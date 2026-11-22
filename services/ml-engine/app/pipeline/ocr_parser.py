"""Stage 1: Layout-Aware Document Ingestion & Romanian OCR via Docling 2.140+.

Features:
- Thread-safe singleton DocumentConverter instances (reusing loaded model weights).
- Configured with BCP-47 language tags `iso:ro` and `iso:en` for Romanian diacritics.
- Automatic fallback to `OcrMode.FULL_PAGE` when embedded PDF text density is below
  50 characters per page (scanned leases, smartphone photos, image-only PDFs).
- Preserves reading order, tables (TableFormer), section headings, page numbers,
  and top-left-origin bounding boxes for frontend PDF overlay highlighting.
- Tracks per-page OCR confidence and reports blurry pages (< 0.55 confidence).
"""

from __future__ import annotations

import logging
import re
import tempfile
import threading
from pathlib import Path
from typing import Literal

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import (
    NativePdfPipelineOptions,
    OcrAutoOptions,
    OcrMode,
    PdfPipelineOptions,
    TableFormerMode,
    TableStructureOptions,
)
from docling.document_converter import DocumentConverter, ImageFormatOption, PdfFormatOption
from docling.pipeline.native_pdf_pipeline import NativePdfPipeline
from pypdf import PdfReader

from app.core.config import settings
from app.pipeline.models import BoundingBox, PageQualityInfo, ParsedBlock, ParsedDocument

logger = logging.getLogger("clauzaguard.ocr_parser")

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp", ".tiff", ".tif"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".tiff", ".tif"}

# Legacy cedilla -> canonical Romanian comma-below UTF-8 diacritics
_RO_DIACRITIC_FIX = str.maketrans({"ş": "ș", "ţ": "ț", "Ş": "Ș", "Ţ": "Ț"})

_RO_MARKERS = re.compile(
    r"\b(?:contract(?:ul)?|închiriere|chiriaș|locatar|locator|proprietar(?:ul)?|"
    r"garanți[ae]|reziliere|preaviz|clauz[ăae]|articolul|obligații|consumator|"
    r"legea|codul\s+civil|părțile|prezenta|conform|către|fără|între)\b",
    re.IGNORECASE,
)
_EN_MARKERS = re.compile(
    r"\b(?:agreement|hereby|whereas|tenant|landlord|consumer|termination|"
    r"liability|indemnify|jurisdiction|subscription|renewal|governing\s+law|"
    r"terms\s+of\s+service|privacy\s+policy|without\s+prior\s+notice)\b",
    re.IGNORECASE,
)


def normalize_romanian_text(text: str) -> str:
    """Normalize legacy Romanian cedilla letters to canonical UTF-8 comma-below forms."""
    return text.translate(_RO_DIACRITIC_FIX)


def detect_language(text: str, language_hint: str = "auto") -> Literal["ro", "en"]:
    """Detect whether contract text is Romanian or English."""
    hint = language_hint.lower().strip()
    if hint == "ro":
        return "ro"
    if hint == "en":
        return "en"

    ro_diacritics = sum(text.count(ch) for ch in "ăâîșțĂÂÎȘȚ")
    ro_hits = len(_RO_MARKERS.findall(text))
    en_hits = len(_EN_MARKERS.findall(text))

    if ro_diacritics >= 3 or (ro_hits * 2 + ro_diacritics) >= (en_hits * 2):
        return "ro"
    return "en"


def _measure_pdf_text_density(pdf_path: Path) -> tuple[int, float]:
    """Quickly measure embedded text character density per page using pypdf."""
    try:
        reader = PdfReader(str(pdf_path))
        page_count = max(len(reader.pages), 1)
        total_chars = 0
        for page in reader.pages:
            extracted = page.extract_text() or ""
            total_chars += len(re.sub(r"\s+", "", extracted))
        return page_count, total_chars / page_count
    except Exception as exc:  # noqa: BLE001 - fallback gracefully to Docling OCR
        logger.warning("Failed to measure PDF text density (%s); forcing full-page OCR.", exc)
        return 1, 0.0


def _build_digital_converter() -> DocumentConverter:
    """Fast Docling NativePdfPipeline for digital PDFs with embedded text layers + DOCX."""
    return DocumentConverter(
        allowed_formats=[InputFormat.PDF, InputFormat.DOCX],
        format_options={
            InputFormat.PDF: PdfFormatOption(
                pipeline_cls=NativePdfPipeline,
                pipeline_options=NativePdfPipelineOptions(generate_page_images=False),
            ),
        },
    )


def _build_full_page_ocr_converter() -> DocumentConverter:
    """Docling StandardPdfPipeline with OcrMode.FULL_PAGE (iso:ro, iso:en) for scans & images."""
    ocr_options = OcrAutoOptions(
        mode=OcrMode.FULL_PAGE,
        lang=["iso:ro", "iso:en"],
    )
    pdf_pipeline = PdfPipelineOptions(
        do_ocr=True,
        do_table_structure=True,
        table_structure_options=TableStructureOptions(mode=TableFormerMode.FAST),
        ocr_options=ocr_options,
    )
    image_pipeline = PdfPipelineOptions(
        do_ocr=True,
        do_table_structure=True,
        table_structure_options=TableStructureOptions(mode=TableFormerMode.FAST),
        ocr_options=ocr_options,
    )

    return DocumentConverter(
        allowed_formats=[InputFormat.PDF, InputFormat.IMAGE, InputFormat.DOCX],
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=pdf_pipeline),
            InputFormat.IMAGE: ImageFormatOption(pipeline_options=image_pipeline),
        },
    )


