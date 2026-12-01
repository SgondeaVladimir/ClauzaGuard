import io
import time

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
from app.pipeline.classifier import ClausePrediction
from app.pipeline.rag_retriever import RetrievedStatute, rag_retriever
from app.pipeline.synthesizer import (
    _verify_citations,
    compute_deterministic_risk_score,
)

client = TestClient(app)


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_digital_10_page_pdf() -> bytes:
    """Create a 10-page digital PDF contract with an embedded text layer (no OCR needed)."""
    pages_lines: list[list[str]] = [
        [
            "CONTRACT DE INCHIRIERE LOCUINTA - PAGINA 1",
            "CAPITOLUL I - PARTILE CONTRACTANTE",
            "1.1. Locatorul Ion Ionescu si locatarul Andrei Popescu incheie prezentul contract.",
            "1.2. Locatorul preda apartamentul curat si functional cu utilitatile conectate.",
            "1.3. Locatarul va folosi apartamentul exclusiv in scop rezidential.",
        ],
        [
            "Art. 2 - Durata contractului",
            "2.1. Durata inchirierii este de 12 luni de la data semnarii procesului verbal.",
            "2.2. Contractul se prelungeste automat pe o noua perioada de un an daca",
            "locatarul nu trimite notificare scrisa cu 60 de zile inainte.",
            "2.3. Predarea cheilor se consemneaza intr-un proces verbal semnat de ambele parti.",
        ],
        [
            "Art. 3 - Chiria si plata",
            "3.1. Chiria lunara in suma de 550 EUR se achita lunar prin transfer bancar pana la data de 5.",
            "3.2. Proprietarul poate majora unilateral chiria oricand pe durata contractului, fara acordul scris prealabil al chiriasului.",
            "3.3. Facturile de utilitati se achita pe baza indexului contoarelor individuale.",
        ],
        [
            "Art. 4 - Garantia",
            "4.1. Locatarul achita o garantie echivalenta cu o chirie lunara la semnarea contractului.",
            "4.2. Proprietarul isi rezerva dreptul de a retine integral garantia pentru orice urma de uzura normala a peretilor.",
            "4.3. Contul bancar pentru plata chiriei este RO49AAAA1B31007593840000.",
        ],
        [
            "Art. 5 - Rezilierea contractului",
            "5.1. Proprietarul poate rezilia contractul oricand fara preaviz si fara interventia instantei, evacuand locatarul imediat.",
            "5.2. In cazul denuntarii anticipate de catre chirias, acesta datoreaza penalitati egale cu intreaga chirie ramasa pana la finalul perioadei contractuale.",
            "5.3. Orice notificare se comunica in scris catre adresele partilor.",
        ],
    ]
    # Add 5 more standard administrative pages (SAFE clauses) to reach 10 pages total
    for page_num in range(6, 11):
        pages_lines.append(
            [
                f"Art. {page_num} - Dispozitii administrative si obligatii curente",
                f"{page_num}.1. Locatarul va pastra curatenia spatiilor comune ale imobilului conform regulamentului asociatiei.",
                f"{page_num}.2. Partile convin sa comunice orice defectiune tehnica prin email in termen rezonabil.",
                f"{page_num}.3. Prezentul articol face parte integranta din contractul semnat in doua exemplare originale.",
            ]
        )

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

        ops = ["BT", "/F1 11 Tf", "50 780 Td", "18 TL"]
        for idx, line in enumerate(lines):
            escaped = _escape_pdf_text(line)
            ops.append(f"({escaped}) Tj" if idx == 0 else f"T* ({escaped}) Tj")
        ops.append("ET")
        stream_bytes = "\n".join(ops).encode("latin-1", errors="ignore")

        stream = DecodedStreamObject()
        stream.set_data(stream_bytes)
        content_ref = writer._add_object(stream)
        page[NameObject("/Contents")] = ArrayObject([content_ref])

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_deterministic_risk_score_formula() -> None:
    preds = [
        ClausePrediction(
            severity="ABUSIVE",
            confidence=0.90,
            probabilities={"SAFE": 0.05, "CAUTION": 0.05, "ABUSIVE": 0.90},
        ),
        ClausePrediction(
            severity="CAUTION",
            confidence=0.80,
            probabilities={"SAFE": 0.10, "CAUTION": 0.80, "ABUSIVE": 0.10},
        ),
        ClausePrediction(
            severity="SAFE",
            confidence=0.96,
            probabilities={"SAFE": 0.96, "CAUTION": 0.03, "ABUSIVE": 0.01},
            skip_llm=True,
        ),
    ]
    # round(18 * 0.90 + 7 * 0.80) = round(16.2 + 5.6) = 22
    assert compute_deterministic_risk_score(preds) == 22


def test_citation_verifier_blocks_hallucinated_articles() -> None:
    retrieved = [
        RetrievedStatute(
            id="statute_cod_civil_art_1821",
            statute_code="COD_CIVIL",
            statute_title="Codul Civil",
            jurisdiction="RO",
            article_number="Art. 1821 alin. (1)",
            contract_scope=["RENTAL_LEASE"],
            language="ro",
            content="Locatarul nu răspunde pentru uzura normală.",
            rrf_score=0.032,
            vector_similarity=0.71,
        )
    ]
    llm_output_with_hallucination = [
        "COD_CIVIL | Art. 1821 alin. (1)",
        "LEGEA_999_2099 | Art. 9999 alin. (42)",  # Hallucinated!
    ]
    verified = _verify_citations(llm_output_with_hallucination, retrieved)
    assert len(verified) == 1
    assert verified[0].statute_code == "COD_CIVIL"
    assert verified[0].article_number == "Art. 1821 alin. (1)"


