"""The evaluation harness: the metrics, the splits, the walk-forward loop, and
a check that the harness can see an edge when there is one."""
from __future__ import annotations

import math
import random

import pytest

from catalyst_radar.eval.backtest import Candidate, evaluate, permutation_test, select
from catalyst_radar.eval.metrics import (
    NOISE_BAND,
    bootstrap_ci,
    classify,
    coverage,
    directional_hit_rate,
    hit_rate,
    mean_bps,
    spearman,
    turnover,
)
from catalyst_radar.eval.splits import FILINGS_SPLIT, NEWS_SPLIT, split_for
from catalyst_radar.score import EventFeatures, FixedRanker, fit_ranker


# ------------------------------------------------------------------ metrics

def test_classify_respects_the_noise_band():
    assert classify(0.05) == 1
    assert classify(-0.05) == -1
    assert classify(0.001) == 0
    assert classify(None) == 0


def test_a_move_inside_the_band_is_not_a_hit():
    """Only the move beyond the band counts — a miss inside it is a miss."""
    rate, count = hit_rate([0.01, 0.001, -0.001, -0.01])
    assert count == 4
    assert rate == 0.25


def test_the_hit_rate_counts_only_moves_beyond_the_band():
    rate, _ = hit_rate([0.01, 0.02, -0.01])
    assert rate == pytest.approx(2 / 3)


def test_directional_hit_rate_ignores_the_events_with_no_call():
    rate, count = directional_hit_rate([(0, 0.05), (1, 0.05), (1, -0.05)])
    assert count == 2
    assert rate == 0.5


def test_directional_hit_rate_counts_a_move_inside_the_band_as_a_miss():
    rate, _ = directional_hit_rate([(1, 0.001)])
    assert rate == 0.0


def test_mean_bps_converts_to_basis_points():
    assert mean_bps([0.01, -0.01]) == pytest.approx(0.0)
    assert mean_bps([0.02]) == pytest.approx(200.0)


def test_the_bootstrap_interval_brackets_the_mean():
    values = [0.01, -0.005, 0.02, 0.002, -0.01, 0.03]
    low, high = bootstrap_ci(values, draws=500, seed=1)
    assert low < mean_bps(values) < high


def test_spearman_is_one_for_a_monotone_relationship():
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)


def test_spearman_is_minus_one_for_an_inverted_one():
    assert spearman([1, 2, 3, 4], [40, 30, 20, 10]) == pytest.approx(-1.0)


def test_spearman_needs_three_points():
    assert math.isnan(spearman([1, 2], [1, 2]))


def test_turnover_is_one_when_the_basket_changes_every_day():
    picks = {"d1": {"A"}, "d2": {"B"}, "d3": {"C"}}
    assert turnover(picks) == pytest.approx(1.0)


def test_turnover_is_zero_when_the_basket_never_changes():
    picks = {"d1": {"A"}, "d2": {"A"}, "d3": {"A"}}
    assert turnover(picks) == pytest.approx(0.0)


def test_coverage_is_the_share_of_days_with_a_pick():
    assert coverage(3, 4) == pytest.approx(0.75)


# ------------------------------------------------------------------- splits

def test_the_splits_do_not_overlap():
    for split in (FILINGS_SPLIT, NEWS_SPLIT):
        assert split.train_end < split.report_start
        assert split.in_train(split.train_start)
        assert not split.in_report(split.train_start)
        assert split.in_report(split.report_start)
        assert not split.in_train(split.report_start)


def test_split_for_finds_the_channel():
    assert split_for("filing").name == "filings"
    assert split_for("news").name == "news"
    assert split_for("filings").name == "filings"


def test_split_for_raises_on_an_unknown_channel():
    with pytest.raises(KeyError):
        split_for("astrology")


# --------------------------------------------------------------- candidates

