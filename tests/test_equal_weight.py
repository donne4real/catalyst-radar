"""B4 — the equal-weighted basket that controls the weighting question.

B0 and B1 are both equal-weighted baskets of the names the corpus mentions, and
both come out ahead of the index. That can mean the events chose good stocks,
or it can mean an equal-weighted basket simply beat a cap-weighted index over
the same years. B4 measures the second explanation on its own.

These tests check the three things that make B4 a fair control:

1. the basket is the equal-weighted mean of its members, and a member that is
   missing a day is left out rather than counted as a zero move;
2. it enters the market on the same rule the baselines in its channel use, so
   the two describe the same window;
3. it ranks nothing and calls nothing, so it is not given a rank correlation or
   a direction it never made.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from catalyst_radar.eval import baselines
from catalyst_radar.eval.prices import EQUAL_WEIGHT_TICKER, PriceLookup, equal_weight_levels
from catalyst_radar.prices import PriceBar

MARKET_TZ = ZoneInfo("America/New_York")

TODAY = datetime.now(MARKET_TZ).strftime("%Y-%m-%d")
DAYS = [
    (datetime.fromisoformat(TODAY) - timedelta(days=offset)).strftime("%Y-%m-%d")
    for offset in (4, 3, 2, 1, 0)
]
CLOSES = {
    "SPY": [200.0, 201.0, 202.0, 203.0, 204.0],
    "AAPL": [100.0, 101.0, 102.0, 103.0, 104.0],
    "MSFT": [100.0, 99.0, 100.0, 101.0, 100.0],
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


def _lookup(members=("AAPL", "MSFT")):
    return PriceLookup(
        _store(),
        ["AAPL"],
        DAYS[0],
        TODAY,
        equal_weight_tickers=list(members),
    )


# --------------------------------------------------------------- the series


def test_the_basket_is_the_mean_of_its_members():
    """Equal weight means equal weight — the mean, not the sum."""
    lookup = _lookup()
    levels = lookup.closes[EQUAL_WEIGHT_TICKER]

    assert levels[DAYS[0]] == pytest.approx(1.0)
    # Day two: AAPL +1%, MSFT −1%, so the mean is zero and the basket is flat.
    assert levels[DAYS[1]] == pytest.approx(1.0)
    # Day three: the mean of the two members' second-day returns.
    expected = ((102.0 / 101.0 - 1.0) + (100.0 / 99.0 - 1.0)) / 2
    assert levels[DAYS[2]] == pytest.approx(1.0 * (1.0 + expected))


def test_a_member_missing_a_day_is_left_out_not_counted_as_no_move():
    """A missing bar is not a zero return — a zero would say the stock died."""
    members = {
        "AAPL": {DAYS[0]: 100.0, DAYS[1]: 110.0, DAYS[2]: 121.0},
        "MSFT": {DAYS[0]: 100.0, DAYS[2]: 100.0},
    }
    levels = equal_weight_levels(members, DAYS[:3])

    # Only AAPL has both ends of the first move: +10%, not +5%.
    assert levels[DAYS[1]] == pytest.approx(1.10)
    # And only AAPL has both ends of the second one.
    assert levels[DAYS[2]] == pytest.approx(1.10 * 1.10)


def test_the_basket_needs_at_least_two_days_to_exist():
    assert equal_weight_levels({}, [DAYS[0]]) == {}
    assert equal_weight_levels({"AAPL": {DAYS[0]: 100.0}}, [DAYS[0], DAYS[1]])


def test_the_basket_is_built_from_the_watchlist_not_the_mentioned_names():
    """The basket must not change with the news, or the two rules stop matching."""
    only_aapl = _lookup(members=("AAPL",))
    both = _lookup(members=("AAPL", "MSFT"))

    aapl_levels = only_aapl.closes[EQUAL_WEIGHT_TICKER]
    both_levels = both.closes[EQUAL_WEIGHT_TICKER]

    assert aapl_levels[DAYS[1]] == pytest.approx(1.01)
    assert both_levels[DAYS[1]] == pytest.approx(1.0)


# ------------------------------------------------------------- the baseline


def test_b4_enters_on_the_rule_it_is_given():
    """A control measured over a different window is not a control."""
    lookup = _lookup()

    same = baselines.b4_equal_weight(lookup, DAYS[:3], horizon=1, rule="same")
    after = baselines.b4_equal_weight(lookup, DAYS[:3], horizon=1, rule="next")

    assert same["rule"] == "same"
    assert after["rule"] == "next"

    same_move = lookup.forward(EQUAL_WEIGHT_TICKER, DAYS[0], 1, rule="same")
    after_move = lookup.forward(EQUAL_WEIGHT_TICKER, DAYS[0], 1, rule="next")

    assert same["picks"][0].ret == pytest.approx(same_move.ret)
    assert after["picks"][0].ret == pytest.approx(after_move.ret)
    # The two rules describe different windows, so they give different numbers.
    assert same["picks"][0].ret != after["picks"][0].ret


def test_the_basket_makes_no_call_and_ranks_nothing():
    """It is bought and held. It never says which way a stock is going."""
    result = baselines.b4_equal_weight(_lookup(), DAYS[:3], horizon=1, rule="same")

    assert result["picks"]
    for pick in result["picks"]:
        assert pick.predicted_sign == 0
        assert pick.score == 0.0


def test_the_baskets_excess_is_measured_against_the_index():
    """The number that matters is the basket against the index, like every other."""
    lookup = _lookup()
    result = baselines.b4_equal_weight(lookup, DAYS[:3], horizon=1, rule="same")

    for pick in result["picks"]:
        move = lookup.forward(EQUAL_WEIGHT_TICKER, pick.day, 1, rule="same")
        assert pick.ret == pytest.approx(move.ret)
        assert pick.bench_ret == pytest.approx(move.bench_ret)
        assert pick.excess == pytest.approx(move.excess)


# ------------------------------------------------------------- the rule mix


class _FakeMentions:
    def __init__(self, first_seen):
        self.first_seen = first_seen


def test_the_dominant_entry_rule_is_counted_not_assumed():
    """Which rule the pool uses is a fact about the corpus, not a choice."""
    mostly_morning = _FakeMentions({
        (DAYS[0], "AAPL"): "09:30",
        (DAYS[1], "AAPL"): "20:00",
        (DAYS[2], "AAPL"): "10:15",
    })
    assert baselines.dominant_entry_rule(mostly_morning, DAYS[0], DAYS[4]) == "same"

    mostly_evening = _FakeMentions({
        (DAYS[0], "AAPL"): "20:00",
        (DAYS[1], "AAPL"): "21:30",
    })
    assert baselines.dominant_entry_rule(mostly_evening, DAYS[0], DAYS[4]) == "next"


def test_a_name_outside_the_window_is_not_counted():
    """The rule is counted over the window being measured, and no wider."""
    mentions = _FakeMentions({
        (DAYS[0], "AAPL"): "20:00",
        ("1999-01-04", "AAPL"): "09:30",
    })
    assert baselines.dominant_entry_rule(mentions, DAYS[0], DAYS[4]) == "next"


def test_an_empty_window_falls_back_to_the_conservative_rule():
    """No names means no rule; the conservative reading stands."""
    mentions = _FakeMentions({})
    assert baselines.dominant_entry_rule(mentions, DAYS[0], DAYS[4]) == "next"


# ------------------------------------------------------------- the published


def test_the_basket_profile_is_measured_from_the_series():
    """A control the reader cannot inspect is a claim, not a measurement."""
    lookup = _lookup()
    profile = baselines.basket_profile(lookup)

    assert profile["basket_members_min"] == 2
    assert profile["basket_members_max"] == 2
    assert profile["basket_days"] == len(lookup.calendar) - 1
    for key in (
        "basket_volatility_annualised",
        "index_volatility_annualised",
        "basket_correlation_with_index",
    ):
        assert not math.isnan(profile[key]), key


def test_the_basket_note_never_publishes_a_missing_number():
    """A dash is the honest reading of a number that could not be measured."""
    from catalyst_radar.eval.runner import _basket_note

    blank = {
        "basket_volatility_annualised": float("nan"),
        "index_volatility_annualised": float("nan"),
        "basket_correlation_with_index": float("nan"),
        "basket_members_min": 0,
        "basket_members_max": 0,
        "basket_days": 0,
    }
    note = _basket_note(blank, 101)

    assert "nan" not in note
    assert "—" in note


def _result_with_b4():
    from catalyst_radar.eval.metrics import Metrics
    from catalyst_radar.eval.runner import EvaluationResult, SystemResult
    from catalyst_radar.eval.splits import split_for

    return EvaluationResult(
        channel="filing",
        horizon=5,
        split=split_for("filing"),
        systems=[
            SystemResult("SYS-LEARNED", "Learned ranker", "system",
                         Metrics(name="SYS-LEARNED", mean_excess_bps=24.3)),
            SystemResult("B0", "Random name", "baseline",
                         Metrics(name="B0", mean_excess_bps=13.7)),
            SystemResult("B4", "Equal-weighted basket of the watchlist", "baseline",
                         Metrics(name="B4", mean_excess_bps=12.1)),
        ],
    )


def test_the_report_compares_the_system_against_b4_and_b0():
    """The weighting control has to be in the comparison, or it is not a control."""
    from catalyst_radar.eval.report import _verdict

    lines = _verdict(_result_with_b4())

    assert any("B4" in line for line in lines)
    assert any("B0" in line for line in lines)


def test_the_payload_publishes_b4():
    """A number nobody can read is not a published measurement."""
    from catalyst_radar.eval.report import evaluation_payload

    payload = evaluation_payload([_result_with_b4()])
    systems = payload["channels"][0]["systems"]

    assert "B4" in systems
    assert systems["B4"]["mean_excess_bps"] == pytest.approx(12.1)
