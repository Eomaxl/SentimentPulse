"""
Redis writer — HSET sentinel:{ticker} and PUBLISH sentiment.updates.{ticker}.

Spec (Section 4.3):
  sentiment:{ticker}         HASH  — sentimentScore, sentiment, probPositive,
                                     probNegative, probNeutral, headline,
                                     publishedAt, articleCount1h, modelVersion
  sentiment.updates.{ticker} Pub/Sub channel — full enriched event JSON
"""

from __future__ import annotations

import json
from typing import Any

import redis as redis_lib
from loguru import logger

from persistence.config import settings


class RedisWriter:
    def __init__(self) -> None:
        self._redis: redis_lib.Redis | None = None
        self._connect()

    def _connect(self) -> None:
        try:
            self._redis = redis_lib.Redis(
                host=settings.redis_host,
                port=settings.redis_port,
                db=settings.redis_db,
                socket_connect_timeout=2,
                decode_responses=True,
            )
            self._redis.ping()
            logger.info(f"Redis writer connected: {settings.redis_host}:{settings.redis_port}")
        except Exception as exc:
            logger.warning(f"Redis unavailable ({exc}). Writes will be logged only.")
            self._redis = None

    def write_event(self, event: dict[str, Any]) -> bool:
        """
        HSET sentiment:{ticker} + PUBLISH sentiment.updates.{ticker}.
        Returns True on success.
        """
        if self._redis is None:
            logger.debug(f"[DRY-RUN REDIS] {event.get('ticker')} | {event.get('sentiment')}")
            return False

        ticker = event.get("ticker", "UNKNOWN")
        scores = event.get("scores", {})

        hash_key = f"sentiment:{ticker}"
        channel = f"sentiment.updates.{ticker}"

        try:
            pipe = self._redis.pipeline()

            # HSET — latest snapshot for /latest endpoint
            pipe.hset(hash_key, mapping={
                "sentimentScore":  str(event.get("sentimentScore", 0.0)),
                "sentiment":       event.get("sentiment", "neutral"),
                "probPositive":    str(scores.get("positive", 0.0)),
                "probNegative":    str(scores.get("negative", 0.0)),
                "probNeutral":     str(scores.get("neutral", 0.0)),
                "headline":        event.get("headline", ""),
                "publishedAt":     str(event.get("publishedAt", 0)),
                "modelVersion":    event.get("modelVersion", ""),
                "ticker":          ticker,
                "company":         event.get("company", ""),
                "sector":          event.get("sector", ""),
            })

            # PUBLISH — live updates for WebSocket stream
            pipe.publish(channel, json.dumps(event))

            pipe.execute()
            return True

        except Exception as exc:
            logger.error(f"Redis write failed for {ticker}: {exc}")
            try:
                self._connect()
            except Exception:
                pass
            return False

    @property
    def client(self) -> redis_lib.Redis | None:
        return self._redis

    def close(self) -> None:
        if self._redis:
            self._redis.close()
