"""Fine-tuning script for ClauzaGuard Stage-3 Clause Risk Classifier.

Supports:
- Primary multilingual model: `xlm-roberta-base`
- Romanian benchmark model:   `dumitrescustefan/bert-base-romanian-cased-v1`
- Multi-task learning: class-weighted Cross-Entropy loss (3-class SAFE/CAUTION/ABUSIVE)
  + BCEWithLogitsLoss (8-label trap taxonomy)
- Post-hoc Temperature Scaling calibration on validation logits minimizing NLL / ECE

Usage:
    python training/train_classifier.py \
        --data-dir data/training/processed \
        --model xlm-roberta-base \
        --epochs 4 \
        --output-dir models/clause-classifier
"""

from __future__ import annotations

import argparse
import itertools
import json
import logging
import sys
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader, Dataset
from transformers import AutoTokenizer, get_linear_schedule_with_warmup

_ML_ENGINE_ROOT = Path(__file__).resolve().parents[1]
if str(_ML_ENGINE_ROOT) not in sys.path:
    sys.path.insert(0, str(_ML_ENGINE_ROOT))

from app.pipeline.classifier import (
    SEVERITY_LABELS,
    SEVERITY_TO_ID,
    TRAP_CATEGORIES,
    TRAP_TO_ID,
    build_multitask_module,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [train_classifier] %(message)s",
)
logger = logging.getLogger("train_classifier")


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


class ClauseDataset(Dataset[dict[str, torch.Tensor]]):
    def __init__(self, rows: list[dict[str, Any]], tokenizer: Any, max_length: int = 256) -> None:
        self.rows = rows
        self.tokenizer = tokenizer
        self.max_length = max_length

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, idx: int) -> dict[str, torch.Tensor]:
        row = self.rows[idx]
        enc = self.tokenizer(
            row["text"],
            truncation=True,
            padding="max_length",
            max_length=self.max_length,
            return_tensors="pt",
        )
        sev_id = SEVERITY_TO_ID[row["severity"]]
        trap_vec = torch.zeros(len(TRAP_CATEGORIES), dtype=torch.float32)
        for cat in row.get("trap_categories") or []:
            if cat in TRAP_TO_ID:
                trap_vec[TRAP_TO_ID[cat]] = 1.0

        return {
            "input_ids": enc["input_ids"].squeeze(0),
            "attention_mask": enc["attention_mask"].squeeze(0),
            "severity_label": torch.tensor(sev_id, dtype=torch.long),
            "trap_labels": trap_vec,
        }


def compute_ece(probs: np.ndarray, labels: np.ndarray, n_bins: int = 10) -> float:
    """Compute Expected Calibration Error (ECE) over multi-class probability predictions."""
    if len(labels) == 0:
        return 0.0
    confidences = probs.max(axis=1)
    predictions = probs.argmax(axis=1)
    accuracies = (predictions == labels).astype(np.float64)

    bin_edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for low, high in itertools.pairwise(bin_edges):
        mask = (confidences > low) & (confidences <= high)
        if np.any(mask):
            bin_acc = accuracies[mask].mean()
            bin_conf = confidences[mask].mean()
            ece += abs(bin_acc - bin_conf) * (mask.sum() / len(labels))
    return float(round(ece, 5))


def fit_temperature_scaling(logits: torch.Tensor, labels: torch.Tensor) -> tuple[float, float, float]:
    """Fit scalar temperature T minimizing NLL on validation logits; return (T, ece_before, ece_after)."""
    with torch.no_grad():
        probs_before = torch.softmax(logits, dim=-1).cpu().numpy()
        labels_np = labels.cpu().numpy()
        ece_before = compute_ece(probs_before, labels_np)

    temperature = nn.Parameter(torch.ones(1, device=logits.device))
    optimizer = torch.optim.LBFGS([temperature], lr=0.05, max_iter=50)
    criterion = nn.CrossEntropyLoss()

    def _closure() -> torch.Tensor:
        optimizer.zero_grad()
        loss = criterion(logits / temperature.clamp(min=0.05, max=10.0), labels)
        loss.backward()
        return loss

    optimizer.step(_closure)
    best_t = float(temperature.detach().clamp(min=0.05, max=10.0).item())

    with torch.no_grad():
        probs_after = torch.softmax(logits / best_t, dim=-1).cpu().numpy()
        ece_after = compute_ece(probs_after, labels_np)

    return round(best_t, 4), ece_before, ece_after


