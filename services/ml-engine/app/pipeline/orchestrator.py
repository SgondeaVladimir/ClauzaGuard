"""End-to-End 5-Stage Contract Analysis Orchestrator.

Coordinates:
- Stage 1: Docling Layout-Aware OCR (`ocr_parser`) [file analysis only]
- Stage 2: Semantic Clause Segmentation (`segmenter`) + Local PII Scrubbing (`pii_scrubber`)
- Stage 3: Tier-1 Calibrated Clause Risk Classifier (`classifier`) + SAFE > 0.92 skip gate
- Stage 4: Hybrid Legal RAG (`rag_retriever`) over pgvector + Romanian/English FTS
- Stage 5: Grounded Structured LLM Synthesis (`synthesizer`) + Deterministic 0-100 Risk Score
"""

from __future__ import annotations

import logging
import time
from typing import Any, Literal

from app.pipeline.classifier import ClausePrediction, clause_classifier
from app.pipeline.deadline_extractor import extract_deadlines
from app.pipeline.models import SegmentedClause
from app.pipeline.ocr_parser import detect_language, ocr_parser
from app.pipeline.omission_detector import detect_missing_protections
from app.pipeline.pii_scrubber import PIIScrubber
from app.pipeline.rag_retriever import RetrievedStatute, rag_retriever
from app.pipeline.segmenter import segment_blocks, segment_raw_text
from app.pipeline.synthesizer import (
    ClauseSynthesisOutput,
    compute_deterministic_risk_score,
    synthesizer,
)

logger = logging.getLogger("clauzaguard.orchestrator")


