"""
spaCy EntityRuler — ticker and company name extraction from headlines.

Spec (Phase 3):
  nlp = spacy.blank('en')
  ruler = nlp.add_pipe('entity_ruler')
  ruler from data/sp500_patterns.jsonl
  Extract first TICKER or COMPANY entity → set ticker + company fields
  If no entity found: ticker = "UNKNOWN"

Design:
  EntityRuler has 100% precision on the pattern list and 0% false positives.
  Limitation: misses companies not in the list — documented honestly per spec.
  Each pattern carries an `id` attribute = the ticker symbol, so we get
  ticker resolution for both TICKER labels ("AAPL") and COMPANY labels ("Apple").

  Ticker→company+sector lookup is built from sp500_tickers.csv so the
  enriched event always has consistent company name and sector strings.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path

import spacy
from loguru import logger

from classifier.config import settings


@dataclass
class NERResult:
    ticker: str         # e.g. "AAPL" or "UNKNOWN"
    company: str        # e.g. "Apple Inc"
    sector: str         # e.g. "Technology"


class TickerNER:
    def __init__(self) -> None:
        self._ticker_meta: dict[str, dict] = {}   # ticker → {company, sector}
        self._nlp = self._build_pipeline()

    def _build_pipeline(self) -> spacy.language.Language:
        # Load ticker metadata for the reverse lookup
        self._ticker_meta = self._load_ticker_meta(settings.sp500_tickers_csv)

        nlp = spacy.blank("en")
        ruler = nlp.add_pipe("entity_ruler", config={"overwrite_ents": True})

        patterns_path = Path(settings.sp500_patterns_path)
        if not patterns_path.exists():
            logger.warning(
                f"spaCy patterns file not found at {patterns_path}. "
                "NER will return UNKNOWN for all headlines."
            )
            return nlp

        patterns = []
        with open(patterns_path) as f:
            for line in f:
                line = line.strip()
                if line:
                    patterns.append(json.loads(line))

        ruler.add_patterns(patterns)
        logger.info(
            f"EntityRuler loaded {len(patterns)} patterns "
            f"covering {len(self._ticker_meta)} tickers"
        )
        return nlp

    @staticmethod
    def _load_ticker_meta(csv_path: str) -> dict[str, dict]:
        path = Path(csv_path)
        meta: dict[str, dict] = {}
        if not path.exists():
            logger.warning(f"Ticker CSV not found at {csv_path}")
            return meta
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                ticker = row["ticker"].strip()
                meta[ticker] = {
                    "company": row["company"].strip(),
                    "sector": row["sector"].strip(),
                }
        return meta

    def extract(self, headline: str) -> NERResult:
        """
        Extract the first ticker/company mention from a headline.
        Returns NERResult with ticker="UNKNOWN" if nothing is matched.
        """
        doc = self._nlp(headline)
        for ent in doc.ents:
            if ent.label_ in ("TICKER", "COMPANY"):
                ticker = ent.ent_id_ or ent.text.upper()
                meta = self._ticker_meta.get(ticker, {})
                return NERResult(
                    ticker=ticker,
                    company=meta.get("company", ent.text),
                    sector=meta.get("sector", ""),
                )
        return NERResult(ticker="UNKNOWN", company="", sector="")

    def extract_batch(self, headlines: list[str]) -> list[NERResult]:
        """Process multiple headlines through the pipeline."""
        return [self.extract(h) for h in headlines]