def compute_class_weights(rows: list[dict[str, Any]]) -> torch.Tensor:
    counts = [0] * len(SEVERITY_LABELS)
    for row in rows:
        counts[SEVERITY_TO_ID[row["severity"]]] += 1
    total = max(sum(counts), 1)
    weights = [
        total / (len(SEVERITY_LABELS) * max(c, 1))
        for c in counts
    ]
    return torch.tensor(weights, dtype=torch.float32)


def train(
    *,
    data_dir: Path,
    model_name: str,
    output_dir: Path,
    epochs: int = 4,
    batch_size: int = 8,
    lr: float = 2e-5,
    max_length: int = 256,
) -> dict[str, Any]:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    logger.info("Training %s on device=%s", model_name, device)

    train_rows = _load_jsonl(data_dir / "train.jsonl")
    val_rows = _load_jsonl(data_dir / "val.jsonl")

    tokenizer = AutoTokenizer.from_pretrained(model_name)
    train_ds = ClauseDataset(train_rows, tokenizer, max_length=max_length)
    val_ds = ClauseDataset(val_rows, tokenizer, max_length=max_length)

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False)

    model = build_multitask_module(model_name).to(device)
    class_weights = compute_class_weights(train_rows).to(device)
    sev_criterion = nn.CrossEntropyLoss(weight=class_weights)
    trap_criterion = nn.BCEWithLogitsLoss()

    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=0.01)
    total_steps = max(len(train_loader) * epochs, 1)
    scheduler = get_linear_schedule_with_warmup(
        optimizer,
        num_warmup_steps=int(0.1 * total_steps),
        num_training_steps=total_steps,
    )

    for epoch in range(1, epochs + 1):
        model.train()
        running_loss = 0.0
        for batch in train_loader:
            optimizer.zero_grad()
            input_ids = batch["input_ids"].to(device)
            attention_mask = batch["attention_mask"].to(device)
            sev_labels = batch["severity_label"].to(device)
            trap_labels = batch["trap_labels"].to(device)

            sev_logits, trap_logits = model(input_ids=input_ids, attention_mask=attention_mask)
            loss = sev_criterion(sev_logits, sev_labels) + 0.5 * trap_criterion(
                trap_logits, trap_labels
            )
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            scheduler.step()
            running_loss += float(loss.item())

        avg_loss = running_loss / max(len(train_loader), 1)
        logger.info("Epoch %d/%d — train_loss=%.4f", epoch, epochs, avg_loss)

    # Validation & Temperature Scaling Calibration
    model.eval()
    val_logits_list: list[torch.Tensor] = []
    val_labels_list: list[torch.Tensor] = []
    with torch.inference_mode():
        for batch in val_loader:
            sev_logits, _ = model(
                input_ids=batch["input_ids"].to(device),
                attention_mask=batch["attention_mask"].to(device),
            )
            val_logits_list.append(sev_logits.cpu())
            val_labels_list.append(batch["severity_label"].cpu())

    if val_logits_list:
        all_val_logits = torch.cat(val_logits_list, dim=0)
        all_val_labels = torch.cat(val_labels_list, dim=0)
        temperature, ece_before, ece_after = fit_temperature_scaling(
            all_val_logits, all_val_labels
        )
    else:
        temperature, ece_before, ece_after = 1.0, 0.0, 0.0

    output_dir.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), output_dir / "model.pt")
    tokenizer.save_pretrained(str(output_dir))

    meta = {
        "backbone_model": model_name,
        "severity_labels": list(SEVERITY_LABELS),
        "trap_categories": list(TRAP_CATEGORIES),
        "temperature": temperature,
        "val_ece_before_calibration": ece_before,
        "val_ece_after_calibration": ece_after,
        "train_samples": len(train_rows),
        "val_samples": len(val_rows),
    }
    (output_dir / "classifier_meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info(
        "Saved fine-tuned checkpoint to %s (T=%.4f, ECE %.4f -> %.4f).",
        output_dir,
        temperature,
        ece_before,
        ece_after,
    )
    return meta


def main() -> None:
    parser = argparse.ArgumentParser(description="Fine-tune ClauzaGuard clause risk classifier.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=_ML_ENGINE_ROOT / "data" / "training" / "processed",
    )
    parser.add_argument(
        "--model",
        type=str,
        default="xlm-roberta-base",
        help="Backbone model (xlm-roberta-base or dumitrescustefan/bert-base-romanian-cased-v1)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=_ML_ENGINE_ROOT / "models" / "clause-classifier",
    )
    parser.add_argument("--epochs", type=int, default=4)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--lr", type=float, default=2e-5)
    args = parser.parse_args()

    train(
        data_dir=args.data_dir,
        model_name=args.model,
        output_dir=args.output_dir,
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
    )


if __name__ == "__main__":
    main()
