"""End-to-End Business Mode Pipeline Orchestrator (Stages B1 -> B6).

Executes:
- Stage B1: Docling layout-aware parsing + Governance Metadata & Outdated Law Hygiene
- Stage B2: Local Corporate Secret & Employee PII Scrubber
- Stage B3: Hierarchical Statement Segmentation + Normative Rule-Quality Classifier
- Stage B4: Bidirectional Compliance Control Gap Mapper (Control -> Policy RRF)
- Stage B5: Intra-Document & Cross-Document Contradiction Engine (NLI + Vector)
- Stage B6: SOP Logic Audit + Grounded Redlines + Deterministic 4-Part Readiness Score
- Optional DB Persistence: writes 1024-d `PolicyStatement` vectors and confirmed
  `PolicyContradiction` records directly into PostgreSQL when `policy_id` is supplied.
"""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from typing import Any, Literal

import psycopg

from app.business_pipeline.contradiction_engine import (
    ConfirmedContradiction,
    detect_contradictions,
)
from app.business_pipeline.corp_scrubber import corporate_scrubber
from app.business_pipeline.gap_mapper import (
    list_valid_control_codes,
    load_controls_for_frameworks,
    map_compliance_gaps,
)
from app.business_pipeline.metadata_extractor import extract_policy_metadata
from app.business_pipeline.policy_classifier import (
    PolicyStatementItem,
    PolicyStatementPrediction,
    compute_clarity_sub_score,
    policy_classifier,
    segment_policy_blocks,
)
from app.business_pipeline.policy_synthesizer import (
    build_grounded_control_clause,
    compute_readiness_score,
    policy_synthesizer,
)
from app.business_pipeline.sop_logic_auditor import audit_sop_logic
from app.core.config import settings
from app.pipeline.models import ParsedBlock
from app.pipeline.ocr_parser import normalize_romanian_text, ocr_parser
from app.pipeline.rag_retriever import BgeM3Embedder, format_pgvector

logger = logging.getLogger("clauzaguard.business.orchestrator")


def persist_policy_statements(
    *,
    policy_id: str,
    statements: list[PolicyStatementItem],
    predictions: list[PolicyStatementPrediction],
    statement_embeddings: dict[int, list[float]],
) -> int:
    """Persist redacted PolicyStatements + 1024-d pgvector embeddings into PostgreSQL."""
    if not statements:
        return 0

    pred_by_idx = {p.statement_index: p for p in predictions}
    embeddings = dict(statement_embeddings)

    # Ensure every persisted statement has a valid 1024-d vector (metadata/short lines too)
    missing = [s for s in statements if s.statement_index not in embeddings]
    if missing:
        texts = [
            f"[{s.section_heading}] {s.redacted_text or s.original_text}"
            if s.section_heading
            else (s.redacted_text or s.original_text)
            for s in missing
        ]
        vecs = BgeM3Embedder.encode_batch(texts, batch_size=16)
        for stmt, vec in zip(missing, vecs, strict=True):
            embeddings[stmt.statement_index] = vec

    insert_sql = """
        INSERT INTO "PolicyStatement" (
            id,
            "policyId",
            "statementIndex",
            "sectionHeading",
            "statementType",
            text,
            "pageNumber",
            "boundingBoxJson",
            embedding
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::vector);
    """

    with psycopg.connect(settings.psycopg_dsn) as conn, conn.cursor() as cur:
        cur.execute('DELETE FROM "PolicyStatement" WHERE "policyId" = %s;', (policy_id,))
        for stmt in statements:
            pred = pred_by_idx.get(stmt.statement_index)
            stmt_type = pred.statement_type if pred else "OBLIGATION"
            bbox_json = (
                json.dumps(stmt.bounding_box.model_dump())
                if stmt.bounding_box
                else None
            )
            cur.execute(
                insert_sql,
                (
                    f"ps_{uuid.uuid4().hex[:20]}",
                    policy_id,
                    stmt.statement_index,
                    stmt.section_heading,
                    stmt_type,
                    stmt.redacted_text or stmt.original_text,
                    stmt.page_number,
                    bbox_json,
                    format_pgvector(embeddings[stmt.statement_index]),
                ),
            )
        conn.commit()
    return len(statements)


