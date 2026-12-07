"""Price lookups for the baseline baskets.

The system's own events arrive with their return already measured and stored.
The baselines do not: they pick names the system never flagged, so their
returns have to be looked up here.

**The entry rule is the same one the system's events get.** A name mentioned
at 09:00 is tradable at that day's close; a name first mentioned at 21:00 is
not. The baselines are handed the earliest mention time for each name, so
neither side is advantaged by the rule.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


def _shift(day: str, days: int) -> str:
    try:
        return (date.fromisoformat(day) + timedelta(days=days)).isoformat()
    except (TypeError, ValueError):
        return day


@dataclass(frozen=True)
class ForwardMove:
    """One measured move."""
    entry_date: str
    entry_close: float
    exit_date: str
    exit_close: float
    ret: float
    bench_ret: float

    @property
    def excess(self) -> float:
        return self.ret - self.bench_ret


class PriceLookup:
    """Closes for a set of tickers, and the trading calendar they share."""
    def __init__(
        self,
        store,
        tickers,
        start: str,
        end: str,
        *,
        benchmark: str = "SPY",
        padding_days: int = 20,
    ):
        self.benchmark = benchmark
        self.start = start
        self.end = end
        calendar_start = _shift(start, -padding_days)
        calendar_end = _shift(end, padding_days)

        benchmark_bars = [
            bar for bar in store.price_bars(benchmark, calendar_start, calendar_end)
            if bar.close is not None
        ]
        self.calendar = [bar.date for bar in benchmark_bars]
        self.closes: dict[str, dict[str, float]] = {
            benchmark: {bar.date: bar.close for bar in benchmark_bars}
        }
        self._index = {day: position for position, day in enumerate(self.calendar)}

        for ticker in sorted(set(tickers)):
            if ticker in self.closes:
                continue
            bars = [
                bar for bar in store.price_bars(ticker, calendar_start, calendar_end)
                if bar.close is not None
            ]
            if bars:
                self.closes[ticker] = {bar.date: bar.close for bar in bars}

    def entry_index(self, day: str, rule: str) -> int | None:
        """Where the entry sits on the trading calendar."""
        if not self.calendar:
            return None
        if rule == "same":
            candidates = [i for i, d in enumerate(self.calendar) if d <= day]
            return candidates[-1] if candidates else None
        for position, calendar_day in enumerate(self.calendar):
            if calendar_day > day:
                return position
        return None

    def forward(self, ticker: str, day: str, horizon: int, rule: str = "next") -> ForwardMove | None:
        """The move from the entry close to the close `horizon` days later."""
        index = self.entry_index(day, rule)
        if index is None:
            return None
        exit_index = index + int(horizon)
        if exit_index >= len(self.calendar):
            return None

        entry_date = self.calendar[index]
        exit_date = self.calendar[exit_index]

        closes = self.closes.get(ticker) or {}
        entry_close = closes.get(entry_date)
        exit_close = closes.get(exit_date)
        if not entry_close or not exit_close:
            return None

        bench = self.closes.get(self.benchmark) or {}
        bench_entry = bench.get(entry_date)
        bench_exit = bench.get(exit_date)
        bench_ret = None
        if bench_entry and bench_exit:
            bench_ret = bench_exit / bench_entry - 1.0

        return ForwardMove(
            entry_date=entry_date,
            entry_close=entry_close,
            exit_date=exit_date,
            exit_close=exit_close,
            ret=exit_close / entry_close - 1.0,
            bench_ret=bench_ret if bench_ret is not None else 0.0,
        )

    def benchmark_return(self, day: str, horizon: int, rule: str = "next") -> float | None:
        """The benchmark's own move over the same window."""
        index = self.entry_index(day, rule)
        if index is None:
            return None
        exit_index = index + int(horizon)
        if exit_index >= len(self.calendar):
            return None
        bench = self.closes.get(self.benchmark) or {}
        entry = bench.get(self.calendar[index])
        exit_close = bench.get(self.calendar[exit_index])
        if not entry or not exit_close:
            return None
        return exit_close / entry - 1.0

    def trading_days(self, start: str | None = None, end: str | None = None) -> list[str]:
        """The trading days in a window."""
        return [
            day for day in self.calendar
            if (start is None or day >= start) and (end is None or day <= end)
        ]