def _candidate(day, ticker, excess, score_features=None, direction="unclear"):
    features = score_features or EventFeatures()
    return Candidate(
        day=day,
        ticker=ticker,
        source_kind="news",
        source_id=1,
        extractor="test",
        features=features,
        ret=excess,
        bench_ret=0.0,
    )


def test_select_takes_the_top_decile_of_the_day():
    candidates = []
    for index in range(10):
        features = EventFeatures(direction="positive", severity=1.0 + index)
        candidates.append(_candidate("2026-12-01", f"T{index}", 0.01, features))
    selection = select(candidates, FixedRanker(), top_fraction=0.1)
    assert len(selection["2026-12-01"]) == 1
    assert selection["2026-12-01"][0].ticker == "T9"


def test_select_keeps_one_story_per_ticker():
    features_low = EventFeatures(direction="positive", severity=1.0)
    features_high = EventFeatures(direction="positive", severity=3.0)
    candidates = [
        _candidate("2026-12-01", "AAPL", 0.01, features_low),
        _candidate("2026-12-01", "AAPL", 0.02, features_high),
    ]
    selection = select(candidates, FixedRanker(), top_fraction=0.5)
    assert len(selection["2026-12-01"]) == 1
    assert selection["2026-12-01"][0].score > 0


def test_select_always_keeps_at_least_one():
    candidates = [_candidate("2026-12-01", "AAPL", 0.01)]
    selection = select(candidates, FixedRanker(), top_fraction=0.1)
    assert len(selection["2026-12-01"]) == 1


def test_evaluate_counts_the_picks_and_the_days():
    candidates = [
        _candidate("2026-12-01", "AAPL", 0.02, EventFeatures(direction="positive")),
        _candidate("2026-12-02", "MSFT", -0.02, EventFeatures(direction="negative")),
    ]
    selection = select(candidates, FixedRanker(), top_fraction=1.0)
    metrics = evaluate(selection, candidates, ["2026-12-01", "2026-12-02"])
    assert metrics.picks == 2
    assert metrics.hit_rate == pytest.approx(0.5)
    # The fixed scorer calls from the extractor's direction: both calls here
    # were right, so both count.
    assert metrics.directional_hit_rate == pytest.approx(1.0)
    assert metrics.directional_calls == 2


def test_coverage_counts_trading_days_only():
    candidates = [_candidate("2026-12-06", "AAPL", 0.02, EventFeatures(direction="positive"))]
    selection = select(candidates, FixedRanker(), top_fraction=1.0)
    metrics = evaluate(
        selection,
        candidates,
        ["2026-12-01", "2026-12-02"],
        trading_days={"2026-12-01", "2026-12-02"},
    )
    assert metrics.days_with_picks == 0
    assert metrics.coverage == pytest.approx(0.0)


# --------------------------------------------------------- permutation test

def test_the_permutation_test_null_is_not_the_observed_value():
    """Shuffling among the picks alone would leave their mean unchanged.

    The null has to be built from the whole window, so the test is that the
    null mean is the population's mean rather than the picks' mean.
    """
    candidates = [
        _candidate("2026-12-01", f"T{index}", 0.001 * (index + 1),
                   EventFeatures(direction="positive"))
        for index in range(10)
    ]
    selection = select(candidates, FixedRanker(), top_fraction=0.2)
    observed = sum(c.excess for c in selection["2026-12-01"]) / len(selection["2026-12-01"])
    result = permutation_test(selection, candidates, observed=observed, draws=200, seed=3)
    assert result["null_mean_bps"] != pytest.approx(observed * 10_000.0)
    assert 0.0 < result["p_value"] <= 1.0


def test_the_permutation_test_finds_a_planted_selection():
    """A selection that only ever picks the winners should be significant."""
    candidates = []
    for index in range(60):
        excess = 0.05 if index % 6 == 0 else -0.005
        candidates.append(_candidate("2026-12-01", f"T{index}", excess))
    selection = {
        "2026-12-01": [candidate for candidate in candidates if candidate.excess > 0]
    }
    observed = sum(c.excess for c in selection["2026-12-01"]) / len(selection["2026-12-01"])
    result = permutation_test(selection, candidates, observed=observed, draws=500, seed=11)
    assert result["p_value"] < 0.05


