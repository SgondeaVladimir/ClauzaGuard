"""Business Mode FastAPI routes mounted additively under /v1/business.

Strictly isolated from Consumer Mode routes (`app/api/routes.py`).
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.api.routes import verify_service_token
from app.business_pipeline.business_orchestrator import (
    analyze_policy_file,
    analyze_policy_text,
)
from app.business_pipeline.corp_scrubber import corporate_scrubber
from app.business_pipeline.gap_mapper import (
    list_valid_control_codes,
    load_control_by_code,
    load_controls_for_frameworks,
    map_compliance_gaps,
)
from app.business_pipeline.metadata_extractor import extract_policy_metadata
from app.business_pipeline.policy_classifier import (
    compute_clarity_sub_score,
    policy_classifier,
    segment_policy_blocks,
)
from app.business_pipeline.policy_synthesizer import (
    build_grounded_control_clause,
    compute_consistency_sub_score,
    compute_readiness_score,
    policy_synthesizer,
)
from app.business_pipeline.sop_logic_auditor import audit_sop_logic
from app.business_pipeline.version_differ import diff_policy_versions
from app.core.config import settings
from app.pipeline.ocr_parser import ALLOWED_EXTENSIONS, ocr_parser

logger = logging.getLogger("clauzaguard.business.routes")

business_router = APIRouter(
    prefix="/v1/business",
    tags=["business"],
)


class DraftMissingControlRequest(BaseModel):
    control_code: str = Field(min_length=3, max_length=64)
    language: Literal["ro", "en"] = "ro"
    industry: str | None = None
    existing_numbering_style: str | None = None
    document_title: str | None = None


class DiffVersionsRequest(BaseModel):
    old_policy_id: str = Field(min_length=3, max_length=64)
    new_policy_id: str = Field(min_length=3, max_length=64)


class BusinessAnalyzeTextRequest(BaseModel):
    raw_text: str = Field(min_length=30, max_length=60_000)
    workspace_id: str = ""
    policy_id: str | None = None
    category: str = "PROCEDURE_SOP"
    target_frameworks: list[str] = Field(default_factory=lambda: ["SOP_QUALITY"])
    language_hint: Literal["ro", "en", "auto"] = "auto"
    check_cross_doc_contradictions: bool = True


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


@business_router.post(
    "/draft-missing-control",
    dependencies=[Depends(verify_service_token)],
)
async def business_draft_missing_control(
    payload: DraftMissingControlRequest,
) -> dict[str, Any]:
    """Section 6.2 endpoint: Generate a complete, insert-ready policy subsection
    strictly grounded in a verified ComplianceControl from PostgreSQL.
    """
    control = load_control_by_code(payload.control_code)
    if control is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Compliance control '{payload.control_code}' was not found in the seeded corpus.",
        )

    draft = await policy_synthesizer.draft_missing_control(
        control=control,
        language=payload.language,
        industry=payload.industry,
        numbering_prefix=payload.existing_numbering_style,
        document_title=payload.document_title,
    )
    return draft.model_dump()


@business_router.post(
    "/gap-audit",
    dependencies=[Depends(verify_service_token)],
)
async def business_gap_audit(
    file: Annotated[UploadFile, File(...)],
    category: Annotated[str, Form()] = "IT_SECURITY_POLICY",
    target_frameworks: Annotated[str, Form()] = '["NIS2_RO"]',
    language_hint: Annotated[Literal["ro", "en", "auto"], Form()] = "auto",
) -> dict[str, Any]:
    """Phase B4 integration endpoint: Executes Stages B1-B4 + SOP Logic Audit +
    Stage B6 Redlines, Missing-Control Boilerplate & Deterministic Readiness Score.
    """
    start = time.perf_counter()
    filename = file.filename or "policy.pdf"
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file extension '{ext}'.",
        )

    content = await file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    try:
        parsed_fws = json.loads(target_frameworks)
        if not isinstance(parsed_fws, list) or not all(isinstance(x, str) for x in parsed_fws):
            raise ValueError("target_frameworks must be a JSON string array")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid target_frameworks JSON: {exc}",
        ) from exc

    parsed = ocr_parser.parse_bytes(content, filename, language_hint=language_hint)
    detected_lang = parsed.detected_language

    scrubbed_blocks = []
    total_redacted = 0
    for blk in parsed.blocks:
        res = corporate_scrubber.scrub_text(blk.text)
        total_redacted += res.redacted_count
        scrubbed_blocks.append(blk.model_copy(update={"text": res.redacted_text}))

    full_scrubbed_text = "\n".join(b.text for b in scrubbed_blocks)
    metadata = extract_policy_metadata(
        full_text=full_scrubbed_text,
        blocks=scrubbed_blocks,
        language=detected_lang,
    )

    statements = segment_policy_blocks(scrubbed_blocks)
    for stmt in statements:
        stmt.redacted_text = stmt.original_text

    predictions = policy_classifier.classify_batch(statements, language=detected_lang)
    clarity_score = compute_clarity_sub_score(predictions)

    # SOP Logic Audit when document is a procedure/runbook or SOP_QUALITY is selected
    normalized_cat = category.upper().strip()
    run_sop_audit = normalized_cat in {"PROCEDURE_SOP", "INCIDENT_RUNBOOK"} or (
        "SOP_QUALITY" in [fw.upper() for fw in parsed_fws]
    )
    sop_audit = (
        audit_sop_logic(statements=statements, language=detected_lang)
        if run_sop_audit
        else None
    )

    # Stage B4: Bidirectional Control -> Policy Gap Mapping
    gap_result = map_compliance_gaps(
        statements=statements,
        predictions=predictions,
        target_frameworks=parsed_fws,
        language=detected_lang,
        sop_procedural_score=sop_audit.procedural_score if sop_audit else None,
    )

    # Populate instant grounded boilerplate clauses for all MISSING / PARTIAL / CONFLICTING controls
    # (on-demand LLM tailoring is available per control via POST /v1/business/draft-missing-control)
    valid_codes = list_valid_control_codes()
    controls_by_code = {
        c.control_code: c for c in load_controls_for_frameworks(parsed_fws)
    }
    for assessment in gap_result.assessments:
        if assessment.status in {"MISSING", "PARTIAL", "CONFLICTING"}:
            ctrl_obj = controls_by_code.get(assessment.control_code)
            if ctrl_obj is not None:
                draft = build_grounded_control_clause(
                    ctrl_obj,
                    language=detected_lang,
                )
                assessment.drafted_clause = draft.drafted_clause

    # Map statement index -> matched control code for grounded citation attachment
    stmt_to_control: dict[int, str] = {}
    for assessment in gap_result.assessments:
        if assessment.matched_statement_index is not None:
            stmt_to_control.setdefault(
                assessment.matched_statement_index, assessment.control_code
            )

    # Synthesize audit-ready redlines for flagged statement defects
    flagged_pairs = [
        (stmt, pred, stmt_to_control.get(stmt.statement_index))
        for stmt, pred in zip(statements, predictions, strict=True)
        if pred.defect_labels and pred.primary_finding_type is not None
    ]
    redlines = (
        await policy_synthesizer.synthesize_redlines_batch(
            flagged_pairs,
            valid_control_codes=valid_codes,
            language=detected_lang,
        )
        if flagged_pairs
        else []
    )

    findings: list[dict[str, Any]] = []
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
                "remediation_effort": "QUICK_WIN",
                "cited_control_code": hf.cited_control_code
                if hf.cited_control_code in valid_codes
                else None,
            }
        )

    for (stmt, pred, _fb), redline in zip(flagged_pairs, redlines, strict=True):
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
                "severity": pred.severity,
                "confidence": pred.confidence,
                "issue_title": pred.issue_title,
                "explanation": pred.explanation,
                "audit_impact": pred.audit_impact,
                "suggested_rewrite": redline.suggested_rewrite,
                "suggested_owner": redline.suggested_owner,
                "remediation_effort": redline.remediation_effort,
                "cited_control_code": redline.cited_control_code,
            }
        )

    if sop_audit:
        for issue in sop_audit.issues:
            findings.append(
                {
                    "statement_index": None,
                    "section_heading": "SOP Procedural Logic",
                    "original_text": None,
                    "page_number": 1,
                    "bounding_box": None,
                    "finding_type": issue.finding_type,
                    "severity": issue.severity,
                    "confidence": 0.95,
                    "issue_title": issue.issue_title,
                    "explanation": issue.explanation,
                    "audit_impact": issue.audit_impact,
                    "suggested_rewrite": issue.suggested_rewrite,
                    "suggested_owner": None,
                    "remediation_effort": "STRUCTURAL",
                    "cited_control_code": issue.cited_control_code
                    if issue.cited_control_code in valid_codes
                    else None,
                }
            )

    consistency_score = compute_consistency_sub_score()
    readiness_score = compute_readiness_score(
        compliance_sub_score=gap_result.compliance_sub_score,
        clarity_sub_score=clarity_score,
        consistency_sub_score=consistency_score,
        governance_sub_score=metadata.governance_score,
    )

    executive_summary = policy_synthesizer.build_executive_summary(
        language=detected_lang,
        readiness_score=readiness_score,
        target_frameworks=parsed_fws,
        assessments=gap_result.assessments,
        metadata=metadata,
        vague_findings_count=len(flagged_pairs),
        sop_audit=sop_audit,
    )

    elapsed_ms = round((time.perf_counter() - start) * 1000)
    return {
        "detected_language": detected_lang,
        "readiness_score": readiness_score,
        "sub_scores": {
            "compliance": gap_result.compliance_sub_score,
            "clarity": clarity_score,
            "consistency": consistency_score,
            "governance": metadata.governance_score,
        },
        "executive_summary": executive_summary,
        "secrets_redacted_count": total_redacted,
        "governance_metadata": metadata.model_dump(exclude={"hygiene_findings"}),
        "findings": findings,
        "control_assessments": [
            a.model_dump(exclude={"top_candidates"}) for a in gap_result.assessments
        ],
        "sop_flow_audit": sop_audit.model_dump() if sop_audit else None,
        "metrics": {
            "statements_count": len(statements),
            "controls_evaluated": len(gap_result.assessments),
            "processing_ms": elapsed_ms,
        },
    }


@business_router.post(
    "/analyze/file",
    dependencies=[Depends(verify_service_token)],
)
async def business_analyze_file(
    file: Annotated[UploadFile, File(...)],
    workspace_id: Annotated[str, Form()] = "",
    policy_id: Annotated[str | None, Form()] = None,
    category: Annotated[str, Form()] = "IT_SECURITY_POLICY",
    target_frameworks: Annotated[str, Form()] = '["NIS2_RO", "ISO_27001_2022"]',
    language_hint: Annotated[Literal["ro", "en", "auto"], Form()] = "auto",
    check_cross_doc_contradictions: Annotated[bool, Form()] = True,
) -> dict[str, Any]:
    """Section 6.1 endpoint: Executes full Business Mode Stages B1-B6 on an uploaded
    corporate policy or SOP PDF/DOCX, including intra- and cross-document contradiction
    detection and optional PostgreSQL pgvector + contradiction persistence.
    """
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

    try:
        parsed_fws = json.loads(target_frameworks)
        if not isinstance(parsed_fws, list) or not all(isinstance(x, str) for x in parsed_fws):
            raise ValueError("target_frameworks must be a JSON string array")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid target_frameworks JSON: {exc}",
        ) from exc

    return await analyze_policy_file(
        content=content,
        filename=filename,
        workspace_id=workspace_id,
        policy_id=policy_id,
        category=category,
        target_frameworks=parsed_fws,
        language_hint=language_hint,
        check_cross_doc_contradictions=check_cross_doc_contradictions,
    )


@business_router.post(
    "/analyze/text",
    dependencies=[Depends(verify_service_token)],
)
async def business_analyze_text(payload: BusinessAnalyzeTextRequest) -> dict[str, Any]:
    """Phase B7 endpoint: Executes Business Mode Stages B1b-B6 on raw policy/SOP text
    extracted from browser-hosted corporate wikis (Notion, Confluence, SharePoint).
    """
    return await analyze_policy_text(
        raw_text=payload.raw_text,
        workspace_id=payload.workspace_id,
        policy_id=payload.policy_id,
        category=payload.category,
        target_frameworks=payload.target_frameworks,
        language_hint=payload.language_hint,
        check_cross_doc_contradictions=payload.check_cross_doc_contradictions,
    )


@business_router.post(
    "/diff-versions",
    dependencies=[Depends(verify_service_token)],
)
async def business_diff_versions(payload: DiffVersionsRequest) -> dict[str, Any]:
    """Section 6.3 endpoint: Semantic statement alignment & Readiness Score delta (V1 -> V2)."""
    try:
        result = diff_policy_versions(
            old_policy_id=payload.old_policy_id,
            new_policy_id=payload.new_policy_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return result.model_dump()
