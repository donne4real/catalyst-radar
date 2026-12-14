"""The walk-forward backtest.

**The loop.** On each day the system has a set of candidates — the events it
flagged. It ranks them and takes the top decile. The picks are then measured
against the index over the next `horizon` trading days.

**Why it is walk-forward.** The ranker is fitted once, on the train window,
and then frozen. On any given day it only ever sees that day's candidates,
so nothing from the future leaks into a decision. The only quantity that
crosses from the past into the future is the ranker's parameters, and those
come from the train window by construction.

**Why the pick is a set of names, not a set of stories.** A portfolio cannot
hold the same company twice, so when two headlines flag the same ticker on
the same day the higher-scoring one is kept.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from ..coverage import cluster_stories
from ..score import EventFeatures, severity_for
from ..sources import source_weight
from .metrics import (
    NOISE_BAND,
    Metrics,
    bootstrap_ci,
    cluster_bootstrap_ci,
    directional_hit_rate,
    hit_rate,
    mean_bps,
    spearman,
    turnover,
)
from .metrics import coverage as coverage_metric

# The filings channel is classified by the SEC's own item codes, so its
# extractor name is not a model but the rule that produced the event.
FILINGS_EXTRACTOR = "sec:item-codes"

# The filing event types worth measuring. "other" is a catch-all and is left
# out, for the same reason the price join leaves it out.
MATERIAL_EVENT_TYPES = ("earnings", "mna", "management", "regulatory")


def week_block(candidate: Candidate) -> str:
    """The trading week a candidate falls in.

    **The market moves in runs**, so a week's returns belong together. The
    block is the week, and the permutation keeps a week whole rather than
    letting a pick be paired with a return from a different regime.
    """
    day = (candidate.day or "")[:10]
    try:
        year, week, _ = date.fromisoformat(day).isocalendar()
    except ValueError:
        return day
    return f"{year}-W{week:02d}"


@dataclass
class Candidate:
    """One event, with everything needed to rank it and measure it."""
    day: str
    ticker: str
    source_kind: str
    source_id: int
    extractor: str
    features: EventFeatures
    ret: float
    bench_ret: float
    entry_date: str = ""
    exit_date: str = ""
    score: float = 0.0
    predicted_sign: int = 0

    @property
    def excess(self) -> float:
        return self.ret - self.bench_ret


def _news_rows(store, horizon: int, extractor: str | None, collection: str | None = None):
    sql = (
        "SELECT e.source_id AS article_id, e.extractor, e.ticker, e.event_type,"
        " e.direction, e.confidence, a.domain,"
        " r.ret, r.benchmark_ret, r.event_date, r.entry_date, r.exit_date"
        " FROM extractions e"
        " JOIN articles a ON a.id = e.source_id AND e.source_kind = 'news'"
        " JOIN event_returns r ON r.source_kind = 'news' AND r.source_id = e.source_id"
        "  AND r.extractor = e.extractor AND r.horizon = ?"
        " WHERE e.source_kind = 'news' AND e.relevant = 1 AND e.guard_status = 'pass'"
        "  AND e.ticker IS NOT NULL AND r.ret IS NOT NULL AND r.benchmark_ret IS NOT NULL"
    )
    params: list = [int(horizon)]
    if extractor:
        sql += " AND e.extractor = ?"
        params.append(extractor)
    if collection:
        # Which collection rule the headline came under. The train and the
        # report window can then be measured under one rule instead of two.
        sql += " AND COALESCE(a.collection, 'daily') = ?"
        params.append(collection)
    return store.conn.execute(sql, params).fetchall()


def _filing_rows(store, horizon: int, event_types=MATERIAL_EVENT_TYPES):
    placeholders = ",".join("?" for _ in event_types)
    sql = (
        "SELECT f.id, f.ticker, f.event_type, f.filing_date,"
        " r.ret, r.benchmark_ret, r.event_date, r.entry_date, r.exit_date"
        " FROM filings f"
        " JOIN event_returns r ON r.source_kind = 'filing' AND r.source_id = f.id"
        f"  AND r.extractor = ? AND r.horizon = ?"
        f" WHERE f.ticker IS NOT NULL AND f.event_type IN ({placeholders})"
        "  AND r.ret IS NOT NULL AND r.benchmark_ret IS NOT NULL"
    )
    params = [FILINGS_EXTRACTOR, int(horizon)]
    params.extend(event_types)
    return store.conn.execute(sql, params).fetchall()


def load_candidates(
    store,
    *,
    channel: str,
    horizon: int = 1,
    extractor: str | None = None,
    start: str | None = None,
    end: str | None = None,
    tiers: dict | None = None,
    clusters: dict | None = None,
    collection: str | None = None,
) -> list[Candidate]:
    """The measurable events of a channel, with their ranking features."""
    candidates: list[Candidate] = []

    if channel == "news":
        for row in _news_rows(store, horizon, extractor, collection):
            day = row["event_date"]
            if start and day < start:
                continue
            if end and day > end:
                continue
            domain = row["domain"] or ""
            publishers = (clusters or {}).get(int(row["article_id"])) or {domain}
            event_type = (row["event_type"] or "other").lower()
            candidates.append(
                Candidate(
                    day=day,
                    ticker=row["ticker"],
                    source_kind="news",
                    source_id=int(row["article_id"]),
                    extractor=row["extractor"],
                    features=EventFeatures(
                        event_type=event_type,
                        direction=row["direction"] or "unclear",
                        confidence=float(row["confidence"] or 0.0),
                        severity=severity_for(event_type),
                        source_weight=source_weight(domain, tiers),
                        outlets=max(1, len(publishers)),
                    ),
                    ret=float(row["ret"]),
                    bench_ret=float(row["benchmark_ret"]),
                    entry_date=row["entry_date"] or "",
                    exit_date=row["exit_date"] or "",
                )
            )
        return candidates

    if channel == "filing":
        for row in _filing_rows(store, horizon):
            day = row["event_date"]
            if start and day < start:
                continue
            if end and day > end:
                continue
            event_type = (row["event_type"] or "other").lower()
            candidates.append(
                Candidate(
                    day=day,
                    ticker=row["ticker"],
                    source_kind="filing",
                    source_id=int(row["id"]),
                    extractor=FILINGS_EXTRACTOR,
                    features=EventFeatures(
                        event_type=event_type,
                        # A filing carries no direction: the SEC's item codes
                        # say what happened, not which way the stock will go.
                        direction="unclear",
                        confidence=0.0,
                        severity=severity_for(event_type),
                        # The primary source, and the most trustworthy one.
                        source_weight=1.0,
                        outlets=1,
                    ),
                    ret=float(row["ret"]),
                    bench_ret=float(row["benchmark_ret"]),
                    entry_date=row["entry_date"] or "",
                    exit_date=row["exit_date"] or "",
                )
            )
        return candidates

    raise KeyError(f"unknown channel: {channel!r}")


def story_clusters(mentions) -> dict[int, set[str]]:
    """Which publishers carried each story."""
    if mentions is None:
        return {}
    return cluster_stories(mentions.articles)


def select(
    candidates: list[Candidate],
    scorer,
    *,
    top_fraction: float = 0.1,
    min_picks: int = 1,
) -> dict[str, list[Candidate]]:
    """Rank each day's candidates and keep the top decile."""
    by_day: dict[str, list[Candidate]] = defaultdict(list)
    for candidate in candidates:
        by_day[candidate.day].append(candidate)

    selection: dict[str, list[Candidate]] = {}
    for day, rows in by_day.items():
        for candidate in rows:
            candidate.score = float(scorer.score(candidate.features))
            edge = float(scorer.edge(candidate.features))
            candidate.predicted_sign = 1 if edge > 0 else (-1 if edge < 0 else 0)

        # A portfolio cannot hold the same company twice: keep the
        # highest-scoring story for each ticker on the day.
        best: dict[str, Candidate] = {}
        for candidate in rows:
            current = best.get(candidate.ticker)
            if current is None or candidate.score > current.score:
                best[candidate.ticker] = candidate

        ranked = sorted(best.values(), key=lambda c: (-c.score, c.ticker))
        keep = max(int(min_picks), math.ceil(top_fraction * len(ranked)))
        selection[day] = ranked[:keep]
    return selection


