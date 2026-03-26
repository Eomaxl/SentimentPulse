"""
Integration-style tests for the classifier pipeline:
  validation → inference → NER → produce enriched/DLQ
All external dependencies (Kafka, model) are mocked.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest


def _make_raw_msg(headline, source="reuters", event_id="test-id-1"):
    return {
        "eventId": event_id,
        "headline": headline,
        "url": "https://example.com/1",
        "source": source,
        "publishedAt": 1_700_000_000_000,
        "ingestedAt": 1_700_000_001_000,
        "metadata": {},
    }


def _make_inference_result(sentiment="positive", score=0.79):
    from classifier.model import InferenceResult
    from classifier.schemas import SentimentScores
    return InferenceResult(
        sentiment=sentiment,
        sentiment_score=score,
        scores=SentimentScores(positive=0.87, negative=0.08, neutral=0.05),
    )


# ── Validation tests ─────────────────────────────────────────────────────────

def test_empty_headline_routes_to_dlq():
    from classifier.main import _is_empty
    assert _is_empty("") is True
    assert _is_empty("   ") is True
    assert _is_empty("Apple beats earnings") is False


def test_non_english_detection():
    from classifier.main import _is_non_english
    assert _is_non_english("苹果公司超越市场预期") is True   # Chinese
    assert _is_non_english("Apple beats earnings") is False
    assert _is_non_english("Goldman fell sharply") is False


def test_ascii_heavy_text_is_english():
    from classifier.main import _is_non_english
    # Mixed but mostly ASCII should pass
    assert _is_non_english("Apple Q1 2026: EPS $2.18 vs $2.10E") is False


# ── Batch processing tests ────────────────────────────────────────────────────

def test_process_batch_valid_message():
    from classifier.main import _process_batch

    msgs = [_make_raw_msg("Apple beats Q1 earnings expectations")]
    mock_clf = MagicMock()
    mock_clf.model_version = "finbert-finetuned-v1.0"
    mock_clf.infer_batch.return_value = [_make_inference_result("positive", 0.79)]

    mock_ner = MagicMock()
    ner_result = MagicMock()
    ner_result.ticker = "AAPL"
    ner_result.company = "Apple Inc"
    ner_result.sector = "Technology"
    mock_ner.extract_batch.return_value = [ner_result]

    mock_producer = MagicMock()
    mock_producer.stats = {"enriched": 1, "dlq": 0}

    _process_batch(msgs, mock_clf, mock_ner, mock_producer)

    mock_producer.publish_enriched.assert_called_once()
    mock_producer.publish_dlq.assert_not_called()

    event = mock_producer.publish_enriched.call_args[0][0]
    assert event.ticker == "AAPL"
    assert event.sentiment == "positive"
    assert event.sentimentScore == 0.79
    assert event.rawEventId == "test-id-1"
    assert event.modelVersion == "finbert-finetuned-v1.0"


def test_process_batch_empty_headline_goes_to_dlq():
    from classifier.main import _process_batch

    msgs = [_make_raw_msg("")]
    mock_clf = MagicMock()
    mock_ner = MagicMock()
    mock_producer = MagicMock()
    mock_producer.stats = {"enriched": 0, "dlq": 1}

    _process_batch(msgs, mock_clf, mock_ner, mock_producer)

    mock_producer.publish_dlq.assert_called_once()
    mock_producer.publish_enriched.assert_not_called()

    dlq_event = mock_producer.publish_dlq.call_args[0][0]
    assert dlq_event.errorReason == "empty_headline"


def test_process_batch_non_english_goes_to_dlq():
    from classifier.main import _process_batch

    msgs = [_make_raw_msg("苹果公司超越市场预期")]
    mock_clf = MagicMock()
    mock_ner = MagicMock()
    mock_producer = MagicMock()
    mock_producer.stats = {"enriched": 0, "dlq": 1}

    _process_batch(msgs, mock_clf, mock_ner, mock_producer)

    mock_producer.publish_dlq.assert_called_once()
    dlq_event = mock_producer.publish_dlq.call_args[0][0]
    assert dlq_event.errorReason == "non_english"


def test_process_batch_mixed_valid_and_invalid():
    from classifier.main import _process_batch

    msgs = [
        _make_raw_msg("Apple beats earnings", event_id="id-1"),
        _make_raw_msg("", event_id="id-2"),                    # empty → DLQ
        _make_raw_msg("Goldman reports record profit", event_id="id-3"),
    ]
    mock_clf = MagicMock()
    mock_clf.model_version = "finbert-finetuned-v1.0"
    mock_clf.infer_batch.return_value = [
        _make_inference_result("positive"),
        _make_inference_result("positive"),
    ]
    mock_ner = MagicMock()
    mock_ner.extract_batch.return_value = [
        MagicMock(ticker="AAPL", company="Apple Inc", sector="Technology"),
        MagicMock(ticker="GS", company="Goldman Sachs", sector="Financials"),
    ]
    mock_producer = MagicMock()
    mock_producer.stats = {"enriched": 2, "dlq": 1}

    _process_batch(msgs, mock_clf, mock_ner, mock_producer)

    assert mock_producer.publish_enriched.call_count == 2
    assert mock_producer.publish_dlq.call_count == 1


def test_enriched_event_schema():
    """Enriched event serialises to valid JSON matching the spec schema."""
    from classifier.schemas import EnrichedSentimentEvent, SentimentScores

    event = EnrichedSentimentEvent(
        rawEventId="raw-001",
        headline="Apple beats Q1 earnings",
        source="reuters",
        publishedAt=1_700_000_000_000,
        sentiment="positive",
        sentimentScore=0.79,
        scores=SentimentScores(positive=0.87, negative=0.08, neutral=0.05),
        ticker="AAPL",
        company="Apple Inc",
        sector="Technology",
        modelVersion="finbert-finetuned-v1.0",
    )

    payload = json.loads(event.kafka_value())
    assert payload["ticker"] == "AAPL"
    assert payload["sentiment"] == "positive"
    assert payload["sentimentScore"] == 0.79
    assert payload["scores"]["positive"] == 0.87
    assert payload["rawEventId"] == "raw-001"
    assert "eventId" in payload
    assert "processedAt" in payload
    assert event.kafka_key() == b"AAPL"
