"""The baselines and the system's own events must be measured the same way.

The system's events come with their return already stored, computed by
`join.py` — from bars that exclude today's unfinished session. The
baselines' returns are computed by `eval/prices.py`. If the two disagree
about where a position enters and where it exits, the comparison between
them is meaningless — so this file checks that they agree.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from catalyst_radar.eval.prices import PriceLookup
from catalyst_radar.prices import PriceBar, PriceSeries

MARKET_TZ = ZoneInfo("America/New_York")

# The session that is running today, and the four sessions before it. The
# dates are relative, so the test does not start failing the day after it
# was written.
TODAY = datetime.now(MARKET_TZ).strftime("%Y-%m-%d")
DAYS = [
    (datetime.fromisoformat(TODAY) - timedelta(days=offset)).strftime("%Y-%m-%d")
    for offset in (4, 3, 2, 1, 0)
]
CLOSES = {
    "AAPL": [100.0, 101.0, 102.0, 103.0, 104.0],
    "SPY": [200.0, 201.0, 202.0, 203.0, 204.0],
}


class _FakeStore:
    """Just enough store for the price lookup."""

    def __init__(self, bars):
        self._bars = bars

    def price_bars(self, ticker, start=None, end=None):
        rows = self._bars.get(ticker, [])
        return [
            bar for bar in rows
            if (start is None or bar.date >= start) and (end is None or bar.date <= end)
        ]


def _store():
    bars = {
        ticker: [PriceBar(date=day, close=close) for day, close in zip(DAYS, closes)]
        for ticker, closes in CLOSES.items()
    }
    return _FakeStore(bars)


def _closed_series(store, ticker):
    """What `join.py` measures against: the bars before today."""
    bars = [bar for bar in store.price_bars(ticker) if bar.date < TODAY]
    return PriceSeries(bars)


def test_the_lookup_enters_and_exits_where_the_event_join_does():
    store = _store()
    lookup = PriceLookup(store, ["AAPL"], DAYS[0], TODAY)
    series = _closed_series(store, "AAPL")

    for day in DAYS[:4]:
        for rule in ("same", "next"):
            for horizon in (1, 2):
                expected = series.forward_return(day, horizon, entry=rule)
                actual = lookup.forward("AAPL", day, horizon, rule)
                if expected is None:
                    assert actual is None, (day, rule, horizon)
                    continue
                assert actual is not None, (day, rule, horizon)
                assert actual.entry_date == expected["entry_date"], (day, rule, horizon)
                assert actual.exit_date == expected["exit_date"], (day, rule, horizon)
                assert actual.ret == pytest.approx(expected["return"], rel=1e-9)


def test_the_lookup_excludes_the_unfinished_session():
    """Today's bar is published as the session runs, so it is not a close."""
    store = _store()
    lookup = PriceLookup(store, ["AAPL"], DAYS[0], TODAY)
    assert TODAY not in lookup.calendar


def test_a_baseline_cannot_be_measured_on_a_day_the_system_cannot():
    """Yesterday's close into today's unfinished close is not a measurement."""
    store = _store()
    lookup = PriceLookup(store, ["AAPL"], DAYS[0], TODAY)
    series = _closed_series(store, "AAPL")
    assert lookup.forward("AAPL", DAYS[3], 1, "same") is None
    assert series.forward_return(DAYS[3], 1, entry="same") is None


def test_the_benchmark_return_is_the_index_over_the_same_window():
    store = _store()
    lookup = PriceLookup(store, ["AAPL"], DAYS[0], TODAY)
    move = lookup.forward("AAPL", DAYS[0], 1, "next")
    # Entered at the close of the second day, out at the close of the third.
    assert move.entry_date == DAYS[1]
    assert move.exit_date == DAYS[2]
    assert move.ret == pytest.approx(102.0 / 101.0 - 1.0)
    assert move.bench_ret == pytest.approx(202.0 / 201.0 - 1.0)
