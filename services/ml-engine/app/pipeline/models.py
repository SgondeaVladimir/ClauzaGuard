from typing import Literal

from pydantic import BaseModel, Field


class BoundingBox(BaseModel):
    """Normalized top-left-origin bounding box in PDF/page coordinate units."""

    x0: float
    y0: float
    x1: float
    y1: float
    page_width: float | None = None
    page_height: float | None = None


class ParsedBlock(BaseModel):
    """Single structural block extracted by Docling with provenance."""

    text: str
    page_number: int = Field(ge=1)
    bounding_box: BoundingBox | None = None
    section_heading: str | None = None
    block_type: str = "paragraph"
    ocr_confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class PageQualityInfo(BaseModel):
    """Per-page extraction density and OCR quality diagnostics."""

    page_number: int = Field(ge=1)
    char_count: int = Field(ge=0)
    ocr_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    is_low_quality: bool = False


class ParsedDocument(BaseModel):
    """Output of Stage 1: Layout-Aware Ingestion & Romanian OCR."""

    filename: str
    page_count: int = Field(ge=1)
    detected_language: Literal["ro", "en"] = "ro"
    ocr_used: bool = False
    ocr_mode: Literal["none", "default", "full_page"] = "none"
    ocr_engine: str = "none"
    avg_chars_per_page: float = Field(ge=0.0)
    low_quality_pages: list[int] = Field(default_factory=list)
    pages: list[PageQualityInfo] = Field(default_factory=list)
    blocks: list[ParsedBlock] = Field(default_factory=list)
    full_text: str = ""


class SegmentedClause(BaseModel):
    """Output of Stage 2: Semantic Clause Segmentation & Local PII Redaction."""

    clause_index: int = Field(ge=0)
    section_heading: str | None = None
    original_text: str
    contextualized_text: str
    redacted_text: str | None = None
    page_number: int | None = Field(default=None, ge=1)
    bounding_box: BoundingBox | None = None
    pii_redacted_count: int = Field(default=0, ge=0)
