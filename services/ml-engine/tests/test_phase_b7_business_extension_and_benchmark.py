"""Phase B7 tests:
1. `POST /v1/business/analyze/text` (Notion/Confluence/SharePoint live wiki policy & SOP audit)
2. Corporate Quantitative Benchmark Suite (`training/evaluate_ablation.py::run_corporate_benchmark`)
   measuring Control Gap Recall/F1, Contradiction Ablation (Naive Cosine vs NLI Engine),
   and Redline Citation Faithfulness (0 invented control IDs, 0 repealed law leaks).
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from fastapi.testclient import TestClient

_ML_ROOT = Path(__file__).resolve().parents[1]
if str(_ML_ROOT) not in sys.path:
    sys.path.insert(0, str(_ML_ROOT))

from app.core.config import settings
from app.main import app
from training.evaluate_ablation import run_corporate_benchmark

client = TestClient(app)


def test_business_analyze_text_auth_and_validation() -> None:
    r_unauth = client.post(
        "/v1/business/analyze/text",
        json={"raw_text": "This is a corporate SOP with more than thirty characters."},
    )
    assert r_unauth.status_code == 401

    r_short = client.post(
        "/v1/business/analyze/text",
        headers={"X-Service-Token": settings.ml_service_token},
        json={"raw_text": "Too short"},
    )
    assert r_short.status_code == 422


def test_business_analyze_text_wiki_sop_redacts_secrets_and_audits_gaps(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_provider", "offline")
    monkeypatch.setattr(settings, "enable_local_nli", False)

    wiki_sop = (
        "INCIDENT RESPONSE RUNBOOK (NOTION WIKI)\n"
        "1. Trigger\n"
        "1.1. When an alert fires on internal bastion 10.42.8.15 (db-prod.corp.local), "
        "the on-call engineer should investigate promptly.\n"
        "2. Remediation\n"
        "2.1. Restart the container using token sk-proj-1234567890abcdef1234567890abcdef "
        "and notify management as soon as possible.\n"
    )

    resp = client.post(
        "/v1/business/analyze/text",
        headers={"X-Service-Token": settings.ml_service_token},
        json={
            "raw_text": wiki_sop,
            "category": "INCIDENT_RUNBOOK",
            "target_frameworks": ["SOP_QUALITY", "NIS2_RO"],
            "language_hint": "auto",
            "check_cross_doc_contradictions": False,
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert data["detected_language"] == "en"
    assert data["secrets_redacted_count"] >= 2
    assert data["metrics"]["ocr_used"] is False
    assert 0 <= data["readiness_score"] <= 100
    assert data["sop_flow_audit"] is not None
    assert len(data["findings"]) >= 2
    assert len(data["control_assessments"]) >= 30

    # Ensure raw IP and raw API key never leak into findings
    serialized = str(data["findings"])
    assert "10.42.8.15" not in serialized
    assert "sk-proj-1234567890abcdef1234567890abcdef" not in serialized


def test_corporate_gold_benchmark_ablation_and_faithfulness(monkeypatch) -> None:
    """Phase B7 Acceptance Criteria:
    - 10 gold-standard policies evaluated for Control Gap Recall & F1
    - Contradiction engine outperforms naive cosine similarity on Precision & F1
    - 100% Redline Citation Faithfulness with 0 invented control IDs and 0 repealed-law leaks.
    """
    monkeypatch.setattr(settings, "llm_provider", "offline")
    monkeypatch.setattr(settings, "enable_local_nli", False)

    report = asyncio.run(run_corporate_benchmark(emit_json=False))

    gap = report["control_gap_detection"]
    assert gap["policies_evaluated"] == 10
    assert gap["planted_omissions_total"] == 40
    assert gap["recall"] >= 0.85, f"Control Gap Recall too low: {gap}"
    assert gap["f1"] >= 0.80, f"Control Gap F1 too low: {gap}"

    contra = report["contradiction_detection_ablation"]
    assert contra["pairs_evaluated"] == 16
    baseline = contra["baseline_naive_cosine"]
    engine = contra["clauzaguard_nli_engine"]
    assert engine["precision"] > baseline["precision"], (
        f"Expected NLI engine precision ({engine['precision']}) > naive cosine ({baseline['precision']})"
    )
    assert engine["f1"] > baseline["f1"], (
        f"Expected NLI engine F1 ({engine['f1']}) > naive cosine ({baseline['f1']})"
    )
    assert engine["f1"] >= 0.85, f"Contradiction engine F1 below target: {contra}"

    faith = report["redline_citation_faithfulness"]
    assert faith["total_control_citations"] > 0
    assert faith["invented_control_ids"] == 0
    assert faith["faithfulness_rate"] == 1.0
    assert faith["repealed_law_violations"] == 0
    assert faith["repealed_laws_flagged_in_inputs"] == "3/3"
