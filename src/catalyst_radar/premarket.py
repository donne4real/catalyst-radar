"""Pre-market & intraday live quote fetcher and gap-chasing guard.

Daily OHLCV bars alone cannot tell you at 08:15 ET whether a stock with great
overnight news is quietly flat, gapping +3% into a breakout, gapping +14% into
exhaustion, or selling off -5% on "sell the news."

This module queries Yahoo Finance's keyless chart endpoint with
`includePrePost=true` for shortlisted Action Board tickers only, fails
gracefully when offline, and produces a transparent gap-guard label.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass

import requests

from .prices import USER_AGENT, YAHOO_CHART, yahoo_symbol


@dataclass(frozen=True)
class LiveQuote:
    ticker: str
    live_price: float
    prev_close: float | None = None
    gap_pct: float | None = None
    session_state: str = "unknown"  # premarket | regular | afterhours | closed | unknown
    intraday_volume: float | None = None
    as_of_epoch: int | None = None
    market_cap_usd: float | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def _session_from_meta(meta: dict, now_ts: int | None = None) -> str:
    now = int(now_ts if now_ts is not None else time.time())
    periods = meta.get("currentTradingPeriod") or {}
    for key, label in (("pre", "premarket"), ("regular", "regular"), ("post", "afterhours")):
        slot = periods.get(key) or {}
        start = slot.get("start")
        end = slot.get("end")
        if start and end and start <= now <= end:
            return label
    return "closed"


def parse_live_quote(ticker: str, payload: dict, *, now_ts: int | None = None) -> LiveQuote | None:
    """Parse pre-market/intraday live quote from a Yahoo chart response."""
    results = (payload or {}).get("chart", {}).get("result") or []
    if not results:
        return None
    result = results[0]
    meta = result.get("meta") or {}

    session_state = _session_from_meta(meta, now_ts=now_ts)
    reg_price = meta.get("regularMarketPrice")
    reg_price_f = float(reg_price) if reg_price and float(reg_price) > 0 else None

    # Reference close depends on session:
    # - During afterhours/closed, compare the extended price against today's
    #   regular close (`regularMarketPrice`), NOT `chartPreviousClose` (which on
    #   multi-day charts is 2+ days ago and creates fake +20% gap alerts!).
    # - During premarket/regular, compare against `previousClose` (or `chartPreviousClose`).
    if session_state in ("afterhours", "closed") and reg_price_f:
        prev_close_f = reg_price_f
    else:
        raw_prev = meta.get("previousClose") or meta.get("chartPreviousClose")
        prev_close_f = float(raw_prev) if raw_prev and float(raw_prev) > 0 else None

    quotes = (result.get("indicators") or {}).get("quote") or [{}]
    quote = quotes[0] or {}
    closes = quote.get("close") or []
    volumes = quote.get("volume") or []
    timestamps = result.get("timestamp") or []

    live_price: float | None = None
    as_of_epoch: int | None = None
    for idx in range(len(closes) - 1, -1, -1):
        val = closes[idx]
        if val is not None and float(val) > 0:
            live_price = float(val)
            as_of_epoch = int(timestamps[idx]) if idx < len(timestamps) and timestamps[idx] else None
            break

    if live_price is None and reg_price_f:
        live_price = reg_price_f
        as_of_epoch = meta.get("regularMarketTime")

    if live_price is None:
        return None

    gap_pct = (
        round(live_price / prev_close_f - 1.0, 4)
        if prev_close_f
        else None
    )
    reg_vol = meta.get("regularMarketVolume")
    intraday_vol = (
        float(reg_vol)
        if reg_vol is not None and float(reg_vol) > 0
        else (sum(float(v) for v in volumes if v is not None and v > 0) or None)
    )

    mcap_raw = meta.get("marketCap")
    market_cap_usd = float(mcap_raw) if mcap_raw and float(mcap_raw) > 0 else None

    return LiveQuote(
        ticker=ticker.upper(),
        live_price=round(live_price, 2),
        prev_close=round(prev_close_f, 2) if prev_close_f else None,
        gap_pct=gap_pct,
        session_state=session_state,
        intraday_volume=round(intraday_vol, 0) if intraday_vol else None,
        as_of_epoch=as_of_epoch,
        market_cap_usd=round(market_cap_usd, 0) if market_cap_usd else None,
    )


def evaluate_gap_guard(
    gap_pct: float | None,
    *,
    direction: str = "positive",
    atr_pct: float | None = None,
) -> tuple[str, str | None]:
    """Classify a live pre-market/open gap into a guard state and actionable note.

    Thresholds scale with `atr_pct` so high-volatility small-caps/biotechs are
    judged relative to their normal daily range rather than mega-cap % bands.

    Returns `(state, note)` where state is one of:
    `normal`, `breakaway_gap`, `gap_extended`, `sell_the_news`.
    """
    if gap_pct is None:
        return "normal", None

    ext_thresh = max(0.08, (atr_pct * 2.5) if atr_pct else 0.08)
    breakaway_thresh = max(0.015, min(0.04, (atr_pct * 0.5) if atr_pct else 0.015))
    # Keep -2.5% for normal/large-cap volatility; widen up to -6% for >6% ATR small-caps.
    stn_thresh = -max(0.025, min(0.06, (atr_pct * 0.75) if (atr_pct and atr_pct >= 0.06) else 0.025))

    if direction == "positive":
        if gap_pct >= ext_thresh:
            return (
                "gap_extended",
                f"Extended live gap ({gap_pct * 100:+.1f}%) — do not chase open; wait for VWAP/pullback hold",
            )
        if gap_pct <= stn_thresh:
            return (
                "sell_the_news",
                f"Sell-the-news live drop ({gap_pct * 100:+.1f}%) despite positive catalyst — wait for price reclaim",
            )
        if gap_pct >= breakaway_thresh:
            return (
                "breakaway_gap",
                f"Constructive live gap ({gap_pct * 100:+.1f}%) confirming catalyst demand",
            )
    return "normal", None


def fetch_live_quote(
    ticker: str,
    session: requests.Session | None = None,
    timeout: int = 12,
) -> LiveQuote | None:
    """Fetch one ticker's live/pre-market quote. Returns None on any network error."""
    symbol = yahoo_symbol(ticker)
    sess = session or requests.Session()
    try:
        resp = sess.get(
            YAHOO_CHART.format(symbol=symbol),
            params={"range": "1d", "interval": "5m", "includePrePost": "true"},
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return None
        return parse_live_quote(ticker, resp.json())
    except (requests.RequestException, ValueError):
        return None


def fetch_live_quotes(
    tickers: list[str],
    *,
    max_workers: int = 6,
    timeout: int = 12,
) -> dict[str, LiveQuote]:
    """Concurrently fetch live/pre-market quotes for a short list of tickers."""
    unique = list(dict.fromkeys(t.upper() for t in tickers if t))
    if not unique:
        return {}

    def _one(sym: str) -> tuple[str, LiveQuote | None]:
        return sym, fetch_live_quote(sym, timeout=timeout)

    out: dict[str, LiveQuote] = {}
    with ThreadPoolExecutor(max_workers=min(max_workers, len(unique))) as pool:
        for sym, quote in pool.map(_one, unique):
            if quote is not None:
                out[sym] = quote
    return out
