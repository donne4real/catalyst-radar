"""SEC EDGAR ingestion — 8-K filings with their item codes.

Two things this module gets right that a naive scraper would not:

1. **Item-code classification.** The SEC already codes what each filing is
   about (`1.01` material agreement, `2.02` results, `5.02` management change
   and so on). That means the filings channel needs **no LLM to classify** — only
   to interpret. Roughly half the LLM budget disappears.

2. **Complete history.** `data.sec.gov` serves the most recent ~1,000 filings
   per company in one document and older ones in numbered shards. A backtest
   needs those shards, so they are fetched too.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

import requests

from ..config import Settings, UniverseEntry
from ..entities import TickerMap
from ..storage import Filing, Store

# 8-K item code -> event type. Codes not listed fall through to "other".
ITEM_EVENT_MAP = {
    "1.01": "mna",         # Entry into a Material Definitive Agreement
    "1.02": "mna",         # Termination of a Material Definitive Agreement
    "2.01": "mna",         # Completion of Acquisition or Disposition of Assets
    "2.02": "earnings",    # Results of Operations and Financial Condition
    "2.03": "other",       # Creation of a Direct Financial Obligation
    "2.04": "other",       # Triggering Events Accelerating or Increasing an Obligation
    "2.05": "other",       # Costs Associated with Exit or Disposal Activities
    "2.06": "earnings",    # Material Impairments
    "3.01": "regulatory",  # Notice of Delisting or Failure to Satisfy a Listing Rule
    "3.02": "regulatory",  # Unregistered Sales of Equity Securities
    "3.03": "regulatory",  # Material Modification to Rights of Security Holders
    "4.01": "regulatory",  # Changes in Registrant's Certifying Accountant
    "4.02": "earnings",    # Non-Reliance on Previously Issued Financial Statements
    "5.01": "management",  # Changes in Control of Registrant
    "5.02": "management",  # Departure/Election of Directors or Certain Officers
    "5.03": "management",  # Amendments to Articles of Incorporation or Bylaws
    "5.07": "other",       # Submission of Matters to a Vote of Security Holders
    "7.01": "other",       # Regulation FD Disclosure
    "8.01": "other",       # Other Events
    "8.02": "mna",         # Completion of Acquisition or Disposition of Assets
}

# 9.01 (financial statements and exhibits) is a container, not an event.
# When a filing carries several codes, the most specific one wins.
ITEM_PRIORITY = [
    "1.01", "1.02", "2.01", "2.02", "5.02", "5.01", "2.06", "4.02",
    "3.01", "4.01", "2.03", "2.04", "2.05", "3.02", "3.03", "5.03",
    "5.07", "8.02", "7.01", "8.01",
]

SHARDS_BASE = "https://data.sec.gov/submissions/"
ARCHIVE_BASE = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{document}"


def map_items(items: str | None) -> str | None:
    """Map a comma-separated list of 8-K item codes to a single event type.

    Returns None when there are no item codes at all — which happens, because
    `items` is empty for older filings and for some 8-K/A submissions.
    """
    if not items:
        return None
    codes = {c.strip() for c in items.split(",") if c.strip()}
    if not codes:
        return None
    for code in ITEM_PRIORITY:
        if code in codes:
            return ITEM_EVENT_MAP.get(code, "other")
    return "other"


class RateLimiter:
    """Keeps request spacing under a source's fair-access limit."""

    def __init__(self, min_interval: float):
        self.min_interval = float(min_interval)
        self._last = 0.0

    def wait(self) -> None:
        delta = time.monotonic() - self._last
        if delta < self.min_interval:
            time.sleep(self.min_interval - delta)
        self._last = time.monotonic()


def _get_json(session: requests.Session, url: str, headers: dict, limiter: RateLimiter,
              retries: int = 4) -> dict:
    last_error: Exception | None = None
    for attempt in range(retries):
        limiter.wait()
        try:
            resp = session.get(url, headers=headers, timeout=45)
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (403, 429, 500, 502, 503, 504):
                time.sleep(2 ** attempt)
                last_error = RuntimeError(f"HTTP {resp.status_code} for {url}")
                continue
            resp.raise_for_status()
        except (requests.RequestException, ValueError) as exc:
            time.sleep(2 ** attempt)
            last_error = exc
    raise RuntimeError(f"could not fetch {url}: {last_error}")


