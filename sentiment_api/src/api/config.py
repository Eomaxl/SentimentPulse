from __future__ import annotations
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql://postgres:postgres@localhost:5432/sentimentpulse"
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0

    # History default window
    history_default_hours: int = 24

    # Rate limiting (enforced via slowapi or middleware if added)
    rate_limit_per_second: int = 100


settings = Settings()
