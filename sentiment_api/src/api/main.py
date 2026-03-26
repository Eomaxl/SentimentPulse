"""
SentimentPulse Sentiment API — FastAPI application.

Port 8081 (avoids conflict with FinStream API on 8080 — per spec Section 6 Phase 4).

Endpoints:
  GET  /v1/sentiment/{ticker}/latest       — Redis HGETALL
  GET  /v1/sentiment/{ticker}/history      — TimescaleDB continuous aggregate
  GET  /v1/sentiment/sector/{sector}       — sector aggregation
  GET  /v1/sentiment/drift-alerts          — z-score alerts
  GET  /v1/sentiment/health                — liveness
  WS   /v1/sentiment/stream/{ticker}       — Redis pub/sub live stream

Run:
    uvicorn api.main:app --host 0.0.0.0 --port 8081 --reload
"""

from __future__ import annotations

from contextlib import asynccontextmanager

import redis.asyncio as aioredis
from fastapi import FastAPI, WebSocket
from loguru import logger

from api.config import settings
from api.routers.sentiment import router as sentiment_router
from api.websocket import sentiment_stream

try:
    import asyncpg
    _ASYNCPG_AVAILABLE = True
except ImportError:
    _ASYNCPG_AVAILABLE = False


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Startup ───────────────────────────────────────────────────────────────
    logger.info("SentimentPulse API starting...")

    # TimescaleDB connection pool
    if _ASYNCPG_AVAILABLE:
        try:
            app.state.db = await asyncpg.create_pool(
                settings.database_url,
                min_size=2,
                max_size=10,
                command_timeout=30,
            )
            logger.info(f"asyncpg pool connected: {settings.database_url}")
        except Exception as exc:
            logger.warning(f"DB unavailable at startup ({exc}). Endpoints will return 503.")
            app.state.db = _NullPool()
    else:
        logger.warning("asyncpg not installed. DB endpoints disabled.")
        app.state.db = _NullPool()

    # Redis async client
    try:
        app.state.redis = aioredis.Redis(
            host=settings.redis_host,
            port=settings.redis_port,
            db=settings.redis_db,
            decode_responses=True,
        )
        await app.state.redis.ping()
        logger.info(f"Redis connected: {settings.redis_host}:{settings.redis_port}")
    except Exception as exc:
        logger.warning(f"Redis unavailable at startup ({exc}).")
        app.state.redis = _NullRedis()

    logger.info("API ready.")
    yield

    # ── Shutdown ──────────────────────────────────────────────────────────────
    if hasattr(app.state.db, "close"):
        await app.state.db.close()
    if hasattr(app.state.redis, "aclose"):
        await app.state.redis.aclose()
    logger.info("API stopped.")


app = FastAPI(
    title="SentimentPulse API",
    description=(
        "Real-time financial news sentiment — "
        "mirrors Bloomberg BQuant Textual Analytics interface"
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(sentiment_router)


@app.websocket("/v1/sentiment/stream/{ticker}")
async def ws_sentiment_stream(ticker: str, websocket: WebSocket):
    await sentiment_stream(ticker, websocket, app.state.redis)


# ── Null objects for graceful degradation ─────────────────────────────────────

class _NullPool:
    """Stand-in when asyncpg is unavailable — routes raise 503."""
    async def fetch(self, *a, **kw):
        raise RuntimeError("Database not connected")
    async def fetchval(self, *a, **kw):
        raise RuntimeError("Database not connected")
    async def fetchrow(self, *a, **kw):
        raise RuntimeError("Database not connected")
    async def close(self):
        pass


class _NullRedis:
    """Stand-in when Redis is unavailable."""
    async def hgetall(self, *a, **kw): return {}
    async def get(self, *a, **kw): return None
    async def scan(self, *a, **kw): return (0, [])
    async def ping(self): raise RuntimeError("Redis not connected")
    async def aclose(self): pass
    def pubsub(self): raise RuntimeError("Redis not connected")
