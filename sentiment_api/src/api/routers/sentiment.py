"""
REST endpoints for the Sentiment API (spec Section 5.1).

GET /v1/sentiment/{ticker}/latest     — Redis HGETALL, sub-5ms
GET /v1/sentiment/{ticker}/history    — TimescaleDB continuous aggregate
GET /v1/sentiment/sector/{sector}     — sector aggregation, last 24h
GET /v1/sentiment/drift-alerts        — Redis SCAN + z-score filter
GET /v1/health                        — liveness check
"""

from __future__ import annotations

import json
from datetime import datetime, timezone, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from api.dependencies import get_db, get_redis
from api.schemas import (
    DriftAlert,
    HealthResponse,
    HistoryBucket,
    LatestSentimentResponse,
    SectorSentimentItem,
)

router = APIRouter(prefix="/v1/sentiment")


# ── /latest ───────────────────────────────────────────────────────────────────

@router.get("/{ticker}/latest", response_model=LatestSentimentResponse)
async def get_latest(ticker: str, redis=Depends(get_redis)):
    """
    Returns the latest sentiment snapshot for a ticker from Redis.
    Sub-5ms response time (single HGETALL).
    """
    key = f"sentiment:{ticker.upper()}"
    data = await redis.hgetall(key)

    if not data:
        raise HTTPException(
            status_code=404,
            detail={"error": "TICKER_NOT_FOUND", "message": f"No sentiment data for: {ticker}"},
        )

    return LatestSentimentResponse(
        ticker=ticker.upper(),
        sentiment=data.get("sentiment", "neutral"),
        sentimentScore=float(data.get("sentimentScore", 0.0)),
        probPositive=float(data.get("probPositive", 0.0)),
        probNegative=float(data.get("probNegative", 0.0)),
        probNeutral=float(data.get("probNeutral", 0.0)),
        headline=data.get("headline", ""),
        publishedAt=int(data.get("publishedAt", 0)),
        modelVersion=data.get("modelVersion", ""),
        company=data.get("company", ""),
        sector=data.get("sector", ""),
    )


# ── /history ──────────────────────────────────────────────────────────────────

_RESOLUTION_SQL = {
    "1h": """
        SELECT
            bucket::text,
            ticker,
            avg_sentiment,
            article_count,
            positive_count,
            negative_count
        FROM sentiment_hourly
        WHERE ticker = $1
          AND bucket BETWEEN $2 AND $3
        ORDER BY bucket ASC
    """,
    "6h": """
        SELECT
            time_bucket('6 hours', time)::text AS bucket,
            ticker,
            AVG(sentiment_score)                AS avg_sentiment,
            COUNT(*)                            AS article_count,
            SUM(CASE WHEN sentiment='positive' THEN 1 ELSE 0 END) AS positive_count,
            SUM(CASE WHEN sentiment='negative' THEN 1 ELSE 0 END) AS negative_count
        FROM sentiment_events
        WHERE ticker = $1
          AND time BETWEEN $2 AND $3
        GROUP BY bucket, ticker
        ORDER BY bucket ASC
    """,
    "1d": """
        SELECT
            time_bucket('1 day', time)::text   AS bucket,
            ticker,
            AVG(sentiment_score)               AS avg_sentiment,
            COUNT(*)                           AS article_count,
            SUM(CASE WHEN sentiment='positive' THEN 1 ELSE 0 END) AS positive_count,
            SUM(CASE WHEN sentiment='negative' THEN 1 ELSE 0 END) AS negative_count
        FROM sentiment_events
        WHERE ticker = $1
          AND time BETWEEN $2 AND $3
        GROUP BY bucket, ticker
        ORDER BY bucket ASC
    """,
}


