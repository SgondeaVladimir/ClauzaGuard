"""Stage 2: Semantic Legal Clause Segmentation.

Splits parsed contract blocks (from Docling) or raw webpage text into coherent
legal clauses using Romanian and English statutory/contract markers rather than
arbitrary fixed-size character windows. Retains parent section headings,
page provenance, and merged bounding boxes.
"""

from __future__ import annotations

import re

from app.pipeline.models import BoundingBox, ParsedBlock, SegmentedClause

# Matches section/chapter/article headings in Romanian & English contracts
_SECTION_HEADING_RE = re.compile(
    r"^(?:"
    r"(?:CAPITOLUL|CAP\.?|SECȚIUNEA|SECTIUNEA|TITLUL|ANEXA)\s+[IVXLCDM\d]+"
    r"|(?:Art(?:icolul)?\.?\s*\d+(?:\.\d+)?)"
    r"|(?:Article|Section|Clause|Chapter|Schedule|Exhibit)\s+[IVXLCDM\d]+(?:\.\d+)?"
    r"|(?:[IVXLCDM]+\.\s+[A-ZĂÂÎȘȚ][A-ZĂÂÎȘȚ\s\-/&,]{2,})"
    r")(?:\s*[-–—:.]\s*.*)?$",
    re.IGNORECASE,
)

# Matches inline clause boundary starters inside multi-clause paragraphs
_CLAUSE_BOUNDARY_RE = re.compile(
    r"(?m)^(?="
    r"(?:Art(?:icolul)?\.?\s*\d+)"
    r"|(?:Clause|Section|Article)\s+\d+"
    r"|(?:\d{1,2}\.\d{1,2}(?:\.\d{1,2})?\.?\s+)"
    r"|(?:\(\d{1,2}\)\s+)"
    r"|(?:[a-z]\)\s+)"
    r"|(?:[•▪◦\-–]\s+)"
    r")"
)

_MAX_CLAUSE_CHARS = 950
_MIN_STANDALONE_CLAUSE_CHARS = 30


def is_section_heading(text: str, block_type: str = "paragraph") -> bool:
    """Return True if a text block looks like a contract section/article heading."""
    cleaned = text.strip()
    if not cleaned:
        return False
    if block_type in {"section_header", "title"}:
        return True
    if len(cleaned) > 140:
        return False
    if _SECTION_HEADING_RE.match(cleaned):
        # Avoid treating a long full-sentence "Art. 5. Proprietarul are dreptul..." as heading-only
        if len(cleaned) <= 95 and cleaned.count(".") <= 2 and not cleaned.endswith("."):
            return True
        if re.match(
            r"^(?:CAPITOLUL|SECȚIUNEA|SECTIUNEA|TITLUL|ANEXA|CHAPTER|SECTION|ARTICLE|ARTICOLUL)\b",
            cleaned,
            re.IGNORECASE,
        ) and len(cleaned) <= 110:
            return True
    # Short ALL-CAPS headings (e.g. "OBIECTUL CONTRACTULUI", "GARANȚIA DE BUNĂ EXECUȚIE")
    letters = [ch for ch in cleaned if ch.isalpha()]
    return (
        len(letters) >= 5
        and len(cleaned) <= 85
        and all(ch.isupper() for ch in letters)
        and not cleaned.endswith(".")
    )


def _merge_boxes(boxes: list[BoundingBox]) -> BoundingBox | None:
    if not boxes:
        return None
    return BoundingBox(
        x0=round(min(b.x0 for b in boxes), 2),
        y0=round(min(b.y0 for b in boxes), 2),
        x1=round(max(b.x1 for b in boxes), 2),
        y1=round(max(b.y1 for b in boxes), 2),
        page_width=boxes[0].page_width,
        page_height=boxes[0].page_height,
    )


def _contextualize(heading: str | None, text: str) -> str:
    """Attach parent section heading using Docling's contextualize() pattern."""
    if not heading:
        return text
    if text.lower().startswith(heading.lower()):
        return text
    return f"{heading}\n{text}"


def _split_long_clause(text: str, max_chars: int = _MAX_CLAUSE_CHARS) -> list[str]:
    """Split unusually long single paragraphs along sentence boundaries without slicing obligations."""
    if len(text) <= max_chars:
        return [text]

    sentences = re.split(r"(?<=[.!?;])\s+(?=[A-ZĂÂÎȘȚ0-9(])", text)
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        candidate = f"{current} {sentence}".strip() if current else sentence
        if len(candidate) <= max_chars or not current:
            current = candidate
        else:
            chunks.append(current)
            current = sentence
    if current:
        chunks.append(current)
    return chunks