def persist_policy_contradictions(
    *,
    workspace_id: str,
    source_policy_id: str,
    contradictions: list[ConfirmedContradiction],
) -> int:
    """Persist confirmed intra- and cross-document PolicyContradiction rows into PostgreSQL."""
    insert_sql = """
        INSERT INTO "PolicyContradiction" (
            id,
            "workspaceId",
            "sourcePolicyId",
            "targetPolicyId",
            "isCrossDocument",
            "sourceSection",
            "sourceExcerpt",
            "targetSection",
            "targetExcerpt",
            "nliScore",
            severity,
            "conflictSummary",
            "recommendedFix",
            resolved,
            "createdAt"
        )
        VALUES (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
            %s::"FindingSeverity", %s, %s, false, NOW()
        );
    """
    with psycopg.connect(settings.psycopg_dsn) as conn, conn.cursor() as cur:
        cur.execute(
            'DELETE FROM "PolicyContradiction" WHERE "sourcePolicyId" = %s;',
            (source_policy_id,),
        )
        for item in contradictions:
            target_id = (
                item.target_policy_id
                if (item.is_cross_document and item.target_policy_id)
                else source_policy_id
            )
            cur.execute(
                insert_sql,
                (
                    f"pc_{uuid.uuid4().hex[:20]}",
                    workspace_id,
                    source_policy_id,
                    target_id,
                    item.is_cross_document,
                    item.source_section,
                    item.source_excerpt,
                    item.target_section,
                    item.target_excerpt,
                    item.nli_score,
                    item.severity,
                    item.conflict_summary,
                    item.recommended_fix,
                ),
            )
        conn.commit()
    return len(contradictions)


_CORP_RO_RE = re.compile(
    r"\b(?:politic[ăa]|procedur[ăa]|regulament(?:ul)?|angajaț(?:ii|ilor)|angajat(?:ii|ilor)?|"
    r"trebuie|obligați[ia]|responsabil(?:ul)?|revizuire|aprobat|încălcare|incalcare|"
    r"securitat(?:e|ea)|confidențialitat|conform|către|fără|între|preveder(?:i|ile))\b",
    re.IGNORECASE,
)
_CORP_EN_RE = re.compile(
    r"\b(?:policy|procedure|runbook|employees|must|shall|should|owner|approved|"
    r"review\s+date|effective\s+date|incident|backup|access\s+control|compliance|"
    r"security|escalat(?:e|ion)|audit|within\s+\d+\s+(?:hours|days))\b",
    re.IGNORECASE,
)


def detect_corporate_language(
    text: str,
    language_hint: Literal["ro", "en", "auto"] = "auto",
) -> Literal["ro", "en"]:
    """Detect Romanian vs English accurately on corporate policy & SOP wiki text."""
    if language_hint in {"ro", "en"}:
        return language_hint
    ro_diacritics = sum(text.count(ch) for ch in "ăâîșțĂÂÎȘȚ")
    ro_hits = len(_CORP_RO_RE.findall(text))
    en_hits = len(_CORP_EN_RE.findall(text))
    if ro_diacritics >= 3 or (ro_hits * 2 + ro_diacritics) > (en_hits * 2):
        return "ro"
    if en_hits > 0:
        return "en"
    return "ro"


