"""
Tests for the FinBERT inference wrapper.
Mocks the HuggingFace model so no GPU / download required.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import torch


def _make_classifier():
    """Build a FinBERTClassifier with a mocked model."""
    import types

    mock_model = MagicMock()
    mock_tokenizer = MagicMock()

    # Simulate a 3-class model with id2label
    mock_config = MagicMock()
    mock_config.id2label = {0: "negative", 1: "neutral", 2: "positive"}
    mock_model.config = mock_config

    # Simulate tokenizer returning a dict of tensors
    mock_tokenizer.return_value = {
        "input_ids": torch.zeros(1, 10, dtype=torch.long),
        "attention_mask": torch.ones(1, 10, dtype=torch.long),
    }

    # Simulate model returning logits: positive > neutral > negative
    mock_output = MagicMock()
    mock_output.logits = torch.tensor([[0.1, 0.2, 2.5]])  # positive wins
    mock_model.return_value = mock_output

    with (
        patch("classifier.model.AutoTokenizer.from_pretrained", return_value=mock_tokenizer),
        patch(
            "classifier.model.AutoModelForSequenceClassification.from_pretrained",
            return_value=mock_model,
        ),
        patch("classifier.model.Path") as mock_path,
    ):
        # Make the fine-tuned path appear to exist
        mock_path.return_value.__truediv__ = lambda self, other: MagicMock(
            **{"exists.return_value": True}
        )
        from classifier.model import FinBERTClassifier
        return FinBERTClassifier()


def test_infer_batch_positive():
    clf = _make_classifier()
    results = clf.infer_batch(["Apple beats earnings"])
    assert len(results) == 1
    r = results[0]
    assert r.sentiment == "positive"
    assert r.scores.positive > r.scores.negative
    assert -1.0 <= r.sentiment_score <= 1.0


def test_infer_batch_empty_returns_empty():
    clf = _make_classifier()
    assert clf.infer_batch([]) == []


def test_infer_batch_preserves_order():
    """Results list must be same length and order as input."""
    import torch
    from unittest.mock import MagicMock, patch

    mock_model = MagicMock()
    mock_tokenizer = MagicMock()
    mock_config = MagicMock()
    mock_config.id2label = {0: "negative", 1: "neutral", 2: "positive"}
    mock_model.config = mock_config
    mock_tokenizer.return_value = {
        "input_ids": torch.zeros(3, 10, dtype=torch.long),
        "attention_mask": torch.ones(3, 10, dtype=torch.long),
    }
    mock_output = MagicMock()
    # negative, neutral, positive in that order
    mock_output.logits = torch.tensor([
        [2.5, 0.1, 0.1],   # negative
        [0.1, 2.5, 0.1],   # neutral
        [0.1, 0.1, 2.5],   # positive
    ])
    mock_model.return_value = mock_output

    with (
        patch("classifier.model.AutoTokenizer.from_pretrained", return_value=mock_tokenizer),
        patch(
            "classifier.model.AutoModelForSequenceClassification.from_pretrained",
            return_value=mock_model,
        ),
        patch("classifier.model.Path") as mock_path,
    ):
        mock_path.return_value.__truediv__ = lambda self, other: MagicMock(
            **{"exists.return_value": True}
        )
        from classifier.model import FinBERTClassifier
        clf = FinBERTClassifier()

    results = clf.infer_batch(["bad", "meh", "good"])
    assert results[0].sentiment == "negative"
    assert results[1].sentiment == "neutral"
    assert results[2].sentiment == "positive"
