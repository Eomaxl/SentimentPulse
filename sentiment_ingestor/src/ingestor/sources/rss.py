"""
Yahoo Finance RSS + Reuters RSS ingestion.

Spec reference (Phase 2):
  - Yahoo Finance: https://finance.yahoo.com/rss/headline?s={ticker}
  - 50 tickers, one feedparser.parse() per ticker, thread pool
  - Reuters: business + company RSS feeds

feedparser handles HTTP itself, so we run it in a ThreadPoolExecutor to
parallelise the 50+ ticker fetches without blocking the APScheduler thread.
"""

from __future__ import annotations

import csv
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Iterator

import feedparser
from loguru import logger

from ingestor.config import settings
from ingestor.schemas import RawHeadlineEvent


# ── Ticker list ───────────────────────────────────────────────────────────────

def load_tickers(csv_path: str) -> list[dict]:
    """
    Load tickers from data/sp500_tickers.csv.
    Each row: ticker, company, sector
    Returns list of dicts, or a hardcoded default 50 if file not found.
    """
    path = Path(csv_path)
    if path.exists():
        with open(path, newline="") as f:
            return list(csv.DictReader(f))

    logger.warning(f"Ticker CSV not found at {csv_path}. Using default 50 S&P 500 tickers.")
    # Default top-50 by market cap — covers Bloomberg's most-watched instruments
    defaults = [
        ("AAPL", "Apple Inc", "Technology"),
        ("MSFT", "Microsoft Corp", "Technology"),
        ("NVDA", "NVIDIA Corp", "Technology"),
        ("AMZN", "Amazon.com Inc", "Consumer Discretionary"),
        ("GOOGL", "Alphabet Inc", "Communication Services"),
        ("META", "Meta Platforms", "Communication Services"),
        ("TSLA", "Tesla Inc", "Consumer Discretionary"),
        ("AVGO", "Broadcom Inc", "Technology"),
        ("JPM", "JPMorgan Chase", "Financials"),
        ("LLY", "Eli Lilly", "Health Care"),
        ("V", "Visa Inc", "Financials"),
        ("UNH", "UnitedHealth Group", "Health Care"),
        ("XOM", "Exxon Mobil", "Energy"),
        ("MA", "Mastercard Inc", "Financials"),
        ("JNJ", "Johnson & Johnson", "Health Care"),
        ("HD", "Home Depot", "Consumer Discretionary"),
        ("PG", "Procter & Gamble", "Consumer Staples"),
        ("COST", "Costco Wholesale", "Consumer Staples"),
        ("MRK", "Merck & Co", "Health Care"),
        ("ABBV", "AbbVie Inc", "Health Care"),
        ("CVX", "Chevron Corp", "Energy"),
        ("CRM", "Salesforce Inc", "Technology"),
        ("BAC", "Bank of America", "Financials"),
        ("NFLX", "Netflix Inc", "Communication Services"),
        ("AMD", "Advanced Micro Devices", "Technology"),
        ("KO", "Coca-Cola Co", "Consumer Staples"),
        ("PEP", "PepsiCo Inc", "Consumer Staples"),
        ("TMO", "Thermo Fisher Scientific", "Health Care"),
        ("WMT", "Walmart Inc", "Consumer Staples"),
        ("ACN", "Accenture PLC", "Technology"),
        ("MCD", "McDonald's Corp", "Consumer Discretionary"),
        ("CSCO", "Cisco Systems", "Technology"),
        ("ABT", "Abbott Laboratories", "Health Care"),
        ("GS", "Goldman Sachs", "Financials"),
        ("MS", "Morgan Stanley", "Financials"),
        ("NOW", "ServiceNow Inc", "Technology"),
        ("INTC", "Intel Corp", "Technology"),
        ("TXN", "Texas Instruments", "Technology"),
        ("QCOM", "Qualcomm Inc", "Technology"),
        ("AMGN", "Amgen Inc", "Health Care"),
        ("GE", "GE Aerospace", "Industrials"),
        ("RTX", "RTX Corp", "Industrials"),
        ("CAT", "Caterpillar Inc", "Industrials"),
        ("SPGI", "S&P Global", "Financials"),
        ("BLK", "BlackRock Inc", "Financials"),
        ("DE", "Deere & Co", "Industrials"),
        ("PFE", "Pfizer Inc", "Health Care"),
        ("T", "AT&T Inc", "Communication Services"),
        ("VZ", "Verizon Communications", "Communication Services"),
        ("USB", "U.S. Bancorp", "Financials"),
    ]
    return [{"ticker": t, "company": c, "sector": s} for t, c, s in defaults]


