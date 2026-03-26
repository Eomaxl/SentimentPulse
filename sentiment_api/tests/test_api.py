"""
Tests for FastAPI endpoints using TestClient with mocked DB and Redis.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def mock_db():
    db = AsyncMock()
    db.fetchval = AsyncMock(return_value=1)
    db.fetch = AsyncMock(return_value=[])
    return db


@pytest.fixture
def mock_redis():
    r = AsyncMock()
    r.ping = AsyncMock(return_value=True)
    r.hgetall = AsyncMock(return_value={})
    r.get = AsyncMock(return_value=None)
    r.scan = AsyncMock(return_value=(0, []))
    return r


@pytest.fixture
def client(mock_db, mock_redis):
    from api.main import app
    with TestClient(app, raise_server_exceptions=True) as c:
        # Override AFTER lifespan runs (lifespan sets NullPool/NullRedis when
        # real infra is unavailable; we replace them here with test mocks).
        app.state.db = mock_db
        app.state.redis = mock_redis
        yield c


# ── /latest ───────────────────────────────────────────────────────────────────

def test_latest_returns_404_when_no_data(client, mock_redis):
    mock_redis.hgetall = AsyncMock(return_value={})
    resp = client.get("/v1/sentiment/AAPL/latest")
    assert resp.status_code == 404
    assert resp.json()["detail"]["error"] == "TICKER_NOT_FOUND"


def test_latest_returns_200_with_redis_data(client, mock_redis):
    mock_redis.hgetall = AsyncMock(return_value={
        "sentiment": "positive",
        "sentimentScore": "0.79",
        "probPositive": "0.87",
        "probNegative": "0.08",
        "probNeutral": "0.05",
        "headline": "Apple beats Q1 earnings",
        "publishedAt": "1700000000000",
        "modelVersion": "finbert-finetuned-v1.0",
        "company": "Apple Inc",
        "sector": "Technology",
    })
    resp = client.get("/v1/sentiment/AAPL/latest")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ticker"] == "AAPL"
    assert body["sentiment"] == "positive"
    assert abs(body["sentimentScore"] - 0.79) < 1e-6
    assert body["company"] == "Apple Inc"


def test_latest_normalises_ticker_to_uppercase(client, mock_redis):
    mock_redis.hgetall = AsyncMock(return_value={
        "sentiment": "neutral", "sentimentScore": "0.1",
        "probPositive": "0.3", "probNegative": "0.2", "probNeutral": "0.5",
        "headline": "test", "publishedAt": "0", "modelVersion": "v1",
    })
    resp = client.get("/v1/sentiment/aapl/latest")
    assert resp.status_code == 200
    assert resp.json()["ticker"] == "AAPL"


# ── /history ──────────────────────────────────────────────────────────────────

def test_history_returns_empty_list_when_no_rows(client, mock_db):
    mock_db.fetch = AsyncMock(return_value=[])
    resp = client.get("/v1/sentiment/AAPL/history")
    assert resp.status_code == 200
    assert resp.json() == []


def test_history_returns_400_for_invalid_resolution(client):
    resp = client.get("/v1/sentiment/AAPL/history?resolution=5m")
    assert resp.status_code == 400


def test_history_maps_rows_correctly(client, mock_db):
    row = MagicMock()
    row.__getitem__ = lambda self, key: {
        "bucket": "2026-03-24T09:00:00+00:00",
        "avg_sentiment": 0.42,
        "article_count": 14,
        "positive_count": 10,
        "negative_count": 2,
    }[key]

    mock_db.fetch = AsyncMock(return_value=[row])
    resp = client.get("/v1/sentiment/AAPL/history?resolution=1h")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["ticker"] == "AAPL"
    assert abs(body[0]["avgSentiment"] - 0.42) < 1e-3
    assert body[0]["articleCount"] == 14


# ── /drift-alerts ─────────────────────────────────────────────────────────────

def test_drift_alerts_returns_empty_when_no_keys(client, mock_redis):
    mock_redis.scan = AsyncMock(return_value=(0, []))
    resp = client.get("/v1/sentiment/drift-alerts")
    assert resp.status_code == 200
    assert resp.json() == []


def test_drift_alerts_filters_by_threshold(client, mock_redis):
    drift_record = json.dumps({
        "ticker": "NVDA",
        "zScore": -2.8,
        "direction": "negative_crash",
        "currentSentiment": -0.6,
        "windowSize": 120,
    })
    mock_redis.scan = AsyncMock(return_value=(0, ["sentiment:drift:NVDA"]))
    mock_redis.get = AsyncMock(return_value=drift_record)

    resp = client.get("/v1/sentiment/drift-alerts")
    assert resp.status_code == 200
    alerts = resp.json()
    assert len(alerts) == 1
    assert alerts[0]["ticker"] == "NVDA"
    assert alerts[0]["direction"] == "negative_crash"
    assert abs(alerts[0]["zScore"] - (-2.8)) < 1e-6


def test_drift_alerts_excludes_below_threshold(client, mock_redis):
    drift_record = json.dumps({
        "ticker": "T",
        "zScore": 0.5,      # below default threshold of 2.0
        "direction": "positive_surge",
        "currentSentiment": 0.1,
        "windowSize": 50,
    })
    mock_redis.scan = AsyncMock(return_value=(0, ["sentiment:drift:T"]))
    mock_redis.get = AsyncMock(return_value=drift_record)

    resp = client.get("/v1/sentiment/drift-alerts")
    assert resp.status_code == 200
    assert resp.json() == []


# ── /health ───────────────────────────────────────────────────────────────────

def test_health_ok_when_both_connected(client, mock_db, mock_redis):
    mock_db.fetchval = AsyncMock(return_value=1)
    mock_redis.ping = AsyncMock(return_value=True)
    resp = client.get("/v1/sentiment/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["components"]["timescaledb"] == "ok"
    assert body["components"]["redis"] == "ok"


def test_health_degraded_when_db_down(client, mock_db, mock_redis):
    mock_db.fetchval = AsyncMock(side_effect=RuntimeError("DB connection refused"))
    mock_redis.ping = AsyncMock(return_value=True)
    resp = client.get("/v1/sentiment/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "degraded"
    assert "error" in body["components"]["timescaledb"]


# ── Schemas ───────────────────────────────────────────────────────────────────

def test_drift_alert_schema_requires_valid_direction():
    from pydantic import ValidationError
    from api.schemas import DriftAlert
    with pytest.raises(ValidationError):
        DriftAlert(
            ticker="AAPL",
            currentSentiment=0.5,
            zScore=2.5,
            direction="invalid_direction",
            windowSize=100,
        )