async def _run_stages_2_to_5(
    *,
    clauses: list[SegmentedClause],
    detected_language: Literal["ro", "en"],
    contract_type: str,
    enable_pii_redaction: bool,
    ocr_used: bool,
    low_quality_pages: list[int],
    start_time: float,
) -> dict[str, Any]:
    # Stage 2b: Local PII Redaction (strictly in volatile memory)
    scrubber = PIIScrubber()
    total_pii_redacted = 0
    redacted_texts: list[str] = []
    contextualized_redacted: list[str] = []

    for clause in clauses:
        if enable_pii_redaction:
            res = scrubber.scrub_text(clause.original_text)
            ctx_res = scrubber.scrub_text(clause.contextualized_text)
            clause.redacted_text = res.redacted_text
            clause.pii_redacted_count = res.redacted_count
            total_pii_redacted += res.redacted_count
            redacted_texts.append(res.redacted_text)
            contextualized_redacted.append(ctx_res.redacted_text)
        else:
            clause.redacted_text = clause.original_text
            redacted_texts.append(clause.original_text)
            contextualized_redacted.append(clause.contextualized_text)

    # Stage 3: Local Clause Risk Classification
    predictions: list[ClausePrediction] = clause_classifier.predict_batch(
        contextualized_redacted
    )

    # Routing efficiency gate: skip Stage 4 (RAG) and Stage 5 (LLM) for high-confidence SAFE
    flagged_indices: list[int] = [
        idx for idx, pred in enumerate(predictions) if not pred.skip_llm
    ]
    safe_skipped_count = len(predictions) - len(flagged_indices)

    # Stage 4: Batch Hybrid Legal RAG ONLY for flagged / low-confidence clauses
    retrieved_by_idx: dict[int, list[RetrievedStatute]] = {}
    if flagged_indices:
        flagged_texts = [contextualized_redacted[i] for i in flagged_indices]
        rag_results = rag_retriever.retrieve_batch(
            flagged_texts,
            contract_type=contract_type,
            top_k=3,
        )
        for idx, rag_res in zip(flagged_indices, rag_results, strict=True):
            retrieved_by_idx[idx] = rag_res.results

    # Stage 5: Grounded LLM Synthesis ONLY for flagged clauses (concurrent)
    synthesis_by_idx: dict[int, ClauseSynthesisOutput] = {}
    if flagged_indices:
        synth_inputs = [
            (
                redacted_texts[idx],
                predictions[idx],
                retrieved_by_idx.get(idx, []),
            )
            for idx in flagged_indices
        ]
        synth_outputs = await synthesizer.synthesize_clauses_batch(
            synth_inputs,
            language=detected_language,
        )
        for idx, synth_out in zip(flagged_indices, synth_outputs, strict=True):
            synthesis_by_idx[idx] = synth_out

    # Stage 3b: Missing Protections Detector (Omission Audit — never inflates Risk Score)
    full_redacted_text = "\n\n".join(contextualized_redacted)
    omission_audit = detect_missing_protections(
        full_text=full_redacted_text,
        contract_type=contract_type,
        language=detected_language,
        total_clauses=len(clauses),
    )

    # Stage 3c: Deadline & Auto-Renewal Radar (.ics export metadata)
    # Use raw redacted clause text (without repeated "[Section: Art. X]" prefixes)
    # so sentences spanning adjacent PDF blocks stay contiguous for regex matching.
    full_plain_redacted = "\n\n".join(redacted_texts)
    deadline_radar = extract_deadlines(
        full_text=full_plain_redacted,
        contract_type=contract_type,
        language=detected_language,
    )

    # Compute deterministic Risk Score (never invented by LLM)
    risk_score = compute_deterministic_risk_score(predictions)
    abusive_count = sum(1 for p in predictions if p.severity == "ABUSIVE")
    caution_count = sum(1 for p in predictions if p.severity == "CAUTION")

    trap_freq: dict[str, int] = {}
    for p in predictions:
        for cat in p.trap_categories:
            trap_freq[cat] = trap_freq.get(cat, 0) + 1
    top_traps = [
        cat for cat, _ in sorted(trap_freq.items(), key=lambda kv: kv[1], reverse=True)
    ]

    executive_summary = synthesizer.build_executive_summary(
        contract_type=contract_type,
        language=detected_language,
        risk_score=risk_score,
        abusive_count=abusive_count,
        caution_count=caution_count,
        top_traps=top_traps,
    )

    # Assemble Section 5 findings array
    findings: list[dict[str, Any]] = []
    providers_seen: set[str] = set()

    for idx, (clause, pred) in enumerate(zip(clauses, predictions, strict=True)):
        synth = synthesis_by_idx.get(idx)
        if synth:
            providers_seen.add(synth.provider_used)
        findings.append(
            {
                "clause_index": clause.clause_index,
                "section_heading": clause.section_heading,
                "original_text": redacted_texts[idx],
                "page_number": clause.page_number,
                "bounding_box": (
                    clause.bounding_box.model_dump() if clause.bounding_box else None
                ),
                "severity": pred.severity,
                "classifier_confidence": pred.confidence,
                "trap_categories": pred.trap_categories,
                "plain_explanation": synth.plain_explanation if synth else None,
                "consumer_impact": synth.consumer_impact if synth else None,
                "suggested_rewrite": synth.suggested_rewrite if synth else None,
                "cited_laws": (
                    [law.model_dump() for law in synth.cited_laws] if synth else []
                ),
            }
        )

    processing_ms = round((time.perf_counter() - start_time) * 1000)
    logger.info(
        "Audit complete: %d clauses (%d abusive, %d caution, %d SAFE skipped) | "
        "risk=%d | pii=%d | %dms",
        len(clauses),
        abusive_count,
        caution_count,
        safe_skipped_count,
        risk_score,
        total_pii_redacted,
        processing_ms,
    )

    return {
        "detected_language": detected_language,
        "risk_score": risk_score,
        "executive_summary": executive_summary,
        "pii_redacted_count": total_pii_redacted,
        "low_quality_pages": low_quality_pages,
        "metrics": {
            "total_clauses": len(clauses),
            "abusive_count": abusive_count,
            "caution_count": caution_count,
            "safe_skipped_count": safe_skipped_count,
            "missing_protections_count": omission_audit.missing_count,
            "deadlines_count": len(deadline_radar.deadlines),
            "ocr_used": ocr_used,
            "processing_ms": processing_ms,
            "classifier_backend": clause_classifier.backend_name,
            "llm_provider_used": (
                next(iter(providers_seen)) if providers_seen else "skipped_all_safe"
            ),
        },
        "findings": findings,
        "omission_audit": omission_audit.model_dump(),
        "deadline_radar": deadline_radar.model_dump(),
    }


async def analyze_file(
    *,
    content: bytes,
    filename: str,
    contract_type: str = "OTHER",
    language_hint: str = "auto",
    enable_pii_redaction: bool = True,
) -> dict[str, Any]:
    """Execute full Stages 1-5 on an uploaded PDF/DOCX/Image contract."""
    start = time.perf_counter()
    parsed = ocr_parser.parse_bytes(
        content,
        filename,
        language_hint=language_hint,
    )
    clauses = segment_blocks(parsed.blocks)
    return await _run_stages_2_to_5(
        clauses=clauses,
        detected_language=parsed.detected_language,
        contract_type=contract_type,
        enable_pii_redaction=enable_pii_redaction,
        ocr_used=parsed.ocr_used,
        low_quality_pages=parsed.low_quality_pages,
        start_time=start,
    )


async def analyze_text(
    *,
    raw_text: str,
    contract_type: str = "TERMS_OF_SERVICE",
    language_hint: str = "auto",
    enable_pii_redaction: bool = True,
) -> dict[str, Any]:
    """Execute Stages 2-5 on raw contract or webpage text (bypasses OCR for speed)."""
    start = time.perf_counter()
    detected_lang = detect_language(raw_text, language_hint)
    clauses = segment_raw_text(raw_text)
    return await _run_stages_2_to_5(
        clauses=clauses,
        detected_language=detected_lang,
        contract_type=contract_type,
        enable_pii_redaction=enable_pii_redaction,
        ocr_used=False,
        low_quality_pages=[],
        start_time=start,
    )
