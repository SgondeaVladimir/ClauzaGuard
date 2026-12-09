"""Semantic Policy Version Differ (V1 -> V2 comparison).

Aligns PolicyStatements from `old_policy_id` and `new_policy_id` using their
persisted 1024-d `BAAI/bge-m3` embeddings in PostgreSQL, computing:
- Overall & per-sub-score Readiness Score deltas (e.g. 54 -> 88, +34)
- Resolved findings vs. persistent findings vs. newly introduced findings
- Control coverage transitions (e.g. MISSING -> COVERED, PARTIAL -> COVERED)
- Semantic clause changes (`ADDED`, `REMOVED`, `MODIFIED` with similarity score)
"""

from __future__ import annotations

import logging
from typing import Any, Literal

import psycopg
from pydantic import BaseModel, Field

from app.business_pipeline.gap_mapper import _cosine_sim, _parse_pgvector_text
from app.core.config import settings

logger = logging.getLogger("clauzaguard.business.version_differ")


class ScoreDelta(BaseModel):
    old_overall: int
    new_overall: int
    overall_delta: int
    old_compliance: int
    new_compliance: int
    compliance_delta: int
    old_clarity: int
    new_clarity: int
    clarity_delta: int
    old_consistency: int
    new_consistency: int
    consistency_delta: int
    old_governance: int
    new_governance: int
    governance_delta: int


class FindingDiffItem(BaseModel):
    finding_type: str
    severity: str
    issue_title: str
    section_heading: str | None = None
    cited_control_code: str | None = None


class ControlTransitionItem(BaseModel):
    control_code: str
    framework: str
    old_status: str
    new_status: str
    direction: Literal["IMPROVED", "REGRESSED"]


class ClauseChangeItem(BaseModel):
    change_type: Literal["ADDED", "REMOVED", "MODIFIED"]
    section_heading: str | None = None
    old_text: str | None = None
    new_text: str | None = None
    similarity_score: float | None = None


class VersionDiffResult(BaseModel):
    old_policy_id: str
    new_policy_id: str
    old_title: str
    new_title: str
    old_version: int
    new_version: int
    score_delta: ScoreDelta
    resolved_findings: list[FindingDiffItem] = Field(default_factory=list)
    persistent_findings: list[FindingDiffItem] = Field(default_factory=list)
    new_findings: list[FindingDiffItem] = Field(default_factory=list)
    control_transitions: list[ControlTransitionItem] = Field(default_factory=list)
    clause_changes: list[ClauseChangeItem] = Field(default_factory=list)
    new_contradictions_count: int = 0
    summary: str = ""


_STATUS_RANK = {
    "CONFLICTING": 0,
    "MISSING": 1,
    "PARTIAL": 2,
    "COVERED": 3,
}


def _finding_fingerprint(row: dict[str, Any]) -> str:
    """Stable matching key to detect whether a finding was resolved, persisted, or newly added."""
    ftype = str(row.get("finding_type") or "")
    ctrl = str(row.get("cited_control_code") or "").strip().upper()
    title = str(row.get("issue_title") or "").strip().lower()[:60]
    section = str(row.get("section_heading") or "").strip().lower()[:40]
    if ctrl:
        return f"{ftype}|{ctrl}|{title[:30]}"
    return f"{ftype}|{section}|{title}"


