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
from datetime import date, datetime, timedelta
from bisect import bisect_right
from zoneinfo import ZoneInfo

MARKET_TZ = ZoneInfo("America/New_York")

# The synthetic ticker the equal-weighted basket is filed under. It is not a
# security — it is the basket itself, written as a price series so the same
# forward-return code can measure it.
EQUAL_WEIGHT_TICKER = "EQW100"


def equal_weight_levels(
    members: dict[str, dict[str, float]],
    calendar: list[str],
) -> dict[str, float]:
    """The equal-weighted basket of the watchlist, as a price series.

    Every trading day the basket holds one unit of every member present that
    day, so its daily return is the mean of the members' daily returns. A
    member missing a day — listed later, or halted — is left out of that day's
    average rather than counted as a zero return, because a zero would say the
    stock fell to nothing.

    **Why this exists.** The baselines draw from the names the corpus mentions,
    and they come out ahead of the index. That can mean the events selected good
    stocks, or it can mean an equal-weighted basket simply beat a
    cap-weighted one over the same years. This series is the second
    explanation, measured: if it lands near the baselines' number, the
    baselines' number was never about the events.

    The series starts at 1.0 and compounds, so it reads like any other price
    series.
    """
    if len(calendar) < 2:
        return {}
    levels: dict[str, float] = {calendar[0]: 1.0}
    level = 1.0
    for previous, day in zip(calendar, calendar[1:]):
        returns = []
        for closes in members.values():
            before = closes.get(previous)
            after = closes.get(day)
            if before and after:
                returns.append(after / before - 1.0)
        if returns:
            level *= 1.0 + sum(returns) / len(returns)
        levels[day] = level
    return levels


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
        equal_weight_tickers=None,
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
        # Today's session is unfinished: the price source publishes the day's
        # bar as the session runs, so measuring an exit against it would make
        # the result depend on what time you happened to run. The event join
        # excludes it, and the baselines have to exclude it too — otherwise a
        # baseline could be measured on a day the system's own events cannot
        # be measured on.
        today = datetime.now(MARKET_TZ).strftime("%Y-%m-%d")
        benchmark_bars = [bar for bar in benchmark_bars if bar.date < today]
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
                if bar.close is not None and bar.date < today
            ]
            if bars:
                self.closes[ticker] = {bar.date: bar.close for bar in bars}

        # The equal-weighted basket of the watchlist. It is built from the
        # store's own bars, so it needs no new data source, and it is built
        # from the **watchlist** rather than from the names the corpus happens
        # to mention — otherwise the basket would change with the news, and
        # the two collection rules would not be comparable.
        members = equal_weight_tickers if equal_weight_tickers is not None else tickers
        member_closes: dict[str, dict[str, float]] = {}
        for ticker in sorted(set(members)):
            if ticker == self.benchmark:
                continue
            if ticker in self.closes:
                member_closes[ticker] = self.closes[ticker]
                continue
            bars = [
                bar for bar in store.price_bars(ticker, calendar_start, calendar_end)
                if bar.close is not None and bar.date < today
            ]
            if bars:
                member_closes[ticker] = {bar.date: bar.close for bar in bars}
        self.equal_weight_members = member_closes
        self.equal_weight = equal_weight_levels(member_closes, self.calendar)
        if self.equal_weight:
            self.closes[EQUAL_WEIGHT_TICKER] = self.equal_weight

    def entry_index(self, day: str, rule: str) -> int | None:
        """Where the entry sits on the trading calendar."""
        if not self.calendar:
            return None
        if rule == "same":
            index = bisect_right(self.calendar, day) - 1
            return index if index >= 0 else None
        index = bisect_right(self.calendar, day)
        return index if index < len(self.calendar) else None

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
