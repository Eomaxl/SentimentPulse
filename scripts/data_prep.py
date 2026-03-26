"""
Phase 1 — Week 1: Data preparation.

Downloads FinancialPhraseBank (sentences_allagree) and FiQA-SA from HuggingFace,
applies label mapping, creates stratified train/val/test splits, and saves them
to data/ as Arrow datasets ready for training.

Usage:
    python -m scripts.data_prep
"""

from __future__ import annotations

import json
from pathlib import Path

from datasets import ClassLabel, DatasetDict, concatenate_datasets, load_dataset
from sklearn.model_selection import train_test_split

# ── label constants ────────────────────────────────────────────────────────────
LABEL2ID = {"negative": 0, "neutral": 1, "positive": 2}
ID2LABEL = {v: k for k, v in LABEL2ID.items()}

DATA_DIR = Path(__file__).parent.parent / "data"
DATA_DIR.mkdir(exist_ok=True)


# ── FinancialPhraseBank ────────────────────────────────────────────────────────

def load_financial_phrasebank() -> DatasetDict:
    """
    Loads FinancialPhraseBank 'sentences_allagree' (highest-quality split).
    Labels are already: 0=negative, 1=neutral, 2=positive.
    Returns a DatasetDict with train/val/test keys.
    """
    print("Loading FinancialPhraseBank (sentences_allagree)...")
    ds = load_dataset("financial_phrasebank", "sentences_allagree", trust_remote_code=True)

    # The dataset ships as a single 'train' split — we create our own splits.
    full = ds["train"]
    print(f"  Total sentences: {len(full)}")

    # Rename 'label' feature to ensure consistent naming downstream.
    # Labels are already 0/1/2 (negative/neutral/positive) per HF dataset card.
    labels = full["label"]
    texts = full["sentence"]

    # Stratified 80/10/10 split
    train_texts, temp_texts, train_labels, temp_labels = train_test_split(
        texts, labels, test_size=0.2, stratify=labels, random_state=42
    )
    val_texts, test_texts, val_labels, test_labels = train_test_split(
        temp_texts, temp_labels, test_size=0.5, stratify=temp_labels, random_state=42
    )

    from datasets import Dataset

    def make_split(txts, lbls):
        return Dataset.from_dict({"text": list(txts), "label": list(lbls)})

    return DatasetDict(
        {
            "train": make_split(train_texts, train_labels),
            "validation": make_split(val_texts, val_labels),
            "test": make_split(test_texts, test_labels),
        }
    )


# ── FiQA-SA ───────────────────────────────────────────────────────────────────

def _fiqa_score_to_label(score: float) -> int:
    """Binarise continuous FiQA sentiment score → 0/1/2."""
    if score < 0:
        return LABEL2ID["negative"]
    elif score == 0:
        return LABEL2ID["neutral"]
    else:
        return LABEL2ID["positive"]


def load_fiqa_sa() -> DatasetDict:
    """
    Loads FiQA-SA (pauri32/fiqa-2018) sentiment headlines.
    Binarises continuous scores to 3-class labels.
    Returns a DatasetDict with train/val/test keys.
    """
    print("Loading FiQA-SA (pauri32/fiqa-2018)...")
    try:
        ds = load_dataset("pauri32/fiqa-2018", trust_remote_code=True)
    except Exception as e:
        print(f"  Warning: could not load pauri32/fiqa-2018 ({e}). Skipping FiQA-SA.")
        return DatasetDict()

    # The dataset may have different split names — normalise.
    available = list(ds.keys())
    print(f"  Available splits: {available}")

    # Collect all rows into one list then re-split.
    texts, labels = [], []
    for split_name in available:
        split_ds = ds[split_name]
        # Column names vary; try common options.
        text_col = next(
            (c for c in ["sentence", "headline", "text", "question"] if c in split_ds.column_names),
            None,
        )
        score_col = next(
            (c for c in ["sentiment_score", "score", "label"] if c in split_ds.column_names),
            None,
        )
        if text_col is None or score_col is None:
            print(f"  Skipping split '{split_name}': columns {split_ds.column_names}")
            continue

        for row in split_ds:
            raw_score = row[score_col]
            try:
                score_val = float(raw_score)
            except (ValueError, TypeError):
                continue
            texts.append(row[text_col])
            labels.append(_fiqa_score_to_label(score_val))

    if not texts:
        print("  No usable FiQA-SA rows found. Skipping.")
        return DatasetDict()

    print(f"  Total FiQA-SA sentences: {len(texts)}")

    train_texts, temp_texts, train_labels, temp_labels = train_test_split(
        texts, labels, test_size=0.2, stratify=labels, random_state=42
    )
    val_texts, test_texts, val_labels, test_labels = train_test_split(
        temp_texts, temp_labels, test_size=0.5, stratify=temp_labels, random_state=42
    )

    from datasets import Dataset

    def make_split(txts, lbls):
        return Dataset.from_dict({"text": list(txts), "label": list(lbls)})

    return DatasetDict(
        {
            "train": make_split(train_texts, train_labels),
            "validation": make_split(val_texts, val_labels),
            "test": make_split(test_texts, test_labels),
        }
    )


# ── Merge & save ──────────────────────────────────────────────────────────────

def merge_and_save(fpb: DatasetDict, fiqa: DatasetDict) -> DatasetDict:
    """Concatenates the two datasets and saves to data/combined/."""
    from datasets import Dataset

    splits = {}
    for split in ["train", "validation", "test"]:
        parts = []
        if split in fpb:
            parts.append(fpb[split])
        if split in fiqa:
            parts.append(fiqa[split])
        splits[split] = concatenate_datasets(parts) if parts else Dataset.from_dict({"text": [], "label": []})

    combined = DatasetDict(splits)

    out_dir = DATA_DIR / "combined"
    combined.save_to_disk(str(out_dir))
    print(f"\nCombined dataset saved to {out_dir}")

    for split, ds in combined.items():
        label_counts = {}
        for lbl in ds["label"]:
            label_counts[ID2LABEL[lbl]] = label_counts.get(ID2LABEL[lbl], 0) + 1
        print(f"  {split:12s}: {len(ds):5d} rows  {label_counts}")

    # Warn if Neutral > 50% of training data (class imbalance signal)
    train_labels = combined["train"]["label"]
    neutral_frac = train_labels.count(LABEL2ID["neutral"]) / max(len(train_labels), 1)
    if neutral_frac > 0.50:
        print(
            f"\n  ⚠  Neutral class = {neutral_frac:.1%} of training data "
            "(> 50%). Consider class weights in loss."
        )

    return combined


def main():
    fpb = load_financial_phrasebank()
    fiqa = load_fiqa_sa()
    merge_and_save(fpb, fiqa)
    print("\nData preparation complete.")


if __name__ == "__main__":
    main()
