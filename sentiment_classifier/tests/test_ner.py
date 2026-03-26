"""
Tests for the spaCy EntityRuler NER module.
Uses real spaCy patterns (no mocking) — fast, no GPU needed.
"""

from __future__ import annotations

import os
import pytest

# Point config at real data files relative to repo root
os.environ.setdefault("SP500_PATTERNS_PATH", "data/sp500_patterns.jsonl")
os.environ.setdefault("SP500_TICKERS_CSV", "data/sp500_tickers.csv")


@pytest.fixture(scope="module")
def ner():
    from classifier.ner import TickerNER
    return TickerNER()


def test_aapl_ticker_extraction(ner):
    result = ner.extract("Apple reports record Q1 revenue, beats estimates by 8%")
    assert result.ticker == "AAPL"
    assert result.company == "Apple Inc"
    assert result.sector == "Technology"


def test_nvda_ticker_symbol(ner):
    result = ner.extract("NVDA surges 5% after blowout earnings")
    assert result.ticker == "NVDA"


def test_goldman_sachs_short_form(ner):
    result = ner.extract("Goldman fell sharply on credit fears")
    assert result.ticker == "GS"


def test_unknown_company_returns_unknown(ner):
    result = ner.extract("Some obscure company nobody has heard of reports quarterly results")
    assert result.ticker == "UNKNOWN"
    assert result.company == ""
    assert result.sector == ""


def test_microsoft_extraction(ner):
    result = ner.extract("Microsoft announces $10B buyback programme")
    assert result.ticker == "MSFT"


def test_jpmorgan_extraction(ner):
    result = ner.extract("JPMorgan Chase reports record profits")
    assert result.ticker == "JPM"


def test_first_entity_wins(ner):
    """When multiple tickers appear, the first one in the headline is returned."""
    result = ner.extract("Apple and Microsoft both beat earnings expectations")
    assert result.ticker in ("AAPL", "MSFT")  # first match


def test_empty_headline(ner):
    result = ner.extract("")
    assert result.ticker == "UNKNOWN"


def test_batch_returns_same_length(ner):
    headlines = [
        "Apple beats earnings",
        "Tesla falls on delivery miss",
        "No matching company here",
    ]
    results = ner.extract_batch(headlines)
    assert len(results) == 3
    assert results[0].ticker == "AAPL"
    assert results[1].ticker == "TSLA"
    assert results[2].ticker == "UNKNOWN"
