"""The evaluation harness: the metrics, the splits, the walk-forward loop, and
a check that the harness can see an edge when there is one."""
from __future__ import annotations

import math
import random

import pytest

from catalyst_radar.eval.backtest import (
    Candidate,
    block_permutation_test,
    evaluate,
    permutation_test,
    select,
    week_block,
)
from catalyst_radar.eval.metrics import (
    NOISE_BAND,
    bootstrap_ci,
    classify,
    cluster_bootstrap_ci,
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


# --------------------------------------------------- the dependence-aware tests

def _clustered_picks(companies=20, per_company=20, seed=3):
    """Picks that are correlated inside a company and spread across companies.

    Each company has one return, repeated for all its picks — the same
    company files again next week and moves the same way. Treating those picks
    as independent observations is exactly the mistake the published notes
    warn about.
    """
    rng = random.Random(seed)
    candidates = []
    for company in range(companies):
        excess = rng.uniform(-0.02, 0.02)
        for index in range(per_company):
            candidates.append(
                _candidate("2026-12-01", f"T{company:03d}", excess)
            )
    return candidates


def test_the_clustered_interval_is_never_narrower_than_the_plain_one():
    """Resampling whole companies can only make the interval wider."""
    candidates = _clustered_picks()
    values = [candidate.excess for candidate in candidates]
    clusters: dict[str, list[float]] = {}
    for candidate in candidates:
        clusters.setdefault(candidate.ticker, []).append(candidate.excess)

    plain_low, plain_high = bootstrap_ci(values, draws=800, seed=5)
    cluster_low, cluster_high = cluster_bootstrap_ci(clusters, draws=800, seed=5)

    assert cluster_low <= plain_low
    assert cluster_high >= plain_high


def test_the_clustered_interval_widens_materially_on_correlated_picks():
    """The gap has to be big enough to matter, not just numerically bigger."""
    candidates = _clustered_picks()
    values = [candidate.excess for candidate in candidates]
    clusters: dict[str, list[float]] = {}
    for candidate in candidates:
        clusters.setdefault(candidate.ticker, []).append(candidate.excess)

    plain_low, plain_high = bootstrap_ci(values, draws=800, seed=5)
    cluster_low, cluster_high = cluster_bootstrap_ci(clusters, draws=800, seed=5)

    plain_width = plain_high - plain_low
    cluster_width = cluster_high - cluster_low
    assert cluster_width > plain_width * 1.5


def test_the_clustered_interval_needs_more_than_one_cluster():
    """One cluster is not a sample. There is no interval to give."""
    single_low, single_high = cluster_bootstrap_ci({"A": [0.1, 0.2]})
    empty_low, empty_high = cluster_bootstrap_ci({})

    assert math.isnan(single_low) and math.isnan(single_high)
    assert math.isnan(empty_low) and math.isnan(empty_high)


def test_the_block_permutation_still_finds_a_planted_edge():
    """A stricter null must still see a real edge, or it is just noise."""
    candidates = []
    for week in range(8):
        # Mondays, so each week is its own ISO week and its own block.
        day = f"2026-10-{26 + week * 7:02d}" if week < 2 else f"2026-11-{2 + (week - 2) * 7:02d}"
        for index in range(6):
            excess = 0.05 if index == 0 else -0.005
            candidates.append(_candidate(day, f"W{week}T{index}", excess))
    selection: dict[str, list] = {}
    for candidate in candidates:
        if candidate.excess > 0:
            selection.setdefault(candidate.day, []).append(candidate)
    observed = sum(c.excess for rows in selection.values() for c in rows) / sum(
        len(rows) for rows in selection.values()
    )
    result = block_permutation_test(
        selection, candidates, observed=observed, block_of=week_block, draws=500, seed=11
    )
    assert result["p_value"] < 0.05


def test_the_block_permutation_is_never_more_significant_than_the_whole_window_one():
    """Keeping the market's runs intact can only make the null harder to beat."""
    candidates = []
    for week in range(30):
        day = f"2026-11-{week % 28 + 1:02d}"
        # A week that moves together: the first half is up, the second is down.
        for index in range(4):
            excess = 0.04 if index < 2 else -0.04
            candidates.append(_candidate(day, f"W{week}T{index}", excess))
    picks = [c for c in candidates if c.excess > 0]
    selection: dict[str, list] = {}
    for candidate in picks:
        selection.setdefault(candidate.day, []).append(candidate)
    observed = sum(c.excess for c in picks) / len(picks)

    whole = permutation_test(selection, candidates, observed=observed, draws=500, seed=13)
    blocked = block_permutation_test(
        selection, candidates, observed=observed, block_of=week_block, draws=500, seed=13
    )
    assert blocked["p_value"] >= whole["p_value"]


def test_a_week_is_the_block():
    """Two events in the same week share a block; a month later does not."""
    first = _candidate("2026-11-04", "A", 0.01)
    second = _candidate("2026-11-06", "B", 0.01)
    later = _candidate("2026-12-08", "C", 0.01)
    assert week_block(first) == week_block(second)
    assert week_block(first) != week_block(later)


def test_a_day_the_harness_cannot_parse_still_forms_a_block():
    """A malformed date must not crash the permutation."""
    odd = _candidate("not-a-date", "A", 0.01)
    assert isinstance(week_block(odd), str)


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

# ------------------------------------------------------- what gets published

def _result(channel="news", train_rows=0, report_rows=0, learned=False,
            collection=None, horizon=1):
    """A minimal result, for the tests that only care about the payload."""
    from catalyst_radar.eval.metrics import Metrics
    from catalyst_radar.eval.runner import EvaluationResult, SystemResult

    systems = [SystemResult(name="SYS-FIXED", label="Fixed", kind="fixed",
                             metrics=Metrics(name="SYS-FIXED"))]
    if learned:
        systems.append(SystemResult(name="SYS-LEARNED", label="Learned", kind="learned",
                                     metrics=Metrics(name="SYS-LEARNED")))
    return EvaluationResult(channel=channel, horizon=horizon, split=NEWS_SPLIT,
                             collection=collection,
                             train_rows=train_rows, report_rows=report_rows,
                             report_days=5, systems=systems)


def test_the_payload_publishes_the_size_of_the_train_window():
    """A reader has to be able to see *why* nothing was fitted."""
    from catalyst_radar.eval.report import evaluation_payload

    payload = evaluation_payload([_result(train_rows=1050, report_rows=834)])
    channel = payload["channels"][0]

    assert channel["train_rows"] == 1050
    assert channel["report_rows"] == 834


def test_the_payload_says_whether_anything_was_fitted():
    """The harness refuses to fit below 200 train events; the page says which."""
    from catalyst_radar.eval.report import evaluation_payload

    without = evaluation_payload([_result(train_rows=12)])["channels"][0]
    with_fit = evaluation_payload([_result(train_rows=1050, learned=True)])["channels"][0]

    assert without["fitted"] is False
    assert with_fit["fitted"] is True


def test_the_collection_rule_is_published_with_the_measurement():
    """Two rules, two measurements — and a reader has to be able to tell them apart."""
    from catalyst_radar.eval.report import evaluation_payload
    from catalyst_radar.eval.runner import EvaluationResult

    every = EvaluationResult(channel="news", horizon=1, split=NEWS_SPLIT, collection=None)
    one_rule = EvaluationResult(channel="news", horizon=1, split=NEWS_SPLIT,
                                 collection="backfill")

    payload = evaluation_payload([every, one_rule])

    assert payload["channels"][0]["collection"] == "daily+backfill"
    assert payload["channels"][1]["collection"] == "backfill"

def test_the_summary_table_says_which_collection_rule_each_row_used():
    """Two news rows that look the same but carry different numbers are worse
    than no table at all."""
    from catalyst_radar.eval.report import render_all

    every = _result(train_rows=1896, report_rows=834, learned=True)
    one_rule = _result(train_rows=1864, report_rows=536, learned=True,
                       collection="backfill")

    text = render_all([every, one_rule])

    assert "news (every headline collected)" in text
    assert "news (backfilled headlines only)" in text


def test_an_empty_report_window_says_why_it_is_empty():
    """Zero events because the market has not got there yet is not the same
    thing as zero events because the pipeline broke."""
    from catalyst_radar.eval.report import render

    text = render(_result(train_rows=1883, report_rows=0, horizon=5))

    assert "Nothing in the report window has a 5-day exit yet" in text
    assert "1,883" in text
