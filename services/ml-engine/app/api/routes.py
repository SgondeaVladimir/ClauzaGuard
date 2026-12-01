import time
from typing import Annotated, Any, Literal

import psycopg
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.core.config import settings
from app.pipeline.ocr_parser import ALLOWED_EXTENSIONS, ocr_parser
from app.pipeline.orchestrator import analyze_file, analyze_text
from app.pipeline.pii_scrubber import PIIScrubber
from app.pipeline.rag_retriever import rag_retriever
from app.pipeline.segmenter import segment_blocks
from app.pipeline.synthesizer import synthesizer

router = APIRouter()


class RagSearchRequest(BaseModel):
    clause_text: str = Field(min_length=5)
    contract_type: str | None = None
    top_k: int = Field(default=3, ge=1, le=10)


class AnalyzeTextRequest(BaseModel):
    url: str | None = None
    raw_text: str = Field(min_length=20)
    contract_type: str = "TERMS_OF_SERVICE"
    language_hint: Literal["ro", "en", "auto"] = "auto"
    enable_pii_redaction: bool = True


class GenerateActionRequest(BaseModel):
    draft_type: Literal["NEGOTIATION_EMAIL", "ANPC_COMPLAINT", "WITHDRAWAL_NOTICE"]
    language: Literal["ro", "en"] = "ro"
    tone: Literal["polite", "firm"] = "polite"
    findings: list[dict[str, Any]] = Field(min_length=1)
    missing_protections: list[dict[str, Any]] = Field(default_factory=list)


def verify_service_token(x_service_token: str | None = Header(default=None)) -> None:
    """Validate internal service-to-service token on protected /v1 endpoints."""
    if not settings.ml_service_token:
        return
    if x_service_token != settings.ml_service_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-Service-Token header",
        )


def _check_database() -> dict[str, Any]:
    start = time.perf_counter()
    try:
        with (
            psycopg.connect(settings.psycopg_dsn, connect_timeout=3) as conn,
            conn.cursor() as cur,
        ):
            cur.execute("SELECT 1;")
            cur.execute(
                "SELECT extversion FROM pg_extension WHERE extname = 'vector';"
            )
            row = cur.fetchone()
            pgvector_version = row[0] if row else None
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return {
            "status": "ok",
            "latency_ms": latency_ms,
            "pgvector_installed": pgvector_version is not None,
            "pgvector_version": pgvector_version,
        }
    except (psycopg.Error, OSError) as exc:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return {
            "status": "error",
            "latency_ms": latency_ms,
            "pgvector_installed": False,
            "error": str(exc),
        }


@router.get("/health", tags=["Health"])
def health_check() -> dict[str, Any]:
    """Liveness + Postgres/pgvector readiness endpoint."""
    db_status = _check_database()
    overall = "ok" if db_status["status"] == "ok" else "degraded"
    return {
        "status": overall,
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
        "llm_provider": synthesizer.active_provider(),
        "database": db_status,
    }


@router.get("/v1/health", tags=["Health"], dependencies=[Depends(verify_service_token)])
def v1_health_check() -> dict[str, Any]:
    """Authenticated v1 health check used by the Next.js BFF."""
    return health_check()


