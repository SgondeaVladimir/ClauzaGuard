"""Business Mode FastAPI routes mounted additively under /v1/business.

Strictly isolated from Consumer Mode routes (`app/api/routes.py`).
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.api.routes import verify_service_token
from app.business_pipeline.corp_scrubber import corporate_scrubber
from app.business_pipeline.metadata_extractor import extract_policy_metadata
from app.business_pipeline.policy_classifier import (
    compute_clarity_sub_score,
    policy_classifier,
    segment_policy_blocks,
)
from app.core.config import settings
from app.pipeline.ocr_parser import ALLOWED_EXTENSIONS, ocr_parser

logger = logging.getLogger("clauzaguard.business.routes")

business_router = APIRouter(
    prefix="/v1/business",
    tags=["business"],
)


@business_router.post(
    "/hygiene-check",
    dependencies=[Depends(verify_service_token)],
)
async def business_hygiene_check(
    file: Annotated[UploadFile, File(...)],
    category: Annotated[str, Form()] = "IT_SECURITY_POLICY",
    language_hint: Annotated[Literal["ro", "en", "auto"], Form()] = "auto",
) -> dict[str, Any]:
    """Phase B3 endpoint: Parse PDF/DOCX, scrub corporate secrets/PII, audit governance
    metadata & repealed laws, and flag vague/unowned/missing-SLA obligations.
    """
    start = time.perf_counter()
    filename = file.filename or "policy.pdf"
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file extension '{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}",
        )

    content = await file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum size of {settings.max_upload_bytes // (1024 * 1024)} MB.",
        )

    # Stage B1: Docling layout-aware parsing (reuses Consumer OCR singleton)
    parsed = ocr_parser.parse_bytes(content, filename, language_hint=language_hint)
    detected_lang = parsed.detected_language

    # Stage B2: Local Corporate Secret & Employee PII Scrubbing (before metadata/classification)
    scrubbed_blocks = []
    total_redacted = 0
    redaction_counts: dict[str, int] = {}
    for blk in parsed.blocks:
        res = corporate_scrubber.scrub_text(blk.text)
        total_redacted += res.redacted_count
        for cat, n in res.counts_by_category.items():
            redaction_counts[cat] = redaction_counts.get(cat, 0) + n
        scrubbed_blocks.append(blk.model_copy(update={"text": res.redacted_text}))

    full_scrubbed_text = "\n".join(b.text for b in scrubbed_blocks)

    # Stage B1b: Governance Metadata & Outdated Statutory Reference Hygiene Audit
    metadata = extract_policy_metadata(
        full_text=full_scrubbed_text,
        blocks=scrubbed_blocks,
        language=detected_lang,
    )

    # Stage B3: Hierarchical Statement Segmentation & Normative Quality Classification
    statements = segment_policy_blocks(scrubbed_blocks)
    for stmt in statements:
        stmt.redacted_text = stmt.original_text

    predictions = policy_classifier.classify_batch(statements, language=detected_lang)
    clarity_score = compute_clarity_sub_score(predictions)

    findings: list[dict[str, Any]] = []
    # Include governance hygiene findings (MISSING_METADATA / OUTDATED_REFERENCE)
    for hf in metadata.hygiene_findings:
        findings.append(
            {
                "statement_index": None,
                "section_heading": "Document Control / Header",
                "original_text": None,
                "page_number": 1,
                "bounding_box": None,
                "finding_type": hf.finding_type,
                "severity": hf.severity,
                "confidence": 1.0,
                "issue_title": hf.issue_title,
                "explanation": hf.explanation,
                "audit_impact": hf.audit_impact,
                "suggested_rewrite": hf.suggested_rewrite,
                "suggested_owner": None,
                "cited_control_code": hf.cited_control_code,
            }
        )

    # Include statement-level auditability defect findings
    for stmt, pred in zip(statements, predictions, strict=True):
        if not pred.defect_labels or pred.primary_finding_type is None:
            continue
        findings.append(
            {
                "statement_index": stmt.statement_index,
                "section_heading": stmt.section_heading,
                "original_text": stmt.redacted_text,
                "page_number": stmt.page_number,
                "bounding_box": (
                    stmt.bounding_box.model_dump() if stmt.bounding_box else None
                ),
                "finding_type": pred.primary_finding_type,
                "defect_labels": pred.defect_labels,
                "severity": pred.severity,
                "confidence": pred.confidence,
                "triggered_signals": pred.triggered_signals,
                "issue_title": pred.issue_title,
                "explanation": pred.explanation,
                "audit_impact": pred.audit_impact,
                "suggested_owner": pred.suggested_owner,
            }
        )

    elapsed_ms = round((time.perf_counter() - start) * 1000)
    logger.info(
        "Business hygiene check complete: category=%s | statements=%d | findings=%d | redacted=%d | clarity=%d | governance=%d | %dms",
        category,
        len(statements),
        len(findings),
        total_redacted,
        clarity_score,
        metadata.governance_score,
        elapsed_ms,
    )

    return {
        "detected_language": detected_lang,
        "category": category,
        "secrets_redacted_count": total_redacted,
        "redaction_summary": redaction_counts,
        "governance_metadata": metadata.model_dump(exclude={"hygiene_findings"}),
        "sub_scores": {
            "clarity": clarity_score,
            "governance": metadata.governance_score,
        },
        "metrics": {
            "statements_count": len(statements),
            "findings_count": len(findings),
            "ocr_used": parsed.ocr_used,
            "processing_ms": elapsed_ms,
            "classifier_backend": policy_classifier.backend_name,
        },
        "findings": findings,
    }
