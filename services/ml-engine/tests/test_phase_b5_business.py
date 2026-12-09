"""Phase B5 tests: Intra-Document & Cross-Document Contradiction Engine (NLI)
and full Business Mode Orchestrator (`POST /v1/business/analyze/file`).
"""

from __future__ import annotations

import asyncio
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

from app.business_pipeline.contradiction_engine import detect_contradictions
from app.business_pipeline.policy_classifier import (
    PolicyStatementClassifier,
    segment_policy_text,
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


def test_intra_document_password_expiry_contradiction(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_provider", "offline")
    monkeypatch.setattr(settings, "enable_local_nli", False)

    text = (
        "3. Password Management\n"
        "All employee passwords must expire every 90 days and must be rotated by the IT Administrator.\n"
        "8. Authentication Exceptions\n"
        "Employee passwords do not expire unless an active account compromise is suspected."
    )
    stmts = segment_policy_text(text)
    preds = PolicyStatementClassifier().classify_batch(stmts, language="en")

    res = asyncio.run(
        detect_contradictions(
            statements=stmts,
            predictions=preds,
            check_cross_doc_contradictions=False,
            language="en",
        )
    )

    assert len(res.contradictions) >= 1
    c = res.contradictions[0]
    assert c.is_cross_document is False
    assert c.nli_score > 0.72
    assert c.severity in {"CRITICAL", "HIGH"}
    assert "90 days" in c.source_excerpt or "90 days" in c.target_excerpt
    assert res.consistency_sub_score < 100
    assert res.nli_backend_used == "hybrid_numeric_fallback"


def test_scope_differentiation_does_not_false_positive_privileged_vs_standard(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_provider", "offline")
    monkeypatch.setattr(settings, "enable_local_nli", False)

    text = (
        "3. Access Reviews\n"
        "Privileged admin accounts must be reviewed quarterly by the CISO with logs retained in Jira.\n"
        "Standard user accounts must be reviewed annually by the IT Administrator with logs retained in Jira."
    )
    stmts = segment_policy_text(text)
    preds = PolicyStatementClassifier().classify_batch(stmts, language="en")

    res = asyncio.run(
        detect_contradictions(
            statements=stmts,
            predictions=preds,
            check_cross_doc_contradictions=False,
            language="en",
        )
    )

    assert res.contradictions == []
    assert res.consistency_sub_score == 100


def test_romanian_cadence_and_byod_polarity_contradictions(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_provider", "offline")
    monkeypatch.setattr(settings, "enable_local_nli", False)

    text = (
        "4. Backup si Restaurare\n"
        "Administratorul IT trebuie să testeze restaurarea backup-urilor lunar și să arhiveze raportul.\n"
        "7. Continuitate Operationala\n"
        "Testarea restaurării backup-urilor se efectuează anual de către Administratorul IT.\n"
        "9. Dispozitive Personale (BYOD)\n"
        "Utilizarea dispozitivelor personale (BYOD) pentru accesul la email este strict interzisă.\n"
        "12. Munca la Distanta\n"
        "Utilizarea dispozitivelor personale (BYOD) pentru accesul la email este permisă angajaților."
    )
    stmts = segment_policy_text(text)
    preds = PolicyStatementClassifier().classify_batch(stmts, language="ro")

    res = asyncio.run(
        detect_contradictions(
            statements=stmts,
            predictions=preds,
            check_cross_doc_contradictions=False,
            language="ro",
        )
    )

    assert len(res.contradictions) >= 2
    combined_excerpts = " ".join(
        f"{c.source_excerpt} {c.target_excerpt}" for c in res.contradictions
    ).lower()
    assert "lunar" in combined_excerpts and "anual" in combined_excerpts
    assert "interzis" in combined_excerpts and "permis" in combined_excerpts
    assert res.consistency_sub_score <= 60


def test_cross_document_contradiction_e2e_with_postgres_persistence(monkeypatch) -> None:
    """Phase B5 Acceptance Criterion:
    Uploading two test policies containing a deliberate contradiction
    ('backup restore tested monthly' vs. 'backup restore tested annually')
    detects and flags the exact conflicting excerpts across both documents
    with `is_cross_document: true` and persists to PostgreSQL PolicyContradiction.
    """
    monkeypatch.setattr(settings, "llm_provider", "offline")
    monkeypatch.setattr(settings, "enable_local_nli", False)

    uid = uuid.uuid4().hex[:10]
    user_id = f"usr_b5_{uid}"
    ws_id = f"ws_b5_{uid}"
    pol1_id = f"pol_b5_1_{uid}"
    pol2_id = f"pol_b5_2_{uid}"

    # Seed temporary User + CorporateWorkspace + 2 PolicyDocument shells
    with psycopg.connect(settings.psycopg_dsn) as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO "User" (id, email, name, "emailVerified", "preferredMode", "createdAt", "updatedAt")
            VALUES (%s, %s, 'Phase B5 Tester', true, 'BUSINESS'::"WorkspaceMode", NOW(), NOW());
            """,
            (user_id, f"b5-{uid}@example.com"),
        )
        cur.execute(
            """
            INSERT INTO "CorporateWorkspace" (id, "ownerId", name, industry, "defaultFrameworks", "createdAt", "updatedAt")
            VALUES (%s, %s, 'Phase B5 Test Corp', 'IT', ARRAY['NIS2_RO', 'ISO_27001_2022']::"ComplianceFramework"[], NOW(), NOW());
            """,
            (ws_id, user_id),
        )
        cur.execute(
            """
            INSERT INTO "PolicyDocument" (id, "workspaceId", title, category, language, "targetFrameworks", status, "createdAt", "updatedAt")
            VALUES
              (%s, %s, 'IT Backup & Continuity Policy', 'IT_SECURITY_POLICY'::"PolicyCategory", 'en', ARRAY['ISO_27001_2022']::"ComplianceFramework"[], 'CLASSIFYING'::"ScanStatus", NOW(), NOW()),
              (%s, %s, 'Disaster Recovery Runbook SOP', 'PROCEDURE_SOP'::"PolicyCategory", 'en', ARRAY['ISO_27001_2022', 'SOP_QUALITY']::"ComplianceFramework"[], 'CLASSIFYING'::"ScanStatus", NOW(), NOW());
            """,
            (pol1_id, ws_id, pol2_id, ws_id),
        )
        conn.commit()

    try:
        # Policy 1: Backup restore tested MONTHLY
        pdf_1 = _build_pdf(
            [
                [
                    "IT BACKUP AND CONTINUITY POLICY",
                    "Document ID: POL-BKP-001 | Version: 1.0",
                    "Policy Owner: CISO | Approved by: CTO",
                    "Effective Date: 2026-01-15 | Next Review Date: 2027-01-15",
                    "Classification: Internal | Target Audience: IT Operations",
                    "1. Backup Restore Verification",
                    "1.1. The IT Administrator must ensure backup restore is tested monthly",
                    "with restoration reports archived in Jira for at least 12 months.",
                ]
            ]
        )
        r1 = client.post(
            "/v1/business/analyze/file",
            headers={"X-Service-Token": settings.ml_service_token},
            files={"file": ("backup_policy.pdf", pdf_1, "application/pdf")},
            data={
                "workspace_id": ws_id,
                "policy_id": pol1_id,
                "category": "IT_SECURITY_POLICY",
                "target_frameworks": json.dumps(["ISO_27001_2022"]),
                "language_hint": "en",
                "check_cross_doc_contradictions": "true",
            },
        )
        assert r1.status_code == 200, r1.text
        b1 = r1.json()
        assert b1["metrics"]["persisted_statements"] >= 1
        assert b1["contradictions"] == []

        # Policy 2: Backup restore tested ANNUALLY (deliberate cross-document contradiction!)
        pdf_2 = _build_pdf(
            [
                [
                    "DISASTER RECOVERY RUNBOOK SOP",
                    "Document ID: SOP-DR-002 | Version: 1.0",
                    "Policy Owner: IT Ops Lead | Approved by: CISO",
                    "Effective Date: 2026-06-01 | Next Review Date: 2027-06-01",
                    "Classification: Internal | Target Audience: IT Operations",
                    "2. Recovery Testing Schedule",
                    "2.1. Backup restore must be tested annually by the IT Administrator",
                    "and the resulting verification report must be stored in Jira.",
                ]
            ]
        )
        r2 = client.post(
            "/v1/business/analyze/file",
            headers={"X-Service-Token": settings.ml_service_token},
            files={"file": ("dr_runbook.pdf", pdf_2, "application/pdf")},
            data={
                "workspace_id": ws_id,
                "policy_id": pol2_id,
                "category": "PROCEDURE_SOP",
                "target_frameworks": json.dumps(["ISO_27001_2022", "SOP_QUALITY"]),
                "language_hint": "en",
                "check_cross_doc_contradictions": "true",
            },
        )
        assert r2.status_code == 200, r2.text
        b2 = r2.json()

        cross_docs = [c for c in b2["contradictions"] if c["is_cross_document"] is True]
        assert len(cross_docs) >= 1, f"Expected cross-doc contradiction, got {b2['contradictions']}"
        hit = cross_docs[0]
        assert hit["target_policy_id"] == pol1_id
        assert hit["target_policy_title"] == "IT Backup & Continuity Policy"
        assert "annually" in hit["source_excerpt"].lower()
        assert "monthly" in hit["target_excerpt"].lower()
        assert hit["nli_score"] > 0.72
        assert b2["sub_scores"]["consistency"] < 100
        assert b2["metrics"]["persisted_contradictions"] >= 1

        # Verify persisted row in PostgreSQL PolicyContradiction table
        with psycopg.connect(settings.psycopg_dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT "isCrossDocument", "sourcePolicyId", "targetPolicyId", "nliScore"
                FROM "PolicyContradiction"
                WHERE "workspaceId" = %s;
                """,
                (ws_id,),
            )
            db_rows = cur.fetchall()
        assert len(db_rows) >= 1
        assert db_rows[0][0] is True
        assert db_rows[0][1] == pol2_id
        assert db_rows[0][2] == pol1_id
        assert float(db_rows[0][3]) > 0.72
    finally:
        # Clean up temp user (cascades CorporateWorkspace, PolicyDocument, PolicyStatement, PolicyContradiction)
        with psycopg.connect(settings.psycopg_dsn) as conn, conn.cursor() as cur:
            cur.execute('DELETE FROM "User" WHERE id = %s;', (user_id,))
            conn.commit()
