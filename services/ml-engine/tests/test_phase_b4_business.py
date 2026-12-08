"""Phase B4 unit & integration tests: Bidirectional Compliance Gap Mapper,
SOP Logic Auditor, Policy Synthesizer, and Deterministic Audit Readiness Score.
"""

from __future__ import annotations

import io
import json

from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
)

from app.business_pipeline.gap_mapper import (
    ControlAssessmentItem,
    compute_compliance_sub_score,
    list_valid_control_codes,
)
from app.business_pipeline.policy_classifier import segment_policy_text
from app.business_pipeline.policy_synthesizer import (
    compute_consistency_sub_score,
    compute_readiness_score,
    verify_control_code,
)
from app.business_pipeline.sop_logic_auditor import audit_sop_logic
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


def test_deterministic_readiness_compliance_and_consistency_formulas() -> None:
    # Compliance: 2 COVERED (2.0) + 1 PARTIAL (0.45) + 1 MISSING (0.0) = 2.45 / 4 = 61.25 -> 61
    sample_assessments = [
        ControlAssessmentItem(
            control_id="1",
            control_code="C1",
            framework="NIS2_RO",
            control_title="T1",
            category="Cat",
            statutory_reference="Ref",
            status="COVERED",
        ),
        ControlAssessmentItem(
            control_id="2",
            control_code="C2",
            framework="NIS2_RO",
            control_title="T2",
            category="Cat",
            statutory_reference="Ref",
            status="COVERED",
        ),
        ControlAssessmentItem(
            control_id="3",
            control_code="C3",
            framework="NIS2_RO",
            control_title="T3",
            category="Cat",
            statutory_reference="Ref",
            status="PARTIAL",
        ),
        ControlAssessmentItem(
            control_id="4",
            control_code="C4",
            framework="NIS2_RO",
            control_title="T4",
            category="Cat",
            statutory_reference="Ref",
            status="MISSING",
        ),
    ]
    assert compute_compliance_sub_score(sample_assessments) == 61

    # Consistency: 100 - 20*1 - 8*2 = 64
    assert compute_consistency_sub_score(high_contradictions=1, medium_contradictions=2) == 64

    # Readiness: round(0.45*61 + 0.25*70 + 0.15*64 + 0.15*80) = round(27.45 + 17.5 + 9.6 + 12.0) = 67
    assert (
        compute_readiness_score(
            compliance_sub_score=61,
            clarity_sub_score=70,
            consistency_sub_score=64,
            governance_sub_score=80,
        )
        == 67
    )


def test_verify_control_code_blocks_invented_ids() -> None:
    valid = {"NIS2_RO_ART13_24H", "ISO27001_A8_13"}
    assert verify_control_code("NIS2_RO_ART13_24H", valid) == "NIS2_RO_ART13_24H"
    assert verify_control_code("NIS2_HALLUCINATED_999", valid) is None
    assert (
        verify_control_code("NIS2_HALLUCINATED_999", valid, fallback_code="ISO27001_A8_13")
        == "ISO27001_A8_13"
    )


