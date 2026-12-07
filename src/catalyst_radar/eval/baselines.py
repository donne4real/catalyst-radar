"""B0 to B3 — the things the system has to beat.

| | Baseline | What it proves |
|---|---|---|
| B0 | A random name from the ones mentioned that day | The floor |
| B1 | Equal-weight basket of every name mentioned that day | "Mentioned" is not "opportunity" |
| B2 | VADER sentiment on the day's headlines, top decile | The naive-sentiment bar |
| B3 | Buy and hold the index over the same window | "Is this better than the index?" |

The pool every baseline draws from is the set of **mentioned** names — the
companies a headline named, whether or not the extractor thought it was an
event. That is the point: the baselines get to see everything the corpus
mentions, and the system has to do better than that with a fraction of it.

B0 is drawn many times and averaged, because a single random draw is a
number, not a baseline.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, replace
from datetime import datetime, timezone

from ..join import CLOSE_HOUR
from ..score import EventFeatures
from .backtest import FILINGS_EXTRACTOR, MATERIAL_EVENT_TYPES, Candidate
from .metrics import DEFAULT_SEED, NOISE_BAND

# How many times B0 is drawn. Two hundred draws puts the standard error of
# the mean well under the differences the report is about.
B0_DRAWS = 200


@dataclass
class PoolPick:
    """A name in the baseline pool, with everything measured."""
    day: str
    ticker: str
    ret: float
    bench_ret: float
    sentiment: float = 0.0
    score: float = 0.0
    predicted_sign: int = 0

    @property
    def excess(self) -> float:
        return self.ret - self.bench_ret


def _clean_title(title: str) -> str:
    """Strip the publisher Google News appends: `Headline - Publisher`."""
    if " - " not in title:
        return title
    head, _, tail = title.rpartition(" - ")
    if head and len(tail) <= 40:
        return head
    return title


def sentiment_by_day(index) -> dict[tuple[str, str], float]:
    """The mean VADER score of the headlines that named each company.

    VADER is the standard lexicon-based sentiment scorer, and it is the
    honest bar for B2: a naive screen that reads every headline and picks the
    most positive one. A different headline for the same company, or the same
    headline for a different company, changes the number — which is why the
    score is averaged over the company's headlines for the day rather than
    taken from the loudest one.
    """
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

    analyzer = SentimentIntensityAnalyzer()
    totals: dict[tuple[str, str], list[float]] = {}
    for article in index.articles:
        title = index.titles.get(article.id)
        if not title:
            continue
        score = analyzer.polarity_scores(_clean_title(title))["compound"]
        for ticker in article.tickers:
            totals.setdefault((article.day, ticker), []).append(float(score))
    return {key: sum(values) / len(values) for key, values in totals.items()}


def build_pool(
    index,
    lookup,
    *,
    horizon: int,
    start: str,
    end: str,
    sentiments: dict | None = None,
) -> dict[str, list[PoolPick]]:
    """Every mentioned name on every day, with its move measured."""
    sentiments = sentiments or {}
    pool: dict[str, list[PoolPick]] = {}

    for (day, ticker), clock in index.first_seen.items():
        if day < start or day > end:
            continue
        rule = "same" if clock < f"{CLOSE_HOUR:02d}:00" else "next"
        move = lookup.forward(ticker, day, horizon, rule)
        if move is None:
            continue
        sentiment = float(sentiments.get((day, ticker), 0.0))
        pool.setdefault(day, []).append(
            PoolPick(
                day=day,
                ticker=ticker,
                ret=move.ret,
                bench_ret=move.bench_ret,
                sentiment=sentiment,
                # The score and the call belong to the sentiment baseline, which
                # is the one that ranks by them. The other baselines make no
                # call and clear them before they are measured.
                score=sentiment,
                predicted_sign=1 if sentiment > 0 else (-1 if sentiment < 0 else 0),
            )
        )

    for rows in pool.values():
        rows.sort(key=lambda pick: pick.ticker)
    return pool


def filing_pool(store, *, horizon: int, start: str, end: str) -> dict[str, list[PoolPick]]:
    """The filings channel's pool: every company that filed on the day.

    A filing has no headline to read, so there is no sentiment baseline and
    no mention time — the pool is the filings themselves, measured with the
    same entry rule the system gets.
    """
    placeholders = ",".join("?" for _ in MATERIAL_EVENT_TYPES)
    rows = store.conn.execute(
        "SELECT f.id, f.ticker, r.event_date, r.ret, r.benchmark_ret"
        " FROM filings f JOIN event_returns r ON r.source_kind = 'filing'"
        "  AND r.source_id = f.id AND r.extractor = ? AND r.horizon = ?"
        f" WHERE f.ticker IS NOT NULL AND f.event_type IN ({placeholders})"
        "  AND r.ret IS NOT NULL AND r.benchmark_ret IS NOT NULL",
        [FILINGS_EXTRACTOR, int(horizon), *MATERIAL_EVENT_TYPES],
    ).fetchall()

    pool: dict[str, list[PoolPick]] = {}
    for row in rows:
        day = row["event_date"]
        if day < start or day > end:
            continue
        pool.setdefault(day, []).append(
            PoolPick(
                day=day,
                ticker=row["ticker"],
                ret=float(row["ret"]),
                bench_ret=float(row["benchmark_ret"]),
            )
        )
    for rows_ in pool.values():
        rows_.sort(key=lambda pick: pick.ticker)
    return pool


def without_a_call(pick: PoolPick) -> PoolPick:
    """A copy of a pick with its score and its direction cleared.

    An equal-weight basket makes no directional call and ranks nothing, so
    it is measured with neither.
    """
    return replace(pick, score=0.0, predicted_sign=0)


def as_candidates(picks: list[PoolPick]) -> list[Candidate]:
    """Turn pool picks into candidates, so one evaluator measures them all."""
    candidates = []
    for pick in picks:
        candidates.append(
            Candidate(
                day=pick.day,
                ticker=pick.ticker,
                source_kind="baseline",
                source_id=0,
                extractor="baseline",
                features=EventFeatures(),
                ret=pick.ret,
                bench_ret=pick.bench_ret,
                score=pick.score,
                predicted_sign=pick.predicted_sign,
            )
        )
    return candidates


def b1_mentioned(pool: dict[str, list[PoolPick]]) -> dict[str, list[PoolPick]]:
    """The whole basket: every name mentioned that day."""
    return {day: list(rows) for day, rows in pool.items()}


def b0_random(
    pool: dict[str, list[PoolPick]],
    *,
    draws: int = B0_DRAWS,
    seed: int = DEFAULT_SEED,
) -> list[dict[str, list[PoolPick]]]:
    """`draws` random baskets, one name a day."""
    rng = random.Random(seed)
    result = []
    for _ in range(int(draws)):
        draw: dict[str, list[PoolPick]] = {}
        for day in sorted(pool):
            rows = pool[day]
            if rows:
                draw[day] = [rng.choice(rows)]
        result.append(draw)
    return result


def b2_sentiment(
    pool: dict[str, list[PoolPick]],
    *,
    top_fraction: float = 0.1,
) -> dict[str, list[PoolPick]]:
    """The most positive names of the day, by VADER sentiment."""
    import math

    selection: dict[str, list[PoolPick]] = {}
    for day, rows in pool.items():
        ranked = sorted(rows, key=lambda pick: (-pick.sentiment, pick.ticker))
        keep = max(1, math.ceil(top_fraction * len(ranked)))
        picked = []
        for pick in ranked[:keep]:
            # A copy, not the pool's own object: the pool is shared with the
            # other baselines, and this one has its own score.
            scored = replace(
                pick,
                score=pick.sentiment,
                predicted_sign=1 if pick.sentiment > 0 else 0,
            )
            picked.append(scored)
        selection[day] = picked
    return selection


def b3_index(lookup, days: list[str], *, horizon: int, band: float = NOISE_BAND) -> dict:
    """Buy and hold the index over the window.

    The index's own move is measured with the same entry rule the system's
    events get, so the two numbers describe the same window.
    """
    closes = lookup.closes.get(lookup.benchmark) or {}
    picks: list[PoolPick] = []
    for day in days:
        move = lookup.benchmark_return(day, horizon, rule="next")
        if move is None:
            continue
        picks.append(
            PoolPick(
                day=day,
                ticker=lookup.benchmark,
                ret=move,
                bench_ret=0.0,
                sentiment=0.0,
                score=move,
                predicted_sign=1 if move > band else 0,
            )
        )
    return {"picks": picks, "days": days}
