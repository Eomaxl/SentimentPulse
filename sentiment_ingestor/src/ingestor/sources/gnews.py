"""
GNews API ingestion (optional — Phase 2 week 4 addition).

Free tier: 100 requests/day, 10 articles/request → ~1,000 headlines/day.
Set GNEWS_API_KEY in .env to enable. Leave empty to skip silently.

Usage per spec:
  Query: ticker symbol + "earnings" (e.g. q=AAPL+earnings)
  Cycle through top-10 tickers to stay within 100 req/day limit.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterator

import httpx
from loguru import logger

from ingestor.config import settings
from ingestor.schemas import RawHeadlineEvent

# GNews API response date format
_GNEWS_DATE_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

# Only query these tickers via GNews to stay within 100 req/day free tier
# (100 reqs ÷ 10 per run ÷ 24-hour day = roughly 10 unique tickers/run)
GNEWS_TICKERS = [
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL",
    "META", "TSLA", "JPM", "GS", "MS",
]


def _parse_gnews_date(date_str: str) -> int:
    try:
        dt = datetime.strptime(date_str, _GNEWS_DATE_FORMAT).replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except (ValueError, TypeError):
        return int(datetime.now(timezone.utc).timestamp() * 1000)


def fetch_gnews(tickers: list[str] | None = None) -> Iterator[RawHeadlineEvent]:
    """
    Fetch GNews for a list of ticker symbols.
    Skips silently if GNEWS_API_KEY is not configured.
    """
    if not settings.gnews_api_key:
        logger.debug("GNews API key not set — skipping GNews ingestion")
        return

    target_tickers = tickers or GNEWS_TICKERS
    total = 0

    with httpx.Client(timeout=10) as client:
        for ticker in target_tickers:
            params = {
                "q": f"{ticker} earnings OR revenue OR guidance",
                "lang": "en",
                "country": "us",
                "max": settings.gnews_max_results,
                "apikey": settings.gnews_api_key,
            }
            try:
                resp = client.get(settings.gnews_base_url, params=params)
                resp.raise_for_status()
                data = resp.json()
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 429:
                    logger.warning("GNews rate limit hit — stopping GNews ingestion for this run")
                    return
                logger.warning(f"GNews HTTP error for {ticker}: {exc}")
                continue
            except Exception as exc:
                logger.warning(f"GNews request error for {ticker}: {exc}")
                continue

            for article in data.get("articles", []):
                headline = article.get("title", "").strip()
                url = article.get("url", "").strip()
                if not headline or not url:
                    continue

                total += 1
                yield RawHeadlineEvent(
                    headline=headline,
                    url=url,
                    source="gnews",
                    publishedAt=_parse_gnews_date(article.get("publishedAt", "")),
                    metadata={
                        "category": "market_news",
                        "language": "en",
                        "ticker": ticker,
                        "gnewsSource": article.get("source", {}).get("name", ""),
                    },
                )

    logger.info(f"GNews: {total} headlines fetched")
