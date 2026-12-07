"""Daily price bars and the forward-return join.

**Where the prices come from.** The Yahoo Finance chart endpoint: keyless, no
account, and one request per ticker returns the whole history. It is an
unofficial endpoint, so a failure is an expected failure mode here and not
an exception — the ticker is recorded as missing and the run continues.

**Two decisions that matter for the backtest:**

1. **Which symbol.** Yahoo writes class-B tickers with a hyphen (`BRK-B`)
   where the watchlist uses a dot (`BRK.B`).
2. **When you can trade.** A headline published on day D is not tradable at
   D's close — you learn about it after. So the entry is the close of the
   first trading day *after* D, and the exit is the close `h` trading days
   later. The same-day variant is available for comparison, because the
   honest answer depends on how late in the day the news landed.
"""
from __future__ import annotations

import json
import time
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

YAHOO_CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"

# Yahoo asks for a browser-like agent. The SEC wants a contact address; this
# endpoint wants the other thing.
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CatalystRadar/0.1"

# The index and the ETF the baselines are measured against.
BENCHMARKS = {"SPY": "SPY", "^GSPC": "^GSPC"}


@dataclass(frozen=True)
class PriceBar:
    """One trading day."""

    date: str
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    volume: float | None = None


def yahoo_symbol(ticker: str) -> str:
    """`BRK.B` → `BRK-B`. Yahoo uses the hyphen spelling."""
    return (ticker or "").strip().upper().replace(".", "-")


def _round(value):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else round(number, 6)


def parse_chart(payload: dict, timezone_name: str = "America/New_York") -> list[PriceBar]:
    """Turn a chart response into daily bars.

    The timestamps are the moment the bar opened, so the date is taken in
    the exchange's own timezone — otherwise a bar that opened at 09:30 EST
    would land on the previous UTC day for part of the year.
    """
    results = (payload or {}).get("chart", {}).get("result") or []
    if not results:
        return []
    result = results[0]
    quotes = (result.get("indicators") or {}).get("quote") or [{}]
    quote = quotes[0] or {}

    zone = ZoneInfo(timezone_name)
    timestamps = result.get("timestamp") or []
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    volumes = quote.get("volume") or []

    bars: list[PriceBar] = []
    for index, stamp in enumerate(timestamps):
        day = datetime.fromtimestamp(stamp, timezone.utc).astimezone(zone).strftime("%Y-%m-%d")
        bars.append(
            PriceBar(
                date=day,
                open=_round(opens[index] if index < len(opens) else None),
                high=_round(highs[index] if index < len(highs) else None),
                low=_round(lows[index] if index < len(lows) else None),
                close=_round(closes[index] if index < len(closes) else None),
                volume=_round(volumes[index] if index < len(volumes) else None),
            )
        )
    return bars


def fetch_bars(
    ticker: str,
    session: requests.Session | None = None,
    timeout: int = 60,
    cache_dir: Path | None = None,
    retries: int = 3,
    start_date: str | None = None,
) -> list[PriceBar]:
    """Every daily bar for one ticker. Cached, so a re-run costs no request.

    `start_date` asks for a window instead of the whole history — the daily
    job only needs the last few weeks, and a small response every day is
    cheaper than a megabyte per ticker.
    """
    symbol = yahoo_symbol(ticker)
    window = (start_date or "").replace("-", "") or "all"
    cache_path = None
    if cache_dir:
        cache_path = (
            Path(cache_dir) / "prices" / f"{symbol.replace('^', '_')}_{window}.json"
        )
        if cache_path.exists():
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
            return parse_chart(payload)

    session = session or requests.Session()
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    last_error = ""

    params: dict = {"period2": int(time.time()), "interval": "1d"}
    if start_date:
        params["period1"] = int(
            datetime.strptime(start_date, "%Y-%m-%d")
            .replace(tzinfo=timezone.utc)
            .timestamp()
        )
    else:
        params["period1"] = 0

    for attempt in range(retries):
        try:
            response = session.get(
                YAHOO_CHART.format(symbol=symbol),
                params=params,
                headers=headers,
                timeout=timeout,
            )
            if response.status_code == 200:
                payload = response.json()
                if payload.get("chart", {}).get("result"):
                    if cache_path:
                        cache_path.parent.mkdir(parents=True, exist_ok=True)
                        cache_path.write_text(json.dumps(payload), encoding="utf-8")
                    return parse_chart(payload)
                last_error = "no data in the response"
            elif response.status_code == 404:
                return []
            else:
                last_error = f"HTTP {response.status_code}"
        except (requests.RequestException, ValueError) as exc:
            last_error = str(exc)
        time.sleep(2 ** attempt)

    raise RuntimeError(f"could not fetch prices for {ticker}: {last_error}")


class PriceSeries:
    """Bars in date order, with a lookup that does not walk the whole series.

    The join measures tens of thousands of events against the same handful
    of price histories, so the lookup has to be a binary search rather than
    a scan — and the sort happens once, when the series is built.
    """

    def __init__(self, bars):
        usable = [bar for bar in bars if bar.close is not None]
        usable.sort(key=lambda bar: bar.date)
        self.bars = usable
        self.dates = [bar.date for bar in usable]

    def __len__(self) -> int:
        return len(self.bars)

    def index_after(self, day: str) -> int | None:
        """The first bar on or after the day after `day`."""
        index = bisect_right(self.dates, day)
        return index if index < len(self.bars) else None

    def index_on_or_before(self, day: str) -> int | None:
        """The last bar on or before `day`."""
        index = bisect_right(self.dates, day) - 1
        return index if index >= 0 else None

    def close_on(self, day: str) -> float | None:
        index = bisect_left(self.dates, day)
        if index < len(self.dates) and self.dates[index] == day:
            return self.bars[index].close
        return None

    def forward_return(
        self, event_date: str, horizon_days: int = 1, entry: str = "next"
    ) -> dict | None:
        """The return from the close you could trade at to the close `h` days later."""
        if not self.bars:
            return None
        if entry == "same":
            index = self.index_on_or_before(event_date)
        else:
            index = self.index_after(event_date)
        if index is None:
            return None

        exit_index = index + int(horizon_days)
        if exit_index >= len(self.bars):
            return None

        entry_bar = self.bars[index]
        exit_bar = self.bars[exit_index]
        if not entry_bar.close:
            return None

        return {
            "entry_date": entry_bar.date,
            "entry_close": entry_bar.close,
            "exit_date": exit_bar.date,
            "exit_close": exit_bar.close,
            "return": exit_bar.close / entry_bar.close - 1.0,
            "trading_days": exit_index - index,
        }


def forward_return(
    bars: list[PriceBar],
    event_date: str,
    horizon_days: int = 1,
    entry: str = "next",
) -> dict | None:
    """The return from the close you could trade at to the close `h` days later.

    `entry="next"` takes the close of the first trading day *after* the
    event date — the conservative reading, since the news was out before you
    could act on the event day's close. `entry="same"` takes the close of the
    event day itself.

    Returns `None` when there is not enough history to measure the horizon.
    """
    return PriceSeries(bars).forward_return(event_date, horizon_days, entry)


def forward_returns(
    bars: list[PriceBar],
    event_date: str,
    horizons: tuple[int, ...] = (1, 5),
) -> dict[int, dict | None]:
    """The same measurement at several horizons."""
    return {horizon: forward_return(bars, event_date, horizon) for horizon in horizons}