# ------------------------------------------------------------------ power

def _synthetic_market(days=150, per_day=12, seed=7):
    """A market with one planted, learnable edge.

    One candidate a day is genuinely more likely to go up — it is the one
    with high severity, high confidence and high source weight, so a ranker
    can learn to pick it. Everything else is noise.
    """
    rng = random.Random(seed)
    candidates = []
    for day_index in range(days):
        day = f"2020-{1 + (day_index // 28):02d}-{1 + (day_index % 28):02d}"
        for slot in range(per_day):
            planted = slot == 0
            if planted:
                features = EventFeatures(
                    event_type="earnings",
                    direction="positive",
                    confidence=0.95,
                    severity=3.0,
                    source_weight=0.9,
                    outlets=4,
                )
                excess = 0.03 if rng.random() < 0.65 else -0.03
            else:
                features = EventFeatures(
                    event_type="other",
                    direction="unclear",
                    confidence=0.3,
                    severity=1.0,
                    source_weight=0.3,
                    outlets=1,
                )
                excess = rng.gauss(0.0, 0.02)
            candidates.append(_candidate(day, f"T{slot}", excess, features))
    return candidates


def test_the_harness_finds_a_planted_edge():
    """The harness has the power to see an edge, so a null means a null.

    This is the check that makes the null result meaningful: the same
    code, the same metrics and the same permutation test, run against a
    market where the edge is real.
    """
    candidates = _synthetic_market()
    features_rows = [
        (candidate.features, 1.0 if candidate.excess > NOISE_BAND else
         (0.0 if candidate.excess < -NOISE_BAND else 0.5))
        for candidate in candidates
    ]
    ranker = fit_ranker(features_rows, l2=1.0, iterations=1500)

    days = sorted({candidate.day for candidate in candidates})
    selection = select(candidates, ranker, top_fraction=0.1)
    metrics = evaluate(selection, candidates, days)

    assert metrics.hit_rate > 0.55
    assert metrics.mean_excess_bps > 20.0

    observed = metrics.mean_excess_bps / 10_000.0
    result = permutation_test(selection, candidates, observed=observed, draws=500, seed=5)
    assert result["p_value"] < 0.05


def test_the_harness_reports_a_null_on_a_market_with_no_edge():
    """And a null on a market without one."""
    rng = random.Random(3)
    candidates = []
    for day_index in range(150):
        day = f"2020-{1 + (day_index // 28):02d}-{1 + (day_index % 28):02d}"
        for slot in range(12):
            features = EventFeatures(
                event_type="earnings" if slot == 0 else "other",
                direction="positive" if slot == 0 else "unclear",
                confidence=0.95 if slot == 0 else 0.3,
                severity=3.0 if slot == 0 else 1.0,
                source_weight=0.9 if slot == 0 else 0.3,
                outlets=4 if slot == 0 else 1,
            )
            candidates.append(_candidate(day, f"T{slot}", rng.gauss(0.0, 0.02), features))

    features_rows = [
        (candidate.features, 1.0 if candidate.excess > NOISE_BAND else
         (0.0 if candidate.excess < -NOISE_BAND else 0.5))
        for candidate in candidates
    ]
    ranker = fit_ranker(features_rows, l2=1.0, iterations=1500)
    days = sorted({candidate.day for candidate in candidates})
    selection = select(candidates, ranker, top_fraction=0.1)
    metrics = evaluate(selection, candidates, days)

    observed = metrics.mean_excess_bps / 10_000.0
    result = permutation_test(selection, candidates, observed=observed, draws=500, seed=5)
    assert result["p_value"] > 0.05
