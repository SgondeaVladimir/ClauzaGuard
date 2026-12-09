"""Phase B6 tests: Semantic Policy Version Diffing (V1 -> V2) via BAAI/bge-m3
and `POST /v1/business/diff-versions`, plus superseded-parent exclusion in cross-doc checks.
"""

from __future__ import annotations

import io
import json
import uuid

import psycopg
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
)

from app.core.config import settings
from app.main import app

client = TestClient(app)


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_pdf(pages_lines: list[list[str]]) -> bytes:
    writer = PdfWriter()
    for lines in pages_lines:
        page = writer.add_blank_page(width=595, height=842)
        font_dict = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        font_ref = writer._add_object(font_dict)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
        )
        ops = ["BT", "/F1 10.5 Tf", "45 785 Td", "18 TL"]
        for idx, line in enumerate(lines):
            escaped = _escape_pdf_text(line)
            ops.append(f"({escaped}) Tj" if idx == 0 else f"T* ({escaped}) Tj")
        ops.append("ET")
        stream = DecodedStreamObject()
        stream.set_data("\n".join(ops).encode("latin-1", errors="ignore"))
        content_ref = writer._add_object(stream)
        page[NameObject("/Contents")] = ArrayObject([content_ref])
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _persist_audit_to_db(
    conn: psycopg.Connection,
    *,
    policy_id: str,
    ml_payload: dict,
) -> None:
    """Mirror Next.js BFF `persistBusinessAuditResult` so `diff_policy_versions` reads full scores,
    findings, and control assessments from PostgreSQL.
    """
    with conn.cursor() as cur:
        sub = ml_payload["sub_scores"]
        cur.execute(
            """
            UPDATE "PolicyDocument"
            SET status = 'COMPLETED'::"ScanStatus",
                language = %s,
                "readinessScore" = %s,
                "complianceSubScore" = %s,
                "claritySubScore" = %s,
                "consistencySubScore" = %s,
                "governanceSubScore" = %s,
                "executiveSummary" = %s,
                "updatedAt" = NOW()
            WHERE id = %s;
            """,
            (
                ml_payload["detected_language"],
                ml_payload["readiness_score"],
                sub["compliance"],
                sub["clarity"],
                sub["consistency"],
                sub["governance"],
                ml_payload["executive_summary"],
                policy_id,
            ),
        )

        for finding in ml_payload.get("findings", []):
            cur.execute(
                """
                INSERT INTO "PolicyFinding" (
                    id, "policyId", "statementIndex", "sectionHeading", "originalText",
                    "pageNumber", "findingType", severity, confidence, "issueTitle",
                    explanation, "auditImpact", "suggestedRewrite", "suggestedOwner",
                    "remediationEffort", "citedControlCode"
                )
                VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s::"PolicyFindingType", %s::"FindingSeverity", %s, %s,
                    %s, %s, %s, %s,
                    %s, %s
                );
                """,
                (
                    f"pf_{uuid.uuid4().hex[:14]}",
                    policy_id,
                    finding.get("statement_index"),
                    finding.get("section_heading"),
                    finding.get("original_text"),
                    finding.get("page_number"),
                    finding["finding_type"],
                    finding["severity"],
                    finding["confidence"],
                    finding["issue_title"],
                    finding["explanation"],
                    finding["audit_impact"],
                    finding.get("suggested_rewrite"),
                    finding.get("suggested_owner"),
                    finding.get("remediation_effort"),
                    finding.get("cited_control_code"),
                ),
            )

        cur.execute('SELECT "controlCode", id FROM "ComplianceControl";')
        control_map = {row[0]: row[1] for row in cur.fetchall()}

        for assess in ml_payload.get("control_assessments", []):
            ctrl_id = control_map.get(assess["control_code"])
            if not ctrl_id:
                continue
            cur.execute(
                """
                INSERT INTO "ControlAssessment" (
                    id, "policyId", "controlId", status, "matchedSection",
                    "matchedStatementIndex", "evidenceSnippet", "gapExplanation",
                    "draftedClause"
                )
                VALUES (%s, %s, %s, %s::"ControlCoverageStatus", %s, %s, %s, %s, %s);
                """,
                (
                    f"ca_{uuid.uuid4().hex[:14]}",
                    policy_id,
                    ctrl_id,
                    assess["status"],
                    assess.get("matched_section"),
                    assess.get("matched_statement_index"),
                    assess.get("evidence_snippet"),
                    assess.get("gap_explanation"),
                    assess.get("drafted_clause"),
                ),
            )
        conn.commit()


def test_diff_versions_rejects_missing_token_and_unknown_policy() -> None:
    r_unauth = client.post(
        "/v1/business/diff-versions",
        json={"old_policy_id": "missing_old", "new_policy_id": "missing_new"},
    )
    assert r_unauth.status_code == 401

    r_404 = client.post(
        "/v1/business/diff-versions",
        headers={"X-Service-Token": settings.ml_service_token},
        json={"old_policy_id": "nonexistent_v1", "new_policy_id": "nonexistent_v2"},
    )
    assert r_404.status_code == 404


