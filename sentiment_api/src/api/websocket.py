"""
WebSocket endpoint: WS /v1/sentiment/stream/{ticker}

Spec (Section 5.1):
  Connects to Redis SUBSCRIBE sentiment.updates.{ticker}
  Pushes a message each time a new article is classified for this ticker.

  Server push message format:
  {
    "type":           "SENTIMENT_UPDATE",
    "ticker":         "AAPL",
    "sentiment":      "positive",
    "sentimentScore": 0.79,
    "headline":       "Apple reports record Q1 revenue...",
    "source":         "reuters",
    "publishedAt":    "2026-03-07T09:42:00Z",
    "rollingScore1h": 0.52
  }

Uses redis.asyncio pubsub — each WebSocket connection gets its own
subscribe channel. Connection cleanup runs on disconnect.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from fastapi import WebSocket, WebSocketDisconnect
from loguru import logger


async def sentiment_stream(ticker: str, websocket: WebSocket, redis) -> None:
    """
    Subscribe to Redis channel for `ticker` and forward events to the WebSocket client.
    Sends a ping every 30 seconds to keep the connection alive.
    """
    ticker = ticker.upper()
    channel = f"sentiment.updates.{ticker}"

    await websocket.accept()
    logger.info(f"WebSocket connected: {ticker}")

    pubsub = redis.pubsub()
    await pubsub.subscribe(channel)

    try:
        # Send a welcome message so the client knows it's connected
        await websocket.send_json({
            "type": "CONNECTED",
            "ticker": ticker,
            "channel": channel,
        })

        while True:
            # Non-blocking get with a short timeout so we can also send pings
            try:
                message = await asyncio.wait_for(
                    pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0),
                    timeout=31.0,   # overall timeout — sends ping if nothing arrives in 30s
                )
            except asyncio.TimeoutError:
                # 30-second ping to keep connection alive through proxies
                await websocket.send_json({"type": "PING"})
                continue

            if message is None:
                # No message yet — brief yield
                await asyncio.sleep(0.05)
                continue

            if message["type"] != "message":
                continue

            try:
                event = json.loads(message["data"])
            except (json.JSONDecodeError, TypeError):
                continue

            scores = event.get("scores", {})
            push = {
                "type": "SENTIMENT_UPDATE",
                "ticker": event.get("ticker", ticker),
                "sentiment": event.get("sentiment", "neutral"),
                "sentimentScore": event.get("sentimentScore", 0.0),
                "headline": event.get("headline", ""),
                "source": event.get("source", ""),
                "publishedAt": _epoch_ms_to_iso(event.get("publishedAt", 0)),
                "scores": scores,
            }
            await websocket.send_json(push)

    except WebSocketDisconnect:
        logger.info(f"WebSocket disconnected: {ticker}")
    except Exception as exc:
        logger.warning(f"WebSocket error for {ticker}: {exc}")
    finally:
        await pubsub.unsubscribe(channel)
        await pubsub.aclose()


def _epoch_ms_to_iso(epoch_ms: int) -> str:
    try:
        dt = datetime.fromtimestamp(epoch_ms / 1000, tz=timezone.utc)
        return dt.isoformat()
    except (OSError, OverflowError, ValueError):
        return ""