def _rows_from_columns(block: dict) -> list[dict]:
    """Turn the SEC's parallel-list format into a list of row dicts."""
    if not block:
        return []
    keys = [k for k, v in block.items() if isinstance(v, list)]
    if not keys:
        return []
    length = max(len(block[k]) for k in keys)
    rows = []
    for i in range(length):
        rows.append({k: (block[k][i] if i < len(block[k]) else None) for k in keys})
    return rows


def _filings_from_block(block: dict, cik: str, ticker: str, forms: set[str]) -> list[Filing]:
    out: list[Filing] = []
    for row in _rows_from_columns(block):
        form = (row.get("form") or "").strip()
        if form not in forms:
            continue
        accession = (row.get("accessionNumber") or "").strip()
        if not accession:
            continue
        filing_date = (row.get("filingDate") or "").strip()
        if not filing_date:
            continue
        items = (row.get("items") or "").strip() or None
        accepted = (row.get("acceptanceDateTime") or "").strip() or None
        document = (row.get("primaryDocument") or "").strip()
        url = (
            ARCHIVE_BASE.format(
                cik=int(cik),
                accession=accession.replace("-", ""),
                document=document,
            )
            if document
            else None
        )
        out.append(
            Filing(
                accession_number=accession,
                cik=str(int(cik)),
                ticker=ticker,
                form=form,
                filing_date=filing_date,
                accepted_at=accepted,
                items=items,
                event_type=map_items(items),
                primary_document=document or None,
                source_url=url,
            )
        )
    return out


def fetch_company_filings(
    cik: int,
    ticker: str,
    settings: Settings,
    session: requests.Session,
    limiter: RateLimiter,
    include_history: bool = True,
) -> list[Filing]:
    """All event-bearing filings for one company."""
    sec = settings.sec
    headers = {"User-Agent": settings.user_agent, "Accept-Encoding": "gzip, deflate"}
    url = sec.get("submissions_url", "https://data.sec.gov/submissions/CIK{cik:010d}.json")
    url = url.format(cik=int(cik))

    payload = _get_json(session, url, headers, limiter)
    filings_block = payload.get("filings", {}) or {}
    forms = set(settings.forms)
    out = _filings_from_block(filings_block.get("recent", {}), cik, ticker, forms)

    if include_history:
        for shard in filings_block.get("files", []) or []:
            name = shard.get("name")
            if not name:
                continue
            shard_payload = _get_json(session, SHARDS_BASE + name, headers, limiter)
            out.extend(_filings_from_block(shard_payload, cik, ticker, forms))
    return out


def ingest_edgar(
    universe: list[UniverseEntry],
    ticker_map: TickerMap,
    settings: Settings,
    store: Store,
    run_id: str,
    session: requests.Session | None = None,
    limit: int | None = None,
    progress=None,
    include_history: bool | None = None,
) -> dict:
    """Fetch filings for every watched ticker and store the new ones."""
    session = session or requests.Session()
    limiter = RateLimiter(settings.sec.get("min_interval_seconds", 0.15))
    if include_history is None:
        include_history = bool(settings.sec.get("include_history", True))

    stats = {"companies": 0, "filings_seen": 0, "filings_new": 0, "missing_cik": 0}
    for entry in (universe[:limit] if limit else universe):
        cik = ticker_map.cik_for(entry.ticker)
        if cik is None:
            stats["missing_cik"] += 1
            continue
        try:
            filings = fetch_company_filings(
                cik, entry.ticker, settings, session, limiter, include_history
            )
        except Exception as exc:  # one bad company must not kill the run
            stats.setdefault("errors", []).append(f"{entry.ticker}: {exc}")
            continue
        stats["companies"] += 1
        stats["filings_seen"] += len(filings)
        for filing in filings:
            _, is_new = store.insert_filing(filing, run_id)
            if is_new:
                stats["filings_new"] += 1
        if progress:
            progress(f"  EDGAR {entry.ticker}: {len(filings)} filings "
                     f"({stats['filings_new']} new so far)")
    return stats