def test_version_diff_v1_to_v2_readiness_jump_and_transitions(monkeypatch) -> None:
    """Uploading V1 (weak, outdated IT policy) followed by V2 (fixed governance, NIS2 24h/72h
    DNSC notifications, mandatory MFA, monthly backups) must:
    - Increase overall Readiness Score (`overall_delta > 0`) and governance score
    - Report resolved findings & upgraded (`IMPROVED`) control transitions
    - Detect semantic `ADDED` / `MODIFIED` clause changes via `BAAI/bge-m3` embeddings
    - NOT flag a false cross-document contradiction between V2 and its superseded parent V1.
    """
    monkeypatch.setattr(settings, "llm_provider", "offline")
    monkeypatch.setattr(settings, "enable_local_nli", False)

    uid = uuid.uuid4().hex[:10]
    user_id = f"usr_b6_{uid}"
    ws_id = f"ws_b6_{uid}"
    v1_id = f"pol_b6_v1_{uid}"
    v2_id = f"pol_b6_v2_{uid}"

    with psycopg.connect(settings.psycopg_dsn) as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO "User" (id, email, name, "emailVerified", "preferredMode", "createdAt", "updatedAt")
            VALUES (%s, %s, 'Phase B6 Tester', true, 'BUSINESS'::"WorkspaceMode", NOW(), NOW());
            """,
            (user_id, f"b6-{uid}@example.com"),
        )
        cur.execute(
            """
            INSERT INTO "CorporateWorkspace" (id, "ownerId", name, industry, "defaultFrameworks", "createdAt", "updatedAt")
            VALUES (%s, %s, 'Phase B6 Corp', 'FinTech', ARRAY['NIS2_RO', 'ISO_27001_2022']::"ComplianceFramework"[], NOW(), NOW());
            """,
            (ws_id, user_id),
        )
        cur.execute(
            """
            INSERT INTO "PolicyDocument" (id, "workspaceId", "versionNumber", title, category, language, "targetFrameworks", status, "createdAt", "updatedAt")
            VALUES (%s, %s, 1, 'Corporate IT Security Policy', 'IT_SECURITY_POLICY'::"PolicyCategory", 'en', ARRAY['NIS2_RO', 'ISO_27001_2022']::"ComplianceFramework"[], 'CLASSIFYING'::"ScanStatus", NOW(), NOW());
            """,
            (v1_id, ws_id),
        )
        conn.commit()

    try:
        # V1: weak modals, repealed ISO 27001:2013 & CERT-RO, missing owner/review dates, no DNSC 24h/72h
        pdf_v1 = _build_pdf(
            [
                [
                    "CORPORATE IT SECURITY POLICY",
                    "Effective Date: 2021-03-01",
                    "Aligned with ISO 27001:2013 and CERT-RO guidelines under Legea 362/2018.",
                    "1. Access Control",
                    "1.1. Employees should periodically change passwords and try to use strong credentials.",
                    "2. Backup Operations",
                    "2.1. Backups should be tested annually as soon as possible when time permits.",
                    "3. Incident Handling",
                    "3.1. Security incidents should be reported promptly to management.",
                ]
            ]
        )

        r_v1 = client.post(
            "/v1/business/analyze/file",
            headers={"X-Service-Token": settings.ml_service_token},
            files={"file": ("it_policy_v1.pdf", pdf_v1, "application/pdf")},
            data={
                "workspace_id": ws_id,
                "policy_id": v1_id,
                "category": "IT_SECURITY_POLICY",
                "target_frameworks": json.dumps(["NIS2_RO", "ISO_27001_2022"]),
                "language_hint": "en",
                "check_cross_doc_contradictions": "true",
            },
        )
        assert r_v1.status_code == 200, r_v1.text
        v1_data = r_v1.json()

        with psycopg.connect(settings.psycopg_dsn) as conn:
            _persist_audit_to_db(conn, policy_id=v1_id, ml_payload=v1_data)
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO "PolicyDocument" (
                        id, "workspaceId", "parentPolicyId", "versionNumber",
                        title, category, language, "targetFrameworks", status, "createdAt", "updatedAt"
                    )
                    VALUES (
                        %s, %s, %s, 2,
                        'Corporate IT Security Policy', 'IT_SECURITY_POLICY'::"PolicyCategory", 'en',
                        ARRAY['NIS2_RO', 'ISO_27001_2022']::"ComplianceFramework"[], 'CLASSIFYING'::"ScanStatus",
                        NOW(), NOW()
                    );
                    """,
                    (v2_id, ws_id, v1_id),
                )
                conn.commit()

        # V2: complete governance metadata, OUG 155/2024 + ISO 27001:2022, concrete 24h/72h DNSC SLAs,
        # mandatory MFA, monthly backups, SIEM logging, quarterly access reviews.
        pdf_v2 = _build_pdf(
            [
                [
                    "CORPORATE IT SECURITY POLICY",
                    "Document ID: POL-SEC-001 | Version: 2.0",
                    "Policy Owner: Chief Information Security Officer (CISO) | Approved by: Chief Executive Officer (CEO)",
                    "Effective Date: 2026-06-01 | Next Review Date: 2027-06-01",
                    "Classification: Internal | Target Audience: All Employees and Contractors",
                    "Aligned with OUG 155/2024 (NIS2 Romania) and ISO/IEC 27001:2022.",
                    "1. Access Control and Multi-Factor Authentication",
                    "1.1. The IT Administrator must enforce phishing-resistant multi-factor authentication (MFA)",
                    "for all corporate accounts, VPN connections, and privileged administrative interfaces, with audit logs retained in SIEM.",
                    "1.2. The CISO must perform quarterly access rights reviews for all privileged accounts and retain signed Jira approval records.",
                    "2. Backup Operations and Business Continuity",
                    "2.1. The IT Administrator must execute automated encrypted daily backups with immutable offline copies",
                    "and test full backup restoration monthly, archiving restoration verification reports in Jira.",
                    "3. Incident Handling and DNSC Reporting",
                    "3.1. Upon detecting a significant cybersecurity incident, the CISO must submit an early warning",
                    "to the National Cyber Security Directorate (DNSC) within 24 hours, a formal incident notification within 72 hours,",
                    "and a final root-cause report within 30 days via the DNSC PNRISC portal.",
                    "4. Vulnerability Management and Patching",
                    "4.1. The Security Operations Lead must remediate critical CVSS vulnerabilities within 72 hours",
                    "and run automated vulnerability scans monthly across all production servers.",
                ]
            ]
        )

        r_v2 = client.post(
            "/v1/business/analyze/file",
            headers={"X-Service-Token": settings.ml_service_token},
            files={"file": ("it_policy_v2.pdf", pdf_v2, "application/pdf")},
            data={
                "workspace_id": ws_id,
                "policy_id": v2_id,
                "category": "IT_SECURITY_POLICY",
                "target_frameworks": json.dumps(["NIS2_RO", "ISO_27001_2022"]),
                "language_hint": "en",
                "check_cross_doc_contradictions": "true",
            },
        )
        assert r_v2.status_code == 200, r_v2.text
        v2_data = r_v2.json()

        # V2 changed backup cadence from 'annually' (V1) to 'monthly' (V2):
        # Must NOT flag a false cross-doc contradiction against its own superseded parent V1!
        cross_vs_parent = [
            c
            for c in v2_data.get("contradictions", [])
            if c.get("target_policy_id") == v1_id
        ]
        assert cross_vs_parent == [], (
            f"V2 must not contradict its superseded parent V1, got: {cross_vs_parent}"
        )

        with psycopg.connect(settings.psycopg_dsn) as conn:
            _persist_audit_to_db(conn, policy_id=v2_id, ml_payload=v2_data)

        # Now call POST /v1/business/diff-versions
        r_diff = client.post(
            "/v1/business/diff-versions",
            headers={"X-Service-Token": settings.ml_service_token},
            json={"old_policy_id": v1_id, "new_policy_id": v2_id},
        )
        assert r_diff.status_code == 200, r_diff.text
        diff = r_diff.json()

        assert diff["old_policy_id"] == v1_id
        assert diff["new_policy_id"] == v2_id
        assert diff["old_version"] == 1
        assert diff["new_version"] == 2

        score_delta = diff["score_delta"]
        assert score_delta["overall_delta"] > 0, (
            f"Expected Readiness Score improvement, got {score_delta}"
        )
        assert score_delta["governance_delta"] > 0, (
            f"Expected governance sub-score improvement, got {score_delta}"
        )
        assert score_delta["new_overall"] > score_delta["old_overall"]

        # Resolved findings must capture eliminated V1 defects (weak modals / repealed laws / missing metadata)
        assert len(diff["resolved_findings"]) >= 2

        # At least one compliance control must transition upward (e.g. MISSING -> PARTIAL/COVERED)
        improved_transitions = [
            t for t in diff["control_transitions"] if t["direction"] == "IMPROVED"
        ]
        assert len(improved_transitions) >= 1, (
            f"Expected upgraded controls in V2, got {diff['control_transitions']}"
        )

        # Semantic clause changes must report ADDED / MODIFIED clauses
        assert len(diff["clause_changes"]) >= 1
        change_types = {c["change_type"] for c in diff["clause_changes"]}
        assert change_types & {"ADDED", "MODIFIED"}
        assert "Audit Readiness:" in diff["summary"]
    finally:
        with psycopg.connect(settings.psycopg_dsn) as conn, conn.cursor() as cur:
            cur.execute('DELETE FROM "User" WHERE id = %s;', (user_id,))
            conn.commit()
