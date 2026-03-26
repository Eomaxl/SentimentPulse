"""
TimescaleDB persistence via psycopg2.

Spec (Phase 4):
  Consume from enriched.sentiment, batch 100 rows,
  INSERT INTO sentiment_events WITH ON CONFLICT DO UPDATE.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from loguru import logger

try:
    import psycopg2
    import psycopg2.extras
    _PG_AVAILABLE = True
except ImportError:
    _PG_AVAILABLE = False

from persistence.config import settings

# SQL for upsert — conflict key is (time, ticker, source)
_UPSERT_SQL = """
INSERT INTO sentiment_events (
    time, ticker, company, sector, source, headline,
    sentiment, sentiment_score,
    prob_positive, prob_negative, prob_neutral,
    model_version, processed_at
) VALUES %s
ON CONFLICT (time, ticker, source) DO UPDATE SET
    sentiment       = EXCLUDED.sentiment,
    sentiment_score = EXCLUDED.sentiment_score,
    prob_positive   = EXCLUDED.prob_positive,
    prob_negative   = EXCLUDED.prob_negative,
    prob_neutral    = EXCLUDED.prob_neutral,
    headline        = EXCLUDED.headline,
    processed_at    = EXCLUDED.processed_at;
"""


def _epoch_ms_to_ts(epoch_ms: int) -> datetime:
    return datetime.fromtimestamp(epoch_ms / 1000, tz=timezone.utc)


def _event_to_row(event: dict[str, Any]) -> tuple:
    scores = event.get("scores", {})
    return (
        _epoch_ms_to_ts(event["publishedAt"]),
        event.get("ticker", "UNKNOWN"),
        event.get("company", ""),
        event.get("sector", ""),
        event.get("source", "unknown"),
        event.get("headline", ""),
        event.get("sentiment", "neutral"),
        float(event.get("sentimentScore", 0.0)),
        float(scores.get("positive", 0.0)),
        float(scores.get("negative", 0.0)),
        float(scores.get("neutral", 0.0)),
        event.get("modelVersion", ""),
        _epoch_ms_to_ts(event.get("processedAt", event["publishedAt"])),
    )


class TimescaleDBWriter:
    def __init__(self) -> None:
        self._conn = None
        self._connect()

    def _connect(self) -> None:
        if not _PG_AVAILABLE:
            logger.warning("psycopg2 not installed. DB writes disabled.")
            return
        try:
            self._conn = psycopg2.connect(settings.database_url)
            self._conn.autocommit = False
            logger.info(f"TimescaleDB connected: {settings.database_url}")
        except Exception as exc:
            logger.warning(f"TimescaleDB unavailable ({exc}). Writes will be logged only.")
            self._conn = None

    def insert_batch(self, events: list[dict[str, Any]]) -> int:
        """
        Batch-upsert events into sentiment_events.
        Returns number of rows affected.
        """
        if not events:
            return 0

        rows = [_event_to_row(e) for e in events]

        if self._conn is None:
            logger.debug(f"[DRY-RUN DB] Would insert {len(rows)} rows")
            return 0

        try:
            with self._conn.cursor() as cur:
                psycopg2.extras.execute_values(cur, _UPSERT_SQL, rows, page_size=100)
            self._conn.commit()
            logger.debug(f"TimescaleDB: upserted {len(rows)} rows")
            return len(rows)
        except Exception as exc:
            self._conn.rollback()
            logger.error(f"TimescaleDB insert failed ({exc}). Rolling back.")
            # Attempt reconnect for next batch
            try:
                self._connect()
            except Exception:
                pass
            return 0

    def close(self) -> None:
        if self._conn:
            self._conn.close()