def test_sop_logic_auditor_flags_happy_path_and_passes_resilient_sop() -> None:
    weak_sop_text = (
        "Employee Offboarding Procedure\n"
        "1. HR sends an email to IT when an employee leaves.\n"
        "2. The IT administrator disables the user account.\n"
        "3. Finance collects the company laptop."
    )
    weak_audit = audit_sop_logic(
        statements=segment_policy_text(weak_sop_text),
        language="en",
    )
    weak_codes = {i.code for i in weak_audit.issues}
    assert "SOP_MISSING_ENTRY_CRITERIA" in weak_codes
    assert "SOP_MISSING_EXIT_CRITERIA" in weak_codes
    assert "SOP_SINGLE_POINT_OF_FAILURE" in weak_codes
    assert "SOP_MISSING_EXCEPTION_HANDLING" in weak_codes
    assert "SOP_UNASSIGNED_HANDOFF" in weak_codes
    assert weak_audit.procedural_score == 0

    strong_sop_text = (
        "Employee Offboarding SOP\n"
        "1. Entry Criteria / Trigger: This SOP is triggered when HR logs an approved termination request in Jira.\n"
        "2. Step 1: HR opens a Jira ticket assigned to IT Ops Lead with a 4-hour handoff SLA.\n"
        "3. Escalation: If the IT Ops Lead is unavailable or on leave, escalate within 2 hours to the backup owner (Security Lead).\n"
        "4. Exception Handling: If account revocation fails, halt closure, execute rollback of SSO tokens, and open a P1 incident.\n"
        "5. Exit Criteria / Definition of Done: Ticket is closed once access revocation logs are attached and HR confirms completion."
    )
    strong_audit = audit_sop_logic(
        statements=segment_policy_text(strong_sop_text),
        language="en",
    )
    assert strong_audit.issues == []
    assert strong_audit.procedural_score == 100


def test_phase_b4_partial_it_policy_against_nis2_ro_acceptance_criteria(monkeypatch) -> None:
    """Phase B4 Acceptance Criterion:
    Auditing a partial IT policy against NIS2_RO accurately marks covered controls
    (COVERED), flags missing 24h/72h DNSC reporting as MISSING or PARTIAL, generates
    an insert-ready Romanian/English clause, and outputs a reproducible Readiness Score.
    """
    monkeypatch.setattr(settings, "llm_provider", "offline")

    pdf_bytes = _build_pdf(
        [
            [
                "POLITICA DE SECURITATE INFORMATICA",
                "Cod Document: POL-SEC-2026-01 | Versiune: 2.0",
                "Proprietar: CISO | Aprobat de: Director General",
                "Data intrarii in vigoare: 01.02.2026",
                "Data urmatoarei revizuiri: 01.02.2027",
                "Clasificare: Intern | Aplicabilitate: Toti angajatii",
                "1. Autentificare Multi-Factor (MFA) si Comunicatii",
                "1.1. Administratorul IT trebuie sa impuna autentificare multi-factor (MFA)",
                "pentru toate conturile privilegiate, accesul VPN la distanta si sistemele",
                "critice, utilizand canale criptate pentru comunicatiile de urgenta, cu",
                "evidente pastrate in jurnalul SIEM.",
            ],
            [
                "2. Continuitatea Activitatii si Backup-uri",
                "2.1. Administratorul IT trebuie sa mentina copii de rezerva (backup)",
                "criptate si izolate offsite/imutabile cu obiective RTO 4 ore si RPO 1 ora,",
                "iar restaurarea backup-urilor se testeaza trimestrial de catre Administratorul",
                "IT cu arhivarea raportului de testare in sistemul de tichete Jira.",
                "3. Raportarea Incidentelor",
                "3.1. Incidentele majore ar trebui raportate prompt echipei IT pentru analiza.",
            ],
        ]
    )

    resp1 = client.post(
        "/v1/business/gap-audit",
        headers={"X-Service-Token": settings.ml_service_token},
        files={"file": ("partial_nis2_policy.pdf", pdf_bytes, "application/pdf")},
        data={
            "category": "IT_SECURITY_POLICY",
            "target_frameworks": json.dumps(["NIS2_RO"]),
            "language_hint": "ro",
        },
    )
    assert resp1.status_code == 200, resp1.text
    body1 = resp1.json()

    resp2 = client.post(
        "/v1/business/gap-audit",
        headers={"X-Service-Token": settings.ml_service_token},
        files={"file": ("partial_nis2_policy.pdf", pdf_bytes, "application/pdf")},
        data={
            "category": "IT_SECURITY_POLICY",
            "target_frameworks": json.dumps(["NIS2_RO"]),
            "language_hint": "ro",
        },
    )
    assert resp2.status_code == 200, resp2.text
    body2 = resp2.json()

    # Reproducible deterministic Readiness Score
    assert body1["readiness_score"] == body2["readiness_score"]
    sub = body1["sub_scores"]
    assert body1["readiness_score"] == compute_readiness_score(
        compliance_sub_score=sub["compliance"],
        clarity_sub_score=sub["clarity"],
        consistency_sub_score=sub["consistency"],
        governance_sub_score=sub["governance"],
    )

    by_code = {a["control_code"]: a for a in body1["control_assessments"]}

    # Properly written MFA & Backup controls must be COVERED
    assert by_code["NIS2_RO_ART11_MFA_COMMS"]["status"] == "COVERED"
    assert by_code["NIS2_RO_ART11_BCP_BACKUP"]["status"] == "COVERED"

    # Missing 24h / 72h DNSC reporting must be flagged MISSING or PARTIAL with insert-ready RO clause
    assert by_code["NIS2_RO_ART13_24H"]["status"] in {"MISSING", "PARTIAL"}
    assert by_code["NIS2_RO_ART13_72H"]["status"] in {"MISSING", "PARTIAL"}
    assert by_code["NIS2_RO_ART13_24H"]["drafted_clause"] is not None
    assert "24" in by_code["NIS2_RO_ART13_24H"]["drafted_clause"]
    assert "DNSC" in by_code["NIS2_RO_ART13_24H"]["drafted_clause"]

    # Omitted supply chain control must be MISSING
    assert by_code["NIS2_RO_ART11_SUPPLY_CHAIN"]["status"] == "MISSING"

    # ZERO invented control codes across all findings
    valid_codes = list_valid_control_codes()
    for f in body1["findings"]:
        if f.get("cited_control_code"):
            assert f["cited_control_code"] in valid_codes, (
                f"Hallucinated control code: {f['cited_control_code']}"
            )


