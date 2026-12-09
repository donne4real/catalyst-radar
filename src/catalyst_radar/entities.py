"""Ticker and CIK resolution.

The SEC publishes `company_tickers.json` — an authoritative ticker / CIK /
company-name map. It is the whitelist that stops the extractor from inventing
a ticker, and the bridge from a ticker to the filings that mention it.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests


def sec_ticker_candidates(ticker: str) -> list[str]:
    """SEC ticker spellings to try for a symbol from another source.

    Wikipedia writes class-B tickers with a dot (`BRK.B`); the SEC writes them
    with a hyphen (`BRK-B`). Both spellings are tried, in order.
    """
    t = (ticker or "").strip().upper()
    if not t:
        return []
    candidates = [t]
    for variant in (t.replace(".", "-"), t.replace("-", ".")):
        if variant not in candidates:
            candidates.append(variant)
    return candidates


class TickerMap:
    """Ticker -> {"cik": int, "title": str}, plus O(1) reverse CIK lookup."""

    def __init__(self, entries: dict[str, dict]):
        self._entries = entries
        self._by_cik: dict[int, tuple[str, str]] = {}
        for ticker, info in entries.items():
            cik_val = int(info["cik"])
            # Keep the shortest / primary symbol when a CIK has multiple share classes
            prev = self._by_cik.get(cik_val)
            if prev is None or len(ticker) < len(prev[0]):
                self._by_cik[cik_val] = (ticker, info.get("title", ""))

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, ticker: str) -> bool:
        return ticker.upper() in self._entries

    def get(self, ticker: str) -> dict | None:
        entry = self._entries.get(ticker.upper())
        if entry:
            return entry
        for candidate in sec_ticker_candidates(ticker):
            entry = self._entries.get(candidate)
            if entry:
                return entry
        return None

    def cik_for(self, ticker: str) -> int | None:
        entry = self.get(ticker)
        return entry["cik"] if entry else None

    def title_for(self, ticker: str) -> str | None:
        entry = self.get(ticker)
        return entry["title"] if entry else None

    def lookup_cik(self, cik: int | str) -> tuple[str, str] | None:
        """Return `(ticker, company_title)` for an SEC CIK, or None."""
        try:
            cik_int = int(str(cik).strip())
        except (TypeError, ValueError):
            return None
        return self._by_cik.get(cik_int)

    @property
    def tickers(self) -> list[str]:
        return sorted(self._entries)


def fetch_ticker_map(
    url: str,
    cache_dir: Path,
    user_agent: str,
    session: requests.Session | None = None,
    max_age_hours: int = 24,
    limiter=None,
) -> TickerMap:
    """Download the SEC ticker map, caching it so repeat runs cost no request."""
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / "company_tickers.json"

    if cache_path.exists():
        age = time.time() - cache_path.stat().st_mtime
        if age < max_age_hours * 3600:
            return _parse_ticker_map(json.loads(cache_path.read_text(encoding="utf-8")))

    session = session or requests.Session()
    headers = {"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"}
    if limiter:
        limiter.wait()
    resp = session.get(url, headers=headers, timeout=60)
    resp.raise_for_status()
    payload = resp.json()

    tmp = cache_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    tmp.replace(cache_path)
    return _parse_ticker_map(payload)


def _parse_ticker_map(payload: dict) -> TickerMap:
    entries: dict[str, dict] = {}
    for row in payload.values():
        ticker = (row.get("ticker") or "").upper().strip()
        if not ticker:
            continue
        entries[ticker] = {
            "cik": int(row["cik_str"]),
            "title": (row.get("title") or "").strip(),
        }
    return TickerMap(entries)