def select_with_scores(
    candidates: list[Candidate],
    scores: list[float],
    *,
    top_fraction: float = 0.1,
    min_picks: int = 1,
    min_score: float | None = None,
) -> dict[str, list[Candidate]]:
    """Rank each day's candidates from precomputed scores, with optional abstention.

    When `min_score` is set and `min_picks == 0`, days where no candidate
    clears the conviction threshold produce an empty pick list (abstention).
    """
    if len(candidates) != len(scores):
        raise ValueError("candidates and scores must have the same length")

    by_day: dict[str, list[tuple[Candidate, float]]] = defaultdict(list)
    for candidate, raw_score in zip(candidates, scores):
        by_day[candidate.day].append((candidate, float(raw_score)))

    selection: dict[str, list[Candidate]] = {}
    for day, rows in by_day.items():
        best: dict[str, tuple[Candidate, float]] = {}
        for candidate, sc in rows:
            candidate.score = sc
            candidate.predicted_sign = 1 if sc > 0 else (-1 if sc < 0 else 0)
            current = best.get(candidate.ticker)
            if current is None or sc > current[1]:
                best[candidate.ticker] = (candidate, sc)

        eligible = [
            (cand, sc)
            for cand, sc in best.values()
            if min_score is None or sc >= min_score
        ]
        if not eligible:
            if min_picks > 0:
                eligible = list(best.values())
            else:
                selection[day] = []
                continue

        ranked = sorted(eligible, key=lambda pair: (-pair[1], pair[0].ticker))
        keep = max(int(min_picks), math.ceil(top_fraction * len(best)))
        selection[day] = [cand for cand, _ in ranked[:keep]]
    return selection


