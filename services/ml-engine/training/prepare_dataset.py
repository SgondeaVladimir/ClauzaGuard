"""Dataset preparation script for ClauzaGuard Stage-3 Clause Risk Classifier.

Downloads HuggingFace `LawInformedAI/claudette_tos` (EU Directive 93/13/EEC
unfair ToS corpus) when `datasets` is available, maps its categories into our
3-class severity (`SAFE`, `CAUTION`, `ABUSIVE`) and 8-label trap taxonomy, and
merges with the curated Romanian contract clause dataset.

Usage:
    python training/prepare_dataset.py --output-dir data/training/processed
"""

from __future__ import annotations

import argparse
import json
import logging
import random
from pathlib import Path
from typing import Any

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [prepare_dataset] %(message)s",
)
logger = logging.getLogger("prepare_dataset")

_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RO_CURATED = _ROOT / "data" / "training" / "romanian_curated_clauses.json"
DEFAULT_OUTPUT_DIR = _ROOT / "data" / "training" / "processed"

# Map CLAUDETTE ToS categories to ClauzaGuard's 8-label trap taxonomy
CLAUDETTE_TO_TRAP: dict[str, str] = {
    "a": "UNFAIR_JURISDICTION",        # Arbitration
    "arbitration": "UNFAIR_JURISDICTION",
    "ch": "UNILATERAL_MODIFICATION",   # Unilateral Change
    "unilateral_change": "UNILATERAL_MODIFICATION",
    "ter": "UNILATERAL_MODIFICATION",  # Unilateral Termination
    "unilateral_termination": "UNILATERAL_MODIFICATION",
    "ltd": "LIABILITY_WAIVER",         # Limitation of Liability
    "limitation_of_liability": "LIABILITY_WAIVER",
    "cr": "UNILATERAL_MODIFICATION",   # Content Removal
    "content_removal": "UNILATERAL_MODIFICATION",
    "use": "AUTO_RENEWAL_TRAP",        # Contract by Using
    "contract_by_using": "AUTO_RENEWAL_TRAP",
    "law": "UNFAIR_JURISDICTION",      # Choice of Law
    "choice_of_law": "UNFAIR_JURISDICTION",
    "j": "UNFAIR_JURISDICTION",        # Jurisdiction
    "jurisdiction": "UNFAIR_JURISDICTION",
}


def load_claudette_records(max_samples: int | None = None) -> list[dict[str, Any]]:
    """Load `LawInformedAI/claudette_tos` from HuggingFace Hub if `datasets` is installed."""
    try:
        from datasets import load_dataset
    except ImportError:
        logger.warning(
            "HuggingFace `datasets` package is not installed; skipping CLAUDETTE download. "
            "Install with `pip install datasets` to include CLAUDETTE ToS training rows."
        )
        return []

    try:
        dataset = load_dataset("LawInformedAI/claudette_tos")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not download LawInformedAI/claudette_tos (%s); using local set only.", exc)
        return []

    records: list[dict[str, Any]] = []
    for split_name in dataset:
        for row in dataset[split_name]:
            text = str(row.get("text") or row.get("sentence") or "").strip()
            if len(text) < 15:
                continue

            raw_label = row.get("label")
            raw_cat = str(row.get("category") or row.get("unfairness_type") or "").lower().strip()
            is_unfair = bool(raw_label) and str(raw_label).lower() not in {"0", "fair", "safe", "none"}

            traps: list[str] = []
            if raw_cat in CLAUDETTE_TO_TRAP:
                traps.append(CLAUDETTE_TO_TRAP[raw_cat])

            severity = "ABUSIVE" if is_unfair else "SAFE"
            records.append(
                {
                    "text": text,
                    "severity": severity,
                    "trap_categories": traps if is_unfair else [],
                    "language": "en",
                    "contract_type": "TERMS_OF_SERVICE",
                    "source": "claudette_tos",
                }
            )
            if max_samples and len(records) >= max_samples:
                return records

    logger.info("Loaded %d rows from LawInformedAI/claudette_tos.", len(records))
    return records


def load_romanian_curated(path: Path = DEFAULT_RO_CURATED) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    for row in data:
        row.setdefault("source", "romanian_curated")
    logger.info("Loaded %d curated Romanian/English rows from %s.", len(data), path.name)
    return data


def stratified_split(
    records: list[dict[str, Any]],
    *,
    val_ratio: float = 0.15,
    test_ratio: float = 0.15,
    seed: int = 42,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    rng = random.Random(seed)
    by_label: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        by_label.setdefault(rec["severity"], []).append(rec)

    train: list[dict[str, Any]] = []
    val: list[dict[str, Any]] = []
    test: list[dict[str, Any]] = []

    for label, group in by_label.items():
        rng.shuffle(group)
        n = len(group)
        n_test = max(1, round(n * test_ratio)) if n >= 3 else 0
        n_val = max(1, round(n * val_ratio)) if n >= 4 else 0
        test.extend(group[:n_test])
        val.extend(group[n_test : n_test + n_val])
        train.extend(group[n_test + n_val :])
        logger.info("Split severity=%s: train=%d, val=%d, test=%d", label, n - n_test - n_val, n_val, n_test)

    rng.shuffle(train)
    rng.shuffle(val)
    rng.shuffle(test)
    return train, val, test


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def prepare_dataset(
    *,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    include_claudette: bool = True,
    max_claudette: int | None = None,
    seed: int = 42,
) -> dict[str, int]:
    rows = load_romanian_curated()
    if include_claudette:
        rows.extend(load_claudette_records(max_samples=max_claudette))

    train, val, test = stratified_split(rows, seed=seed)
    write_jsonl(output_dir / "train.jsonl", train)
    write_jsonl(output_dir / "val.jsonl", val)
    write_jsonl(output_dir / "test.jsonl", test)

    summary = {"total": len(rows), "train": len(train), "val": len(val), "test": len(test)}
    logger.info("Dataset prepared in %s: %s", output_dir, summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare ClauzaGuard Stage-3 training splits.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--skip-claudette", action="store_true")
    parser.add_argument("--max-claudette", type=int, default=None)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    prepare_dataset(
        output_dir=args.output_dir,
        include_claudette=not args.skip_claudette,
        max_claudette=args.max_claudette,
        seed=args.seed,
    )


if __name__ == "__main__":
    main()
