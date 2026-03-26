"""
SentimentPulse News Ingestor — entry point.

Runs three APScheduler jobs, staggered by source to avoid hitting multiple
external APIs simultaneously:

  t+0s   SEC EDGAR  — every 60s
  t+20s  Yahoo RSS  — every 60s
  t+40s  Reuters RSS — every 60s
  t+0s   GNews      — every 120s (only if API key configured)

Each job:
  1. Fetches headlines from the source
  2. Deduplicates by URL via Redis (in-process fallback)
  3. Publishes new events to Kafka raw.headlines

Run:
    python -m ingestor.main
or via Docker:
    docker compose up sentiment-ingestor
"""

from __future__ import annotations

import signal
import sys
import time

from apscheduler.schedulers.background import BackgroundScheduler
from loguru import logger

from ingestor.config import settings
from ingestor.dedup import Deduplicator
from ingestor.producer import HeadlineProducer
from ingestor.sources.edgar import fetch_filings
from ingestor.sources.gnews import fetch_gnews
from ingestor.sources.rss import fetch_reuters_rss, fetch_yahoo_rss, load_tickers

# ── Shared state (singletons reused across scheduler invocations) ─────────────
_dedup: Deduplicator | None = None
_producer: HeadlineProducer | None = None
_tickers: list[dict] = []


def _ingest(source_name: str, events_iter) -> tuple[int, int]:
    """
    Consume an iterator of RawHeadlineEvents, dedup, and produce to Kafka.
    Returns (new_count, duplicate_count).
    """
    new_count = dupe_count = 0
    for event in events_iter:
        if _dedup.check_and_mark(event.url):
            _producer.publish(event)
            new_count += 1
        else:
            dupe_count += 1
    if new_count or dupe_count:
        logger.info(
            f"{source_name}: +{new_count} new, {dupe_count} dupes "
            f"[dedup={_dedup.backend}, "
            f"kafka published={_producer.stats['published']}]"
        )
    return new_count, dupe_count


def job_edgar():
    """Poll SEC EDGAR for today's 8-K/6-K filings."""
    try:
        _ingest("EDGAR", fetch_filings(query="earnings"))
    except Exception as exc:
        logger.exception(f"EDGAR job failed: {exc}")


def job_yahoo_rss():
    """Poll Yahoo Finance RSS for all configured tickers."""
    try:
        _ingest("Yahoo", fetch_yahoo_rss(_tickers))
    except Exception as exc:
        logger.exception(f"Yahoo RSS job failed: {exc}")


def job_reuters_rss():
    """Poll Reuters RSS feeds."""
    try:
        _ingest("Reuters", fetch_reuters_rss())
    except Exception as exc:
        logger.exception(f"Reuters RSS job failed: {exc}")


def job_gnews():
    """Poll GNews API (only runs if GNEWS_API_KEY is set)."""
    try:
        _ingest("GNews", fetch_gnews())
    except Exception as exc:
        logger.exception(f"GNews job failed: {exc}")


def _build_scheduler() -> BackgroundScheduler:
    scheduler = BackgroundScheduler()

    # Stagger start times to avoid simultaneous outbound requests
    scheduler.add_job(
        job_edgar,
        "interval",
        seconds=settings.edgar_poll_interval_seconds,
        id="edgar",
        max_instances=1,
        misfire_grace_time=30,
        next_run_time=_now_plus(0),
    )
    scheduler.add_job(
        job_yahoo_rss,
        "interval",
        seconds=settings.rss_poll_interval_seconds,
        id="yahoo_rss",
        max_instances=1,
        misfire_grace_time=30,
        next_run_time=_now_plus(20),
    )
    scheduler.add_job(
        job_reuters_rss,
        "interval",
        seconds=settings.rss_poll_interval_seconds,
        id="reuters_rss",
        max_instances=1,
        misfire_grace_time=30,
        next_run_time=_now_plus(40),
    )
    scheduler.add_job(
        job_gnews,
        "interval",
        seconds=settings.gnews_poll_interval_seconds,
        id="gnews",
        max_instances=1,
        misfire_grace_time=60,
        next_run_time=_now_plus(0),
    )
    return scheduler


def _now_plus(seconds: float):
    from datetime import datetime, timezone, timedelta
    return datetime.now(timezone.utc) + timedelta(seconds=seconds)


def main():
    global _dedup, _producer, _tickers

    logger.info("SentimentPulse News Ingestor starting...")
    logger.info(f"  Kafka:  {settings.kafka_bootstrap_servers}")
    logger.info(f"  Topic:  {settings.kafka_topic_raw_headlines}")
    logger.info(f"  Redis:  {settings.redis_host}:{settings.redis_port}")

    _dedup = Deduplicator()
    _producer = HeadlineProducer()
    _tickers = load_tickers(settings.tickers_csv_path)

    logger.info(f"  Tickers: {len(_tickers)} loaded (dedup backend: {_dedup.backend})")

    scheduler = _build_scheduler()
    scheduler.start()
    logger.info("Scheduler started. Jobs: EDGAR, Yahoo RSS, Reuters RSS, GNews")

    # Handle SIGINT / SIGTERM for clean Docker shutdown
    def _shutdown(signum, frame):
        logger.info(f"Signal {signum} received — shutting down...")
        scheduler.shutdown(wait=False)
        _producer.close()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    # Block main thread
    try:
        while True:
            time.sleep(10)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        scheduler.shutdown(wait=False)
        _producer.close()
        logger.info("Ingestor stopped.")


if __name__ == "__main__":
    main()