def evaluate(
    selection: dict[str, list[Candidate]],
    candidates: list[Candidate],
    days: list[str],
    *,
    name: str = "",
    band: float = NOISE_BAND,
    trading_days: set[str] | None = None,
    slippage_bps: float = 0.0,
) -> Metrics:
    """Measure a selection over a window (optionally net of round-trip slippage)."""
    slip = float(slippage_bps) / 10_000.0
    picks = [candidate for day in sorted(selection) for candidate in selection[day]]
    gross_excesses = [candidate.excess for candidate in picks]
    excesses = [ex - slip for ex in gross_excesses]

    rate, _ = hit_rate(excesses, band)
    calls = [(candidate.predicted_sign, candidate.excess) for candidate in candidates]
    directional, call_count = directional_hit_rate(calls, band)
    mean, (low, high) = mean_bps(excesses), bootstrap_ci(excesses)

    by_company: dict[str, list[float]] = {}
    for candidate in picks:
        by_company.setdefault(candidate.ticker or "", []).append(candidate.excess - slip)
    cluster_low, cluster_high = cluster_bootstrap_ci(by_company)

    ic = spearman(
        [candidate.score for candidate in candidates],
        [candidate.excess for candidate in candidates],
    )

    daily_picks = {
        day: {candidate.ticker for candidate in rows}
        for day, rows in selection.items()
        if rows
    }
    if trading_days is None:
        trading_days = set(days)
    days_with_picks = len([day for day in daily_picks if day in trading_days])

    daily_means = []
    for rows in selection.values():
        if rows:
            daily_means.append(sum(row.excess - slip for row in rows) / len(rows))

    return Metrics(
        name=name,
        picks=len(picks),
        days=len(days),
        days_with_picks=days_with_picks,
        hit_rate=rate,
        directional_calls=call_count,
        directional_hit_rate=directional,
        mean_excess_bps=mean,
        ci_low_bps=low,
        ci_high_bps=high,
        ic=ic,
        coverage=coverage_metric(days_with_picks, len(days)),
        turnover=turnover(daily_picks),
        extras={
            "daily_mean_excess_bps": mean_bps(daily_means),
            "mean_return_bps": mean_bps([candidate.ret - slip for candidate in picks]),
            "gross_mean_excess_bps": mean_bps(gross_excesses),
            "slippage_bps": float(slippage_bps),
            "ci_low_bps_clustered": cluster_low,
            "ci_high_bps_clustered": cluster_high,
            "clusters": len(by_company),
        },
    )


