"""
Kafka producer wrapper.

Per spec:
  - Topic: raw.headlines
  - Key:   source name (bytes)
  - Value: JSON (bytes)
  - Compression: lz4
  - Falls back gracefully if Kafka is unavailable (logs + counts dropped messages)
"""

from __future__ import annotations

from loguru import logger

from ingestor.config import settings
from ingestor.schemas import RawHeadlineEvent

try:
    from kafka import KafkaProducer
    from kafka.errors import KafkaError
    _KAFKA_AVAILABLE = True
except ImportError:
    _KAFKA_AVAILABLE = False


class HeadlineProducer:
    def __init__(self) -> None:
        self._producer: "KafkaProducer | None" = None
        self._dropped = 0
        self._published = 0
        self._connect()

    def _connect(self) -> None:
        if not _KAFKA_AVAILABLE:
            logger.warning("kafka-python not installed. Producer disabled.")
            return
        try:
            self._producer = KafkaProducer(
                bootstrap_servers=settings.kafka_bootstrap_servers,
                compression_type=settings.kafka_compression_type,
                acks="all",                      # wait for leader + replicas
                retries=3,
                max_block_ms=5_000,              # don't block main loop > 5s
                value_serializer=None,           # we handle serialisation ourselves
                key_serializer=None,
            )
            logger.info(
                f"Kafka producer connected to {settings.kafka_bootstrap_servers}"
            )
        except Exception as exc:
            logger.warning(
                f"Kafka unavailable ({exc}). Events will be logged but not produced. "
                "Start Kafka to enable production."
            )
            self._producer = None

    def publish(self, event: RawHeadlineEvent) -> bool:
        """
        Publish a RawHeadlineEvent to raw.headlines.
        Returns True on success, False if Kafka is unavailable.
        """
        if self._producer is None:
            logger.debug(f"[DROPPED] {event.source} | {event.headline[:80]}")
            self._dropped += 1
            return False

        try:
            future = self._producer.send(
                topic=settings.kafka_topic_raw_headlines,
                key=event.kafka_key(),
                value=event.kafka_value(),
            )
            future.get(timeout=10)          # block briefly to catch send errors
            self._published += 1
            logger.debug(f"[PUBLISHED] {event.source} | {event.headline[:80]}")
            return True
        except Exception as exc:
            logger.error(f"Kafka send failed ({exc}): {event.headline[:80]}")
            self._dropped += 1
            return False

    def flush(self) -> None:
        if self._producer:
            self._producer.flush()

    def close(self) -> None:
        if self._producer:
            self._producer.flush()
            self._producer.close()
            logger.info(
                f"Producer closed. Published={self._published}, Dropped={self._dropped}"
            )

    @property
    def stats(self) -> dict:
        return {"published": self._published, "dropped": self._dropped}
