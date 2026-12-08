"""The numbers.

Every metric here is computed with the noise band in mind: **a 0.3% move is
not a directional call.** A move inside the band counts as a miss, not as half
a win. Without that rule the hit rate is inflated by noise, and a coin flip
that happens to land on a 0.1% move would score 50% honest and 100% lucky.

The metrics are:

* **hit rate** — of the picks, the share that beat the index by more than the
  band.
* **directional hit rate** — of the events where the system actually made a
  call, the share where the direction it called was the direction the stock
  went.
* **mean excess return** — the picks' return against the index, in basis
  points, with a bootstrap interval.
* **information coefficient** — the rank correlation between the score and
  the realised excess return.
* **coverage** — the share of days on which the system produced anything.
* **turnover** — how much of the basket changed from one day to the next.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

import numpy as np

# The noise band. A move smaller than this is not a directional call.
NOISE_BAND = 0.003

# Fixed so every run of the harness is reproducible.
DEFAULT_SEED = 20261207


def classify(excess: float | None, band: float = NOISE_BAND) -> int:
    """`+1` for a move up beyond the band, `-1` for down, `0` for noise."""
    if excess is None:
        return 0
    if excess > band:
        return 1
    if excess < -band:
        return -1
    return 0


def hit_rate(excesses, band: float = NOISE_BAND) -> tuple[float, int]:
    """The share of picks that beat the index by more than the band."""
    values = [e for e in excesses if e is not None]
    if not values:
        return float("nan"), 0
    hits = sum(1 for value in values if value > band)
    return hits / len(values), len(values)


def directional_hit_rate(calls, band: float = NOISE_BAND) -> tuple[float, int]:
    """Of the calls made, the share that were right.

    `calls` is a list of `(predicted_sign, excess)`. A call whose predicted
    sign is zero is not a call and is not counted. A realised move inside the
    band is a miss — the system called a direction and the market did not
    deliver one.
    """
    judged = [(sign, excess) for sign, excess in calls if sign]
    if not judged:
        return float("nan"), 0
    hits = 0
    for sign, excess in judged:
        actual = classify(excess, band)
        if actual == sign:
            hits += 1
    return hits / len(judged), len(judged)


def mean_bps(values) -> float:
    """The mean of a set of returns, in basis points."""
    clean = [v for v in values if v is not None]
    if not clean:
        return float("nan")
    return float(np.mean(clean)) * 10_000.0


def bootstrap_ci(
    values,
    *,
    draws: int = 2000,
    seed: int = DEFAULT_SEED,
    alpha: float = 0.05,
) -> tuple[float, float]:
    """A percentile bootstrap interval for the mean, in basis points."""
    clean = [v for v in values if v is not None]
    if len(clean) < 2:
        return float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    sample = np.array(clean, dtype=float)
    means = np.empty(int(draws), dtype=float)
    for index in range(int(draws)):
        picks = rng.integers(0, len(sample), size=len(sample))
        means[index] = sample[picks].mean()
    low = float(np.percentile(means, 100 * alpha / 2)) * 10_000.0
    high = float(np.percentile(means, 100 * (1 - alpha / 2))) * 10_000.0
    return low, high


def cluster_bootstrap_ci(
    clusters: dict[str, list[float]],
    *,
    draws: int = 2000,
    seed: int = DEFAULT_SEED,
    alpha: float = 0.05,
) -> tuple[float, float]:
    """A percentile bootstrap interval that resamples whole clusters.

    The plain bootstrap resamples individual picks, and the picks are **not**
    independent: the same company files again next week, and the market moves
    in runs. Treating a thousand picks as a thousand unrelated observations
    answers "what would this number look like if these picks had nothing to
    do with each other", which is not the question — and it makes the interval
    too narrow.

    Resampling whole clusters keeps the dependence inside a cluster, so the
    interval can only get wider. That is the honest direction: a wider
    interval never turns a null into a result.

    `clusters` maps a cluster name to the values in it.
    """
    groups = [values for values in clusters.values() if values]
    if len(groups) < 2:
        return float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    means = np.empty(int(draws), dtype=float)
    for index in range(int(draws)):
        picks = rng.integers(0, len(groups), size=len(groups))
        sample = [value for pick in picks for value in groups[pick]]
        means[index] = float(np.mean(sample))
    low = float(np.percentile(means, 100 * alpha / 2)) * 10_000.0
    high = float(np.percentile(means, 100 * (1 - alpha / 2))) * 10_000.0
    return low, high


def rankdata(values) -> list[float]:
    """Ranks with ties averaged."""
    array = np.asarray(values, dtype=float)
    order = np.argsort(array, kind="mergesort")
    ranks = np.empty(len(array), dtype=float)
    ranks[order] = np.arange(1, len(array) + 1, dtype=float)

    sorted_values = array[order]
    start = 0
    for index in range(1, len(sorted_values) + 1):
        if index == len(sorted_values) or sorted_values[index] != sorted_values[start]:
            if index - start > 1:
                average = (start + 1 + index) / 2.0
                ranks[order[start:index]] = average
            start = index
    return ranks.tolist()


def spearman(left, right) -> float:
    """The rank correlation between two series."""
    if len(left) != len(right):
        raise ValueError("spearman needs two series of the same length")
    if len(left) < 3:
        return float("nan")
    a = np.array(rankdata(left), dtype=float)
    b = np.array(rankdata(right), dtype=float)
    if a.std() == 0 or b.std() == 0:
        return float("nan")
    return float(np.corrcoef(a, b)[0, 1])


def coverage(days_with_picks: int, days_total: int) -> float:
    """The share of days on which the system produced anything."""
    if days_total <= 0:
        return float("nan")
    return days_with_picks / days_total


def turnover(daily_picks: dict[str, set]) -> float:
    """How much of the basket changed from one day to the next.

    One is a signal that is replaced every day — which is what noise looks
    like. Zero is a signal that never changes.
    """
    days = [day for day in sorted(daily_picks) if daily_picks[day]]
    if len(days) < 2:
        return float("nan")
    similarities = []
    for first, second in zip(days, days[1:]):
        left = daily_picks[first]
        right = daily_picks[second]
        union = left | right
        similarities.append(len(left & right) / len(union) if union else 0.0)
    return 1.0 - float(np.mean(similarities))


@dataclass
class Metrics:
    """Everything measured about one system over one window."""
    name: str = ""
    picks: int = 0
    days: int = 0
    days_with_picks: int = 0
    hit_rate: float = float("nan")
    directional_calls: int = 0
    directional_hit_rate: float = float("nan")
    mean_excess_bps: float = float("nan")
    ci_low_bps: float = float("nan")
    ci_high_bps: float = float("nan")
    ic: float = float("nan")
    ic_days: int = 0
    coverage: float = float("nan")
    turnover: float = float("nan")
    extras: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)
