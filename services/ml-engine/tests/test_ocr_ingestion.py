import io
import logging
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.core.config import settings
from app.main import app

client = TestClient(app)


def _make_valid_cnp(first_12: str) -> str:
    key = (2, 7, 9, 1, 4, 6, 3, 5, 8, 2, 7, 9)
    total = sum(int(first_12[i]) * key[i] for i in range(12))
    rem = total % 11
    ctrl = 1 if rem == 10 else rem
    return f"{first_12}{ctrl}"


def _load_unicode_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/segoeui.ttf"),
        Path("C:/Windows/Fonts/calibri.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    ]
    for font_path in candidates:
        if font_path.exists():
            return ImageFont.truetype(str(font_path), size=size)
    return ImageFont.load_default()


def _render_scanned_romanian_lease_pdf(cnp: str, iban: str) -> bytes:
    """Create a genuine 5-page image-only (0 embedded text) Romanian apartment lease PDF."""
    pages_content: list[list[tuple[str, bool]]] = [
        [
            ("CONTRACT DE ÎNCHIRIERE LOCUINȚĂ", True),
            ("CAPITOLUL I - PĂRȚILE CONTRACTANTE", True),
            (
                (
                    f"1.1. Locatorul Ion Ionescu, identificat cu C.I. seria RX nr. 123456, "
                    f"CNP {cnp}, telefon +40 721 234 567, email locator@exemplu.ro, "
                    "își asumă calitatea de proprietar al apartamentului situat în București."
                ),
                False,
            ),
            (
                (
                    "1.2. Locatarul Andrei Popescu închiriază locuința pentru folosință "
                    "rezidențială, în condițiile prezentului contract și ale Codului Civil."
                ),
                False,
            ),
        ],
        [
            ("Art. 2 - Obiectul și durata contractului", True),
            (
                (
                    "2.1. Durata închirierii este de douăsprezece luni, începând cu data "
                    "semnării procesului-verbal de predare-primire a apartamentului."
                ),
                False,
            ),
            (
                (
                    "2.2. Contractul se prelungește automat pe o nouă perioadă de un an "
                    "dacă locatarul nu trimite notificare scrisă cu șaizeci de zile înainte."
                ),
                False,
            ),
        ],
        [
            ("Art. 3 - Chiria și modalități de plată", True),
            (
                (
                    f"3.1. Chiria lunară în cuantum de 550 EUR se achită prin transfer "
                    f"bancar în contul IBAN {iban} până la data de 5 a fiecărei luni."
                ),
                False,
            ),
            (
                (
                    "3.2. Proprietarul poate majora unilateral chiria oricând pe durata "
                    "contractului, fără acordul scris prealabil al chiriașului."
                ),
                False,
            ),
        ],
        [
            ("Art. 4 - Garanția și rețineri", True),
            (
                (
                    "4.1. Locatarul achită o garanție echivalentă cu două chirii lunare "
                    "la data semnării prezentului acord de închiriere."
                ),
                False,
            ),
            (
                (
                    "4.2. Proprietarul își rezervă dreptul de a reține integral garanția "
                    "pentru orice urmă de uzură normală a pereților sau mobilierului."
                ),
                False,
            ),
        ],
        [
            ("Art. 5 - Rezilierea unilaterală", True),
            (
                (
                    "5.1. Proprietarul poate rezilia contractul oricând fără preaviz și "
                    "fără intervenția instanței judecătorești, evacuând locatarul imediat."
                ),
                False,
            ),
            (
                (
                    "5.2. În cazul denunțării de către chiriaș, acesta datorează penalități "
                    "egale cu întreaga chirie rămasă până la finalul perioadei contractuale."
                ),
                False,
            ),
        ],
    ]

    heading_font = _load_unicode_font(34)
    body_font = _load_unicode_font(26)

    page_images: list[Image.Image] = []
    width, height = 1240, 1754  # A4 at ~150 DPI
    margin_x = 90
    max_text_width = width - 2 * margin_x

    for entries in pages_content:
        img = Image.new("RGB", (width, height), color=(255, 255, 255))
        draw = ImageDraw.Draw(img)
        y = 110

        for text, is_heading in entries:
            font = heading_font if is_heading else body_font
            line_height = 50 if is_heading else 40

            # Simple word wrap
            words = text.split()
            lines: list[str] = []
            current = ""
            for word in words:
                candidate = f"{current} {word}".strip() if current else word
                bbox = draw.textbbox((0, 0), candidate, font=font)
                if bbox[2] - bbox[0] <= max_text_width or not current:
                    current = candidate
                else:
                    lines.append(current)
                    current = word
            if current:
                lines.append(current)

            for line in lines:
                draw.text((margin_x, y), line, fill=(15, 23, 42), font=font)
                y += line_height
            y += 38 if is_heading else 46

        page_images.append(img)

    buf = io.BytesIO()
    page_images[0].save(
        buf,
        format="PDF",
        save_all=True,
        append_images=page_images[1:],
        resolution=150.0,
    )
    return buf.getvalue()


def test_five_page_scanned_romanian_lease_ingestion(caplog) -> None:
    cnp = _make_valid_cnp("190051540001")
    iban = "RO49AAAA1B31007593840000"
    pdf_bytes = _render_scanned_romanian_lease_pdf(cnp=cnp, iban=iban)

    with caplog.at_level(logging.INFO):
        response = client.post(
            "/v1/ingest/file",
            headers={"X-Service-Token": settings.ml_service_token},
            files={"file": ("contract_inchiriere_scanat_5p.pdf", pdf_bytes, "application/pdf")},
            data={"language_hint": "auto", "enable_pii_redaction": "true"},
        )

    assert response.status_code == 200, response.text
    payload = response.json()

    # 1. All 5 pages parsed via automatic FULL_PAGE OCR fallback
    assert payload["page_count"] == 5
    assert payload["ocr_used"] is True
    assert payload["ocr_mode"] == "full_page"
    assert payload["detected_language"] == "ro"
    assert payload["total_clauses"] >= 8

    # 2. Clauses span all 5 pages with valid top-left bounding boxes
    clauses = payload["clauses"]
    pages_seen = {c["page_number"] for c in clauses}
    assert pages_seen == {1, 2, 3, 4, 5}, f"Expected all 5 pages, got {pages_seen}"
    assert all(c["bounding_box"] is not None for c in clauses)
    for clause in clauses:
        bb = clause["bounding_box"]
        assert bb["x0"] < bb["x1"]
        assert bb["y0"] < bb["y1"]
        assert bb["page_width"] > 0
        assert bb["page_height"] > 0

    # 3. Clean UTF-8 Romanian diacritics preserved across extracted clauses
    combined_text = "\n".join(
        f"{c.get('section_heading') or ''} {c['text']}" for c in clauses
    )
    diacritics_found = {ch for ch in "ăâîșțĂÂÎȘȚ" if ch in combined_text}
    assert len(diacritics_found) >= 3, (
        f"Expected Romanian UTF-8 diacritics in OCR output, found {diacritics_found}. "
        f"Sample text: {combined_text[:500]}"
    )

    # 4. Zero leaked CNP or IBAN strings in API response OR logs
    assert cnp not in response.text
    assert iban not in response.text
    assert cnp not in caplog.text
    assert iban not in caplog.text
    assert payload["pii_redacted_count"] >= 2
    assert "[CNP_REDACTED]" in combined_text
    assert "[IBAN_REDACTED]" in combined_text
