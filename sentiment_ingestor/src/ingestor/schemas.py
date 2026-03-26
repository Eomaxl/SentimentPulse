"""
Pydantic schema for the raw.headlines Kafka event.

Schema matches Section 4.1 of the build guide exactly.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from pydantic import BaseModel, Field


class RawHeadlineEvent(BaseModel):
    eventId: str = Field(default_factory=lambda: str(uuid.uuid4()))
    headline: str
    url: str
    source: str                          # reuters | edgar | gnews | yahoo
    publishedAt: int                     # epoch milliseconds
    ingestedAt: int = Field(default_factory=lambda: int(time.time() * 1000))
    metadata: dict[str, Any] = Field(default_factory=dict)

    def kafka_key(self) -> bytes:
        """Partition key per spec: source name."""
        return self.source.encode()

    def kafka_value(self) -> bytes:
        return self.model_dump_json().encode()
