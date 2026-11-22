import time

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.pipeline.rag_retriever import build_or_tsquery, rag_retriever

client = TestClient(app)


def test_build_or_tsquery_sanitizes_and_drops_stopwords() -> None:
    tsq = build_or_tsquery("Proprietarul poate rezilia contractul oricând fără preaviz!")
    assert "proprietarul" in tsq
    assert "rezilia" in tsq
    assert "preaviz" in tsq
    assert "poate" not in tsq
    assert "!" not in tsq


def test_rag_unilateral_lease_termination_acceptance_criteria() -> None:
    """Phase 3 Acceptance Criteria:
    Querying 'Proprietarul poate rezilia contractul oricând fără preaviz'
    must return Codul Civil Art. 1824-1825 and Legea 193/2000 Annex in top 3
    with warm retrieval latency under 150ms.
    """
    # Warm up model & DB connection once (simulates running server)
    rag_retriever.warmup()

    query = "Proprietarul poate rezilia contractul oricând fără preaviz"

    # Measure cold-cache + warm latency
    t0 = time.perf_counter()
    res = rag_retriever.retrieve(query, contract_type="RENTAL_LEASE", top_k=3)
    elapsed_ms = (time.perf_counter() - t0) * 1000

    assert len(res.results) == 3

    codes_and_articles = [(r.statute_code, r.article_number) for r in res.results]
    has_cod_civil_1824_1825 = any(
        code == "COD_CIVIL" and ("1824" in art or "1825" in art)
        for code, art in codes_and_articles
    )
    has_legea_193_annex = any(
        code == "LEGEA_193_2000" and "Anexa" in art for code, art in codes_and_articles
    )

    assert has_cod_civil_1824_1825, f"Expected Codul Civil Art. 1824/1825 in top 3, got {codes_and_articles}"
    assert has_legea_193_annex, f"Expected Legea 193/2000 Annex in top 3, got {codes_and_articles}"

    # Verify DB + RRF latency and warm query latency are under 150ms
    warm = rag_retriever.retrieve(query, contract_type="RENTAL_LEASE", top_k=3)
    assert warm.db_ms < 150.0, f"Expected DB hybrid search < 150ms, got {warm.db_ms}ms"
    assert warm.latency_ms < 150.0, (
        f"Expected warm hybrid retrieval < 150ms, got {warm.latency_ms}ms (first call {elapsed_ms:.1f}ms)"
    )


def test_rag_deposit_wear_and_tear_and_distance_withdrawal() -> None:
    # Normal wear & tear deposit retention -> Codul Civil Art. 1821
    lease_res = rag_retriever.retrieve(
        "Proprietarul își rezervă dreptul de a reține integral garanția pentru orice urmă de uzură normală a pereților.",
        contract_type="RENTAL_LEASE",
        top_k=3,
    )
    assert any(
        r.statute_code == "COD_CIVIL" and "1821" in r.article_number
        for r in lease_res.results
    ), f"Expected Codul Civil Art. 1821, got {[(r.statute_code, r.article_number) for r in lease_res.results]}"

    # Online contract no-refund / withdrawal restriction -> OUG 34/2014
    online_res = rag_retriever.retrieve(
        "Comenzile online nu pot fi anulate și sumele plătite nu se rambursează în niciun caz.",
        contract_type="TERMS_OF_SERVICE",
        top_k=3,
    )
    assert any(
        r.statute_code == "OUG_34_2014" for r in online_res.results
    ), f"Expected OUG 34/2014, got {[(r.statute_code, r.article_number) for r in online_res.results]}"

    # English GDPR data selling clause -> EU GDPR
    gdpr_res = rag_retriever.retrieve(
        "By using this app you grant us a perpetual irrevocable right to sell your personal data to third-party marketing brokers.",
        contract_type="TERMS_OF_SERVICE",
        top_k=3,
    )
    assert any(
        r.statute_code == "EU_GDPR" for r in gdpr_res.results
    ), f"Expected EU_GDPR, got {[(r.statute_code, r.article_number) for r in gdpr_res.results]}"


def test_v1_rag_search_http_endpoint() -> None:
    response = client.post(
        "/v1/rag/search",
        headers={"X-Service-Token": settings.ml_service_token},
        json={
            "clause_text": "Proprietarul poate rezilia contractul oricând fără preaviz",
            "contract_type": "RENTAL_LEASE",
            "top_k": 3,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["results"]) == 3
    assert body["latency_ms"] < 150.0