def _split_block_into_clause_texts(text: str) -> list[str]:
    """Split a block along legal sub-clause markers while keeping cohesive obligations intact."""
    normalized = re.sub(r"\r\n?", "\n", text).strip()
    if not normalized:
        return []

    parts = [p.strip() for p in _CLAUSE_BOUNDARY_RE.split(normalized) if p and p.strip()]
    if not parts:
        parts = [normalized]

    # Further split double-newline paragraphs if any segment is still multi-paragraph
    expanded: list[str] = []
    for part in parts:
        sub_paras = [sp.strip() for sp in re.split(r"\n{2,}", part) if sp.strip()]
        for sp in sub_paras:
            single_line = re.sub(r"[ \t]*\n[ \t]*", " ", sp)
            single_line = re.sub(r"\s{2,}", " ", single_line).strip()
            expanded.extend(_split_long_clause(single_line))

    return expanded


def _extract_inline_article_heading(text: str) -> tuple[str | None, str]:
    """Detect inline article prefixes like 'Art. 6 - Garanția: Proprietarul...'."""
    match = re.match(
        r"^((?:Art(?:icolul)?\.?\s*\d+(?:\.\d+)?|Clause\s+\d+|Section\s+\d+)"
        r"(?:\s*[-–—:]\s*[^.:\n]{2,60})?)\s*[:\-–—]\s+(.+)$",
        text,
        re.IGNORECASE,
    )
    if match and len(match.group(2).strip()) >= 25:
        return match.group(1).strip(), match.group(2).strip()
    return None, text


def segment_blocks(blocks: list[ParsedBlock]) -> list[SegmentedClause]:
    """Segment Docling ParsedBlocks into structured legal clauses with provenance."""
    clauses: list[SegmentedClause] = []
    current_heading: str | None = None

    pending_text: str | None = None
    pending_heading: str | None = None
    pending_page: int | None = None
    pending_boxes: list[BoundingBox] = []

    def _flush_pending() -> None:
        nonlocal pending_text, pending_heading, pending_page, pending_boxes
        if not pending_text:
            return
        clauses.append(
            SegmentedClause(
                clause_index=len(clauses),
                section_heading=pending_heading,
                original_text=pending_text,
                contextualized_text=_contextualize(pending_heading, pending_text),
                page_number=pending_page,
                bounding_box=_merge_boxes(pending_boxes),
            )
        )
        pending_text = None
        pending_heading = None
        pending_page = None
        pending_boxes = []

    for block in blocks:
        raw_text = block.text.strip()
        if not raw_text:
            continue

        if block.section_heading:
            current_heading = block.section_heading.strip()

        if is_section_heading(raw_text, block.block_type):
            _flush_pending()
            current_heading = re.sub(r"\s+", " ", raw_text).strip()
            continue

        pieces = _split_block_into_clause_texts(raw_text)
        for piece in pieces:
            inline_heading, body = _extract_inline_article_heading(piece)
            if inline_heading:
                _flush_pending()
                current_heading = inline_heading
                piece_text = body
            else:
                piece_text = piece

            # Merge very short trailing fragments (e.g., stray sub-lines) into previous clause on same page
            if (
                len(piece_text) < _MIN_STANDALONE_CLAUSE_CHARS
                and pending_text is not None
                and pending_page == block.page_number
            ):
                pending_text = f"{pending_text} {piece_text}".strip()
                if block.bounding_box is not None:
                    pending_boxes.append(block.bounding_box)
                continue

            _flush_pending()
            pending_text = piece_text
            pending_heading = current_heading
            pending_page = block.page_number
            pending_boxes = [block.bounding_box] if block.bounding_box is not None else []

    _flush_pending()
    return clauses


def segment_raw_text(raw_text: str) -> list[SegmentedClause]:
    """Segment raw contract text (e.g. Chrome extension Terms of Service) into clauses."""
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", raw_text.replace("\r\n", "\n")) if p.strip()]
    synthetic_blocks = [
        ParsedBlock(
            text=para,
            page_number=1,
            bounding_box=None,
            block_type="section_header" if is_section_heading(para) else "paragraph",
        )
        for para in paragraphs
    ]
    return segment_blocks(synthetic_blocks)
