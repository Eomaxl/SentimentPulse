"""
Prometheus metrics for the Sentiment Classifier.

Spec: headlines_classified_total labelled by sentiment and source.
Exposed on HTTP port 8000 via prometheus_client.start_http_server().
"""

from __future__ import annotations

from prometheus_client import Counter, Histogram, start_http_server
from loguru import logger

from classifier.config import settings

# ── Counters ──────────────────────────────────────────────────────────────────

headlines_classified = Counter(
    "headlines_classified_total",
    "Total headlines successfully classified",
    ["sentiment", "source"],
)

headlines_dlq = Counter(
    "headlines_dlq_total",
    "Total headlines routed to DLQ",
    ["reason"],
)

# ── Histograms ────────────────────────────────────────────────────────────────

inference_latency = Histogram(
    "inference_latency_seconds",
    "FinBERT batch inference wall-clock time",
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0],
)

batch_size_hist = Histogram(
    "classifier_batch_size",
    "Number of headlines per inference batch",
    buckets=[1, 4, 8, 16, 32, 48, 64],
)

kafka_consumer_lag = Counter(
    "kafka_consumer_lag_total",
    "Cumulative Kafka consumer lag (messages behind)",
)


def start_metrics_server() -> None:
    try:
        start_http_server(settings.prometheus_port)
        logger.info(f"Prometheus metrics available at :{settings.prometheus_port}/metrics")
    except OSError as exc:
        logger.warning(f"Could not start Prometheus HTTP server: {exc}")
