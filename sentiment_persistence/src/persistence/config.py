from __future__ import annotations
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # ── Kafka ─────────────────────────────────────────────────────────────────
    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_consumer_group: str = "sentiment-persistence"
    kafka_topic_enriched: str = "enriched.sentiment"
    kafka_auto_offset_reset: str = "earliest"

    # ── Batching ──────────────────────────────────────────────────────────────
    batch_size: int = 100           # per spec: "batch 100 rows"
    batch_timeout_seconds: float = 5.0

    # ── TimescaleDB ───────────────────────────────────────────────────────────
    database_url: str = "postgresql://postgres:postgres@localhost:5432/sentimentpulse"

    # ── Redis ─────────────────────────────────────────────────────────────────
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0

    # ── Drift z-score ─────────────────────────────────────────────────────────
    # Number of historical hourly scores to keep per ticker for z-score calc
    # 720 = 30 days × 24 hours
    drift_window_size: int = 720
    drift_alert_threshold: float = 2.0


settings = Settings()
