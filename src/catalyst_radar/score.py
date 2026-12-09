"""The ranking — what the system puts at the top of the list.

Two scorers live here, and they are reported side by side.

**`FixedRanker`** is the hand-designed score from the design document:

    priority = severity × direction_score × source_weight × log(1 + outlets)

Nothing in it is fitted. It is the score the design starts from, and it is
the honest control for the learned one: a system that never learned anything
cannot be said to have been tuned on a window.

**`LearnedRanker`** is the tuned one. An L2-regularised logistic regression
over the same features, fitted on the **train window only**, estimating the
chance that the stock beats the index by more than the noise band. Its output
is a probability, and the ranking is by how far that probability sits from a
coin flip.

Both are trained on the train window and evaluated on a disjoint report
window. The l2 strength is chosen on the train window too — never on the
report window, and the train score of the chosen value is reported next to
the report score so the gap between them is visible.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

# The event vocabulary. One list for both channels, so a model fitted on the
# filings channel and one fitted on the news channel are comparable.
EVENT_TYPES: tuple[str, ...] = (
    "earnings",
    "guidance",
    "mna",
    "management",
    "regulatory",
    "product",
    "litigation",
    "financing",
    "macro",
    "other",
    "unknown",
)

# Materiality by event type. This is the severity term of the design
# document's formula; it is derived from the event type rather than asked of
# the extractor, so the same number is available on both channels.
SEVERITY_BY_TYPE: dict[str, float] = {
    "earnings": 3.0,
    "guidance": 2.0,
    "mna": 3.0,
    "management": 2.0,
    "regulatory": 3.0,
    "product": 2.0,
    "litigation": 3.0,
    "financing": 2.0,
    "macro": 1.0,
    "other": 1.0,
    "unknown": 1.0,
}

# The direction term of the design document's formula. An unclear direction
# is discounted rather than dropped, so a hedged headline still ranks below a
# clear one.
DIRECTION_SCORES: dict[str, float] = {
    "positive": 1.0,
    "negative": -1.0,
    "neutral": 0.0,
    "unclear": 0.2,
}

FEATURE_NAMES: tuple[str, ...] = (
    "bias",
    "direction_positive",
    "direction_negative",
    "confidence",
    "severity",
    "source_weight",
    "log_outlets",
) + tuple(f"type_{name}" for name in EVENT_TYPES)


@dataclass(frozen=True)
class EventFeatures:
    """Everything the ranking knows about one event."""
    event_type: str = "unknown"
    direction: str = "unclear"
    confidence: float = 0.0
    severity: float = 1.0
    source_weight: float = 0.3
    outlets: int = 1

    @property
    def direction_score(self) -> float:
        return DIRECTION_SCORES.get(self.direction, 0.2)

    @property
    def priority(self) -> float:
        """The hand-designed score."""
        return (
            self.severity
            * self.direction_score
            * self.source_weight
            * math.log1p(self.outlets)
        )


def severity_for(event_type: str | None) -> float:
    """Materiality for an event type."""
    return SEVERITY_BY_TYPE.get((event_type or "").lower(), SEVERITY_BY_TYPE["unknown"])


def direction_sign(direction: str | None) -> int:
    """`+1` for a bullish call, `-1` for a bearish one, `0` for no call.

    A neutral or unclear direction is not a call. The priority score still
    discounts it (see `DIRECTION_SCORES`), but nothing may be scored as a
    prediction the extractor did not make.
    """
    if direction == "positive":
        return 1
    if direction == "negative":
        return -1
    return 0


def feature_vector(features: EventFeatures) -> list[float]:
    """The numeric row the model is fitted on."""
    event_type = (features.event_type or "unknown").lower()
    if event_type not in EVENT_TYPES:
        event_type = "unknown"
    row = [
        1.0,
        1.0 if features.direction == "positive" else 0.0,
        1.0 if features.direction == "negative" else 0.0,
        float(features.confidence),
        (float(features.severity) - 1.0) / 2.0,
        float(features.source_weight),
        math.log1p(max(0, int(features.outlets))),
    ]
    row.extend(1.0 if event_type == name else 0.0 for name in EVENT_TYPES)
    return row


class FixedRanker:
    """The design document's formula, unfitted."""

    name = "fixed"

    def score(self, features: EventFeatures) -> float:
        """The priority score — higher is more worth reading."""
        return features.priority

    def probability(self, features: EventFeatures) -> float:
        """The fixed score carries no probability, so it maps to a flat 0.5."""
        return 0.5

    def edge(self, features: EventFeatures) -> float:
        """The directional call the fixed score makes.

        It is the extractor's direction and nothing else — an unclear or
        neutral direction is no call at all.
        """
        return float(direction_sign(features.direction))


