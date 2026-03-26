from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # ── Kafka ─────────────────────────────────────────────────────────────────
    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_consumer_group: str = "sentiment-classifier"
    kafka_topic_raw_headlines: str = "raw.headlines"
    kafka_topic_enriched: str = "enriched.sentiment"
    kafka_topic_dlq: str = "sentiment.dlq"
    kafka_compression_type: str = "lz4"
    kafka_auto_offset_reset: str = "earliest"

    # ── Batch inference ───────────────────────────────────────────────────────
    batch_size: int = 64           # max messages per inference pass
    batch_timeout_seconds: float = 5.0   # flush after this many seconds even if batch not full
    max_token_length: int = 128    # BERT max — truncate anything longer

    # ── Model ─────────────────────────────────────────────────────────────────
    model_dir: str = "models/finbert-finetuned"   # local fine-tuned model
    model_fallback: str = "ProsusAI/finbert"      # zero-shot fallback
    model_version: str = "finbert-finetuned-v1.0"

    # ── NER ───────────────────────────────────────────────────────────────────
    sp500_patterns_path: str = "data/sp500_patterns.jsonl"
    sp500_tickers_csv: str = "data/sp500_tickers.csv"

    # ── Prometheus ────────────────────────────────────────────────────────────
    prometheus_port: int = 8000


settings = Settings()