def test_draft_missing_control_endpoint_ro_en_and_unknown_404(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_provider", "offline")

    for lang, expected_phrase in (("ro", "24 de ore"), ("en", "24 hours")):
        resp = client.post(
            "/v1/business/draft-missing-control",
            headers={"X-Service-Token": settings.ml_service_token},
            json={
                "control_code": "NIS2_RO_ART13_24H",
                "language": lang,
                "industry": "FinTech",
                "existing_numbering_style": "4.3",
                "document_title": "IT Security Policy",
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["control_code"] == "NIS2_RO_ART13_24H"
        assert data["framework"] == "NIS2_RO"
        assert "4.3" in data["section_title"]
        assert expected_phrase in data["drafted_clause"]
        assert "ISO/DNSC" in data["disclaimer"]

    not_found = client.post(
        "/v1/business/draft-missing-control",
        headers={"X-Service-Token": settings.ml_service_token},
        json={"control_code": "NON_EXISTENT_999", "language": "en"},
    )
    assert not_found.status_code == 404


def test_gap_audit_english_sop_triggers_sop_flow_audit(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_provider", "offline")

    sop_pdf = _build_pdf(
        [
            [
                "STANDARD OPERATING PROCEDURE - DATABASE PATCHING",
                "1. The IT Administrator applies monthly security patches to servers.",
                "2. HR is notified by email once patching completes.",
            ]
        ]
    )
    resp = client.post(
        "/v1/business/gap-audit",
        headers={"X-Service-Token": settings.ml_service_token},
        files={"file": ("db_patching_sop.pdf", sop_pdf, "application/pdf")},
        data={
            "category": "PROCEDURE_SOP",
            "target_frameworks": json.dumps(["SOP_QUALITY"]),
            "language_hint": "en",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["sop_flow_audit"] is not None
    assert body["sop_flow_audit"]["has_escalation_fallback"] is False
    assert body["sop_flow_audit"]["has_exception_handling"] is False
    assert any(f["finding_type"] == "BROKEN_PROCESS_STEP" for f in body["findings"])
