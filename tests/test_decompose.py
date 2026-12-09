"""The feature decomposition has to be able to find a feature that matters.

A decomposition that cannot see a planted signal is a picture, not a
measurement — so this file plants one, the way the rest of the harness plants
one, and checks that the feature it plants shows up in the table.

It also checks the two properties the decomposition depends on:

1. a feature left out of the fit is really out of the model, and
2. the contribution carries an interval, because a difference between two
   noisy selections is not a number without one.
"""
from __future__ import annotations

import math

import pytest

from catalyst_radar.eval.backtest import Candidate
from catalyst_radar.eval.decompose import decompose
from catalyst_radar.score import FEATURE_NAMES, EventFeatures, fit_ranker


def _candidate(day, ticker, excess, features):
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


def _planted(rows: int = 900):
    """A market where `confidence` really does predict the move.

    Half the events carry a high confidence and a high excess; half carry a low
    confidence and a low excess. **Nothing else carries the signal** — the
    direction is unclear on every event, the severity and the source weight
    are constant and the event type is the same throughout. That matters: if
    two features carried the same signal, the model could use either one and
    removing one of them would change nothing, which would make the test
    prove less than it looks like it proves.
    """
    candidates = []
    for index in range(rows):
        high = index % 2 == 0
        candidates.append(
            _candidate(
                # The day has to hold a *mix* of the two groups. If every day
                # held only one of them, the high days and the low days would
                # cancel in the average and the objective would read zero no
                # matter what the model learned.
                f"2026-11-{(index // 7) % 28 + 1:02d}",
                f"T{index}",
                0.02 if high else -0.02,
                EventFeatures(
                    event_type="earnings",
                    direction="unclear",
                    confidence=0.9 if high else 0.1,
                    severity=1.0,
                    source_weight=0.3,
                    outlets=1,
                ),
            )
        )
    return candidates


def test_dropping_a_feature_removes_it_from_the_model():
    rows = [(candidate.features, 1.0) for candidate in _planted(200)]
    full = fit_ranker(rows, l2=1.0)
    reduced = fit_ranker(rows, l2=1.0, drop=("severity",))

    assert "severity" in full.feature_names
    assert "severity" not in reduced.feature_names
    assert len(reduced.feature_names) == len(FEATURE_NAMES) - 1
    assert len(reduced.weights) == len(reduced.feature_names)
    assert len(reduced.means) == len(reduced.feature_names) - 1


def test_dropping_an_unknown_feature_is_refused():
    rows = [(candidate.features, 1.0) for candidate in _planted(20)]
    with pytest.raises(KeyError):
        fit_ranker(rows, l2=1.0, drop=("not_a_feature",))


def test_the_decomposition_finds_the_feature_it_planted():
    """The power check: a decomposition that cannot see a signal is a picture."""
    result = decompose(_planted(), l2=1.0)
    by_name = {row["feature"]: row for row in result["features"]}

    assert "confidence" in by_name
    assert by_name["confidence"]["contribution_bps"] > 0.0


def test_every_feature_is_reported_with_an_interval():
    result = decompose(_planted(400), l2=1.0)

    names = {row["feature"] for row in result["features"]}
    assert names == set(FEATURE_NAMES) - {"bias"}
    for row in result["features"]:
        assert not math.isnan(row["contribution_bps"])
        assert not math.isnan(row["ci_low_bps"])
        assert not math.isnan(row["ci_high_bps"])
        assert row["ci_low_bps"] <= row["ci_high_bps"]
        # Established means the interval sits on one side of zero.
        expected = row["ci_low_bps"] > 0.0 or row["ci_high_bps"] < 0.0
        assert row["established"] is expected


def test_the_features_are_ordered_by_contribution():
    result = decompose(_planted(400), l2=1.0)
    contributions = [row["contribution_bps"] for row in result["features"]]
    assert contributions == sorted(contributions, reverse=True)


def test_nothing_to_decompose_is_said_plainly():
    result = decompose([], l2=1.0)
    assert result["features"] == []
    assert result["rows"] == 0
    assert "no" in result["note"].lower() or "nothing" in result["note"].lower()