def block_permutation_test(
    selection: dict[str, list[Candidate]],
    candidates: list[Candidate],
    *,
    observed: float,
    block_of,
    draws: int = 2000,
    seed: int = 20261207,
) -> dict:
    """The permutation test that keeps the market's runs intact.

    The whole-window shuffle lets a pick be paired with a return from a
    completely different regime — the pandemic, the 2022 drawdown, a calm
    quarter — which is what makes that null distribution too wide and the
    p-value too small. **The market moves in runs**, and the published notes
    already say so; the test has to agree with them.

    Permuting *within* blocks keeps a block's moves together. A block is one
    week of trading, so the null is the honest one: the ranking did no better
    than picking at random inside the same weeks. The block sizes are
    preserved exactly, so the null is computed on the same number of picks as
    the observation, and it can only be harder to beat than the whole-window
    shuffle.
    """
    import numpy as np

    picks = [candidate for day in sorted(selection) for candidate in selection[day]]
    if len(picks) < 2 or len(candidates) < 2:
        return {"p_value": float("nan"), "draws": 0, "null_mean_bps": float("nan")}

    position = {id(candidate): index for index, candidate in enumerate(candidates)}
    pick_positions = [position[id(candidate)] for candidate in picks if id(candidate) in position]
    if len(pick_positions) < 2:
        return {"p_value": float("nan"), "draws": 0, "null_mean_bps": float("nan")}

    values = np.array([candidate.excess for candidate in candidates], dtype=float)

    # The candidate slots in each block, and the pick slots in each block.
    block_slots: dict[str, list[int]] = {}
    for index, candidate in enumerate(candidates):
        block_slots.setdefault(block_of(candidate), []).append(index)
    pick_slots: dict[str, list[int]] = {}
    for slot in pick_positions:
        pick_slots.setdefault(block_of(candidates[slot]), []).append(slot)

    # Where in the pick list each slot sits, so the null mean is assembled in
    # the same order every draw.
    where = {slot: index for index, slot in enumerate(pick_positions)}

    rng = np.random.default_rng(seed)
    null = np.empty(int(draws), dtype=float)
    for index in range(int(draws)):
        assigned = np.empty(len(pick_positions), dtype=float)
        for block, slots in pick_slots.items():
            # This block's own returns, shuffled among the block's own slots.
            permuted = rng.permutation(values[block_slots[block]])
            for offset, slot in enumerate(slots):
                assigned[where[slot]] = permuted[offset]
        null[index] = assigned.mean()

    observed_bps = observed * 10_000.0
    null_bps = null * 10_000.0
    at_least_as_extreme = int(np.sum(np.abs(null_bps) >= abs(observed_bps)))
    return {
        "p_value": (1 + at_least_as_extreme) / (int(draws) + 1),
        "draws": int(draws),
        "null_mean_bps": float(null_bps.mean()),
        "null_std_bps": float(null_bps.std()),
        "blocks": len(pick_slots),
    }


def permutation_test(
    selection: dict[str, list[Candidate]],
    candidates: list[Candidate],
    *,
    observed: float,
    draws: int = 2000,
    seed: int = 20261207,
) -> dict:
    """How often a ranking with no information would have done as well.

    The picks are fixed — they come from the scores, which do not depend on
    the returns — and the returns are shuffled across **all** the window's
    candidates and then handed back to the picks. Shuffling among the picks
    alone would leave their mean unchanged and prove nothing; shuffling
    across the whole population asks the right question: if the ranking
    carried no information, what would a selection this size have returned?

    Under that null the observed result is drawn from the same distribution
    as every shuffle, and the p-value is how often the shuffles did at least
    as well.
    """
    import numpy as np

    picks = [candidate for day in sorted(selection) for candidate in selection[day]]
    if len(picks) < 2 or len(candidates) < 2:
        return {"p_value": float("nan"), "draws": 0, "null_mean_bps": float("nan")}

    position = {id(candidate): index for index, candidate in enumerate(candidates)}
    pick_positions = [position[id(candidate)] for candidate in picks if id(candidate) in position]
    if len(pick_positions) < 2:
        return {"p_value": float("nan"), "draws": 0, "null_mean_bps": float("nan")}

    values = np.array([candidate.excess for candidate in candidates], dtype=float)
    rng = np.random.default_rng(seed)
    null = np.empty(int(draws), dtype=float)
    for index in range(int(draws)):
        shuffled = rng.permutation(values)
        null[index] = shuffled[pick_positions].mean()

    observed_bps = observed * 10_000.0
    null_bps = null * 10_000.0
    at_least_as_extreme = int(np.sum(np.abs(null_bps) >= abs(observed_bps)))
    return {
        "p_value": (1 + at_least_as_extreme) / (int(draws) + 1),
        "draws": int(draws),
        "null_mean_bps": float(null_bps.mean()),
        "null_std_bps": float(null_bps.std()),
    }