class DoclingOCRParser:
    """Singleton manager for Docling converters with automatic scanned-PDF fallback."""

    _lock = threading.Lock()
    _default_converter: DocumentConverter | None = None
    _full_page_converter: DocumentConverter | None = None

    @classmethod
    def get_default_converter(cls) -> DocumentConverter:
        if cls._default_converter is None:
            with cls._lock:
                if cls._default_converter is None:
                    logger.info(
                        "Initializing singleton Docling NativePdfPipeline converter (digital PDFs + DOCX)"
                    )
                    cls._default_converter = _build_digital_converter()
        return cls._default_converter

    @classmethod
    def get_full_page_converter(cls) -> DocumentConverter:
        if cls._full_page_converter is None:
            with cls._lock:
                if cls._full_page_converter is None:
                    logger.info(
                        "Initializing singleton Docling converter (OcrMode.FULL_PAGE, iso:ro/iso:en)"
                    )
                    cls._full_page_converter = _build_full_page_ocr_converter()
        return cls._full_page_converter

    @classmethod
    def warmup(cls, *, include_full_page: bool = True) -> None:
        """Eagerly initialize converter pipelines so model weights load at startup."""
        default_conv = cls.get_default_converter()
        default_conv.initialize_pipeline(InputFormat.PDF)
        if include_full_page:
            full_conv = cls.get_full_page_converter()
            full_conv.initialize_pipeline(InputFormat.PDF)

    def parse_bytes(
        self,
        content: bytes,
        filename: str,
        *,
        language_hint: str = "auto",
    ) -> ParsedDocument:
        """Parse raw uploaded document bytes into structured blocks with bounding boxes."""
        suffix = Path(filename).suffix.lower()
        if suffix not in ALLOWED_EXTENSIONS:
            raise ValueError(
                f"Unsupported file extension '{suffix}'. "
                f"Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
            )

        with tempfile.TemporaryDirectory(prefix="clauzaguard_ingest_") as tmpdir:
            tmp_path = Path(tmpdir) / f"upload{suffix}"
            tmp_path.write_bytes(content)
            return self.parse_file(tmp_path, original_filename=filename, language_hint=language_hint)

    def parse_file(
        self,
        file_path: Path | str,
        *,
        original_filename: str | None = None,
        language_hint: str = "auto",
    ) -> ParsedDocument:
        """Parse a local file path with Docling, applying full-page OCR fallback when needed."""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Input file not found: {path}")

        suffix = path.suffix.lower()
        if suffix not in ALLOWED_EXTENSIONS:
            raise ValueError(f"Unsupported file extension '{suffix}'.")

        display_name = original_filename or path.name
        ocr_mode: Literal["none", "default", "full_page"] = "default"
        ocr_used = False
        expected_pages = 1

        if suffix == ".docx":
            ocr_mode = "none"
            result = self.get_default_converter().convert(str(path))
        elif suffix in IMAGE_EXTENSIONS:
            ocr_mode = "full_page"
            ocr_used = True
            result = self.get_full_page_converter().convert(str(path))
        else:
            # PDF: check embedded text density first (< 50 chars/page -> scanned PDF)
            expected_pages, embedded_density = _measure_pdf_text_density(path)
            if embedded_density < settings.ocr_min_chars_per_page:
                logger.info(
                    "PDF '%s' has low embedded text density (%.1f chars/page < %.1f); "
                    "using OcrMode.FULL_PAGE.",
                    display_name,
                    embedded_density,
                    settings.ocr_min_chars_per_page,
                )
                ocr_mode = "full_page"
                ocr_used = True
                result = self.get_full_page_converter().convert(str(path))
            else:
                ocr_mode = "default"
                result = self.get_default_converter().convert(str(path))
                # Secondary fallback: if extracted text is still sparse, re-run with full-page OCR
                prelim_text = result.document.export_to_markdown() or ""
                extracted_density = len(re.sub(r"\s+", "", prelim_text)) / max(expected_pages, 1)
                if extracted_density < settings.ocr_min_chars_per_page:
                    logger.info(
                        "PDF '%s' yielded sparse text in DEFAULT mode (%.1f chars/page); "
                        "retrying with OcrMode.FULL_PAGE.",
                        display_name,
                        extracted_density,
                    )
                    ocr_mode = "full_page"
                    ocr_used = True
                    result = self.get_full_page_converter().convert(str(path))

        return self._build_parsed_document(
            result=result,
            filename=display_name,
            ocr_used=ocr_used,
            ocr_mode=ocr_mode,
            expected_pages=expected_pages,
            language_hint=language_hint,
        )

    def _build_parsed_document(
        self,
        *,
        result: object,
        filename: str,
        ocr_used: bool,
        ocr_mode: Literal["none", "default", "full_page"],
        expected_pages: int,
        language_hint: str,
    ) -> ParsedDocument:
        doc = result.document  # type: ignore[attr-defined]
        doc_pages = getattr(doc, "pages", {}) or {}
        page_count = max(len(doc_pages), expected_pages, 1)

        # Extract per-page OCR confidence scores if populated by Docling
        confidence_report = getattr(result, "confidence", None)
        page_confidences: dict[int, float] = {}
        if confidence_report is not None:
            raw_page_scores = getattr(confidence_report, "pages", None) or {}
            for page_no, score_obj in raw_page_scores.items():
                ocr_score = getattr(score_obj, "ocr_score", None)
                if isinstance(ocr_score, (int, float)) and ocr_score >= 0:
                    page_confidences[int(page_no)] = round(float(ocr_score), 4)

        blocks: list[ParsedBlock] = []
        chars_per_page: dict[int, int] = {p: 0 for p in range(1, page_count + 1)}
        current_heading: str | None = None

        for item, _level in doc.iterate_items():
            label_obj = getattr(item, "label", None)
            label_str = (
                str(getattr(label_obj, "value", label_obj)).lower()
                if label_obj is not None
                else "paragraph"
            )

            # Skip non-textual picture placeholders
            if label_str in {"picture", "figure"}:
                continue

            if label_str == "table" and hasattr(item, "export_to_markdown"):
                raw_text = item.export_to_markdown(doc=doc) or ""
            else:
                raw_text = getattr(item, "text", None) or ""

            text = normalize_romanian_text(raw_text).strip()
            if not text:
                continue

            if label_str in {"section_header", "title"}:
                block_type = "section_header"
                current_heading = re.sub(r"\s+", " ", text)
            elif label_str == "list_item":
                block_type = "list_item"
            elif label_str == "table":
                block_type = "table"
            elif label_str == "footnote":
                block_type = "footnote"
            else:
                block_type = "paragraph"

            page_no = 1
            bbox: BoundingBox | None = None
            provs = getattr(item, "prov", None) or []
            if provs:
                first_prov = provs[0]
                page_no = int(getattr(first_prov, "page_no", 1) or 1)
                raw_bbox = getattr(first_prov, "bbox", None)
                page_meta = doc_pages.get(page_no)
                page_size = getattr(page_meta, "size", None) if page_meta is not None else None
                page_w = float(page_size.width) if page_size is not None else None
                page_h = float(page_size.height) if page_size is not None else None

                if raw_bbox is not None:
                    norm_bbox = (
                        raw_bbox.to_top_left_origin(page_h)
                        if page_h is not None and hasattr(raw_bbox, "to_top_left_origin")
                        else raw_bbox
                    )
                    x0 = min(float(norm_bbox.l), float(norm_bbox.r))
                    x1 = max(float(norm_bbox.l), float(norm_bbox.r))
                    y0 = min(float(norm_bbox.t), float(norm_bbox.b))
                    y1 = max(float(norm_bbox.t), float(norm_bbox.b))
                    bbox = BoundingBox(
                        x0=round(x0, 2),
                        y0=round(y0, 2),
                        x1=round(x1, 2),
                        y1=round(y1, 2),
                        page_width=round(page_w, 2) if page_w is not None else None,
                        page_height=round(page_h, 2) if page_h is not None else None,
                    )

            chars_per_page[page_no] = chars_per_page.get(page_no, 0) + len(text)
            blocks.append(
                ParsedBlock(
                    text=text,
                    page_number=page_no,
                    bounding_box=bbox,
                    section_heading=current_heading if block_type != "section_header" else text,
                    block_type=block_type,
                    ocr_confidence=page_confidences.get(page_no),
                )
            )

        page_infos: list[PageQualityInfo] = []
        low_quality_pages: list[int] = []
        for p in range(1, page_count + 1):
            c_count = chars_per_page.get(p, 0)
            p_conf = page_confidences.get(p)
            is_blurry = (
                p_conf is not None and p_conf < settings.ocr_min_confidence
            ) or (ocr_used and c_count < 15)
            if is_blurry:
                low_quality_pages.append(p)
            page_infos.append(
                PageQualityInfo(
                    page_number=p,
                    char_count=c_count,
                    ocr_confidence=p_conf,
                    is_low_quality=is_blurry,
                )
            )

        full_text = "\n\n".join(b.text for b in blocks)
        avg_chars = round(sum(chars_per_page.values()) / max(page_count, 1), 2)

        return ParsedDocument(
            filename=filename,
            page_count=page_count,
            detected_language=detect_language(full_text, language_hint),
            ocr_used=ocr_used,
            ocr_mode=ocr_mode,
            ocr_engine="docling_auto_ocr" if ocr_mode != "none" else "none",
            avg_chars_per_page=avg_chars,
            low_quality_pages=low_quality_pages,
            pages=page_infos,
            blocks=blocks,
            full_text=full_text,
        )


ocr_parser = DoclingOCRParser()
