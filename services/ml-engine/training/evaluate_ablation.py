"""Section 9 & Phase B7: Reproducible ML Evaluation & Ablation Benchmark Suite.

Consumer Mode Suite (`--suite consumer`):
1. Precision, Recall, and Macro-F1 on the minority ABUSIVE class comparing:
   - Baseline A: Simple keyword/regex detector
   - Model C:    ClauzaGuard Calibrated Stage-3 Classifier
2. Citation Faithfulness Rate (% of cited articles verified in PostgreSQL corpus)
3. Calibration Metrics: Expected Calibration Error (ECE)
4. Latency & Cost Efficiency: % of SAFE clauses filtered out before LLM calls

Business Mode Corporate Benchmark Suite (`--suite business`, Phase B7):
1. Control Gap Recall, Precision & F1 across 10 gold-standard RO/EN policies with
   known covered controls and planted omissions across all 5 compliance frameworks
2. Contradiction Detection Precision/Recall/F1 ablation comparing:
   - Baseline A: Naive BAAI/bge-m3 cosine similarity threshold (0.62 <= sim <= 0.94)
   - Model B:    ClauzaGuard Contradiction Engine (mDeBERTa NLI / Hybrid NLI + Scope Guard + Verifier)
3. Redline Citation Faithfulness ensuring zero invented control IDs and zero repealed
   statutes/standards leaked into suggested rewrites or drafted clauses

Usage:
    services/ml-engine/.venv/Scripts/python.exe services/ml-engine/training/evaluate_ablation.py --suite all
    services/ml-engine/.venv/Scripts/python.exe services/ml-engine/training/evaluate_ablation.py --suite business
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import psycopg
from sklearn.metrics import f1_score, precision_score, recall_score

_ML_ENGINE_ROOT = Path(__file__).resolve().parents[1]
if str(_ML_ENGINE_ROOT) not in sys.path:
    sys.path.insert(0, str(_ML_ENGINE_ROOT))

from app.business_pipeline.contradiction_engine import detect_contradictions
from app.business_pipeline.gap_mapper import (
    _cosine_sim,
    list_valid_control_codes,
    load_controls_for_frameworks,
    map_compliance_gaps,
)
from app.business_pipeline.metadata_extractor import extract_policy_metadata
from app.business_pipeline.policy_classifier import (
    PolicyStatementItem,
    policy_classifier,
    segment_policy_text,
)
from app.business_pipeline.policy_synthesizer import (
    build_grounded_control_clause,
    policy_synthesizer,
)
from app.business_pipeline.sop_logic_auditor import audit_sop_logic
from app.core.config import settings
from app.pipeline.classifier import SEVERITY_TO_ID, clause_classifier
from app.pipeline.rag_retriever import BgeM3Embedder, rag_retriever
from app.pipeline.synthesizer import synthesizer
from training.train_classifier import compute_ece

EVAL_DATASET = _ML_ENGINE_ROOT / "data" / "training" / "romanian_curated_clauses.json"
CORPORATE_GOLD_DATASET = (
    _ML_ENGINE_ROOT / "data" / "evaluation" / "corporate_gold_benchmark.json"
)

_NAIVE_KEYWORDS_RE = re.compile(
    r"\b(?:abuziv|penalit|garanți|rezili|unilateral|automat|ramburs|arbitraj|vinde\s+datele)\b",
    re.IGNORECASE,
)

# Repealed laws/standards that must NEVER be recommended as current obligations in rewrites/drafts
_REPEALED_STATUTE_LEAK_RE = re.compile(
    r"\b(?:legea\s+(?:nr\.?\s*)?362\s*/\s*2018|legea\s+(?:nr\.?\s*)?677\s*/\s*2001|"
    r"iso(?:/iec)?\s*27001\s*:\s*2013|cert[\-\s]?ro)\b",
    re.IGNORECASE,
)
_REPEAL_REPLACEMENT_CONTEXT_RE = re.compile(
    r"(?:înlocu|inlocu|abrogat|replace|repeal|instead\s+of|nu\s+mai|actualizați|update\s+reference)",
    re.IGNORECASE,
)


def _baseline_a_predict(text: str) -> str:
    return "ABUSIVE" if _NAIVE_KEYWORDS_RE.search(text) else "SAFE"


def _binary_metrics(y_true: list[int], y_pred: list[int]) -> dict[str, Any]:
    tp = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == 1 and p == 1)
    fp = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == 0 and p == 1)
    fn = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == 1 and p == 0)
    tn = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == 0 and p == 0)
    return {
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
    }


async def run_evaluation(*, emit_json: bool = True) -> dict[str, Any]:
    """Consumer Mode Evaluation & Ablation Suite."""
    rows: list[dict[str, Any]] = json.loads(EVAL_DATASET.read_text(encoding="utf-8"))
    y_true_abusive = [1 if r["severity"] == "ABUSIVE" else 0 for r in rows]
    y_true_3class = np.array([SEVERITY_TO_ID[r["severity"]] for r in rows])

    # 1. Baseline A (Naive keyword detector)
    base_preds = [1 if _baseline_a_predict(r["text"]) == "ABUSIVE" else 0 for r in rows]
    baseline_metrics = {
        "precision_abusive": round(
            float(precision_score(y_true_abusive, base_preds, zero_division=0)), 4
        ),
        "recall_abusive": round(
            float(recall_score(y_true_abusive, base_preds, zero_division=0)), 4
        ),
        "macro_f1": round(
            float(f1_score(y_true_abusive, base_preds, average="macro", zero_division=0)),
            4,
        ),
    }

    # 2. ClauzaGuard Stage-3 Classifier
    t0 = time.perf_counter()
    model_outputs = clause_classifier.predict_batch([r["text"] for r in rows])
    cls_ms = round((time.perf_counter() - t0) * 1000, 2)

    model_preds_abusive = [1 if p.severity == "ABUSIVE" else 0 for p in model_outputs]
    probs_matrix = np.array(
        [
            [p.probabilities["SAFE"], p.probabilities["CAUTION"], p.probabilities["ABUSIVE"]]
            for p in model_outputs
        ]
    )
    ece = compute_ece(probs_matrix, y_true_3class)

    model_metrics = {
        "backend": clause_classifier.backend_name,
        "precision_abusive": round(
            float(precision_score(y_true_abusive, model_preds_abusive, zero_division=0)),
            4,
        ),
        "recall_abusive": round(
            float(recall_score(y_true_abusive, model_preds_abusive, zero_division=0)), 4
        ),
        "macro_f1": round(
            float(
                f1_score(
                    y_true_abusive, model_preds_abusive, average="macro", zero_division=0
                )
            ),
            4,
        ),
        "ece": ece,
        "inference_ms": cls_ms,
    }

    # 3. Stage-3 SAFE Filtering Efficiency
    safe_rows = [
        p for r, p in zip(rows, model_outputs, strict=True) if r["severity"] == "SAFE"
    ]
    safe_skipped = sum(1 for p in safe_rows if p.skip_llm)
    safe_skip_rate = round(safe_skipped / max(len(safe_rows), 1), 4)

    # 4. Citation Faithfulness Rate (verify every cited statute exists in PostgreSQL)
    with psycopg.connect(settings.psycopg_dsn) as conn, conn.cursor() as cur:
        cur.execute('SELECT "statuteCode", "articleNumber" FROM "LegalStatuteChunk";')
        valid_db_citations = {(row[0], row[1]) for row in cur.fetchall()}

    flagged_indices = [i for i, p in enumerate(model_outputs) if not p.skip_llm]
    rag_results = rag_retriever.retrieve_batch(
        [rows[i]["text"] for i in flagged_indices],
        top_k=3,
    )
    synth_inputs = [
        (rows[idx]["text"], model_outputs[idx], rag_res.results)
        for idx, rag_res in zip(flagged_indices, rag_results, strict=True)
    ]
    synth_outputs = await synthesizer.synthesize_clauses_batch(
        synth_inputs, language="ro"
    )

    total_citations = 0
    faithful_citations = 0
    for synth in synth_outputs:
        for law in synth.cited_laws:
            total_citations += 1
            if (law.statute_code, law.article_number) in valid_db_citations:
                faithful_citations += 1

    faithfulness_rate = round(faithful_citations / max(total_citations, 1), 4)

    report = {
        "dataset_size": len(rows),
        "baseline_a_keyword": baseline_metrics,
        "stage3_classifier": model_metrics,
        "safe_routing_efficiency": {
            "total_safe_clauses": len(safe_rows),
            "skipped_before_llm": safe_skipped,
            "skip_rate": safe_skip_rate,
        },
        "citation_faithfulness": {
            "total_citations": total_citations,
            "verified_in_corpus": faithful_citations,
            "faithfulness_rate": faithfulness_rate,
        },
    }
    if emit_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    return report


async def run_corporate_benchmark(*, emit_json: bool = True) -> dict[str, Any]:
    """Phase B7 Corporate GRC Quantitative Benchmark Suite.

    Evaluates:
    1. Control Gap Recall, Precision & F1 across 10 gold-standard RO/EN policies with planted omissions.
    2. Contradiction Detection Precision/Recall/F1 comparing naive cosine similarity vs.
       ClauzaGuard's NLI / Hybrid Contradiction Engine.
    3. Redline Citation Faithfulness ensuring 0 invented control IDs and 0 repealed-law leaks.
    """
    t_start = time.perf_counter()
    gold = json.loads(CORPORATE_GOLD_DATASET.read_text(encoding="utf-8"))
    policies: list[dict[str, Any]] = gold["gap_benchmark_policies"]
    contra_pairs: list[dict[str, Any]] = gold["contradiction_benchmark_pairs"]

    valid_control_codes = list_valid_control_codes()

    # ------------------------------------------------------------------
    # 1. Control Gap Recall & F1 + 3. Redline Citation Faithfulness
    # ------------------------------------------------------------------
    gap_y_true: list[int] = []
    gap_y_pred: list[int] = []
    per_policy_summary: list[dict[str, Any]] = []

    repealed_expected_policies = 0
    repealed_detected_policies = 0

    total_cited_controls = 0
    verified_cited_controls = 0
    invented_control_ids: list[str] = []
    total_rewrites_checked = 0
    repealed_law_violations: list[dict[str, str]] = []

    for pol in policies:
        lang = pol["language"]
        frameworks = pol["target_frameworks"]
        cat = pol["category"]
        text = pol["text"]

        metadata = extract_policy_metadata(full_text=text, blocks=[], language=lang)
        if pol.get("contains_repealed_laws"):
            repealed_expected_policies += 1
            if metadata.outdated_references:
                repealed_detected_policies += 1

        stmts = segment_policy_text(text)
        for s in stmts:
            s.redacted_text = s.original_text
        preds = policy_classifier.classify_batch(stmts, language=lang)

        sop_audit = (
            audit_sop_logic(statements=stmts, language=lang)
            if (cat in {"PROCEDURE_SOP", "INCIDENT_RUNBOOK"} or "SOP_QUALITY" in frameworks)
            else None
        )

        gap_res = map_compliance_gaps(
            statements=stmts,
            predictions=preds,
            target_frameworks=frameworks,
            language=lang,
            sop_procedural_score=sop_audit.procedural_score if sop_audit else None,
        )
        status_by_code = {a.control_code: a.status for a in gap_res.assessments}

        pol_tp = 0
        pol_fn = 0
        pol_fp = 0
        pol_tn = 0

        for code in pol["planted_missing_controls"]:
            actual_status = status_by_code.get(code, "MISSING")
            is_gap_flagged = 1 if actual_status in {"MISSING", "CONFLICTING"} else 0
            gap_y_true.append(1)
            gap_y_pred.append(is_gap_flagged)
            if is_gap_flagged:
                pol_tp += 1
            else:
                pol_fn += 1

        for code in pol["expected_covered_controls"]:
            actual_status = status_by_code.get(code, "MISSING")
            is_gap_flagged = 1 if actual_status in {"MISSING", "CONFLICTING"} else 0
            gap_y_true.append(0)
            gap_y_pred.append(is_gap_flagged)
            if is_gap_flagged:
                pol_fp += 1
            else:
                pol_tn += 1

        per_policy_summary.append(
            {
                "id": pol["id"],
                "frameworks": frameworks,
                "planted_omissions_detected": f"{pol_tp}/{len(pol['planted_missing_controls'])}",
                "covered_controls_recognized": f"{pol_tn}/{len(pol['expected_covered_controls'])}",
                "compliance_sub_score": gap_res.compliance_sub_score,
            }
        )

        # Redline Citation Faithfulness & Repealed-Law Leak Check
        stmt_to_ctrl: dict[int, str] = {}
        for a in gap_res.assessments:
            if a.matched_statement_index is not None:
                stmt_to_ctrl.setdefault(a.matched_statement_index, a.control_code)

        flagged_pairs = [
            (s, p, stmt_to_ctrl.get(s.statement_index))
            for s, p in zip(stmts, preds, strict=True)
            if p.defect_labels and p.primary_finding_type is not None
        ]
        if flagged_pairs:
            redlines = await policy_synthesizer.synthesize_redlines_batch(
                flagged_pairs,
                valid_control_codes=valid_control_codes,
                language=lang,
            )
            for rl in redlines:
                if rl.cited_control_code:
                    total_cited_controls += 1
                    if rl.cited_control_code in valid_control_codes:
                        verified_cited_controls += 1
                    else:
                        invented_control_ids.append(rl.cited_control_code)
                total_rewrites_checked += 1
                if _REPEALED_STATUTE_LEAK_RE.search(rl.suggested_rewrite) and not (
                    _REPEAL_REPLACEMENT_CONTEXT_RE.search(rl.suggested_rewrite)
                ):
                    repealed_law_violations.append(
                        {"policy_id": pol["id"], "text": rl.suggested_rewrite[:160]}
                    )

        # Also check generated missing-control boilerplate clauses for zero repealed-law leaks
        ctrls_by_code = {c.control_code: c for c in load_controls_for_frameworks(frameworks)}
        for code in pol["planted_missing_controls"][:2]:
            ctrl_obj = ctrls_by_code.get(code)
            if ctrl_obj is not None:
                draft = build_grounded_control_clause(ctrl_obj, language=lang)
                total_cited_controls += 1
                if draft.control_code in valid_control_codes:
                    verified_cited_controls += 1
                else:
                    invented_control_ids.append(draft.control_code)
                total_rewrites_checked += 1
                if _REPEALED_STATUTE_LEAK_RE.search(draft.drafted_clause) and not (
                    _REPEAL_REPLACEMENT_CONTEXT_RE.search(draft.drafted_clause)
                ):
                    repealed_law_violations.append(
                        {"policy_id": pol["id"], "text": draft.drafted_clause[:160]}
                    )

    gap_metrics = _binary_metrics(gap_y_true, gap_y_pred)

    # ------------------------------------------------------------------
    # 2. Contradiction Detection Ablation: Naive Cosine vs. NLI Engine
    # ------------------------------------------------------------------
    contra_y_true: list[int] = []
    naive_cosine_preds: list[int] = []
    engine_preds: list[int] = []
    nli_backend_used = "unknown"

    all_pair_texts: list[str] = []
    for pair in contra_pairs:
        all_pair_texts.append(pair["text_a"])
        all_pair_texts.append(pair["text_b"])
    pair_embeddings = BgeM3Embedder.encode_batch(all_pair_texts, batch_size=32)

    for idx, pair in enumerate(contra_pairs):
        y_true = 1 if pair["expected_contradiction"] else 0
        contra_y_true.append(y_true)

        vec_a = pair_embeddings[idx * 2]
        vec_b = pair_embeddings[idx * 2 + 1]
        cos_sim = _cosine_sim(vec_a, vec_b)

        # Baseline A: Naive cosine similarity band (0.62 <= sim <= 0.94)
        naive_cosine_preds.append(1 if 0.62 <= cos_sim <= 0.94 else 0)

        # Model B: ClauzaGuard Contradiction Engine (NLI + Scope Guard + Verifier)
        stmt_a = PolicyStatementItem(
            statement_index=0,
            section_heading=pair["section_a"],
            original_text=pair["text_a"],
            redacted_text=pair["text_a"],
            page_number=1,
        )
        stmt_b = PolicyStatementItem(
            statement_index=1,
            section_heading=pair["section_b"],
            original_text=pair["text_b"],
            redacted_text=pair["text_b"],
            page_number=1,
        )
        preds = policy_classifier.classify_batch([stmt_a, stmt_b], language=pair["language"])
        res = await detect_contradictions(
            statements=[stmt_a, stmt_b],
            predictions=preds,
            statement_embeddings={0: vec_a, 1: vec_b},
            check_cross_doc_contradictions=False,
            language=pair["language"],
        )
        nli_backend_used = res.nli_backend_used
        engine_preds.append(1 if len(res.contradictions) > 0 else 0)

    naive_contra_metrics = _binary_metrics(contra_y_true, naive_cosine_preds)
    engine_contra_metrics = _binary_metrics(contra_y_true, engine_preds)

    elapsed_ms = round((time.perf_counter() - t_start) * 1000, 1)

    report = {
        "suite": "business_corporate_benchmark",
        "elapsed_ms": elapsed_ms,
        "control_gap_detection": {
            "policies_evaluated": len(policies),
            "planted_omissions_total": sum(gap_y_true),
            "expected_covered_total": len(gap_y_true) - sum(gap_y_true),
            **gap_metrics,
            "per_policy": per_policy_summary,
        },
        "contradiction_detection_ablation": {
            "pairs_evaluated": len(contra_pairs),
            "true_contradictions": sum(contra_y_true),
            "hard_negatives": len(contra_y_true) - sum(contra_y_true),
            "baseline_naive_cosine": naive_contra_metrics,
            "clauzaguard_nli_engine": {
                "backend": nli_backend_used,
                **engine_contra_metrics,
            },
            "precision_gain": round(
                engine_contra_metrics["precision"] - naive_contra_metrics["precision"],
                4,
            ),
            "f1_gain": round(
                engine_contra_metrics["f1"] - naive_contra_metrics["f1"],
                4,
            ),
        },
        "redline_citation_faithfulness": {
            "total_control_citations": total_cited_controls,
            "verified_in_postgres_corpus": verified_cited_controls,
            "invented_control_ids": len(invented_control_ids),
            "faithfulness_rate": round(
                verified_cited_controls / max(total_cited_controls, 1), 4
            ),
            "rewrites_and_drafts_audited": total_rewrites_checked,
            "repealed_law_violations": len(repealed_law_violations),
            "repealed_laws_flagged_in_inputs": (
                f"{repealed_detected_policies}/{repealed_expected_policies}"
            ),
        },
    }
    if emit_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    return report


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="ClauzaGuard Dual-Mode ML Evaluation & Ablation Benchmark Suite"
    )
    parser.add_argument(
        "--suite",
        choices=["consumer", "business", "all"],
        default="all",
        help="Which benchmark suite to execute (default: all).",
    )
    args = parser.parse_args()

    if args.suite == "consumer":
        await run_evaluation(emit_json=True)
    elif args.suite == "business":
        await run_corporate_benchmark(emit_json=True)
    else:
        consumer = await run_evaluation(emit_json=False)
        business = await run_corporate_benchmark(emit_json=False)
        print(
            json.dumps(
                {"consumer_benchmark": consumer, "corporate_benchmark": business},
                indent=2,
                ensure_ascii=False,
            )
        )


if __name__ == "__main__":
    asyncio.run(main())
