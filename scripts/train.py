"""
Phase 1 — Week 2: Fine-tune FinBERT on the combined dataset.

Usage:
    python -m scripts.train [--epochs 5] [--batch-size 16] [--lr 2e-5]

Outputs:
    models/finbert-finetuned/   — best checkpoint (by val F1)
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import torch
from datasets import load_from_disk
from sklearn.metrics import f1_score
from transformers import (
    AutoModelForSequenceClassification,
    AutoTokenizer,
    DataCollatorWithPadding,
    Trainer,
    TrainingArguments,
)

LABEL2ID = {"negative": 0, "neutral": 1, "positive": 2}
ID2LABEL = {v: k for k, v in LABEL2ID.items()}
MODEL_NAME = "ProsusAI/finbert"
ROOT = Path(__file__).parent.parent
DATA_DIR = ROOT / "data" / "combined"
OUTPUT_DIR = ROOT / "models" / "finbert-finetuned"


def tokenize_dataset(dataset, tokenizer, max_length: int = 128):
    def _tokenize(batch):
        return tokenizer(
            batch["text"],
            truncation=True,
            padding=False,      # DataCollatorWithPadding handles dynamic padding
            max_length=max_length,
        )

    return dataset.map(_tokenize, batched=True, remove_columns=["text"])


def compute_metrics(eval_pred):
    logits, labels = eval_pred
    predictions = np.argmax(logits, axis=-1)
    f1 = f1_score(labels, predictions, average="weighted")
    return {"f1": f1}


def build_class_weights(train_labels: list[int]) -> torch.Tensor | None:
    """Return inverse-frequency class weights if neutral > 50%."""
    counts = np.bincount(train_labels, minlength=3).astype(float)
    neutral_frac = counts[LABEL2ID["neutral"]] / counts.sum()
    if neutral_frac <= 0.50:
        return None
    total = counts.sum()
    weights = total / (len(LABEL2ID) * counts)
    print(f"Applying class weights (neutral={neutral_frac:.1%}): {weights}")
    return torch.tensor(weights, dtype=torch.float)


class WeightedTrainer(Trainer):
    """Trainer subclass that applies class weights to cross-entropy loss."""

    def __init__(self, *args, class_weights: torch.Tensor | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.class_weights = class_weights

    def compute_loss(self, model, inputs, return_outputs=False, **kwargs):
        labels = inputs.pop("labels")
        outputs = model(**inputs)
        logits = outputs.logits
        if self.class_weights is not None:
            loss_fn = torch.nn.CrossEntropyLoss(
                weight=self.class_weights.to(logits.device)
            )
        else:
            loss_fn = torch.nn.CrossEntropyLoss()
        loss = loss_fn(logits, labels)
        return (loss, outputs) if return_outputs else loss


def train(args: argparse.Namespace):
    print(f"Loading dataset from {DATA_DIR}")
    dataset = load_from_disk(str(DATA_DIR))

    print(f"Loading tokeniser from {MODEL_NAME}")
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)

    print("Tokenising dataset...")
    tokenized = tokenize_dataset(dataset, tokenizer, max_length=128)
    tokenized = tokenized.rename_column("label", "labels")
    tokenized.set_format("torch")

    print(f"Loading model from {MODEL_NAME}")
    model = AutoModelForSequenceClassification.from_pretrained(
        MODEL_NAME,
        num_labels=3,
        id2label=ID2LABEL,
        label2id=LABEL2ID,
        ignore_mismatched_sizes=True,
    )

    class_weights = build_class_weights(dataset["train"]["label"])

    use_fp16 = torch.cuda.is_available()
    training_args = TrainingArguments(
        output_dir=str(OUTPUT_DIR),
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size * 2,
        warmup_steps=100,
        weight_decay=0.01,
        learning_rate=args.lr,
        eval_strategy="epoch",
        save_strategy="epoch",
        load_best_model_at_end=True,
        metric_for_best_model="f1",
        greater_is_better=True,
        fp16=use_fp16,
        report_to="none",
        logging_steps=50,
        save_total_limit=2,
    )

    data_collator = DataCollatorWithPadding(tokenizer=tokenizer)

    trainer = WeightedTrainer(
        model=model,
        args=training_args,
        train_dataset=tokenized["train"],
        eval_dataset=tokenized["validation"],
        tokenizer=tokenizer,
        data_collator=data_collator,
        compute_metrics=compute_metrics,
        class_weights=class_weights,
    )

    print("\nStarting training...")
    trainer.train()

    print(f"\nSaving best model to {OUTPUT_DIR}")
    trainer.save_model(str(OUTPUT_DIR))
    tokenizer.save_pretrained(str(OUTPUT_DIR))
    print("Training complete.")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Fine-tune FinBERT on SentimentPulse dataset")
    p.add_argument("--epochs", type=int, default=5)
    p.add_argument("--batch-size", type=int, default=16)
    p.add_argument("--lr", type=float, default=2e-5)
    return p.parse_args()


if __name__ == "__main__":
    train(parse_args())
