from app.pipeline.models import BoundingBox, ParsedBlock
from app.pipeline.segmenter import segment_blocks, segment_raw_text


def test_segment_blocks_preserves_headings_diacritics_and_bboxes() -> None:
    blocks = [
        ParsedBlock(
            text="CAPITOLUL I - PĂRȚILE CONTRACTANTE",
            page_number=1,
            block_type="section_header",
            bounding_box=BoundingBox(x0=50, y0=60, x1=450, y1=82, page_width=595, page_height=842),
        ),
        ParsedBlock(
            text="Prezentul contract de închiriere se încheie între locator și locatar în condițiile Codului Civil.",
            page_number=1,
            bounding_box=BoundingBox(x0=50, y0=95, x1=520, y1=135, page_width=595, page_height=842),
        ),
        ParsedBlock(
            text="Art. 6 - Garanția",
            page_number=2,
            block_type="section_header",
            bounding_box=BoundingBox(x0=50, y0=120, x1=260, y1=142, page_width=595, page_height=842),
        ),
        ParsedBlock(
            text=(
                "6.1. Proprietarul își rezervă dreptul de a reține integral garanția pentru orice urmă "
                "de uzură normală a pereților.\n"
                "6.2. Garanția nu va fi restituită dacă locatarul solicită rezilierea înainte de termen."
            ),
            page_number=2,
            bounding_box=BoundingBox(x0=50, y0=155, x1=530, y1=240, page_width=595, page_height=842),
        ),
    ]

    clauses = segment_blocks(blocks)
    assert len(clauses) == 3

    assert clauses[0].section_heading == "CAPITOLUL I - PĂRȚILE CONTRACTANTE"
    assert clauses[0].page_number == 1
    assert "închiriere" in clauses[0].original_text

    assert clauses[1].section_heading == "Art. 6 - Garanția"
    assert clauses[1].page_number == 2
    assert clauses[1].bounding_box is not None
    assert clauses[1].bounding_box.x0 == 50
    assert "uzură normală" in clauses[1].original_text
    assert clauses[1].contextualized_text.startswith("Art. 6 - Garanția\n")

    assert clauses[2].section_heading == "Art. 6 - Garanția"
    assert "6.2." in clauses[2].original_text


def test_segment_raw_text_english_tos() -> None:
    tos = """
Section 1 - Automatic Renewal

1.1. Your subscription automatically renews every 12 months unless cancelled at least 60 days prior to renewal.

1.2. We may modify pricing unilaterally at any time without prior notice to the consumer.
"""
    clauses = segment_raw_text(tos)
    assert len(clauses) == 2
    assert clauses[0].section_heading == "Section 1 - Automatic Renewal"
    assert "automatically renews" in clauses[0].original_text
    assert "modify pricing unilaterally" in clauses[1].original_text
