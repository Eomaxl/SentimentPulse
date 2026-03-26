"""
Kafka producer for the classifier — writes to enriched.sentiment and sentiment.dlq.

Key per spec: enriched.sentiment is partitioned by tickerSymbol so all events
for AAPL land on the same partition, preserving ordering for drift detection.
"""

from __future__ import annotations

from loguru import logger

from classifier.config import settings
from classifier.schemas import DLQEvent, EnrichedSentimentEvent

try:
    from kafka import KafkaProducer
    _KAFKA_AVAILABLE = True
except ImportError:
    _KAFKA_AVAILABLE = False


class ClassifierProducer:
    def __init__(self) -> None:
        self._producer = None
        self._enriched_count = 0
        self._dlq_count = 0
        self._connect()

    def _connect(self) -> None:
        if not _KAFKA_AVAILABLE:
            logger.warning("kafka-python not installed. Producer disabled.")
            return
        try:
            self._producer = KafkaProducer(
                bootstrap_servers=settings.kafka_bootstrap_servers,
                compression_type=settings.kafka_compression_type,
                acks="all",
                retries=3,
                max_block_ms=5_000,
            )
            logger.info(f"Classifier producer connected to {settings.kafka_bootstrap_servers}")
        except Exception as exc:
            logger.warning(f"Kafka unavailable ({exc}). Events will be logged only.")

    def publish_enriched(self, event: EnrichedSentimentEvent) -> bool:
        if self._producer is None:
            logger.debug(f"[DRY-RUN ENRICHED] {event.ticker} | {event.sentiment} | {event.headline[:70]}")
            self._enriched_count += 1
            return False
        try:
            self._producer.send(
                topic=settings.kafka_topic_enriched,
                key=event.kafka_key(),
                value=event.kafka_value(),
            ).get(timeout=10)
            self._enriched_count += 1
            return True
        except Exception as exc:
            logger.error(f"Failed to publish enriched event: {exc}")
            return False

    def publish_dlq(self, event: DLQEvent) -> bool:
        if self._producer is None:
            logger.debug(f"[DRY-RUN DLQ] reason={event.errorReason} | id={event.originalEventId}")
            self._dlq_count += 1
            return False
        try:
            self._producer.send(
                topic=settings.kafka_topic_dlq,
                key=event.kafka_key(),
                value=event.kafka_value(),
            ).get(timeout=10)
            self._dlq_count += 1
            return True
        except Exception as exc:
            logger.error(f"Failed to publish DLQ event: {exc}")
            return False

    def flush(self) -> None:
        if self._producer:
            self._producer.flush()

    def close(self) -> None:
        if self._producer:
            self._producer.flush()
            self._producer.close()
        logger.info(f"Producer closed. Enriched={self._enriched_count}, DLQ={self._dlq_count}")

    @property
    def stats(self) -> dict:
        return {"enriched": self._enriched_count, "dlq": self._dlq_count}
