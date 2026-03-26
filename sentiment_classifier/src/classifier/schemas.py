"""
Pydantic schemas for the classifier service.

EnrichedSentimentEvent matches Section 4.1 of the build guide exactly.
DLQEvent wraps the original raw message + an error reason.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from pydantic import BaseModel, Field


class SentimentScores(BaseModel):
    positive: float
    negative: float
    neutral: float


class EnrichedSentimentEvent(BaseModel):
    eventId: str = Field(default_factory=lambda: str(uuid.uuid4()))
    rawEventId: str                          # links back to raw.headlines eventId
    headline: str
    source: str
    publishedAt: int                         # epoch ms — copied from raw event
    sentiment: str                           # positive | negative | neutral
    sentimentScore: float                    # P(positive) - P(negative), range [-1, +1]
    scores: SentimentScores
    ticker: str = "UNKNOWN"
    company: str = ""
    sector: str = ""
    modelVersion: str
    processedAt: int = Field(default_factory=lambda: int(time.time() * 1000))

    def kafka_key(self) -> bytes:
        """Partition key: ticker symbol — ensures ordering per ticker."""
        return self.ticker.encode()

    def kafka_value(self) -> bytes:
        return self.model_dump_json().encode()


class DLQEvent(BaseModel):
    originalEventId: str
    originalPayload: dict[str, Any]
    errorReason: str                         # empty_headline | non_english | processing_error
    failedAt: int = Field(default_factory=lambda: int(time.time() * 1000))

    def kafka_key(self) -> bytes:
        return self.originalPayload.get("source", "unknown").encode()

    def kafka_value(self) -> bytes:
        return self.model_dump_json().encode()
