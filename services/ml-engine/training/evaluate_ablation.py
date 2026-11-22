"""Section 9: Reproducible ML Evaluation & Ablation Benchmark Suite.

Evaluates:
1. Precision, Recall, and Macro-F1 on the minority ABUSIVE class comparing:
   - Baseline A: Simple keyword/regex detector
   - Model C:    ClauzaGuard Calibrated Stage-3 Classifier
2. Citation Faithfulness Rate (percentage of cited articles verified in PostgreSQL corpus)
3. Calibration Metrics: Expected Calibration Error (ECE)
4. Latency & Cost Efficiency: percentage of SAFE clauses filtered out before LLM calls

Usage:
    services/ml-engine/.venv/Scripts/python.exe services/ml-engine/training/evaluate_ablation.py
"""

from __future__ import annotations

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

from app.core.config import settings
from app.pipeline.classifier import SEVERITY_TO_ID, clause_classifier
from app.pipeline.rag_retriever import rag_retriever
from app.pipeline.synthesizer import synthesizer
from training.train_classifier import compute_ece

EVAL_DATASET = _ML_ENGINE_ROOT / "data" / "training" / "romanian_curated_clauses.json"

_NAIVE_KEYWORDS_RE = re.compile(
    r"\b(?:abuziv|penalit|garanți|rezili|unilateral|automat|ramburs|arbitraj|vinde\s+datele)\b",
    re.IGNORECASE,
)


def _baseline_a_predict(text: str) -> str:
    return "ABUSIVE" if _NAIVE_KEYWORDS_RE.search(text) else "SAFE"


async def run_evaluation() -> dict[str, Any]:
    rows: list[dict[str, Any]] = json.loads(EVAL_DATASET.read_text(encoding="utf-8"))
    y_true_abusive = [1 if r["severity"] == "ABUSIVE" else 0 for r in rows]
    y_true_3class = np.array([SEVERITY_TO_ID[r["severity"]] for r in rows])

    # 1. Baseline A (Naive keyword detector)
    base_preds = [1 if _baseline_a_predict(r["text"]) == "ABUSIVE" else 0 for r in rows]
    baseline_metrics = {
        "precision_abusive": round(float(precision_score(y_true_abusive, base_preds, zero_division=0)), 4),
        "recall_abusive": round(float(recall_score(y_true_abusive, base_preds, zero_division=0)), 4),
        "macro_f1": round(float(f1_score(y_true_abusive, base_preds, average="macro", zero_division=0)), 4),
    }

    # 2. ClauzaGuard Stage-3 Classifier
    t0 = time.perf_counter()
    model_outputs = clause_classifier.predict_batch([r["text"] for r in rows])
    cls_ms = round((time.perf_counter() - t0) * 1000, 2)

    model_preds_abusive = [1 if p.severity == "ABUSIVE" else 0 for p in model_outputs]
    probs_matrix = np.array(
        [[p.probabilities["SAFE"], p.probabilities["CAUTION"], p.probabilities["ABUSIVE"]] for p in model_outputs]
    )
    ece = compute_ece(probs_matrix, y_true_3class)

    model_metrics = {
        "backend": clause_classifier.backend_name,
        "precision_abusive": round(float(precision_score(y_true_abusive, model_preds_abusive, zero_division=0)), 4),
        "recall_abusive": round(float(recall_score(y_true_abusive, model_preds_abusive, zero_division=0)), 4),
        "macro_f1": round(float(f1_score(y_true_abusive, model_preds_abusive, average="macro", zero_division=0)), 4),
        "ece": ece,
        "inference_ms": cls_ms,
    }

    # 3. Stage-3 SAFE Filtering Efficiency
    safe_rows = [p for r, p in zip(rows, model_outputs, strict=True) if r["severity"] == "SAFE"]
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
    synth_outputs = await synthesizer.synthesize_clauses_batch(synth_inputs, language="ro")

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
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return report


if __name__ == "__main__":
    asyncio.run(run_evaluation())
