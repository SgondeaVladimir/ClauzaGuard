"""Phase B3 comprehensive unit & PDF integration tests for Business Mode.

Covers:
1. corp_scrubber.py: RFC1918 private IPs/CIDR, IPv6 ULA, API keys/JWT/DB URLs,
   internal hostnames/AD domains, Romanian CUI/CIF/Trade Register, employee PII,
   preservation of corporate role titles, and ZERO secret leakage in logs.
2. metadata_extractor.py: complete header hygiene, missing review dates, stale
   review dates (>12 months), repealed statutes (Legea 362/2018, ISO 27001:2013,
   Legea 677/2001, CERT-RO), and deterministic governance_score.
3. policy_classifier.py: hierarchical section paths, RO & EN weak modals, vague
   SLAs vs concrete SLAs, passive/missing owners vs named owners, unverifiable
   controls, statutory conflicts (Codul Muncii unlawful fines), and clarity score.
4. POST /v1/business/hygiene-check E2E: real multi-page Romanian IT Security
   Policy PDF upload with secrets, missing review date, outdated laws, and vague
   obligations.
"""

from __future__ import annotations

import io
import logging
from datetime import date

from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
)

from app.business_pipeline.corp_scrubber import CorporateScrubber
from app.business_pipeline.metadata_extractor import extract_policy_metadata
from app.business_pipeline.policy_classifier import (
    PolicyStatementClassifier,
    compute_clarity_sub_score,
    segment_policy_text,
)
from app.core.config import settings
from app.main import app

client = TestClient(app)


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_sample_it_policy_pdf() -> bytes:
    """Build a realistic 2-page Romanian IT Security Policy PDF for Phase B3 E2E."""
    pages_lines: list[list[str]] = [
        [
            "POLITICA DE SECURITATE INFORMATICA",
            "Cod Document: POL-SEC-014 | Versiune: 1.2",
            "Aprobat de: Director General",
            "Intocmit de: Ion Popescu (ion.popescu@acme-corp.ro, CNP 1900515400013)",
            "CUI: RO14399840 | J40/1234/2020",
            "Data intrarii in vigoare: 10.02.2023",
            "Clasificare: Intern",
            "1. Scop si cadru legislativ",
            "1.1. Prezenta politica se aliniaza la ISO 27001:2013 si Legea nr. 362/2018.",
            "1.2. Raportarea incidentelor catre CERT-RO si Legea nr. 677/2001.",
        ],
        [
            "2. Infrastructura si Controlul Accesului",
            "2.1. Serverele de productie din reteaua 10.24.8.15/24 si 192.168.10.5",
            "ruleaza pe dc01.acme.corp.local si srv-backup01.",
            "2.2. Token monitorizare: sk-live-9876543210abcdef123456.",
            "3. Raportarea Incidentelor si Backup",
            "3.1. Incidentele majore ar trebui raportate prompt echipei relevante.",
            "3.2. Backup-urile se verifica periodic pentru a asigura continuitatea.",
            "3.3. Administratorul IT trebuie sa testeze restaurarea backup-urilor",
            "trimestrial si sa arhiveze raportul de testare in sistemul de tichete.",
        ],
    ]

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


# === 1. Corporate Scrubber Tests ===


def test_corp_scrubber_masks_private_ips_secrets_hosts_cui_and_employee_pii(caplog) -> None:
    scrubber = CorporateScrubber()
    raw = (
        "Subnet intern 10.10.20.5/24, gateway 172.20.1.1 si host 192.168.0.100 (public DNS 8.8.8.8).\n"
        "IPv6 ULA: fd12:3456:789a::1. Servere: dc01.acme.corp.local, srv-prod01, ACME\\andrei.pop.\n"
        "Creds: postgres://admin:SuperSecret99@db-prod01:5432/app | "
        "API key: sk-live-secret1234567890abcdef | AWS: AKIAIOSFODNN7EXAMPLE |\n"
        "JWT: eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3OCJ9.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c\n"
        "CUI: RO14399840, Reg. Com. J40/9988/2021.\n"
        "Intocmit de: Ion Popescu, email ion.popescu@company.ro, tel +40 722 123 456, CNP 1900515400013.\n"
        "Aprobat de: Director General si CISO."
    )

    with caplog.at_level(logging.DEBUG):
        res = scrubber.scrub_text(raw)

    # All sensitive values must be completely absent from redacted output
    forbidden_values = [
        "10.10.20.5",
        "172.20.1.1",
        "192.168.0.100",
        "fd12:3456:789a::1",
        "dc01.acme.corp.local",
        "srv-prod01",
        "ACME\\andrei.pop",
        "SuperSecret99",
        "sk-live-secret1234567890abcdef",
        "AKIAIOSFODNN7EXAMPLE",
        "eyJhbGciOiJIUzI1NiJ9",
        "RO14399840",
        "J40/9988/2021",
        "Ion Popescu",
        "ion.popescu@company.ro",
        "1900515400013",
        "722 123 456",
    ]
    for secret in forbidden_values:
        assert secret not in res.redacted_text, f"Raw secret leaked in text: {secret}"
        assert secret not in repr(res), f"Raw secret leaked in repr: {secret}"
        assert secret not in caplog.text, f"Raw secret leaked in logs: {secret}"

    # Expected placeholders present
    assert "[INTERNAL_IP]" in res.redacted_text
    assert "[SECRET_REDACTED]" in res.redacted_text
    assert "[INTERNAL_HOST]" in res.redacted_text
    assert "[CORP_ENTITY]" in res.redacted_text
    assert "[EMPLOYEE_PII]" in res.redacted_text

    # Public DNS & corporate role titles MUST be preserved cleanly
    assert "8.8.8.8" in res.redacted_text
    assert "Director General" in res.redacted_text
    assert "CISO" in res.redacted_text
    assert res.redacted_count >= 14