def test_ten_page_digital_pdf_end_to_end_under_8s_zero_hallucinations(monkeypatch) -> None:
    """Phase 4 Acceptance Criteria:
    - Full pipeline processes a 10-page digital PDF in under 8 seconds (warm models)
    - Skips LLM calls on high-confidence SAFE clauses
    - Produces valid JSON with zero hallucinated article numbers
    """
    # Keep deterministic local latency test independent of external API free-tier rate limits
    monkeypatch.setattr(settings, "llm_provider", "offline")

    # Warm singleton OCR converter + embedder + DB connection (simulates running production server)
    from app.pipeline.ocr_parser import ocr_parser

    ocr_parser.warmup(include_full_page=False)
    rag_retriever.warmup()

    pdf_bytes = _build_digital_10_page_pdf()

    t0 = time.perf_counter()
    response = client.post(
        "/v1/analyze/file",
        headers={"X-Service-Token": settings.ml_service_token},
        files={"file": ("contract_10_pagini.pdf", pdf_bytes, "application/pdf")},
        data={
            "contract_type": "RENTAL_LEASE",
            "language_hint": "ro",
            "enable_pii_redaction": "true",
        },
    )
    elapsed_s = time.perf_counter() - t0

    assert response.status_code == 200, response.text
    body = response.json()

    # Latency acceptance criterion (< 8 seconds for 10-page digital PDF)
    assert elapsed_s < 8.0, f"Expected < 8s for 10-page digital PDF, took {elapsed_s:.2f}s"

    # Structure & deterministic metrics
    assert body["detected_language"] == "ro"
    assert 0 < body["risk_score"] <= 100
    assert body["pii_redacted_count"] >= 1
    assert "RO49AAAA1B31007593840000" not in response.text

    metrics = body["metrics"]
    assert metrics["total_clauses"] >= 15
    assert metrics["abusive_count"] >= 3
    assert metrics["safe_skipped_count"] >= 10, (
        f"Expected SAFE clauses to skip LLM, got metrics={metrics}"
    )

    # Deadline & Auto-Renewal Radar verification
    assert "deadline_radar" in body
    radar = body["deadline_radar"]
    assert radar["lock_in_months"] == 12
    assert radar["auto_renews"] is True
    assert radar["auto_renewal_notice_days"] == 60
    assert radar["needs_start_date_input"] is True
    assert len(radar["deadlines"]) >= 3

    # Verify ZERO hallucinated legal citations against PostgreSQL corpus
    with psycopg.connect(settings.psycopg_dsn) as conn, conn.cursor() as cur:
        cur.execute('SELECT "statuteCode", "articleNumber" FROM "LegalStatuteChunk";')
        db_citations = {(r[0], r[1]) for r in cur.fetchall()}

    total_cited = 0
    for finding in body["findings"]:
        if finding["severity"] == "SAFE" and finding["classifier_confidence"] > 0.92:
            assert finding["plain_explanation"] is None
            assert finding["cited_laws"] == []
        else:
            for law in finding["cited_laws"]:
                total_cited += 1
                assert (law["statute_code"], law["article_number"]) in db_citations, (
                    f"Hallucinated citation detected: {law}"
                )
    assert total_cited >= 3


def test_analyze_text_and_generate_action_endpoints() -> None:
    text_resp = client.post(
        "/v1/analyze/text",
        headers={"X-Service-Token": settings.ml_service_token},
        json={
            "url": "https://example.ro/termeni",
            "contract_type": "TERMS_OF_SERVICE",
            "language_hint": "en",
            "raw_text": (
                "Section 1 - Refunds\n\n"
                "All sales are final and no refunds under any circumstances will be issued; "
                "you waive your 14-day right of withdrawal.\n\n"
                "Section 2 - Privacy\n\n"
                "You grant us a perpetual, irrevocable right to sell your personal data to third-party brokers.\n\n"
                "Section 3 - Notices\n\n"
                "Written notices shall be sent to the email address provided during registration."
            ),
        },
    )
    assert text_resp.status_code == 200, text_resp.text
    analysis = text_resp.json()
    assert analysis["detected_language"] == "en"
    assert analysis["metrics"]["abusive_count"] >= 2
    assert analysis["metrics"]["safe_skipped_count"] >= 1
    assert "omission_audit" in analysis
    assert analysis["omission_audit"]["contract_type"] == "TERMS_OF_SERVICE"
    assert analysis["omission_audit"]["total_checked"] >= 3
    assert "deadline_radar" in analysis
    assert analysis["deadline_radar"]["contract_type"] == "TERMS_OF_SERVICE"
    assert any(
        d["event_type"] == "WITHDRAWAL_DEADLINE"
        for d in analysis["deadline_radar"]["deadlines"]
    )

    # Generate Negotiation Email & ANPC Complaint from findings (+ missing protections)
    for draft_type in ("NEGOTIATION_EMAIL", "ANPC_COMPLAINT", "WITHDRAWAL_NOTICE"):
        action_resp = client.post(
            "/v1/generate-action",
            headers={"X-Service-Token": settings.ml_service_token},
            json={
                "draft_type": draft_type,
                "language": "ro",
                "tone": "polite",
                "findings": analysis["findings"],
                "missing_protections": analysis["omission_audit"]["missing_protections"],
            },
        )
        assert action_resp.status_code == 200, action_resp.text
        draft = action_resp.json()
        assert len(draft["subject_line"]) > 10
        assert "nu constituie consultanță juridică oficială" in draft["body_text"]
