"""
SentimentPulse Persistence Worker — entry point.

Consumes enriched.sentiment from Kafka, batches up to 100 events,
then for each batch:
  1. Upsert to sentiment_events TimescaleDB hypertable
  2. HSET sentiment:{ticker} in Redis
  3. PUBLISH sentiment.updates.{ticker} for WebSocket clients
  4. Update rolling z-score in sentiment:drift:{ticker}

Run:
    python -m persistence.main
"""

from __future__ import annotations

import json
import signal
import sys
import time
from typing import Any

from loguru import logger

from persistence.config import settings
from persistence.drift import DriftTracker
from persistence.redis_writer import RedisWriter
from persistence.timescaledb import TimescaleDBWriter

try:
    from kafka import KafkaConsumer
    _KAFKA_AVAILABLE = True
except ImportError:
    _KAFKA_AVAILABLE = False


def _process_batch(
    events: list[dict[str, Any]],
    db: TimescaleDBWriter,
    redis: RedisWriter,
    drift: DriftTracker,
) -> None:
    if not events:
        return

    # 1. Batch upsert to TimescaleDB
    inserted = db.insert_batch(events)

    # 2. Redis HSET + PUBLISH + drift update
    for event in events:
        redis.write_event(event)
        ticker = event.get("ticker", "UNKNOWN")
        if ticker != "UNKNOWN":
            score = float(event.get("sentimentScore", 0.0))
            drift.update(ticker, score)

    logger.info(
        f"Batch persisted: {len(events)} events "
        f"(db_rows={inserted}, redis=ok)"
    )


def _run(db: TimescaleDBWriter, redis: RedisWriter, drift: DriftTracker) -> None:
    if not _KAFKA_AVAILABLE:
        logger.error("kafka-python not installed. Cannot start consumer.")
        return

    consumer = KafkaConsumer(
        settings.kafka_topic_enriched,
        bootstrap_servers=settings.kafka_bootstrap_servers,
        group_id=settings.kafka_consumer_group,
        auto_offset_reset=settings.kafka_auto_offset_reset,
        enable_auto_commit=True,
        value_deserializer=lambda b: json.loads(b.decode("utf-8")),
        max_poll_records=settings.batch_size,
        consumer_timeout_ms=int(settings.batch_timeout_seconds * 1000),
    )
    logger.info(
        f"Persistence worker listening on '{settings.kafka_topic_enriched}' "
        f"(group={settings.kafka_consumer_group}, batch={settings.batch_size})"
    )

    buffer: list[dict] = []
    last_flush = time.monotonic()

    try:
        while True:
            records = consumer.poll(timeout_ms=int(settings.batch_timeout_seconds * 1000))
            for _tp, msgs in records.items():
                for msg in msgs:
                    buffer.append(msg.value)

            elapsed = time.monotonic() - last_flush
            if len(buffer) >= settings.batch_size or (buffer and elapsed >= settings.batch_timeout_seconds):
                _process_batch(buffer, db, redis, drift)
                buffer.clear()
                last_flush = time.monotonic()

    except Exception as exc:
        logger.exception(f"Persistence consumer error: {exc}")
    finally:
        consumer.close()


def main() -> None:
    logger.info("SentimentPulse Persistence Worker starting...")
    logger.info(f"  Kafka:  {settings.kafka_bootstrap_servers}")
    logger.info(f"  DB:     {settings.database_url}")
    logger.info(f"  Redis:  {settings.redis_host}:{settings.redis_port}")

    db = TimescaleDBWriter()
    redis = RedisWriter()
    drift = DriftTracker(redis.client)

    def _shutdown(signum, frame):
        logger.info(f"Signal {signum} — shutting down...")
        db.close()
        redis.close()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    try:
        _run(db, redis, drift)
    finally:
        db.close()
        redis.close()
        logger.info("Persistence worker stopped.")


if __name__ == "__main__":
    main()
