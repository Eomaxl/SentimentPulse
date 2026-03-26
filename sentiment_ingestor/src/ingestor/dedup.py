"""
Redis-based URL deduplication.

Per spec (Section 6 / Phase 2):
  - Key: seen_urls (Redis SET)
  - TTL: 48 hours (reset on each new URL added)
  - Before producing: SISMEMBER seen_urls url → skip if present
  - After deciding to produce: SADD seen_urls url

Implementation uses a pipeline for the check+add to minimise round trips.
Falls back to an in-process set if Redis is unavailable, so the ingestor
degrades gracefully during infrastructure startup.
"""

from __future__ import annotations

import redis as redis_lib
from loguru import logger

from ingestor.config import settings

REDIS_KEY = "sentimentpulse:seen_urls"


class Deduplicator:
    def __init__(self) -> None:
        self._redis: redis_lib.Redis | None = None
        self._fallback: set[str] = set()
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
            logger.info(
                "Deduplicator connected to Redis at "
                f"{settings.redis_host}:{settings.redis_port}"
            )
        except Exception as exc:
            logger.warning(
                f"Redis unavailable ({exc}). Using in-process dedup fallback. "
                "Duplicate suppression will not survive restarts."
            )
            self._redis = None

    def is_seen(self, url: str) -> bool:
        """Return True if url was already processed (should skip)."""
        if self._redis is not None:
            try:
                return bool(self._redis.sismember(REDIS_KEY, url))
            except Exception as exc:
                logger.warning(f"Redis read failed ({exc}); falling back to in-process set")
                self._redis = None
        return url in self._fallback

    def mark_seen(self, url: str) -> None:
        """Record url as seen. Resets TTL on the whole set."""
        if self._redis is not None:
            try:
                pipe = self._redis.pipeline()
                pipe.sadd(REDIS_KEY, url)
                pipe.expire(REDIS_KEY, settings.redis_dedup_ttl_seconds)
                pipe.execute()
                return
            except Exception as exc:
                logger.warning(f"Redis write failed ({exc}); falling back to in-process set")
                self._redis = None
        self._fallback.add(url)

    def check_and_mark(self, url: str) -> bool:
        """
        Atomic check-and-mark: returns True if url is NEW (should produce),
        False if already seen (should skip).

        Uses a Lua script on Redis for true atomicity; falls back to
        sequential SISMEMBER + SADD which is fine for single-process ingestor.
        """
        if self._redis is not None:
            try:
                # Lua script: return 1 if new (added), 0 if already present
                script = """
                    local existed = redis.call('SISMEMBER', KEYS[1], ARGV[1])
                    if existed == 0 then
                        redis.call('SADD', KEYS[1], ARGV[1])
                        redis.call('EXPIRE', KEYS[1], ARGV[2])
                        return 1
                    end
                    return 0
                """
                result = self._redis.eval(
                    script, 1, REDIS_KEY, url, settings.redis_dedup_ttl_seconds
                )
                return bool(result)
            except Exception as exc:
                logger.warning(f"Redis eval failed ({exc}); falling back to in-process set")
                self._redis = None

        if url in self._fallback:
            return False
        self._fallback.add(url)
        return True

    @property
    def backend(self) -> str:
        return "redis" if self._redis is not None else "in-process"
