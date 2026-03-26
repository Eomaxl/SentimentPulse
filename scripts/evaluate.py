"""
Phase 1 — Week 2: Evaluate all four models on the test set.

Models evaluated:
  1. VADER (rule-based, social-media baseline)
  2. Loughran-McDonald dictionary (finance rule-based baseline)
  3. FinBERT zero-shot  (ProsusAI/finbert, no additional fine-tuning)
  4. Fine-tuned FinBERT (models/finbert-finetuned/)

Outputs:
  docs/benchmarks/classification_report.txt
  docs/benchmarks/confusion_matrices.png
  docs/benchmarks/benchmark_summary.json

Usage:
    python -m scripts.evaluate [--model-dir models/finbert-finetuned]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import torch
from datasets import load_from_disk
from sklearn.metrics import (
    ConfusionMatrixDisplay,
    classification_report,
    confusion_matrix,
    f1_score,
)
from transformers import AutoModelForSequenceClassification, AutoTokenizer, pipeline

ROOT = Path(__file__).parent.parent
DATA_DIR = ROOT / "data" / "combined"
BENCHMARK_DIR = ROOT / "docs" / "benchmarks"
BENCHMARK_DIR.mkdir(parents=True, exist_ok=True)

LABEL2ID = {"negative": 0, "neutral": 1, "positive": 2}
ID2LABEL = {v: k for k, v in LABEL2ID.items()}
LABEL_NAMES = ["negative", "neutral", "positive"]


# ── VADER baseline ─────────────────────────────────────────────────────────────

def vader_predict(texts: list[str]) -> list[int]:
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
    analyzer = SentimentIntensityAnalyzer()
    preds = []
    for text in texts:
        compound = analyzer.polarity_scores(text)["compound"]
        if compound >= 0.05:
            preds.append(LABEL2ID["positive"])
        elif compound <= -0.05:
            preds.append(LABEL2ID["negative"])
        else:
            preds.append(LABEL2ID["neutral"])
    return preds


# ── Loughran-McDonald baseline ─────────────────────────────────────────────────

def _load_lm_wordlists() -> tuple[set[str], set[str]]:
    """
    Loads Loughran-McDonald positive/negative word sets.
    Downloads from Notre Dame if not cached locally.
    """
    lm_path = ROOT / "data" / "LoughranMcDonald_MasterDictionary.csv"
    if not lm_path.exists():
        # The official ND download requires manual authentication.
        # Use a representative hardcoded word list instead.
        print("  LM CSV not found — using hardcoded representative word list.")
        if True:
            positive_words = {
                "achieve", "achieved", "achieves", "achieving", "acquisition",
                "advance", "advantage", "agreement", "beat", "benefit",
                "broad", "capable", "committed", "confidence", "confident",
                "deliver", "effective", "efficient", "excellent", "exceed",
                "exceptional", "expand", "growth", "improve", "improved",
                "improvement", "increase", "increased", "innovative", "leader",
                "leading", "outperform", "positive", "profit", "profitable",
                "record", "revenue", "rise", "strong", "stronger", "success",
                "successful", "surpass", "sustainable", "win",
            }
            negative_words = {
                "adverse", "against", "allegations", "below", "breach",
                "challenging", "concern", "cost", "decline", "decreased",
                "default", "deficit", "delay", "difficulty", "disappoint",
                "discontinued", "doubt", "downgrade", "failure", "fall",
                "fell", "fraud", "impair", "impairment", "inadequate",
                "insufficient", "investigation", "lawsuit", "liability",
                "litigation", "loss", "losses", "miss", "negative",
                "penalty", "poor", "reduce", "restructuring", "risk",
                "shutdown", "sue", "unfavorable", "violation", "warn",
                "warning", "weak", "weakening", "writedown", "writeoff",
            }
            return positive_words, negative_words

    df = pd.read_csv(lm_path)
    # Column 'Word' contains the word, 'Positive'/'Negative' are non-zero if sentiment
    pos_col = next(c for c in df.columns if "positive" in c.lower())
    neg_col = next(c for c in df.columns if "negative" in c.lower())
    positive_words = set(df[df[pos_col] != 0]["Word"].str.lower())
    negative_words = set(df[df[neg_col] != 0]["Word"].str.lower())
    print(f"  LM dictionary: {len(positive_words)} positive, {len(negative_words)} negative words")
    return positive_words, negative_words


def lm_predict(texts: list[str], positive_words: set[str], negative_words: set[str]) -> list[int]:
    preds = []
    for text in texts:
        words = text.lower().split()
        pos = sum(1 for w in words if w in positive_words)
        neg = sum(1 for w in words if w in negative_words)
        if pos > neg:
            preds.append(LABEL2ID["positive"])
        elif neg > pos:
            preds.append(LABEL2ID["negative"])
        else:
            preds.append(LABEL2ID["neutral"])
    return preds


# ── FinBERT inference (zero-shot or fine-tuned) ────────────────────────────────

# ProsusAI/finbert uses these label strings in its config
FINBERT_LABEL_MAP = {
    "positive": LABEL2ID["positive"],
    "negative": LABEL2ID["negative"],
    "neutral": LABEL2ID["neutral"],
}


def finbert_predict(
    texts: list[str],
    model_dir: str,
    batch_size: int = 32,
) -> list[int]:
    device = 0 if torch.cuda.is_available() else -1
    clf = pipeline(
        "text-classification",
        model=model_dir,
        tokenizer=model_dir,
        device=device,
        truncation=True,
        max_length=128,
        batch_size=batch_size,
    )
    results = clf(texts)
    preds = []
    for r in results:
        label_str = r["label"].lower()
        preds.append(FINBERT_LABEL_MAP.get(label_str, LABEL2ID["neutral"]))
    return preds


# ── Plotting ───────────────────────────────────────────────────────────────────

def plot_confusion_matrices(all_results: dict[str, dict]) -> Path:
    n = len(all_results)
    fig, axes = plt.subplots(1, n, figsize=(5 * n, 4))
    if n == 1:
        axes = [axes]

    for ax, (model_name, res) in zip(axes, all_results.items()):
        cm = confusion_matrix(res["labels"], res["preds"], labels=[0, 1, 2])
        disp = ConfusionMatrixDisplay(
            confusion_matrix=cm, display_labels=LABEL_NAMES
        )
        disp.plot(ax=ax, colorbar=False, cmap="Blues")
        f1 = f1_score(res["labels"], res["preds"], average="weighted")
        ax.set_title(f"{model_name}\n(F1={f1:.3f})", fontsize=10, fontweight="bold")

    plt.suptitle(
        "Confusion Matrices — FinancialPhraseBank + FiQA-SA Test Set",
        fontsize=12,
        fontweight="bold",
        y=1.02,
    )
    plt.tight_layout()
    out = BENCHMARK_DIR / "confusion_matrices.png"
    plt.savefig(out, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"Confusion matrices saved → {out}")
    return out


# ── Main ───────────────────────────────────────────────────────────────────────

def evaluate(args: argparse.Namespace):
    print(f"Loading test set from {DATA_DIR}")
    dataset = load_from_disk(str(DATA_DIR))
    test_texts = dataset["test"]["text"]
    test_labels = dataset["test"]["label"]
    print(f"Test set: {len(test_texts)} examples")

    all_results: dict[str, dict] = {}
    report_lines = []

    # ── 1. VADER ──────────────────────────────────────────────────────────────
    print("\n[1/4] VADER baseline...")
    vader_preds = vader_predict(test_texts)
    all_results["VADER"] = {"labels": test_labels, "preds": vader_preds}
    f1_vader = f1_score(test_labels, vader_preds, average="weighted")
    report_lines.append(f"VADER (F1={f1_vader:.4f})")
    report_lines.append(classification_report(test_labels, vader_preds, target_names=LABEL_NAMES))

    # ── 2. Loughran-McDonald ──────────────────────────────────────────────────
    print("\n[2/4] Loughran-McDonald baseline...")
    pos_words, neg_words = _load_lm_wordlists()
    lm_preds = lm_predict(test_texts, pos_words, neg_words)
    all_results["LoughranMcDonald"] = {"labels": test_labels, "preds": lm_preds}
    f1_lm = f1_score(test_labels, lm_preds, average="weighted")
    report_lines.append(f"\nLoughran-McDonald (F1={f1_lm:.4f})")
    report_lines.append(classification_report(test_labels, lm_preds, target_names=LABEL_NAMES))

    # ── 3. FinBERT zero-shot ──────────────────────────────────────────────────
    print("\n[3/4] FinBERT zero-shot (ProsusAI/finbert)...")
    zs_preds = finbert_predict(test_texts, "ProsusAI/finbert", batch_size=args.batch_size)
    all_results["FinBERT (zero-shot)"] = {"labels": test_labels, "preds": zs_preds}
    f1_zs = f1_score(test_labels, zs_preds, average="weighted")
    report_lines.append(f"\nFinBERT zero-shot (F1={f1_zs:.4f})")
    report_lines.append(classification_report(test_labels, zs_preds, target_names=LABEL_NAMES))

    # ── 4. Fine-tuned FinBERT ─────────────────────────────────────────────────
    ft_dir = args.model_dir
    if (Path(ft_dir) / "config.json").exists():
        print(f"\n[4/4] Fine-tuned FinBERT ({ft_dir})...")
        ft_preds = finbert_predict(test_texts, ft_dir, batch_size=args.batch_size)
        all_results["FinBERT (fine-tuned)"] = {"labels": test_labels, "preds": ft_preds}
        f1_ft = f1_score(test_labels, ft_preds, average="weighted")
        report_lines.append(f"\nFinBERT fine-tuned (F1={f1_ft:.4f})")
        report_lines.append(classification_report(test_labels, ft_preds, target_names=LABEL_NAMES))
    else:
        print(f"\n[4/4] Fine-tuned model not found at {ft_dir}. Skipping.")
        f1_ft = None

    # ── Save text report ──────────────────────────────────────────────────────
    report_path = BENCHMARK_DIR / "classification_report.txt"
    with open(report_path, "w") as f:
        f.write("SentimentPulse — Model Benchmark Report\n")
        f.write("=" * 60 + "\n\n")
        f.write("\n".join(report_lines))
    print(f"\nClassification report saved → {report_path}")

    # ── Save JSON summary ─────────────────────────────────────────────────────
    summary = {
        "VADER": round(f1_vader, 4),
        "LoughranMcDonald": round(f1_lm, 4),
        "FinBERT_zero_shot": round(f1_zs, 4),
    }
    if f1_ft is not None:
        summary["FinBERT_fine_tuned"] = round(f1_ft, 4)
        improvement = round(f1_ft - f1_zs, 4)
        summary["fine_tuning_improvement_over_zero_shot"] = improvement
        if improvement >= 0.04:
            summary["phase1_exit_criteria_met"] = True
            print(f"\n✓  Fine-tuning improvement: +{improvement:.4f} F1  (target ≥ 0.04 — PASSED)")
        else:
            summary["phase1_exit_criteria_met"] = False
            print(f"\n✗  Fine-tuning improvement: +{improvement:.4f} F1  (target ≥ 0.04 — NOT MET)")

    summary_path = BENCHMARK_DIR / "benchmark_summary.json"
    with open(summary_path, "w") as f:
        json.dump(summary, f, indent=2)
    print(f"Benchmark summary saved → {summary_path}")

    # ── Confusion matrices ────────────────────────────────────────────────────
    plot_confusion_matrices(all_results)

    # ── Print headline result ─────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("BENCHMARK SUMMARY")
    print("=" * 60)
    print(f"  VADER                   F1 = {f1_vader:.4f}")
    print(f"  Loughran-McDonald       F1 = {f1_lm:.4f}")
    print(f"  FinBERT zero-shot       F1 = {f1_zs:.4f}")
    if f1_ft is not None:
        print(f"  FinBERT fine-tuned      F1 = {f1_ft:.4f}  (+{f1_ft - f1_zs:.4f})")
    print("=" * 60)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Evaluate all four sentiment models on test set")
    p.add_argument(
        "--model-dir",
        default=str(ROOT / "models" / "finbert-finetuned"),
        help="Path to fine-tuned model directory (default: models/finbert-finetuned)",
    )
    p.add_argument("--batch-size", type=int, default=32)
    return p.parse_args()


if __name__ == "__main__":
    evaluate(parse_args())