@dataclass
class LearnedRanker:
    """A logistic regression fitted on the train window."""

    weights: list[float]
    means: list[float]
    scales: list[float]
    l2: float = 1.0
    iterations: int = 0
    train_loss: float = float("nan")
    name: str = "learned"
    # Which features this model was fitted on. It is a tuple rather than a
    # single number so that a model fitted *without* one feature still reads
    # its own row the way it was trained to.
    feature_names: tuple[str, ...] = FEATURE_NAMES

    @property
    def body_indices(self) -> tuple[int, ...]:
        """Where this model's features sit in the full feature vector."""
        return tuple(
            FEATURE_NAMES.index(name)
            for name in self.feature_names
            if name != "bias"
        )

    def _standardise(self, row: list[float]) -> list[float]:
        out = [1.0]
        for index, mean, scale in zip(self.body_indices, self.means, self.scales):
            out.append((row[index] - mean) / scale if scale else 0.0)
        return out

    def probability(self, features: EventFeatures) -> float:
        row = self._standardise(feature_vector(features))
        z = sum(w * x for w, x in zip(self.weights, row))
        return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))

    def edge(self, features: EventFeatures) -> float:
        """Signed conviction: the distance of the probability from a coin flip."""
        return self.probability(features) - 0.5

    def score(self, features: EventFeatures) -> float:
        """The ranking score — the signed edge."""
        return self.edge(features)


def _soft_loss(logits: np.ndarray, labels: np.ndarray) -> tuple[float, np.ndarray]:
    """Cross-entropy against soft labels, and its gradient."""
    z = np.clip(logits, -30.0, 30.0)
    p = 1.0 / (1.0 + np.exp(-z))
    loss = -float(np.mean(labels * np.log(p + 1e-12) + (1.0 - labels) * np.log(1.0 - p + 1e-12)))
    grad = (p - labels) / len(labels)
    return loss, grad


def fit_ranker(
    rows: list[tuple[EventFeatures, float]],
    *,
    l2: float = 1.0,
    iterations: int = 4000,
    learning_rate: float = 0.15,
    drop: tuple[str, ...] | list[str] | set[str] = (),
) -> LearnedRanker:
    """Fit the logistic regression on the train window.

    `rows` is a list of `(features, label)` where the label is soft: 1.0 for
    a move up beyond the noise band, 0.0 for a move down beyond it, and 0.5
    for a move inside the band — which carries no directional information and
    is therefore treated as neither.

    **`drop` removes features from the fit.** It exists so a model can be
    refitted without one feature and the difference measured — the
    decomposition. The dropped column is removed from the design matrix
    entirely rather than set to zero, so the model cannot read the feature
    back out of the scaling.
    """
    if not rows:
        raise ValueError("cannot fit a ranker on no rows")

    dropped = set(drop)
    unknown = dropped - set(FEATURE_NAMES)
    if unknown:
        raise KeyError(f"unknown feature(s): {sorted(unknown)}")
    kept = tuple(name for name in FEATURE_NAMES if name not in dropped)

    raw = np.array(
        [
            [value for name, value in zip(FEATURE_NAMES, feature_vector(features)) if name in kept]
            for features, _ in rows
        ],
        dtype=float,
    )
    labels = np.array([float(label) for _, label in rows], dtype=float)

    body = raw[:, 1:]
    means = body.mean(axis=0)
    scales = body.std(axis=0)
    scales[scales < 1e-9] = 1.0
    design = np.hstack([np.ones((len(body), 1)), (body - means) / scales])

    weights = np.zeros(design.shape[1], dtype=float)
    penalty = np.concatenate([[0.0], np.ones(design.shape[1] - 1)])

    loss = float("nan")
    for _ in range(int(iterations)):
        logits = design @ weights
        loss, grad = _soft_loss(logits, labels)
        gradient = design.T @ grad + l2 * penalty * weights
        weights -= learning_rate * gradient

    logits = design @ weights
    loss, _ = _soft_loss(logits, labels)

    return LearnedRanker(
        weights=[float(w) for w in weights],
        means=[float(m) for m in means],
        scales=[float(s) for s in scales],
        l2=float(l2),
        iterations=int(iterations),
        train_loss=float(loss),
        feature_names=kept,
    )


@dataclass
class FittedSystem:
    """A ranking system, ready to be reported on."""
    name: str
    ranker: object
    train_rows: int = 0
    train_objective: float = float("nan")
    l2: float | None = None
    notes: list[str] = field(default_factory=list)