@router.get("/{ticker}/history", response_model=list[HistoryBucket])
async def get_history(
    ticker: str,
    db=Depends(get_db),
    from_: Annotated[str | None, Query(alias="from")] = None,
    to: str | None = None,
    resolution: Annotated[str, Query()] = "1h",
):
    """
    Returns hourly (or 6h/1d) bucketed sentiment for a ticker.
    Defaults: last 24 hours, 1h resolution.
    """
    now = datetime.now(timezone.utc)
    t_from = datetime.fromisoformat(from_) if from_ else now - timedelta(hours=24)
    t_to = datetime.fromisoformat(to) if to else now

    if resolution not in _RESOLUTION_SQL:
        raise HTTPException(status_code=400, detail=f"Invalid resolution: {resolution}. Use 1h|6h|1d")

    sql = _RESOLUTION_SQL[resolution]

    try:
        rows = await db.fetch(sql, ticker.upper(), t_from, t_to)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database error: {exc}")

    return [
        HistoryBucket(
            bucket=str(row["bucket"]),
            ticker=ticker.upper(),
            avgSentiment=round(float(row["avg_sentiment"]), 4),
            articleCount=int(row["article_count"]),
            positiveCount=int(row["positive_count"]),
            negativeCount=int(row["negative_count"]),
        )
        for row in rows
    ]


# ── /sector ───────────────────────────────────────────────────────────────────

_SECTOR_SQL = """
    SELECT
        ticker,
        sector,
        AVG(avg_sentiment)  AS avg_sentiment,
        SUM(article_count)  AS article_count
    FROM sentiment_hourly
    WHERE sector = $1
      AND bucket >= NOW() - INTERVAL '24 hours'
    GROUP BY ticker, sector
    ORDER BY avg_sentiment DESC
"""


@router.get("/sector/{sector}", response_model=list[SectorSentimentItem])
async def get_sector(sector: str, db=Depends(get_db)):
    """
    Returns average 24h sentiment for all tickers in a sector,
    ordered most positive first — mirrors Bloomberg's sector view.
    """
    try:
        rows = await db.fetch(_SECTOR_SQL, sector)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database error: {exc}")

    return [
        SectorSentimentItem(
            ticker=row["ticker"],
            sector=row["sector"],
            avgSentiment=round(float(row["avg_sentiment"]), 4),
            articleCount=int(row["article_count"]),
        )
        for row in rows
    ]


# ── /drift-alerts ─────────────────────────────────────────────────────────────

@router.get("/drift-alerts", response_model=list[DriftAlert])
async def get_drift_alerts(
    threshold: float = Query(default=2.0, ge=0.5, le=5.0),
    redis=Depends(get_redis),
):
    """
    Returns tickers where |z-score| exceeds threshold (default 2.0σ).
    This is the Bloomberg Textual Analytics alert type: sudden sentiment
    shifts before price moves.
    """
    alerts: list[DriftAlert] = []

    # SCAN for all drift keys (avoids KEYS blocking on large keyspaces)
    cursor = 0
    pattern = "sentiment:drift:*"
    while True:
        cursor, keys = await redis.scan(cursor, match=pattern, count=100)
        for key in keys:
            raw = await redis.get(key)
            if not raw:
                continue
            try:
                record = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                continue

            z = float(record.get("zScore", 0.0))
            if abs(z) >= threshold:
                direction = record.get("direction", "")
                if direction not in ("positive_surge", "negative_crash"):
                    continue
                alerts.append(
                    DriftAlert(
                        ticker=record.get("ticker", key.split(":")[-1]),
                        currentSentiment=float(record.get("currentSentiment", 0.0)),
                        zScore=z,
                        direction=direction,
                        windowSize=int(record.get("windowSize", 0)),
                    )
                )
        if cursor == 0:
            break

    # Sort by |z-score| descending — most extreme drift first
    alerts.sort(key=lambda a: abs(a.zScore), reverse=True)
    return alerts


# ── /health ───────────────────────────────────────────────────────────────────

@router.get("/health", response_model=HealthResponse, tags=["ops"])
async def health(db=Depends(get_db), redis=Depends(get_redis)):
    components: dict[str, str] = {}
    overall = "ok"

    # DB check
    try:
        await db.fetchval("SELECT 1")
        components["timescaledb"] = "ok"
    except Exception as exc:
        components["timescaledb"] = f"error: {exc}"
        overall = "degraded"

    # Redis check
    try:
        await redis.ping()
        components["redis"] = "ok"
    except Exception as exc:
        components["redis"] = f"error: {exc}"
        overall = "degraded"

    return HealthResponse(status=overall, components=components)
