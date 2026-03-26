"""
SEC EDGAR Full-Text Search ingestion.

Spec reference (Phase 2):
  URL: https://efts.sec.gov/LATEST/search-index?q=%22earnings%22&dateRange=custom&startdt=TODAY
  Extract: accessionNumber, filingDate, entityName, description
  Headline: f"{entityName}: {description}"

EDGAR requires a User-Agent header identifying the requester — requests without
one are blocked. Set EDGAR_USER_AGENT in .env: "YourName your@email.com"

Forms polled: 8-K (US material events), 6-K (foreign private issuers)
These cover earnings releases, M&A announcements, and other market-moving news.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Iterator

import httpx
from loguru import logger

from ingestor.config import settings
from ingestor.schemas import RawHeadlineEvent

# EDGAR rate-limit: no more than 10 requests/second per their policy
_EDGAR_HEADERS = {
    "User-Agent": settings.edgar_user_agent,
    "Accept": "application/json",
}

# Noise words that add nothing to a headline — strip from description
_NOISE_RE = re.compile(
    r"\b(pursuant to|section \d+|rule \d+-\d+|item \d+\.?\d*)\b",
    re.IGNORECASE,
)


def _clean_description(raw: str) -> str:
    """Normalise EDGAR filing description into a readable headline fragment."""
    cleaned = _NOISE_RE.sub("", raw).strip()
    # Collapse multiple spaces
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned or raw  # fall back to original if cleaning empties it


def _parse_published_at(date_str: str) -> int:
    """Parse EDGAR date string (YYYY-MM-DD) → epoch milliseconds."""
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except ValueError:
        return int(datetime.now(timezone.utc).timestamp() * 1000)


def _filing_url(accession_no: str, cik: str) -> str:
    """Build the canonical EDGAR filing URL from accession number and CIK."""
    # Accession number format: XXXXXXXXXX-YY-ZZZZZZ → strip dashes for URL path
    acc_clean = accession_no.replace("-", "")
    cik_padded = cik.lstrip("0").zfill(10) if cik else "0000000000"
    return f"https://www.sec.gov/Archives/edgar/data/{cik_padded}/{acc_clean}/{accession_no}-index.htm"


def fetch_filings(query: str = "earnings") -> Iterator[RawHeadlineEvent]:
    """
    Poll EDGAR full-text search for today's 8-K / 6-K filings matching query.
    Yields RawHeadlineEvent for each unique filing found.
    """
    today = date.today().isoformat()
    params = {
        "q": f'"{query}"',
        "dateRange": "custom",
        "startdt": today,
        "enddt": today,
        "forms": settings.edgar_forms,
        "from": 0,
        "size": settings.edgar_max_results,
    }

    try:
        with httpx.Client(headers=_EDGAR_HEADERS, timeout=15) as client:
            resp = client.get(settings.edgar_base_url, params=params)
            resp.raise_for_status()
    except httpx.HTTPStatusError as exc:
        logger.warning(f"EDGAR HTTP {exc.response.status_code}: {exc}")
        return
    except httpx.RequestError as exc:
        logger.warning(f"EDGAR request error: {exc}")
        return

    try:
        data = resp.json()
    except Exception as exc:
        logger.warning(f"EDGAR response not JSON: {exc}")
        return

    hits = data.get("hits", {}).get("hits", [])
    if not hits:
        logger.debug(f"EDGAR: no filings for query='{query}' on {today}")
        return

    logger.info(f"EDGAR: {len(hits)} filings for query='{query}' on {today}")

    for hit in hits:
        src = hit.get("_source", {})

        # Actual EDGAR EFTS field names (verified against live API):
        #   adsh          → accession number (dashes included)
        #   form          → form type of the matched document (e.g. "EX-99.1")
        #   root_forms    → parent form types list (e.g. ["8-K"])
        #   display_names → ["Company Name  (TICKER)  (CIK 0000XXXXXX)"]
        #   file_date     → YYYY-MM-DD
        #   period_ending → YYYY-MM-DD
        #   ciks          → ["0001856525"]
        #   items         → EDGAR item codes (e.g. ["2.02", "9.01"])

        adsh: str = src.get("adsh", "")
        file_date: str = src.get("file_date", today)
        period: str = src.get("period_ending", "")
        display_names: list[str] = src.get("display_names", [])
        ciks: list[str] = src.get("ciks", [])
        root_forms: list[str] = src.get("root_forms", [])
        items: list[str] = src.get("items", [])

        # Prefer root form (8-K) over matched document form (EX-99.1)
        form_type = root_forms[0] if root_forms else src.get("form", "Filing")

        # Parse company name and ticker from display_names[0]
        # Format: "Core & Main, Inc.  (CNM)  (CIK 0001856525)"
        entity_name = "Unknown Entity"
        ticker_hint = ""
        if display_names:
            raw_name = display_names[0]
            # Everything before the first parenthesised group is the company name
            name_match = re.match(r"^(.+?)\s*\(", raw_name)
            if name_match:
                entity_name = name_match.group(1).strip()
            # First short uppercase group in parens is the ticker (≤5 chars, no spaces)
            ticker_match = re.search(r"\(([A-Z]{1,5})\)", raw_name)
            if ticker_match:
                ticker_hint = ticker_match.group(1)

        # CIK for URL construction
        cik = ciks[0].lstrip("0") if ciks else ""

        # Build human-readable description from items codes if available
        _ITEM_LABELS = {
            "2.02": "Results of Operations and Financial Condition",
            "2.01": "Completion of Acquisition or Disposition",
            "1.01": "Entry into a Material Definitive Agreement",
            "8.01": "Other Events",
            "5.02": "Departure/Appointment of Directors or Officers",
            "9.01": "Financial Statements and Exhibits",
        }
        item_labels = [_ITEM_LABELS.get(i, f"Item {i}") for i in items if i in _ITEM_LABELS]
        description = item_labels[0] if item_labels else f"{form_type} filing"
        if period:
            description += f" (period ending {period})"

        headline = f"{entity_name}: {_clean_description(description)}"

        # Canonical filing URL
        url = _filing_url(adsh, cik) if adsh else (
            f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany"
            f"&company={entity_name}&type={form_type}&dateb=&owner=include&count=10"
        )

        yield RawHeadlineEvent(
            headline=headline,
            url=url,
            source="edgar",
            publishedAt=_parse_published_at(file_date),
            metadata={
                "category": "filing",
                "language": "en",
                "formType": form_type,
                "ticker": ticker_hint,
                "accessionNo": adsh,
                "items": items,
            },
        )
