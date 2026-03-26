"""
Unit tests for source modules — no network calls (mocked).
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest


# ── Schema tests ──────────────────────────────────────────────────────────────

def test_raw_headline_event_schema():
    from ingestor.schemas import RawHeadlineEvent

    ev = RawHeadlineEvent(
        headline="Apple beats Q1 earnings",
        url="https://reuters.com/article/1",
        source="reuters",
        publishedAt=1_700_000_000_000,
        metadata={"category": "earnings", "language": "en"},
    )
    assert ev.source == "reuters"
    assert ev.kafka_key() == b"reuters"

    payload = json.loads(ev.kafka_value())
    assert payload["headline"] == "Apple beats Q1 earnings"
    assert "eventId" in payload
    assert "ingestedAt" in payload


def test_raw_headline_event_defaults():
    from ingestor.schemas import RawHeadlineEvent
    ev = RawHeadlineEvent(
        headline="Test", url="https://example.com", source="test", publishedAt=0
    )
    assert ev.metadata == {}
    assert len(ev.eventId) == 36  # UUID v4


# ── RSS tests ─────────────────────────────────────────────────────────────────

def _make_feed(entries):
    """Build a minimal feedparser-style object."""
    feed = MagicMock()
    feed.bozo = False
    feed.entries = entries
    return feed


def _make_entry(title, link, published="Mon, 24 Mar 2026 09:00:00 +0000"):
    e = MagicMock()
    e.title = title
    e.link = link
    e.published = published
    e.published_parsed = None  # trigger fallback to e.published
    return e


def test_fetch_yahoo_rss_deduplication():
    """Two tickers return same URL — both come through (dedup happens in main.py)."""
    from ingestor.sources.rss import _fetch_yahoo_ticker

    fake_entry = _make_entry("Market update", "https://finance.yahoo.com/news/1")
    fake_feed = _make_feed([fake_entry])

    with patch("ingestor.sources.rss.feedparser.parse", return_value=fake_feed):
        events = _fetch_yahoo_ticker({"ticker": "AAPL", "sector": "Technology"})

    assert len(events) == 1
    assert events[0].source == "yahoo"
    assert events[0].metadata["ticker"] == "AAPL"
    assert events[0].headline == "Market update"


def test_fetch_yahoo_rss_skips_empty_entries():
    from ingestor.sources.rss import _fetch_yahoo_ticker

    entry_no_link = _make_entry("Has title", "")
    entry_no_title = _make_entry("", "https://finance.yahoo.com/news/2")
    fake_feed = _make_feed([entry_no_link, entry_no_title])

    with patch("ingestor.sources.rss.feedparser.parse", return_value=fake_feed):
        events = _fetch_yahoo_ticker({"ticker": "MSFT", "sector": "Technology"})

    assert events == []


def test_reuters_rss_yields_events():
    from ingestor.sources.rss import fetch_reuters_rss

    fake_entry = _make_entry("Fed raises rates", "https://reuters.com/article/fed-1")
    fake_feed = _make_feed([fake_entry])

    with patch("ingestor.sources.rss.feedparser.parse", return_value=fake_feed):
        events = list(fetch_reuters_rss())

    assert len(events) >= 1
    assert events[0].source == "reuters"


# ── EDGAR tests ───────────────────────────────────────────────────────────────

def test_edgar_fetch_filings_parses_response():
    from ingestor.sources.edgar import fetch_filings

    # Use actual EDGAR EFTS field names (verified against live API)
    mock_response = {
        "hits": {
            "hits": [
                {
                    "_source": {
                        "adsh": "0000320193-26-000001",
                        "file_date": "2026-03-24",
                        "form": "EX-99.1",
                        "root_forms": ["8-K"],
                        "period_ending": "2026-03-24",
                        "display_names": ["Apple Inc  (AAPL)  (CIK 0000320193)"],
                        "ciks": ["0000320193"],
                        "items": ["2.02", "9.01"],
                    }
                }
            ]
        }
    }

    mock_resp = MagicMock()
    mock_resp.json.return_value = mock_response
    mock_resp.raise_for_status = MagicMock()

    with patch("ingestor.sources.edgar.httpx.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        mock_client.get.return_value = mock_resp
        mock_client_cls.return_value = mock_client

        events = list(fetch_filings(query="earnings"))

    assert len(events) == 1
    assert events[0].source == "edgar"
    assert "Apple Inc" in events[0].headline
    assert events[0].metadata["ticker"] == "AAPL"
    assert events[0].metadata["formType"] == "8-K"


def test_edgar_handles_http_error_gracefully():
    from ingestor.sources.edgar import fetch_filings
    import httpx

    with patch("ingestor.sources.edgar.httpx.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        mock_client.get.side_effect = httpx.RequestError("connection refused")
        mock_client_cls.return_value = mock_client

        events = list(fetch_filings())

    assert events == []


# ── GNews tests ───────────────────────────────────────────────────────────────

def test_gnews_skipped_when_no_api_key():
    from ingestor.sources.gnews import fetch_gnews
    with patch("ingestor.sources.gnews.settings") as mock_settings:
        mock_settings.gnews_api_key = ""
        events = list(fetch_gnews())
    assert events == []
