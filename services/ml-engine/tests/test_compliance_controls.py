"""Phase B2 verification tests for the seeded ComplianceControl corpus."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import psycopg

_ML_ENGINE_ROOT = Path(__file__).resolve().parents[1]
if str(_ML_ENGINE_ROOT) not in sys.path:
    sys.path.insert(0, str(_ML_ENGINE_ROOT))

from app.core.config import settings
from app.pipeline.rag_retriever import BgeM3Embedder, format_pgvector
from scripts.seed_compliance_controls import load_framework_controls


def test_framework_json_files_meet_minimum_coverage_and_bilingual_schema() -> None:
    controls = load_framework_controls()

    counts: dict[str, int] = {}
    for rec in controls:
        fw = rec["framework"]
        counts[fw] = counts.get(fw, 0) + 1
        # Bilingual title ("RO / EN") and bilingual criteria ("RO | EN")
        assert " / " in rec["title"], f"Expected bilingual title in {rec['controlCode']}"
        assert all(" | " in c for c in rec["mandatoryCriteria"]), (
            f"Expected bilingual mandatoryCriteria in {rec['controlCode']}"
        )

    assert counts.get("NIS2_RO", 0) >= 20
    assert counts.get("ISO_27001_2022", 0) >= 25
    assert counts.get("GDPR_CORP", 0) >= 15
    assert counts.get("CODUL_MUNCII_RO", 0) >= 10
    assert counts.get("SOP_QUALITY", 0) >= 10


def test_database_contains_all_seeded_controls_with_valid_1024d_vectors() -> None:
    expected = load_framework_controls()
    expected_codes = {rec["controlCode"] for rec in expected}

    with psycopg.connect(settings.psycopg_dsn) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT "controlCode", framework::text, vector_dims(embedding)
            FROM "ComplianceControl";
            """
        )
        rows = cur.fetchall()

    db_codes = {r[0] for r in rows}
    assert expected_codes.issubset(db_codes), (
        f"Missing controls in DB: {expected_codes - db_codes}"
    )
    for code, _fw, dims in rows:
        assert dims == 1024, f"Expected 1024-dim vector for {code}, got {dims}"


def _query_framework_controls(
    conn: psycopg.Connection,
    *,
    framework: str,
    query_vec_str: str,
    top_k: int = 3,
) -> tuple[list[tuple[str, float]], float]:
    t0 = time.perf_counter()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT "controlCode", 1 - (embedding <=> %s::vector) AS similarity
            FROM "ComplianceControl"
            WHERE framework = %s::"ComplianceFramework"
            ORDER BY embedding <=> %s::vector
            LIMIT %s;
            """,
            (query_vec_str, framework, query_vec_str, top_k),
        )
        rows = [(r[0], float(r[1])) for r in cur.fetchall()]
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return rows, elapsed_ms


def test_nis2_ro_incident_reporting_retrieval_under_100ms() -> None:
    """Phase B2 Acceptance Criterion:
    A test query against NIS2_RO retrieves incident reporting controls in under 100ms.
    """
    ro_vec = format_pgvector(
        BgeM3Embedder.encode_query(
            "notificare incident securitate cibernetică DNSC termen 24 ore avertizare timpurie 72 ore"
        )
    )
    en_vec = format_pgvector(
        BgeM3Embedder.encode_query(
            "mandatory 24-hour early warning and 72-hour cybersecurity incident reporting to DNSC"
        )
    )

    with psycopg.connect(settings.psycopg_dsn) as conn:
        # Warm connection / HNSW pages once
        _query_framework_controls(conn, framework="NIS2_RO", query_vec_str=ro_vec, top_k=3)

        ro_rows, ro_ms = _query_framework_controls(
            conn, framework="NIS2_RO", query_vec_str=ro_vec, top_k=3
        )
        en_rows, en_ms = _query_framework_controls(
            conn, framework="NIS2_RO", query_vec_str=en_vec, top_k=3
        )

    assert ro_ms < 100.0, f"RO NIS2_RO pgvector query took {ro_ms:.1f}ms (limit 100ms)"
    assert en_ms < 100.0, f"EN NIS2_RO pgvector query took {en_ms:.1f}ms (limit 100ms)"

    ro_codes = {code for code, _ in ro_rows}
    en_codes = {code for code, _ in en_rows}
    assert "NIS2_RO_ART13_24H" in ro_codes, f"Unexpected RO top-3: {ro_rows}"
    assert "NIS2_RO_ART13_72H" in ro_codes, f"Unexpected RO top-3: {ro_rows}"
    assert "NIS2_RO_ART13_24H" in en_codes, f"Unexpected EN top-3: {en_rows}"
    assert "NIS2_RO_ART13_72H" in en_codes, f"Unexpected EN top-3: {en_rows}"


def test_all_five_frameworks_semantic_retrieval() -> None:
    queries = [
        (
            "CODUL_MUNCII_RO",
            "cercetare disciplinară prealabilă convocare scrisă și sancțiuni disciplinare interzicere amenzi salariu",
            {"CM_ART242_G_DISCIPLINARY_PROCEDURE", "CM_ART242_F_LAWFUL_SANCTIONS"},
        ),
        (
            "GDPR_CORP",
            "72 hours personal data breach notification supervisory authority ANSPDCP register",
            {"GDPR_ART33_72H_BREACH"},
        ),
        (
            "ISO_27001_2022",
            "backup copies offline immutable encrypted periodic restore testing",
            {"ISO27001_A8_13"},
        ),
        (
            "SOP_QUALITY",
            "single point of failure deputy backup owner escalation path when approver is unavailable on leave",
            {"SOP_QUAL_04_ESCALATION_FALLBACK"},
        ),
    ]

    with psycopg.connect(settings.psycopg_dsn) as conn:
        for framework, query_text, expected_any in queries:
            vec = format_pgvector(BgeM3Embedder.encode_query(query_text))
            rows, elapsed_ms = _query_framework_controls(
                conn, framework=framework, query_vec_str=vec, top_k=3
            )
            assert elapsed_ms < 100.0, f"{framework} query took {elapsed_ms:.1f}ms"
            returned_codes = {code for code, _ in rows}
            assert returned_codes & expected_any, (
                f"Expected one of {expected_any} in top-3 for {framework}, got {rows}"
            )