# === 2. Governance Metadata & Outdated Statutory References Tests ===


def test_metadata_extractor_detects_complete_fresh_governance_header() -> None:
    text = (
        "Document ID: POL-SEC-2026-01\n"
        "Document Title: Enterprise Information Security Policy\n"
        "Version: 3.0\n"
        "Policy Owner: CISO\n"
        "Approved by: Chief Executive Officer\n"
        "Effective Date: 2026-03-01\n"
        "Last Reviewed Date: 2026-10-15\n"
        "Next Review Date: 2027-10-15\n"
        "Classification: Confidential\n"
        "Target Audience: All employees, contractors, and privileged administrators\n\n"
        "1. Compliance: Aligned with ISO/IEC 27001:2022, OUG 155/2024, Legea 124/2025, and EU GDPR."
    )
    meta = extract_policy_metadata(
        full_text=text,
        language="en",
        reference_date=date(2026, 12, 8),
    )

    assert meta.document_id == "POL-SEC-2026-01"
    assert meta.version == "3.0"
    assert meta.owner == "CISO"
    assert meta.approver == "Chief Executive Officer"
    assert meta.effective_date == "2026-03-01"
    assert meta.last_reviewed_date == "2026-10-15"
    assert meta.next_review_date == "2027-10-15"
    assert meta.classification == "Confidential"
    assert meta.missing_fields == []
    assert meta.is_stale is False
    assert meta.outdated_references == []
    assert meta.governance_score == 100


def test_metadata_extractor_flags_stale_review_missing_fields_and_repealed_laws() -> None:
    text = (
        "Politica Securitate IT\n"
        "Versiune: 1.0\n"
        "Data intrării în vigoare: 15.01.2022\n"
        "Data ultimei revizuiri: 15.01.2023\n\n"
        "Art. 1. Prezenta politică respectă ISO 27001:2013, Legea nr. 362/2018 (NIS1), "
        "Legea nr. 677/2001 și procedurile CERT-RO."
    )
    meta = extract_policy_metadata(
        full_text=text,
        language="ro",
        reference_date=date(2026, 12, 8),
    )

    assert meta.is_stale is True
    assert meta.stale_reason is not None
    assert "owner" in meta.missing_fields
    assert "approver" in meta.missing_fields
    assert "classification" in meta.missing_fields

    outdated_codes = {ref.code for ref in meta.outdated_references}
    assert "OUTDATED_ISO27001_2013" in outdated_codes
    assert "OUTDATED_NIS1_RO" in outdated_codes
    assert "OUTDATED_LAW_677_2001" in outdated_codes
    assert "OUTDATED_CERT_RO" in outdated_codes
    assert meta.governance_score < 40


# === 3. Normative Rule-Quality Classifier Tests ===


