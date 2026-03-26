"""
Ingestor configuration — all values read from environment variables with sensible defaults.
Override via .env file or docker-compose environment: section.
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # ── Kafka ─────────────────────────────────────────────────────────────────
    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_topic_raw_headlines: str = "raw.headlines"
    kafka_compression_type: str = "lz4"  # per spec: lz4 compressed

    # ── Redis ─────────────────────────────────────────────────────────────────
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0
    redis_dedup_ttl_seconds: int = 172_800  # 48 hours per spec

    # ── Ingestor schedule ─────────────────────────────────────────────────────
    edgar_poll_interval_seconds: int = 60
    rss_poll_interval_seconds: int = 60
    gnews_poll_interval_seconds: int = 120   # slower — free tier rate limits

    # ── SEC EDGAR ─────────────────────────────────────────────────────────────
    edgar_base_url: str = "https://efts.sec.gov/LATEST/search-index"
    edgar_forms: str = "8-K,6-K"            # material events + foreign private issuer equiv
    edgar_max_results: int = 40
    edgar_user_agent: str = "SentimentPulse sourav@example.com"  # EDGAR requires User-Agent

    # ── RSS sources ───────────────────────────────────────────────────────────
    yahoo_rss_url: str = "https://finance.yahoo.com/rss/headline?s={ticker}"
    reuters_rss_urls: list[str] = [
        "https://feeds.reuters.com/reuters/businessNews",
        "https://feeds.reuters.com/reuters/companyNews",
    ]
    rss_thread_pool_size: int = 10

    # ── GNews API ─────────────────────────────────────────────────────────────
    gnews_api_key: str = ""                  # leave empty to disable
    gnews_base_url: str = "https://gnews.io/api/v4/search"
    gnews_max_results: int = 10

    # ── Ticker list ───────────────────────────────────────────────────────────
    tickers_csv_path: str = "data/sp500_tickers.csv"


# Singleton — import and use settings everywhere
settings = Settings()
