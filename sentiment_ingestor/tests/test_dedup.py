"""
Unit tests for the Deduplicator — uses the in-process fallback so no Redis needed.
"""

import pytest

# Patch settings before importing dedup
import os
os.environ.setdefault("REDIS_HOST", "localhost-nonexistent-test")


def _make_dedup():
    """Return a Deduplicator in in-process fallback mode."""
    from unittest.mock import patch
    import redis as redis_lib

    with patch.object(redis_lib.Redis, "ping", side_effect=ConnectionError("test")):
        from ingestor.dedup import Deduplicator
        return Deduplicator()


def test_new_url_is_accepted():
    d = _make_dedup()
    assert d.check_and_mark("https://example.com/article-1") is True


def test_duplicate_url_is_rejected():
    d = _make_dedup()
    d.check_and_mark("https://example.com/article-2")
    assert d.check_and_mark("https://example.com/article-2") is False


def test_different_urls_both_accepted():
    d = _make_dedup()
    assert d.check_and_mark("https://example.com/a") is True
    assert d.check_and_mark("https://example.com/b") is True


def test_is_seen_reflects_mark_seen():
    d = _make_dedup()
    url = "https://example.com/article-3"
    assert d.is_seen(url) is False
    d.mark_seen(url)
    assert d.is_seen(url) is True


def test_backend_label_without_redis():
    d = _make_dedup()
    assert d.backend == "in-process"
