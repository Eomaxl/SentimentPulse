"""
FastAPI dependency providers for DB pool and Redis.
Both are initialised once at app startup and stored on app.state.
"""

from __future__ import annotations

from fastapi import Request


def get_db(request: Request):
    """Returns the asyncpg connection pool from app state."""
    return request.app.state.db


def get_redis(request: Request):
    """Returns the async Redis client from app state."""
    return request.app.state.redis
