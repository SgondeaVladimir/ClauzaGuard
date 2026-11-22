"""Seed PostgreSQL LegalStatuteChunk table with BAAI/bge-m3 embeddings.

Usage (from repo root):
    services/ml-engine/.venv/Scripts/python.exe services/ml-engine/scripts/seed_legal_corpus.py
"""

from __future__ import annotations

import json
import logging
import re
import sys
import time
from pathlib import Path
from typing import Any

import psycopg

# Allow running directly as a standalone script
_ML_ENGINE_ROOT = Path(__file__).resolve().parents[1]
if str(_ML_ENGINE_ROOT) not in sys.path:
    sys.path.insert(0, str(_ML_ENGINE_ROOT))

from app.core.config import settings
from app.pipeline.rag_retriever import BgeM3Embedder, format_pgvector

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [seed_legal_corpus] %(message)s",
)
logger = logging.getLogger("seed_legal_corpus")

STATUTES_DIR = _ML_ENGINE_ROOT / "data" / "statutes"


def _deterministic_chunk_id(statute_code: str, article_number: str, language: str) -> str:
    raw = f"{statute_code}_{article_number}_{language}".lower()
    slug = re.sub(r"[^a-z0-9]+", "_", raw).strip("_")
    return f"statute_{slug}"


def load_statute_records(statutes_dir: Path = STATUTES_DIR) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    json_files = sorted(statutes_dir.glob("*.json"))
    if not json_files:
        raise FileNotFoundError(f"No statute JSON files found in {statutes_dir}")

    for file_path in json_files:
        data = json.loads(file_path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise TypeError(f"Expected JSON array in {file_path}")
        logger.info("Loaded %d statute chunks from %s", len(data), file_path.name)
        records.extend(data)
    return records


def seed_legal_corpus(statutes_dir: Path = STATUTES_DIR) -> int:
    start = time.perf_counter()
    records = load_statute_records(statutes_dir)

    texts_to_embed = [
        f"{rec['statute_title']} — {rec['article_number']}\n{rec['content']}"
        for rec in records
    ]

    logger.info(
        "Embedding %d statutory articles with %s (1024-d)...",
        len(texts_to_embed),
        settings.embedding_model_name,
    )
    embeddings = BgeM3Embedder.encode_batch(texts_to_embed, batch_size=16)

    upsert_sql = """
        INSERT INTO "LegalStatuteChunk" (
            id,
            "statuteCode",
            "statuteTitle",
            jurisdiction,
            "articleNumber",
            "contractScope",
            language,
            content,
            embedding,
            "createdAt"
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::vector, NOW())
        ON CONFLICT (id) DO UPDATE SET
            "statuteCode" = EXCLUDED."statuteCode",
            "statuteTitle" = EXCLUDED."statuteTitle",
            jurisdiction = EXCLUDED.jurisdiction,
            "articleNumber" = EXCLUDED."articleNumber",
            "contractScope" = EXCLUDED."contractScope",
            language = EXCLUDED.language,
            content = EXCLUDED.content,
            embedding = EXCLUDED.embedding;
    """

    with psycopg.connect(settings.psycopg_dsn) as conn, conn.cursor() as cur:
        for rec, vec in zip(records, embeddings, strict=True):
            chunk_id = _deterministic_chunk_id(
                rec["statute_code"], rec["article_number"], rec["language"]
            )
            cur.execute(
                upsert_sql,
                (
                    chunk_id,
                    rec["statute_code"],
                    rec["statute_title"],
                    rec["jurisdiction"],
                    rec["article_number"],
                    rec["contract_scope"],
                    rec["language"],
                    rec["content"],
                    format_pgvector(vec),
                ),
            )
        conn.commit()

        cur.execute('SELECT COUNT(*) FROM "LegalStatuteChunk";')
        total_in_db = cur.fetchone()[0]

    elapsed = round(time.perf_counter() - start, 2)
    logger.info(
        "Seeded %d statutory chunks in %.2fs (total rows in LegalStatuteChunk: %d).",
        len(records),
        elapsed,
        total_in_db,
    )
    return len(records)


if __name__ == "__main__":
    seed_legal_corpus()