async def _run_business_pipeline(
    *,
    blocks: list[ParsedBlock],
    detected_lang: Literal["ro", "en"],
    ocr_used: bool,
    workspace_id: str = "",
    policy_id: str | None = None,
    category: str = "IT_SECURITY_POLICY",
    target_frameworks: list[str] | None = None,
    check_cross_doc_contradictions: bool = True,
    started_at: float | None = None,
) -> dict[str, Any]:
    """Shared Stages B1b-B6 execution on layout/text ParsedBlocks."""
    start = started_at if started_at is not None else time.perf_counter()
    frameworks = [
        fw.strip().upper()
        for fw in (target_frameworks or ["NIS2_RO", "ISO_27001_2022"])
        if fw and fw.strip()
    ]
    if not frameworks:
        frameworks = ["SOP_QUALITY"]

    # Stage B2: Local Corporate Secret & Employee PII Scrubbing
    scrubbed_blocks = []
    total_redacted = 0
    redaction_counts: dict[str, int] = {}
    for blk in blocks:
        res = corporate_scrubber.scrub_text(blk.text)
        total_redacted += res.redacted_count
        for cat, n in res.counts_by_category.items():
            redaction_counts[cat] = redaction_counts.get(cat, 0) + n
        scrubbed_blocks.append(blk.model_copy(update={"text": res.redacted_text}))

    full_scrubbed_text = "\n".join(b.text for b in scrubbed_blocks)

    # Stage B1b: Governance Metadata & Outdated Statutory Reference Audit
    metadata = extract_policy_metadata(
        full_text=full_scrubbed_text,
        blocks=scrubbed_blocks,
        language=detected_lang,
    )

    # Stage B3: Hierarchical Statement Segmentation & Normative Quality Classifier
    statements = segment_policy_blocks(scrubbed_blocks)
    for stmt in statements:
        stmt.redacted_text = stmt.original_text

    predictions = policy_classifier.classify_batch(statements, language=detected_lang)
    clarity_score = compute_clarity_sub_score(predictions)

    # Stage B6 (SOP Logic Check when document is a procedure/runbook or SOP_QUALITY selected)
    normalized_cat = (category or "GENERAL_GOVERNANCE").upper().strip()
    run_sop_audit = normalized_cat in {"PROCEDURE_SOP", "INCIDENT_RUNBOOK"} or (
        "SOP_QUALITY" in frameworks
    )
    sop_audit = (
        audit_sop_logic(statements=statements, language=detected_lang)
        if run_sop_audit
        else None
    )

    # Stage B4: Bidirectional Compliance Control Gap Mapper (+ 1024-d statement embeddings)
    gap_result = map_compliance_gaps(
        statements=statements,
        predictions=predictions,
        target_frameworks=frameworks,
        language=detected_lang,
        sop_procedural_score=sop_audit.procedural_score if sop_audit else None,
    )

    # Attach grounded insert-ready boilerplate clauses for MISSING / PARTIAL / CONFLICTING controls
    valid_codes = list_valid_control_codes()
    controls_by_code = {
        c.control_code: c for c in load_controls_for_frameworks(frameworks)
    }
    for assessment in gap_result.assessments:
        if assessment.status in {"MISSING", "PARTIAL", "CONFLICTING"}:
            ctrl_obj = controls_by_code.get(assessment.control_code)
            if ctrl_obj is not None:
                draft = build_grounded_control_clause(
                    ctrl_obj,
                    language=detected_lang,
                )
                assessment.drafted_clause = draft.drafted_clause

    # Stage B5: Intra-Document & Cross-Document Contradiction Engine (NLI + Vector)
    contradiction_result = await detect_contradictions(
        statements=statements,
        predictions=predictions,
        statement_embeddings=gap_result.statement_embeddings,
        workspace_id=workspace_id or None,
        current_policy_id=policy_id,
        check_cross_doc_contradictions=check_cross_doc_contradictions,
        language=detected_lang,
    )

    # Map statement index -> matched control code for grounded citation attachment
    stmt_to_control: dict[int, str] = {}
    for assessment in gap_result.assessments:
        if assessment.matched_statement_index is not None:
            stmt_to_control.setdefault(
                assessment.matched_statement_index, assessment.control_code
            )

    # Stage B6: Synthesize audit-ready redlines for flagged statement defects
    flagged_pairs = [
        (stmt, pred, stmt_to_control.get(stmt.statement_index))
        for stmt, pred in zip(statements, predictions, strict=True)
        if pred.defect_labels and pred.primary_finding_type is not None
    ]
    redlines = (
        await policy_synthesizer.synthesize_redlines_batch(
            flagged_pairs,
            valid_control_codes=valid_codes,
            language=detected_lang,
        )
        if flagged_pairs
        else []
    )

    # Assemble unified findings array matching Section 6.1 contract
    findings: list[dict[str, Any]] = []
    for hf in metadata.hygiene_findings:
        findings.append(
            {
                "statement_index": None,
                "section_heading": "Document Control / Header",
                "original_text": None,
                "page_number": 1,
                "bounding_box": None,
                "finding_type": hf.finding_type,
                "severity": hf.severity,
                "confidence": 1.0,
                "issue_title": hf.issue_title,
                "explanation": hf.explanation,
                "audit_impact": hf.audit_impact,
                "suggested_rewrite": hf.suggested_rewrite,
                "suggested_owner": None,
                "remediation_effort": "QUICK_WIN",
                "cited_control_code": (
                    hf.cited_control_code if hf.cited_control_code in valid_codes else None
                ),
            }
        )

    for (stmt, pred, _fb), redline in zip(flagged_pairs, redlines, strict=True):
        findings.append(
            {
                "statement_index": stmt.statement_index,
                "section_heading": stmt.section_heading,
                "original_text": stmt.redacted_text,
                "page_number": stmt.page_number,
                "bounding_box": (
                    stmt.bounding_box.model_dump() if stmt.bounding_box else None
                ),
                "finding_type": pred.primary_finding_type,
                "severity": pred.severity,
                "confidence": pred.confidence,
                "issue_title": pred.issue_title,
                "explanation": pred.explanation,
                "audit_impact": pred.audit_impact,
                "suggested_rewrite": redline.suggested_rewrite,
                "suggested_owner": redline.suggested_owner,
                "remediation_effort": redline.remediation_effort,
                "cited_control_code": redline.cited_control_code,
            }
        )

    if sop_audit:
        for issue in sop_audit.issues:
            findings.append(
                {
                    "statement_index": None,
                    "section_heading": "SOP Procedural Logic",
                    "original_text": None,
                    "page_number": 1,
                    "bounding_box": None,
                    "finding_type": issue.finding_type,
                    "severity": issue.severity,
                    "confidence": 0.95,
                    "issue_title": issue.issue_title,
                    "explanation": issue.explanation,
                    "audit_impact": issue.audit_impact,
                    "suggested_rewrite": issue.suggested_rewrite,
                    "suggested_owner": None,
                    "remediation_effort": "STRUCTURAL",
                    "cited_control_code": (
                        issue.cited_control_code
                        if issue.cited_control_code in valid_codes
                        else None
                    ),
                }
            )

    # Compute Deterministic 4-Part Audit Readiness Score
    readiness_score = compute_readiness_score(
        compliance_sub_score=gap_result.compliance_sub_score,
        clarity_sub_score=clarity_score,
        consistency_sub_score=contradiction_result.consistency_sub_score,
        governance_sub_score=metadata.governance_score,
    )

    executive_summary = policy_synthesizer.build_executive_summary(
        language=detected_lang,
        readiness_score=readiness_score,
        target_frameworks=frameworks,
        assessments=gap_result.assessments,
        metadata=metadata,
        vague_findings_count=len(flagged_pairs),
        contradictions_count=len(contradiction_result.contradictions),
        sop_audit=sop_audit,
    )

    # Persist 1024-d PolicyStatement vectors & confirmed PolicyContradiction rows when policy_id is given
    persisted_statements = 0
    persisted_contradictions = 0
    if policy_id and policy_id.strip():
        persisted_statements = persist_policy_statements(
            policy_id=policy_id.strip(),
            statements=statements,
            predictions=predictions,
            statement_embeddings=gap_result.statement_embeddings,
        )
        if workspace_id and workspace_id.strip():
            persisted_contradictions = persist_policy_contradictions(
                workspace_id=workspace_id.strip(),
                source_policy_id=policy_id.strip(),
                contradictions=contradiction_result.contradictions,
            )

    elapsed_ms = round((time.perf_counter() - start) * 1000)
    logger.info(
        "Business audit complete (policy=%s | ws=%s): readiness=%d [comp=%d, clar=%d, cons=%d, gov=%d] "
        "| findings=%d | contradictions=%d | redacted=%d | %dms",
        policy_id or "transient",
        workspace_id or "none",
        readiness_score,
        gap_result.compliance_sub_score,
        clarity_score,
        contradiction_result.consistency_sub_score,
        metadata.governance_score,
        len(findings),
        len(contradiction_result.contradictions),
        total_redacted,
        elapsed_ms,
    )

    return {
        "detected_language": detected_lang,
        "readiness_score": readiness_score,
        "sub_scores": {
            "compliance": gap_result.compliance_sub_score,
            "clarity": clarity_score,
            "consistency": contradiction_result.consistency_sub_score,
            "governance": metadata.governance_score,
        },
        "executive_summary": executive_summary,
        "secrets_redacted_count": total_redacted,
        "governance_metadata": metadata.model_dump(exclude={"hygiene_findings"}),
        "findings": findings,
        "control_assessments": [
            a.model_dump(exclude={"top_candidates"}) for a in gap_result.assessments
        ],
        "contradictions": [
            c.model_dump() for c in contradiction_result.contradictions
        ],
        "sop_flow_audit": sop_audit.model_dump() if sop_audit else None,
        "metrics": {
            "statements_count": len(statements),
            "persisted_statements": persisted_statements,
            "persisted_contradictions": persisted_contradictions,
            "controls_evaluated": len(gap_result.assessments),
            "contradiction_candidates": contradiction_result.candidate_pairs_evaluated,
            "nli_backend_used": contradiction_result.nli_backend_used,
            "ocr_used": ocr_used,
            "processing_ms": elapsed_ms,
        },
    }


