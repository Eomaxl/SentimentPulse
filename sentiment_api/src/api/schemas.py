"""Pydantic response models for all API endpoints (spec Section 5.1)."""

from __future__ import annotations
from typing import Literal
from pydantic import BaseModel


class LatestSentimentResponse(BaseModel):
    ticker: str
    sentiment: str
    sentimentScore: float
    probPositive: float
    probNegative: float
    probNeutral: float
    headline: str
    publishedAt: int        # epoch ms
    modelVersion: str
    company: str = ""
    sector: str = ""


class HistoryBucket(BaseModel):
    bucket: str             # ISO-8601 timestamp string
    ticker: str
    avgSentiment: float
    articleCount: int
    positiveCount: int
    negativeCount: int


class SectorSentimentItem(BaseModel):
    ticker: str
    sector: str
    avgSentiment: float
    articleCount: int


class DriftAlert(BaseModel):
    ticker: str
    currentSentiment: float
    zScore: float
    direction: Literal["positive_surge", "negative_crash"]
    windowSize: int


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    components: dict[str, str]
