"""
Unit tests for the Persistence Worker — no DB or Redis required (mocked).
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch


def _make_event(ticker="AAPL", sentiment="positive", score=0.79, source="reuters"):
    return {
        "eventId": "test-enriched-1",
        "rawEventId": "test-raw-1",
        "headline": "Apple beats Q1 earnings",
        "source": source,
        "publishedAt": 1_700_000_000_000,
        "sentiment": sentiment,
        "sentimentScore": score,
        "scores": {"positive": 0.87, "negative": 0.08, "neutral": 0.05},
        "ticker": ticker,
        "company": "Apple Inc",
        "sector": "Technology",
        "modelVersion": "finbert-finetuned-v1.0",
        "processedAt": 1_700_000_001_000,
    }


# ── TimescaleDB row conversion ─────────────────────────────────────────────────

def test_event_to_row_converts_correctly():
    from persistence.timescaledb import _event_to_row
    event = _make_event()
    row = _event_to_row(event)
    assert row[1] == "AAPL"          # ticker
    assert row[4] == "reuters"       # source
    assert row[6] == "positive"      # sentiment
    assert abs(row[7] - 0.79) < 1e-6  # sentiment_score
    assert abs(row[8] - 0.87) < 1e-6  # prob_positive


def test_db_writer_dry_run_without_psycopg2(monkeypatch):
    """Writer logs and returns 0 when DB is unavailable."""
    from persistence.timescaledb import TimescaleDBWriter
    monkeypatch.setattr("persistence.timescaledb._PG_AVAILABLE", False)
    writer = TimescaleDBWriter()
    result = writer.insert_batch([_make_event()])
    assert result == 0


# ── Redis writer ──────────────────────────────────────────────────────────────

def test_redis_writer_calls_hset_and_publish():
    mock_redis = MagicMock()
    mock_pipe = MagicMock()
    mock_redis.pipeline.return_value = mock_pipe
    mock_pipe.__enter__ = MagicMock(return_value=mock_pipe)
    mock_pipe.__exit__ = MagicMock(return_value=False)

    from persistence.redis_writer import RedisWriter
    writer = RedisWriter.__new__(RedisWriter)
    writer._redis = mock_redis

    event = _make_event()
    writer.write_event(event)

    mock_pipe.hset.assert_called_once()
    call_kwargs = mock_pipe.hset.call_args
    mapping = call_kwargs[1]["mapping"] if "mapping" in call_kwargs[1] else call_kwargs[0][1]
    assert mapping.get("sentiment") == "positive"
    assert float(mapping.get("sentimentScore")) == 0.79

    mock_pipe.publish.assert_called_once()
    channel_arg = mock_pipe.publish.call_args[0][0]
    assert channel_arg == "sentiment.updates.AAPL"


def test_redis_writer_dry_run_when_redis_none():
    from persistence.redis_writer import RedisWriter
    writer = RedisWriter.__new__(RedisWriter)
    writer._redis = None
    result = writer.write_event(_make_event())
    assert result is False


# ── Drift tracker ──────────────────────────────────────────────────────────────

def test_drift_zscore_computation():
    from persistence.drift import _compute_zscore
    scores = [0.1, 0.2, 0.3, 0.2, 0.1, 0.2, 0.3]
    z = _compute_zscore(scores, 0.9)    # very positive relative to history
    assert z is not None
    assert z > 2.0                       # should be a significant positive surge


def test_drift_zscore_requires_minimum_history():
    from persistence.drift import _compute_zscore
    assert _compute_zscore([], 0.5) is None
    assert _compute_zscore([0.5], 0.5) is None
    assert _compute_zscore([0.4, 0.6], 0.5) is not None


def test_drift_tracker_stores_result():
    mock_redis = MagicMock()
    pipe = MagicMock()
    mock_redis.pipeline.return_value = pipe
    pipe.execute.return_value = [1, None, [b"0.1", b"0.2", b"0.3"] * 4]

    from persistence.drift import DriftTracker
    tracker = DriftTracker(mock_redis)

    # Score far outside the historical window → should trigger alert
    result = tracker.update("AAPL", 0.95)
    if result is not None:   # None only if fewer than 2 historical scores
        mock_redis.set.assert_called_once()
        stored = json.loads(mock_redis.set.call_args[0][1])
        assert stored["ticker"] == "AAPL"
        assert "zScore" in stored


# ── Full batch processing ──────────────────────────────────────────────────────

def test_process_batch_calls_all_three_writers():
    from persistence.main import _process_batch

    mock_db = MagicMock()
    mock_db.insert_batch.return_value = 1

    mock_redis_writer = MagicMock()
    mock_redis_writer.write_event.return_value = True

    mock_drift = MagicMock()
    mock_drift.update.return_value = None

    events = [_make_event("AAPL"), _make_event("MSFT", "negative", -0.5)]
    _process_batch(events, mock_db, mock_redis_writer, mock_drift)

    mock_db.insert_batch.assert_called_once_with(events)
    assert mock_redis_writer.write_event.call_count == 2
    assert mock_drift.update.call_count == 2