async def analyze_policy_file(
    *,
    content: bytes,
    filename: str,
    workspace_id: str = "",
    policy_id: str | None = None,
    category: str = "IT_SECURITY_POLICY",
    target_frameworks: list[str] | None = None,
    language_hint: Literal["ro", "en", "auto"] = "auto",
    check_cross_doc_contradictions: bool = True,
) -> dict[str, Any]:
    """Execute full Business Mode Stages B1-B6 on an uploaded PDF/DOCX policy or SOP."""
    start = time.perf_counter()
    parsed = ocr_parser.parse_bytes(content, filename, language_hint=language_hint)
    return await _run_business_pipeline(
        blocks=parsed.blocks,
        detected_lang=parsed.detected_language,
        ocr_used=parsed.ocr_used,
        workspace_id=workspace_id,
        policy_id=policy_id,
        category=category,
        target_frameworks=target_frameworks,
        check_cross_doc_contradictions=check_cross_doc_contradictions,
        started_at=start,
    )


async def analyze_policy_text(
    *,
    raw_text: str,
    workspace_id: str = "",
    policy_id: str | None = None,
    category: str = "PROCEDURE_SOP",
    target_frameworks: list[str] | None = None,
    language_hint: Literal["ro", "en", "auto"] = "auto",
    check_cross_doc_contradictions: bool = True,
) -> dict[str, Any]:
    """Execute Business Mode Stages B1b-B6 on live wiki/HTML policy text (Notion/Confluence/SharePoint)."""
    start = time.perf_counter()
    normalized = normalize_romanian_text(raw_text or "").strip()
    detected_lang = detect_corporate_language(normalized, language_hint=language_hint)

    blocks: list[ParsedBlock] = []
    for idx, line in enumerate(normalized.splitlines()):
        cleaned = re.sub(r"[ \t]+", " ", line).strip()
        if not cleaned:
            continue
        blocks.append(
            ParsedBlock(
                index=idx,
                text=cleaned,
                page_number=1,
                label="text",
                bounding_box=None,
            )
        )

    return await _run_business_pipeline(
        blocks=blocks,
        detected_lang=detected_lang,
        ocr_used=False,
        workspace_id=workspace_id,
        policy_id=policy_id,
        category=category,
        target_frameworks=target_frameworks,
        check_cross_doc_contradictions=check_cross_doc_contradictions,
        started_at=start,
    )
