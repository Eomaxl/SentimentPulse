"""
Rolling z-score computation for sentiment drift alerts.

Spec (Section 4.3 / Phase 4):
  Key:    sentiment:drift:{ticker}   STRING — float z-score
  Logic:  rolling mean/std from last 30 days of scores
  Alert:  |z-score| > 2.0 standard deviations from the rolling mean

Implementation:
  Keep a Redis LIST `sentimentpulse:scores:{ticker}` of the last N
  sentiment scores (default 720 = 30 days × 24 hourly scores).
  On each new event, LPUSH the new score and LTRIM to N entries.
  Compute mean and std from the list, derive z-score, store the result.

  This avoids a DB round-trip on every event while still approximating
  the 30-day rolling window accurately enough for portfolio purposes.
"""

from __future__ import annotations

import json
import math
from typing import Any

from loguru import logger

from persistence.config import settings

_SCORES_KEY_PREFIX = "sentimentpulse:scores:"
_DRIFT_KEY_PREFIX = "sentiment:drift:"


def _compute_zscore(scores: list[float], current: float) -> float | None:
    """
    Return the z-score of `current` relative to the population in `scores`.
    Returns None if there are fewer than 2 historical data points.
    """
    n = len(scores)
    if n < 2:
        return None
    mean = sum(scores) / n
    variance = sum((x - mean) ** 2 for x in scores) / n
    std = math.sqrt(variance)
    if std < 1e-9:      # all scores identical → no variance → z-score undefined
        return 0.0
    return (current - mean) / std


class DriftTracker:
    """Computes and stores per-ticker sentiment drift z-scores in Redis."""

    def __init__(self, redis_client) -> None:
        self._redis = redis_client    # sync redis.Redis instance

    def update(self, ticker: str, sentiment_score: float) -> dict[str, Any] | None:
        """
        Push new score into the rolling window, compute z-score, persist.
        Returns the drift record if Redis is available, else None.
        """
        if self._redis is None:
            return None

        scores_key = f"{_SCORES_KEY_PREFIX}{ticker}"
        drift_key = f"{_DRIFT_KEY_PREFIX}{ticker}"

        try:
            pipe = self._redis.pipeline()
            pipe.lpush(scores_key, sentiment_score)
            pipe.ltrim(scores_key, 0, settings.drift_window_size - 1)
            pipe.lrange(scores_key, 0, -1)
            _, _, raw_scores = pipe.execute()

            scores = [float(s) for s in raw_scores]
            z = _compute_zscore(scores[1:], sentiment_score)  # exclude current from history
            if z is None:
                return None

            direction = (
                "positive_surge" if z > 0 else "negative_crash"
            ) if abs(z) >= settings.drift_alert_threshold else "normal"

            drift_record: dict[str, Any] = {
                "ticker": ticker,
                "zScore": round(z, 4),
                "direction": direction,
                "currentSentiment": round(sentiment_score, 4),
                "windowSize": len(scores),
            }
            self._redis.set(drift_key, json.dumps(drift_record))
            return drift_record

        except Exception as exc:
            logger.warning(f"Drift update failed for {ticker}: {exc}")
            return None
