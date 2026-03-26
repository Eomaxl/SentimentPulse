"""
SentimentPulse Sentiment Classifier — entry point.

Consumes raw.headlines from Kafka in batches of up to 64 messages (or 5s timeout),
runs FinBERT inference on the batch, enriches with NER ticker extraction,
then produces to enriched.sentiment (or sentiment.dlq on validation failure).

Validation rules (per spec Section 3.5):
  - Empty or whitespace-only headline → DLQ (reason: empty_headline)
  - Non-ASCII-dominant text → DLQ (reason: non_english)
  - > 128 tokens after tokenisation → truncate and process normally (BERT truncates)

Run:
    python -m classifier.main
"""

from __future__ import annotations

import json
import signal
import sys
import time
from typing import Any

from loguru import logger

from classifier.config import settings
from classifier.metrics import (
    batch_size_hist,
    headlines_classified,
    headlines_dlq,
    inference_latency,
    start_metrics_server,
)
from classifier.model import FinBERTClassifier
from classifier.ner import TickerNER
from classifier.producer import ClassifierProducer
from classifier.schemas import DLQEvent, EnrichedSentimentEvent

try:
    from kafka import KafkaConsumer
    from kafka.errors import KafkaError
    _KAFKA_AVAILABLE = True
except ImportError:
    _KAFKA_AVAILABLE = False


# ── Validation ────────────────────────────────────────────────────────────────

def _is_empty(text: str) -> bool:
    return not text or not text.strip()


def _is_non_english(text: str) -> bool:
    """
    Heuristic: if fewer than 60% of characters are ASCII printable,
    classify as non-English and route to DLQ.
    This catches CJK, Arabic, Cyrillic headlines without a langdetect dep.
    """
    if not text:
        return True
    ascii_chars = sum(1 for c in text if ord(c) < 128)
    return (ascii_chars / len(text)) < 0.60


# ── Batch processing ──────────────────────────────────────────────────────────

def _process_batch(
    messages: list[dict[str, Any]],
    classifier: FinBERTClassifier,
    ner: TickerNER,
    producer: ClassifierProducer,
) -> None:
    """
    Validate, classify, enrich, and produce one batch of raw headline messages.
    """
    valid_msgs: list[dict] = []
    valid_texts: list[str] = []

    for msg in messages:
        headline = msg.get("headline", "")
        event_id = msg.get("eventId", "")

        if _is_empty(headline):
            dlq = DLQEvent(
                originalEventId=event_id,
                originalPayload=msg,
                errorReason="empty_headline",
            )
            producer.publish_dlq(dlq)
            headlines_dlq.labels(reason="empty_headline").inc()
            logger.debug(f"DLQ (empty_headline): eventId={event_id}")
            continue

        if _is_non_english(headline):
            dlq = DLQEvent(
                originalEventId=event_id,
                originalPayload=msg,
                errorReason="non_english",
            )
            producer.publish_dlq(dlq)
            headlines_dlq.labels(reason="non_english").inc()
            logger.debug(f"DLQ (non_english): {headline[:60]}")
            continue

        valid_msgs.append(msg)
        valid_texts.append(headline)

    if not valid_texts:
        return

    batch_size_hist.observe(len(valid_texts))

    # ── Inference ─────────────────────────────────────────────────────────────
    t0 = time.perf_counter()
    try:
        inference_results = classifier.infer_batch(valid_texts)
    except Exception as exc:
        logger.error(f"Inference failed for batch of {len(valid_texts)}: {exc}")
        for msg in valid_msgs:
            dlq = DLQEvent(
                originalEventId=msg.get("eventId", ""),
                originalPayload=msg,
                errorReason="processing_error",
            )
            producer.publish_dlq(dlq)
            headlines_dlq.labels(reason="processing_error").inc()
        return
    elapsed = time.perf_counter() - t0
    inference_latency.observe(elapsed)

    # ── NER ───────────────────────────────────────────────────────────────────
    ner_results = ner.extract_batch(valid_texts)

    # ── Produce enriched events ───────────────────────────────────────────────
    for msg, inf, ner_res in zip(valid_msgs, inference_results, ner_results):
        enriched = EnrichedSentimentEvent(
            rawEventId=msg.get("eventId", ""),
            headline=msg.get("headline", ""),
            source=msg.get("source", "unknown"),
            publishedAt=msg.get("publishedAt", 0),
            sentiment=inf.sentiment,
            sentimentScore=inf.sentiment_score,
            scores=inf.scores,
            ticker=ner_res.ticker,
            company=ner_res.company,
            sector=ner_res.sector,
            modelVersion=classifier.model_version,
        )
        producer.publish_enriched(enriched)
        headlines_classified.labels(
            sentiment=inf.sentiment,
            source=msg.get("source", "unknown"),
        ).inc()

    logger.info(
        f"Batch processed: {len(valid_texts)} classified in {elapsed:.3f}s "
        f"({len(valid_texts)/elapsed:.0f} docs/s) | "
        f"stats={producer.stats}"
    )


