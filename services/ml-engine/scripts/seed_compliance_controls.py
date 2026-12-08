"""Seed PostgreSQL ComplianceControl table with BAAI/bge-m3 embeddings.

Loads structured bilingual compliance framework controls from:
    services/ml-engine/data/frameworks/*.json
and idempotently upserts them into the Prisma `ComplianceControl` table with
1024-dimensional `BAAI/bge-m3` embeddings for Business Mode bidirectional RAG.

Usage (from repo root):
    services/ml-engine/.venv/Scripts/python.exe services/ml-engine/scripts/seed_compliance_controls.py
"""

from __future__ import annotations

import argparse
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
    format="%(asctime)s %(levelname)s [seed_compliance_controls] %(message)s",
)
logger = logging.getLogger("seed_compliance_controls")

FRAMEWORKS_DIR = _ML_ENGINE_ROOT / "data" / "frameworks"

VALID_FRAMEWORKS = {
    "NIS2_RO",
    "ISO_27001_2022",
    "GDPR_CORP",
    "CODUL_MUNCII_RO",
    "SOP_QUALITY",
}

REQUIRED_FIELDS = (
    "framework",
    "controlCode",
    "title",
    "category",
    "language",
    "requirementText",
    "mandatoryCriteria",
    "statutoryReference",
)


def _deterministic_control_id(control_code: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", control_code.lower()).strip("_")
    return f"ctrl_{slug}"


def load_framework_controls(
    frameworks_dir: Path = FRAMEWORKS_DIR,
) -> list[dict[str, Any]]:
    """Load and validate all compliance framework control JSON files."""
    records: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    json_files = sorted(frameworks_dir.glob("*.json"))
    if not json_files:
        raise FileNotFoundError(
            f"No compliance framework JSON files found in {frameworks_dir}"
        )

    for file_path in json_files:
        data = json.loads(file_path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise TypeError(f"Expected JSON array in {file_path}")

        for idx, rec in enumerate(data):
            missing = [f for f in REQUIRED_FIELDS if f not in rec or not rec[f]]
            if missing:
                raise ValueError(
                    f"{file_path.name}[{idx}] missing required fields: {missing}"
                )
            fw = rec["framework"]
            if fw not in VALID_FRAMEWORKS:
                raise ValueError(
                    f"{file_path.name}[{idx}] invalid framework '{fw}'"
                )
            code = rec["controlCode"]
            if code in seen_codes:
                raise ValueError(f"Duplicate controlCode detected: {code}")
            if not isinstance(rec["mandatoryCriteria"], list) or not all(
                isinstance(c, str) and c.strip() for c in rec["mandatoryCriteria"]
            ):
                raise ValueError(
                    f"{file_path.name}[{idx}] mandatoryCriteria must be a non-empty string list"
                )
            seen_codes.add(code)
            records.append(rec)

        logger.info("Loaded %d controls from %s", len(data), file_path.name)

    return records


def build_control_embedding_text(rec: dict[str, Any]) -> str:
    """Build rich bilingual text input for BAAI/bge-m3 embedding."""
    criteria_block = "\n".join(f"- {c}" for c in rec["mandatoryCriteria"])
    return (
        f"[{rec['framework']}] {rec['controlCode']} — {rec['title']}\n"
        f"Category: {rec['category']} | Reference: {rec['statutoryReference']}\n"
        f"{rec['requirementText']}\n"
        f"Mandatory Criteria:\n{criteria_block}"
    )


def seed_compliance_controls(
    frameworks_dir: Path = FRAMEWORKS_DIR,
    *,
    dry_run: bool = False,
) -> dict[str, int]:
    """Embed and upsert all compliance controls into PostgreSQL."""
    start = time.perf_counter()
    records = load_framework_controls(frameworks_dir)

    counts_by_framework: dict[str, int] = {}
    for rec in records:
        fw = rec["framework"]
        counts_by_framework[fw] = counts_by_framework.get(fw, 0) + 1

    if dry_run:
        logger.info(
            "Dry run validated %d compliance controls across frameworks: %s",
            len(records),
            counts_by_framework,
        )
        return counts_by_framework

    texts_to_embed = [build_control_embedding_text(rec) for rec in records]
    logger.info(
        "Embedding %d compliance controls with %s (1024-d)...",
        len(texts_to_embed),
        settings.embedding_model_name,
    )
    embeddings = BgeM3Embedder.encode_batch(texts_to_embed, batch_size=16)

    upsert_sql = """
        INSERT INTO "ComplianceControl" (
            id,
            framework,
            "controlCode",
            title,
            category,
            language,
            "requirementText",
            "mandatoryCriteria",
            "statutoryReference",
            embedding
        )
        VALUES (%s, %s::"ComplianceFramework", %s, %s, %s, %s, %s, %s, %s, %s::vector)
        ON CONFLICT ("controlCode") DO UPDATE SET
            framework = EXCLUDED.framework,
            title = EXCLUDED.title,
            category = EXCLUDED.category,
            language = EXCLUDED.language,
            "requirementText" = EXCLUDED."requirementText",
            "mandatoryCriteria" = EXCLUDED."mandatoryCriteria",
            "statutoryReference" = EXCLUDED."statutoryReference",
            embedding = EXCLUDED.embedding;
    """

    with psycopg.connect(settings.psycopg_dsn) as conn, conn.cursor() as cur:
        for rec, vec in zip(records, embeddings, strict=True):
            ctrl_id = _deterministic_control_id(rec["controlCode"])
            cur.execute(
                upsert_sql,
                (
                    ctrl_id,
                    rec["framework"],
                    rec["controlCode"],
                    rec["title"],
                    rec["category"],
                    rec["language"],
                    rec["requirementText"],
                    rec["mandatoryCriteria"],
                    rec["statutoryReference"],
                    format_pgvector(vec),
                ),
            )
        conn.commit()

        cur.execute(
            'SELECT framework::text, COUNT(*) FROM "ComplianceControl" GROUP BY framework ORDER BY framework;'
        )
        db_counts = dict(cur.fetchall())

    elapsed = round(time.perf_counter() - start, 2)
    logger.info(
        "Seeded %d compliance controls in %.2fs. DB totals by framework: %s",
        len(records),
        elapsed,
        db_counts,
    )
    return db_counts


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Seed ComplianceControl pgvector table for Business Mode"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate JSON files only without embedding or writing to PostgreSQL",
    )
    args = parser.parse_args()
    seed_compliance_controls(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
