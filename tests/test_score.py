"""The ranking: the fixed score, the features, and the fitted ranker."""
from __future__ import annotations

import math

import pytest

from catalyst_radar.score import (
    DIRECTION_SCORES,
    EVENT_TYPES,
    FEATURE_NAMES,
    EventFeatures,
    FixedRanker,
    direction_sign,
    feature_vector,
    fit_ranker,
    severity_for,
)


def test_priority_score_is_the_documented_formula():
    features = EventFeatures(
        event_type="earnings",
        direction="positive",
        confidence=0.9,
        severity=3.0,
        source_weight=0.7,
        outlets=6,
    )
    expected = 3.0 * 1.0 * 0.7 * math.log1p(6)
    assert features.priority == pytest.approx(expected)


def test_a_bearish_event_scores_below_a_bullish_one():
    bullish = EventFeatures(severity=3.0, direction="positive", source_weight=0.7, outlets=3)
    bearish = EventFeatures(severity=3.0, direction="negative", source_weight=0.7, outlets=3)
    assert bullish.priority > 0 > bearish.priority


def test_an_unclear_direction_is_discounted_not_dropped():
    assert DIRECTION_SCORES["unclear"] == 0.2
    assert DIRECTION_SCORES["neutral"] == 0.0


def test_direction_sign_makes_no_call_for_an_unclear_direction():
    assert direction_sign("positive") == 1
    assert direction_sign("negative") == -1
    assert direction_sign("unclear") == 0
    assert direction_sign("neutral") == 0
    assert direction_sign(None) == 0


def test_the_fixed_scorer_makes_no_call_for_an_unclear_direction():
    ranker = FixedRanker()
    assert ranker.edge(EventFeatures(direction="unclear")) == 0.0
    assert ranker.edge(EventFeatures(direction="negative")) == -1.0


def test_severity_falls_back_for_an_unknown_type():
    assert severity_for("earnings") == 3.0
    assert severity_for("guidance") == 2.0
    assert severity_for("something-new") == 1.0
    assert severity_for(None) == 1.0


def test_the_feature_vector_has_one_row_per_name():
    vector = feature_vector(EventFeatures(event_type="earnings", direction="positive"))
    assert len(vector) == len(FEATURE_NAMES)
    assert vector[0] == 1.0
    assert vector[1] == 1.0          # direction_positive
    assert vector[2] == 0.0          # direction_negative
    assert vector[-1] == 0.0         # type_unknown


def test_the_feature_vector_one_hots_the_event_type():
    vector = feature_vector(EventFeatures(event_type="mna"))
    assert vector[FEATURE_NAMES.index("type_mna")] == 1.0
    assert sum(vector[FEATURE_NAMES.index(f"type_{name}")] for name in EVENT_TYPES) == 1.0


def test_an_unknown_event_type_is_one_hot_as_unknown():
    vector = feature_vector(EventFeatures(event_type="weather"))
    assert vector[FEATURE_NAMES.index("type_unknown")] == 1.0


def _separable_rows(count=400):
    """Rows where one feature predicts the label perfectly."""
    rows = []
    for index in range(count):
        bullish = index % 2 == 0
        features = EventFeatures(
            event_type="earnings",
            direction="positive" if bullish else "negative",
            confidence=1.0,
            severity=3.0,
            source_weight=0.7,
            outlets=1,
        )
        rows.append((features, 1.0 if bullish else 0.0))
    return rows


def test_the_ranker_learns_a_separable_pattern():
    rows = _separable_rows()
    ranker = fit_ranker(rows, l2=0.01, iterations=1500)
    bullish = ranker.probability(EventFeatures(direction="positive", confidence=1.0))
    bearish = ranker.probability(EventFeatures(direction="negative", confidence=1.0))
    assert bullish > 0.8
    assert bearish < 0.2
    assert ranker.train_loss < 0.4


def test_the_ranker_keeps_its_edges_signed():
    ranker = fit_ranker(_separable_rows(), l2=0.01, iterations=1500)
    positive = ranker.edge(EventFeatures(direction="positive", confidence=1.0))
    negative = ranker.edge(EventFeatures(direction="negative", confidence=1.0))
    assert positive > 0
    assert negative < 0


def test_a_probability_is_always_a_probability():
    ranker = fit_ranker(_separable_rows(), l2=1.0, iterations=200)
    for direction in ("positive", "negative", "unclear", "neutral"):
        probability = ranker.probability(EventFeatures(direction=direction, confidence=0.5))
        assert 0.0 <= probability <= 1.0


def test_fitting_on_nothing_is_an_error():
    with pytest.raises(ValueError):
        fit_ranker([])


def test_the_ranker_is_deterministic():
    rows = _separable_rows(100)
    first = fit_ranker(rows, l2=1.0, iterations=300)
    second = fit_ranker(rows, l2=1.0, iterations=300)
    assert first.weights == second.weights