def _load_policy_bundle(
    conn: psycopg.Connection,
    policy_id: str,
) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                id,
                title,
                "versionNumber",
                language,
                "readinessScore",
                "complianceSubScore",
                "claritySubScore",
                "consistencySubScore",
                "governanceSubScore"
            FROM "PolicyDocument"
            WHERE id = %s
            LIMIT 1;
            """,
            (policy_id,),
        )
        doc = cur.fetchone()
        if not doc:
            return None

        cur.execute(
            """
            SELECT "statementIndex", "sectionHeading", "statementType", text, embedding::text
            FROM "PolicyStatement"
            WHERE "policyId" = %s
            ORDER BY "statementIndex" ASC;
            """,
            (policy_id,),
        )
        statements = [
            {
                "statement_index": r[0],
                "section_heading": r[1],
                "statement_type": r[2],
                "text": r[3],
                "embedding": _parse_pgvector_text(r[4]),
            }
            for r in cur.fetchall()
        ]

        cur.execute(
            """
            SELECT "findingType"::text, severity::text, "issueTitle", "sectionHeading", "citedControlCode"
            FROM "PolicyFinding"
            WHERE "policyId" = %s;
            """,
            (policy_id,),
        )
        findings = [
            {
                "finding_type": r[0],
                "severity": r[1],
                "issue_title": r[2],
                "section_heading": r[3],
                "cited_control_code": r[4],
            }
            for r in cur.fetchall()
        ]

        cur.execute(
            """
            SELECT cc."controlCode", cc.framework::text, ca.status::text
            FROM "ControlAssessment" ca
            INNER JOIN "ComplianceControl" cc ON cc.id = ca."controlId"
            WHERE ca."policyId" = %s;
            """,
            (policy_id,),
        )
        assessments = {
            r[0]: {"control_code": r[0], "framework": r[1], "status": r[2]}
            for r in cur.fetchall()
        }

        cur.execute(
            """
            SELECT COUNT(*) FROM "PolicyContradiction"
            WHERE "sourcePolicyId" = %s AND resolved = false;
            """,
            (policy_id,),
        )
        open_contradictions = int(cur.fetchone()[0])

    return {
        "id": doc[0],
        "title": doc[1],
        "version_number": int(doc[2] or 1),
        "language": doc[3] or "ro",
        "readiness_score": int(doc[4] or 0),
        "compliance_sub_score": int(doc[5] or 0),
        "clarity_sub_score": int(doc[6] or 0),
        "consistency_sub_score": int(doc[7] or 100),
        "governance_sub_score": int(doc[8] or 0),
        "statements": statements,
        "findings": findings,
        "assessments": assessments,
        "open_contradictions": open_contradictions,
    }


def diff_policy_versions(
    *,
    old_policy_id: str,
    new_policy_id: str,
) -> VersionDiffResult:
    """Compare two audited PolicyDocument versions via BAAI/bge-m3 semantic alignment."""
    with psycopg.connect(settings.psycopg_dsn) as conn:
        old_doc = _load_policy_bundle(conn, old_policy_id)
        new_doc = _load_policy_bundle(conn, new_policy_id)

    if old_doc is None:
        raise ValueError(f"Old policy '{old_policy_id}' not found.")
    if new_doc is None:
        raise ValueError(f"New policy '{new_policy_id}' not found.")

    score_delta = ScoreDelta(
        old_overall=old_doc["readiness_score"],
        new_overall=new_doc["readiness_score"],
        overall_delta=new_doc["readiness_score"] - old_doc["readiness_score"],
        old_compliance=old_doc["compliance_sub_score"],
        new_compliance=new_doc["compliance_sub_score"],
        compliance_delta=new_doc["compliance_sub_score"] - old_doc["compliance_sub_score"],
        old_clarity=old_doc["clarity_sub_score"],
        new_clarity=new_doc["clarity_sub_score"],
        clarity_delta=new_doc["clarity_sub_score"] - old_doc["clarity_sub_score"],
        old_consistency=old_doc["consistency_sub_score"],
        new_consistency=new_doc["consistency_sub_score"],
        consistency_delta=new_doc["consistency_sub_score"] - old_doc["consistency_sub_score"],
        old_governance=old_doc["governance_sub_score"],
        new_governance=new_doc["governance_sub_score"],
        governance_delta=new_doc["governance_sub_score"] - old_doc["governance_sub_score"],
    )

    # 1. Diff findings (resolved vs persistent vs newly introduced)
    old_by_fp: dict[str, dict[str, Any]] = {}
    for f in old_doc["findings"]:
        old_by_fp.setdefault(_finding_fingerprint(f), f)
    new_by_fp: dict[str, dict[str, Any]] = {}
    for f in new_doc["findings"]:
        new_by_fp.setdefault(_finding_fingerprint(f), f)

    resolved = [
        FindingDiffItem(**f)
        for fp, f in old_by_fp.items()
        if fp not in new_by_fp
    ]
    persistent = [
        FindingDiffItem(**f)
        for fp, f in new_by_fp.items()
        if fp in old_by_fp
    ]
    newly_added = [
        FindingDiffItem(**f)
        for fp, f in new_by_fp.items()
        if fp not in old_by_fp
    ]

    # 2. Control coverage status transitions (IMPROVED vs REGRESSED)
    transitions: list[ControlTransitionItem] = []
    for code, new_a in new_doc["assessments"].items():
        old_a = old_doc["assessments"].get(code)
        if not old_a:
            continue
        old_rank = _STATUS_RANK.get(old_a["status"], 1)
        new_rank = _STATUS_RANK.get(new_a["status"], 1)
        if new_rank > old_rank:
            transitions.append(
                ControlTransitionItem(
                    control_code=code,
                    framework=new_a["framework"],
                    old_status=old_a["status"],
                    new_status=new_a["status"],
                    direction="IMPROVED",
                )
            )
        elif new_rank < old_rank:
            transitions.append(
                ControlTransitionItem(
                    control_code=code,
                    framework=new_a["framework"],
                    old_status=old_a["status"],
                    new_status=new_a["status"],
                    direction="REGRESSED",
                )
            )

    # 3. Semantic statement alignment using BAAI/bge-m3 cosine similarity (greedy 1-to-1)
    old_stmts = [s for s in old_doc["statements"] if len(s["text"].strip()) >= 15]
    new_stmts = [s for s in new_doc["statements"] if len(s["text"].strip()) >= 15]

    pairs: list[tuple[float, int, int]] = []
    for oi, os_item in enumerate(old_stmts):
        for ni, ns_item in enumerate(new_stmts):
            sim = (
                1.0
                if os_item["text"].strip() == ns_item["text"].strip()
                else _cosine_sim(os_item["embedding"], ns_item["embedding"])
            )
            if sim >= 0.60:
                pairs.append((sim, oi, ni))

    pairs.sort(key=lambda x: x[0], reverse=True)
    matched_old: set[int] = set()
    matched_new: set[int] = set()
    clause_changes: list[ClauseChangeItem] = []

    for sim, oi, ni in pairs:
        if oi in matched_old or ni in matched_new:
            continue
        matched_old.add(oi)
        matched_new.add(ni)
        os_item = old_stmts[oi]
        ns_item = new_stmts[ni]
        if sim < 0.96 and os_item["text"].strip() != ns_item["text"].strip():
            clause_changes.append(
                ClauseChangeItem(
                    change_type="MODIFIED",
                    section_heading=ns_item["section_heading"] or os_item["section_heading"],
                    old_text=os_item["text"],
                    new_text=ns_item["text"],
                    similarity_score=round(sim, 4),
                )
            )

    for oi, os_item in enumerate(old_stmts):
        if oi not in matched_old:
            clause_changes.append(
                ClauseChangeItem(
                    change_type="REMOVED",
                    section_heading=os_item["section_heading"],
                    old_text=os_item["text"],
                    new_text=None,
                    similarity_score=None,
                )
            )

    for ni, ns_item in enumerate(new_stmts):
        if ni not in matched_new:
            clause_changes.append(
                ClauseChangeItem(
                    change_type="ADDED",
                    section_heading=ns_item["section_heading"],
                    old_text=None,
                    new_text=ns_item["text"],
                    similarity_score=None,
                )
            )

    sign = "+" if score_delta.overall_delta >= 0 else ""
    improved_ctrls = sum(1 for t in transitions if t.direction == "IMPROVED")
    is_ro = new_doc["language"] == "ro"
    summary = (
        f"Audit Readiness: {score_delta.old_overall} → {score_delta.new_overall} ({sign}{score_delta.overall_delta}). "
        f"{len(resolved)} constatări remediate, {improved_ctrls} controale îmbunătățite, "
        f"{len(newly_added)} probleme noi și {len(clause_changes)} modificări semantice de clauze."
        if is_ro
        else f"Audit Readiness: {score_delta.old_overall} -> {score_delta.new_overall} ({sign}{score_delta.overall_delta}). "
        f"{len(resolved)} findings resolved, {improved_ctrls} controls upgraded, "
        f"{len(newly_added)} newly introduced issues, and {len(clause_changes)} semantic clause changes."
    )

    logger.info(
        "Diffed policy versions %s (v%d) -> %s (v%d): readiness %d -> %d | resolved=%d new=%d changes=%d",
        old_policy_id,
        old_doc["version_number"],
        new_policy_id,
        new_doc["version_number"],
        score_delta.old_overall,
        score_delta.new_overall,
        len(resolved),
        len(newly_added),
        len(clause_changes),
    )

    return VersionDiffResult(
        old_policy_id=old_policy_id,
        new_policy_id=new_policy_id,
        old_title=old_doc["title"],
        new_title=new_doc["title"],
        old_version=old_doc["version_number"],
        new_version=new_doc["version_number"],
        score_delta=score_delta,
        resolved_findings=resolved,
        persistent_findings=persistent,
        new_findings=newly_added,
        control_transitions=transitions,
        clause_changes=clause_changes[:60],
        new_contradictions_count=new_doc["open_contradictions"],
        summary=summary,
    )