# ── Date parsing ─────────────────────────────────────────────────────────────

def _parse_rss_date(entry) -> int:
    """Extract publishedAt epoch ms from an RSS entry."""
    # feedparser populates published_parsed (struct_time UTC) when available
    if hasattr(entry, "published_parsed") and entry.published_parsed:
        return int(time.mktime(entry.published_parsed) * 1000)
    if hasattr(entry, "published") and entry.published:
        try:
            dt = parsedate_to_datetime(entry.published)
            return int(dt.timestamp() * 1000)
        except Exception:
            pass
    return int(datetime.now(timezone.utc).timestamp() * 1000)


# ── Yahoo Finance RSS ─────────────────────────────────────────────────────────

def _fetch_yahoo_ticker(ticker_info: dict) -> list[RawHeadlineEvent]:
    """Fetch Yahoo Finance RSS for one ticker. Called from thread pool."""
    ticker = ticker_info["ticker"]
    sector = ticker_info.get("sector", "")
    url = settings.yahoo_rss_url.format(ticker=ticker)

    try:
        feed = feedparser.parse(url)
    except Exception as exc:
        logger.warning(f"Yahoo RSS parse error for {ticker}: {exc}")
        return []

    if feed.bozo and not feed.entries:
        logger.debug(f"Yahoo RSS: empty or malformed feed for {ticker}")
        return []

    events = []
    for entry in feed.entries:
        headline = getattr(entry, "title", "").strip()
        link = getattr(entry, "link", "").strip()
        if not headline or not link:
            continue

        events.append(
            RawHeadlineEvent(
                headline=headline,
                url=link,
                source="yahoo",
                publishedAt=_parse_rss_date(entry),
                metadata={
                    "category": "market_news",
                    "language": "en",
                    "ticker": ticker,
                    "sector": sector,
                },
            )
        )

    return events


def fetch_yahoo_rss(tickers: list[dict]) -> Iterator[RawHeadlineEvent]:
    """
    Fetch Yahoo Finance RSS for all tickers concurrently.
    Uses a thread pool of size rss_thread_pool_size (default 10).
    """
    logger.info(f"Yahoo RSS: fetching {len(tickers)} tickers...")
    total = 0

    with ThreadPoolExecutor(max_workers=settings.rss_thread_pool_size) as executor:
        futures = {
            executor.submit(_fetch_yahoo_ticker, t): t["ticker"] for t in tickers
        }
        for future in as_completed(futures):
            ticker = futures[future]
            try:
                events = future.result()
                total += len(events)
                yield from events
            except Exception as exc:
                logger.warning(f"Yahoo RSS thread error for {ticker}: {exc}")

    logger.info(f"Yahoo RSS: {total} headlines fetched across {len(tickers)} tickers")


# ── Reuters RSS ──────────────────────────────────────────────────────────────

def fetch_reuters_rss() -> Iterator[RawHeadlineEvent]:
    """Fetch Reuters business + company news RSS feeds."""
    total = 0
    for feed_url in settings.reuters_rss_urls:
        try:
            feed = feedparser.parse(feed_url)
        except Exception as exc:
            logger.warning(f"Reuters RSS error ({feed_url}): {exc}")
            continue

        for entry in feed.entries:
            headline = getattr(entry, "title", "").strip()
            link = getattr(entry, "link", "").strip()
            if not headline or not link:
                continue

            total += 1
            yield RawHeadlineEvent(
                headline=headline,
                url=link,
                source="reuters",
                publishedAt=_parse_rss_date(entry),
                metadata={"category": "market_news", "language": "en"},
            )

    logger.info(f"Reuters RSS: {total} headlines fetched")