# ── Consumer loop ─────────────────────────────────────────────────────────────

def _run_consumer(
    classifier: FinBERTClassifier,
    ner: TickerNER,
    producer: ClassifierProducer,
) -> None:
    if not _KAFKA_AVAILABLE:
        logger.error("kafka-python not installed. Cannot start consumer.")
        return

    consumer = KafkaConsumer(
        settings.kafka_topic_raw_headlines,
        bootstrap_servers=settings.kafka_bootstrap_servers,
        group_id=settings.kafka_consumer_group,
        auto_offset_reset=settings.kafka_auto_offset_reset,
        enable_auto_commit=True,
        value_deserializer=lambda b: json.loads(b.decode("utf-8")),
        # Short poll timeout so we can flush partial batches on the 5s timer
        consumer_timeout_ms=int(settings.batch_timeout_seconds * 1000),
        max_poll_records=settings.batch_size,
        fetch_max_bytes=5_242_880,   # 5 MB per fetch
    )
    logger.info(
        f"Consumer listening on '{settings.kafka_topic_raw_headlines}' "
        f"(group={settings.kafka_consumer_group}, "
        f"batch={settings.batch_size}, timeout={settings.batch_timeout_seconds}s)"
    )

    buffer: list[dict] = []
    last_flush = time.monotonic()

    try:
        while True:
            # Poll returns up to max_poll_records messages, or times out
            records = consumer.poll(timeout_ms=int(settings.batch_timeout_seconds * 1000))

            for tp, msgs in records.items():
                for msg in msgs:
                    buffer.append(msg.value)

            now = time.monotonic()
            time_since_flush = now - last_flush
            should_flush = (
                len(buffer) >= settings.batch_size
                or (buffer and time_since_flush >= settings.batch_timeout_seconds)
            )

            if should_flush:
                _process_batch(buffer, classifier, ner, producer)
                buffer.clear()
                last_flush = time.monotonic()

    except Exception as exc:
        logger.exception(f"Consumer loop error: {exc}")
    finally:
        consumer.close()
        logger.info("Kafka consumer closed")


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    logger.info("SentimentPulse Classifier starting...")
    logger.info(f"  Kafka:  {settings.kafka_bootstrap_servers}")
    logger.info(f"  Model:  {settings.model_dir}")

    start_metrics_server()

    # Model load failure raises and crashes the process — intentional per spec
    classifier = FinBERTClassifier()
    ner = TickerNER()
    producer = ClassifierProducer()

    def _shutdown(signum, frame):
        logger.info(f"Signal {signum} received — shutting down...")
        producer.close()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    try:
        _run_consumer(classifier, ner, producer)
    finally:
        producer.close()
        logger.info("Classifier stopped.")


if __name__ == "__main__":
    main()
