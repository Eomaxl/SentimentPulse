"""
FinBERT model loader and batch inference.

Spec (Section 3.5):
  - Load fine-tuned model from models/finbert-finetuned; fall back to ProsusAI/finbert
  - Move to GPU/MPS if available
  - Tokenise batch: max_length=128, truncation=True, padding=True
  - torch.no_grad() inference
  - sentimentScore = P(positive) - P(negative)
  - Model load failure → raise (triggers health check failure; K8s restarts pod)
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import torch
import torch.nn.functional as F
from loguru import logger
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from classifier.config import settings
from classifier.schemas import SentimentScores


@dataclass
class InferenceResult:
    sentiment: str          # positive | negative | neutral
    sentiment_score: float  # P(positive) - P(negative)
    scores: SentimentScores


def _select_device() -> torch.device:
    if torch.cuda.is_available():
        return torch.device("cuda")
    if torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


class FinBERTClassifier:
    """Wraps the FinBERT model for batch inference."""

    def __init__(self) -> None:
        self.device = _select_device()
        self.model_version = settings.model_version
        self._load_model()

    def _load_model(self) -> None:
        model_path = Path(settings.model_dir)
        if (model_path / "config.json").exists():
            source = str(model_path)
            logger.info(f"Loading fine-tuned FinBERT from {source}")
        else:
            source = settings.model_fallback
            logger.warning(
                f"Fine-tuned model not found at {model_path}. "
                f"Falling back to {source}. Run scripts/train.py first."
            )
            self.model_version = "finbert-zero-shot"

        # Raises on failure — per spec this should crash the pod so K8s restarts it
        self.tokenizer = AutoTokenizer.from_pretrained(source)
        self.model = AutoModelForSequenceClassification.from_pretrained(source)
        self.model.to(self.device)
        self.model.eval()

        # Build id→label map; normalise to lowercase
        self._id2label: dict[int, str] = {
            int(k): v.lower()
            for k, v in self.model.config.id2label.items()
        }
        logger.info(
            f"Model ready on {self.device}. "
            f"Labels: {self._id2label}. "
            f"Version: {self.model_version}"
        )

    def infer_batch(self, texts: list[str]) -> list[InferenceResult]:
        """
        Run FinBERT inference on a batch of texts.
        Returns one InferenceResult per text, in the same order.
        """
        if not texts:
            return []

        encoding = self.tokenizer(
            texts,
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=settings.max_token_length,
        )
        # Move tensors to the model's device
        encoding = {k: v.to(self.device) for k, v in encoding.items()}

        with torch.no_grad():
            logits = self.model(**encoding).logits   # (batch, 3)

        probs = F.softmax(logits, dim=-1).cpu().tolist()  # [[p0, p1, p2], ...]

        results = []
        for prob_row in probs:
            label_probs = {self._id2label[i]: p for i, p in enumerate(prob_row)}
            pos = label_probs.get("positive", 0.0)
            neg = label_probs.get("negative", 0.0)
            neu = label_probs.get("neutral", 0.0)

            predicted = max(label_probs, key=label_probs.get)
            score = round(pos - neg, 4)

            results.append(
                InferenceResult(
                    sentiment=predicted,
                    sentiment_score=score,
                    scores=SentimentScores(
                        positive=round(pos, 4),
                        negative=round(neg, 4),
                        neutral=round(neu, 4),
                    ),
                )
            )
        return results