def test_policy_classifier_flags_romanian_and_english_vague_obligations_and_preserves_good_controls() -> None:
    text = (
        "4. Backup & Recovery\n"
        "4.2 Restore Testing\n"
        "Backup-urile se verifică periodic de către echipa relevantă.\n"
        "Incidentele de securitate ar trebui raportate prompt.\n"
        "Access reviews should be performed periodically as soon as possible.\n"
        "Administratorul IT trebuie să testeze restaurarea backup-urilor trimestrial și să arhiveze raportul de testare în Jira.\n"
        "The CISO must submit an early warning to DNSC within 24 hours and log the incident ticket in SIEM.\n"
        "Angajatorul poate aplica o amendă disciplinară cu reținere din salariu fără cercetare disciplinară."
    )
    stmts = segment_policy_text(text)
    classifier = PolicyStatementClassifier()
    preds = classifier.classify_batch(stmts, language="ro")

    assert len(stmts) == 6
    # Verify hierarchical parent section path preservation
    assert stmts[0].section_heading == "4. Backup & Recovery > 4.2 Restore Testing"

    # Statement 0: "Backup-urile se verifică periodic de către echipa relevantă."
    assert "MISSING_SLA" in preds[0].defect_labels
    assert "MISSING_OWNER" in preds[0].defect_labels
    assert "UNVERIFIABLE_CONTROL" in preds[0].defect_labels

    # Statement 1: "Incidentele de securitate ar trebui raportate prompt."
    assert "AMBIGUOUS_VAGUE" in preds[1].defect_labels
    assert "MISSING_SLA" in preds[1].defect_labels
    assert "MISSING_OWNER" in preds[1].defect_labels

    # Statement 2: English vague statement
    assert "AMBIGUOUS_VAGUE" in preds[2].defect_labels
    assert "MISSING_SLA" in preds[2].defect_labels
    assert "MISSING_OWNER" in preds[2].defect_labels

    # Statement 3: Strong Romanian control (named owner + concrete frequency + audit evidence) -> ZERO defects!
    assert preds[3].defect_labels == []

    # Statement 4: Strong English control (named owner + 24h SLA + SIEM ticket evidence) -> ZERO defects!
    assert preds[4].defect_labels == []

    # Statement 5: Unlawful Labor Code fine without prior disciplinary investigation -> CRITICAL LEGAL_CONFLICT_RISK!
    assert "LEGAL_CONFLICT_RISK" in preds[5].defect_labels
    assert preds[5].primary_finding_type == "LEGAL_NON_COMPLIANCE"
    assert preds[5].severity == "CRITICAL"

    clarity_score = compute_clarity_sub_score(preds)
    assert 0 <= clarity_score < 60


# === 4. Phase B3 Acceptance Criterion E2E PDF Upload Test ===


def test_business_hygiene_check_pdf_e2e_redacts_secrets_and_flags_defects(caplog) -> None:
    """Phase B3 Acceptance Criterion:
    Uploading a sample IT Security Policy PDF flags passive/vague sentences
    ('ar trebui', 'periodic', missing role owner), detects missing review dates,
    and logs zero raw internal IPs or employee names.
    """
    pdf_bytes = _build_sample_it_policy_pdf()

    with caplog.at_level(logging.INFO):
        resp = client.post(
            "/v1/business/hygiene-check",
            headers={"X-Service-Token": settings.ml_service_token},
            files={"file": ("politica_securitate_it.pdf", pdf_bytes, "application/pdf")},
            data={"category": "IT_SECURITY_POLICY", "language_hint": "ro"},
        )

    assert resp.status_code == 200, resp.text
    body = resp.json()

    # Zero raw internal IPs, API tokens, CUI, CNP, or employee names in response OR logs
    raw_secrets = [
        "10.24.8.15",
        "192.168.10.5",
        "dc01.acme.corp.local",
        "srv-backup01",
        "sk-live-9876543210abcdef123456",
        "Ion Popescu",
        "ion.popescu@acme-corp.ro",
        "1900515400013",
        "RO14399840",
    ]
    for secret in raw_secrets:
        assert secret not in resp.text, f"Raw secret leaked in HTTP response: {secret}"
        assert secret not in caplog.text, f"Raw secret leaked in server logs: {secret}"

    assert body["secrets_redacted_count"] >= 8
    assert body["detected_language"] == "ro"

    # Metadata & Hygiene assertions
    meta = body["governance_metadata"]
    assert meta["document_id"] == "POL-SEC-014"
    assert meta["version"] == "1.2"
    assert meta["approver"] == "Director General"
    assert meta["is_stale"] is True
    assert "review_date" in meta["missing_fields"]
    outdated_codes = {r["code"] for r in meta["outdated_references"]}
    assert "OUTDATED_ISO27001_2013" in outdated_codes
    assert "OUTDATED_NIS1_RO" in outdated_codes
    assert "OUTDATED_CERT_RO" in outdated_codes

    # Finding assertions: weak modal ('ar trebui'), vague SLA ('prompt'/'periodic'), missing owner, outdated refs
    finding_types = {f["finding_type"] for f in body["findings"]}
    assert "MISSING_METADATA" in finding_types
    assert "OUTDATED_REFERENCE" in finding_types
    assert "MISSING_SLA" in finding_types

    all_defect_labels = {
        lbl for f in body["findings"] for lbl in f.get("defect_labels", [])
    }
    assert "AMBIGUOUS_VAGUE" in all_defect_labels
    assert "MISSING_SLA" in all_defect_labels
    assert "MISSING_OWNER" in all_defect_labels