@router.post(
    "/v1/ingest/file",
    tags=["Ingestion"],
    dependencies=[Depends(verify_service_token)],
)
async def ingest_file(
    file: Annotated[UploadFile, File(...)],
    language_hint: Annotated[str, Form()] = "auto",
    enable_pii_redaction: Annotated[bool, Form()] = True,
) -> dict[str, Any]:
    """Execute Stage 1 (Docling OCR/Layout) + Stage 2 (Clause Segmentation + Local PII Scrubbing)."""
    start = time.perf_counter()
    filename = file.filename or "contract.pdf"
    content = await file.read()

    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.max_upload_bytes // (1024 * 1024)} MB.",
        )

    try:
        parsed_doc = ocr_parser.parse_bytes(
            content,
            filename,
            language_hint=language_hint,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{exc} Supported extensions: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        ) from exc

    clauses = segment_blocks(parsed_doc.blocks)
    scrubber = PIIScrubber()
    total_pii_redacted = 0
    pii_counts: dict[str, int] = {}

    serialized_clauses: list[dict[str, Any]] = []
    for clause in clauses:
        if enable_pii_redaction:
            scrub_res = scrubber.scrub_text(clause.original_text)
            ctx_res = scrubber.scrub_text(clause.contextualized_text)
            clause.redacted_text = scrub_res.redacted_text
            clause.pii_redacted_count = scrub_res.redacted_count
            total_pii_redacted += scrub_res.redacted_count
            for key, val in scrub_res.counts_by_type.items():
                pii_counts[key] = pii_counts.get(key, 0) + val
            display_text = scrub_res.redacted_text
            contextualized = ctx_res.redacted_text
        else:
            display_text = clause.original_text
            contextualized = clause.contextualized_text

        serialized_clauses.append(
            {
                "clause_index": clause.clause_index,
                "section_heading": clause.section_heading,
                "text": display_text,
                "contextualized_text": contextualized,
                "page_number": clause.page_number,
                "bounding_box": (
                    clause.bounding_box.model_dump() if clause.bounding_box else None
                ),
                "pii_redacted_count": clause.pii_redacted_count,
            }
        )

    processing_ms = round((time.perf_counter() - start) * 1000)
    return {
        "filename": parsed_doc.filename,
        "detected_language": parsed_doc.detected_language,
        "page_count": parsed_doc.page_count,
        "ocr_used": parsed_doc.ocr_used,
        "ocr_mode": parsed_doc.ocr_mode,
        "avg_chars_per_page": parsed_doc.avg_chars_per_page,
        "low_quality_pages": parsed_doc.low_quality_pages,
        "pii_redacted_count": total_pii_redacted,
        "pii_summary": pii_counts,
        "total_clauses": len(serialized_clauses),
        "processing_ms": processing_ms,
        "clauses": serialized_clauses,
    }


@router.post(
    "/v1/rag/search",
    tags=["Legal RAG"],
    dependencies=[Depends(verify_service_token)],
)
def rag_search(payload: RagSearchRequest) -> dict[str, Any]:
    """Execute Stage 4 hybrid legal search (pgvector cosine + Romanian/English FTS via RRF)."""
    result = rag_retriever.retrieve(
        payload.clause_text,
        contract_type=payload.contract_type,
        top_k=payload.top_k,
    )
    return result.model_dump()


@router.post(
    "/v1/analyze/file",
    tags=["Analysis"],
    dependencies=[Depends(verify_service_token)],
)
async def analyze_file_endpoint(
    file: Annotated[UploadFile, File(...)],
    contract_type: Annotated[str, Form()] = "OTHER",
    language_hint: Annotated[str, Form()] = "auto",
    enable_pii_redaction: Annotated[bool, Form()] = True,
) -> dict[str, Any]:
    """Execute full Stages 1-5 on an uploaded contract (PDF/DOCX/PNG/JPG)."""
    filename = file.filename or "contract.pdf"
    content = await file.read()

    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.max_upload_bytes // (1024 * 1024)} MB.",
        )

    try:
        return await analyze_file(
            content=content,
            filename=filename,
            contract_type=contract_type,
            language_hint=language_hint,
            enable_pii_redaction=enable_pii_redaction,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{exc} Supported extensions: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        ) from exc


@router.post(
    "/v1/analyze/text",
    tags=["Analysis"],
    dependencies=[Depends(verify_service_token)],
)
async def analyze_text_endpoint(payload: AnalyzeTextRequest) -> dict[str, Any]:
    """Execute Stages 2-5 on raw contract or webpage Terms of Service text."""
    return await analyze_text(
        raw_text=payload.raw_text,
        contract_type=payload.contract_type,
        language_hint=payload.language_hint,
        enable_pii_redaction=payload.enable_pii_redaction,
    )


@router.post(
    "/v1/generate-action",
    tags=["Actions"],
    dependencies=[Depends(verify_service_token)],
)
async def generate_action_endpoint(payload: GenerateActionRequest) -> dict[str, Any]:
    """Generate a negotiation email, ANPC complaint, or 14-day withdrawal notice."""
    draft = await synthesizer.generate_action_draft(
        draft_type=payload.draft_type,
        language=payload.language,
        tone=payload.tone,
        findings=payload.findings,
        missing_protections=payload.missing_protections,
    )
    return {
        "subject_line": draft.subject_line,
        "body_text": draft.body_text,
        "provider_used": draft.provider_used,
    }
