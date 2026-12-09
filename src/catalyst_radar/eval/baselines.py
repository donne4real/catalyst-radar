"""B0 to B4 — the things the system has to beat, and the control for them.

| | Baseline | What it proves |
|---|---|---|
| B0 | A random name from the ones mentioned that day | The floor |
| B1 | Equal-weight basket of every name mentioned that day | "Mentioned" is not "opportunity" |
| B2 | VADER sentiment on the day's headlines, top decile | The naive-sentiment bar |
| B3 | Buy and hold the index over the same window | "Is this better than the index?" |
| B4 | Equal-weight basket of the whole watchlist | "Is this about the events, or about the weighting?" |

The pool every baseline draws from is the set of **mentioned** names — the
companies a headline named, whether or not the extractor thought it was an
event. That is the point: the baselines get to see everything the corpus
mentions, and the system has to do better than that with a fraction of it.

B0 is drawn many times and averaged, because a single random draw is a
number, not a baseline.

**B4 is the control the other baselines need.** B0 and B1 both come out ahead
of the index, and B0 — a *random* name from the ones mentioned — comes out
just as far ahead as B1 — *every* name mentioned. That is what a weighting
effect looks like rather than an event effect, because both of them are
equal-weighted baskets of the same names. B4 measures that explanation on its
own, so the report can say whether a result is about the events or about the
way the basket was built.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace
from datetime import datetime, timezone

from ..join import CLOSE_HOUR
from ..score import EventFeatures
from .backtest import FILINGS_EXTRACTOR, MATERIAL_EVENT_TYPES, Candidate
from .metrics import DEFAULT_SEED, NOISE_BAND
from .prices import EQUAL_WEIGHT_TICKER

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


def dominant_entry_rule(mentions, start: str, end: str) -> str:
    """Which entry rule the pool's names actually get, measured.

    A name mentioned before the close is tradable at that day's close; one
    mentioned after it is not. So the pool mixes two rules, and a basket
    measured against it has to enter the market the way the pool does — or the
    comparison is between two different windows.

    The rule is counted over the window rather than assumed, because which way
    it falls is a fact about the corpus, not a choice to make.
    """
    counts = {"same": 0, "next": 0}
    for (day, _ticker), clock in mentions.first_seen.items():
        if day < start or day > end:
            continue
        rule = "same" if clock < f"{CLOSE_HOUR:02d}:00" else "next"
        counts[rule] += 1
    if not (counts["same"] or counts["next"]):
        return "next"
    return "same" if counts["same"] >= counts["next"] else "next"


def basket_profile(lookup) -> dict:
    """What the basket series itself looks like, so a reader can check it.

    The control is only worth something if the series behind it behaves like the
    basket it claims to be: a daily volatility in the same range as the index's
    rather than a wild one, and a near-perfect correlation with the index
    rather than none. The count of members on each day is published too,
    because a basket that quietly thins out over the window would not be the
    basket it says it is.

    Every number here is measured from the series the harness actually used.
    """
    levels = getattr(lookup, "equal_weight", None) or {}
    index_closes = lookup.closes.get(lookup.benchmark) or {}
    members = getattr(lookup, "equal_weight_members", None) or {}

    calendar = [
        day for day in lookup.calendar
        if day in levels and day in index_closes
    ]
    basket_returns: list[float] = []
    index_returns: list[float] = []
    for previous, day in zip(calendar, calendar[1:]):
        before, after = levels.get(previous), levels.get(day)
        if not (before and after):
            continue
        index_before, index_after = index_closes.get(previous), index_closes.get(day)
        if not (index_before and index_after):
            continue
        basket_returns.append(after / before - 1.0)
        index_returns.append(index_after / index_before - 1.0)

    def volatility(values: list[float]) -> float:
        if len(values) < 2:
            return float("nan")
        mean = sum(values) / len(values)
        variance = sum((value - mean) ** 2 for value in values) / (len(values) - 1)
        return math.sqrt(variance) * math.sqrt(252)

    def correlation(left: list[float], right: list[float]) -> float:
        if len(left) < 2 or len(left) != len(right):
            return float("nan")
        mean_left = sum(left) / len(left)
        mean_right = sum(right) / len(right)
        covariance = sum(
            (a - mean_left) * (b - mean_right) for a, b in zip(left, right)
        ) / (len(left) - 1)
        spread_left = math.sqrt(
            sum((value - mean_left) ** 2 for value in left) / (len(left) - 1)
        )
        spread_right = math.sqrt(
            sum((value - mean_right) ** 2 for value in right) / (len(right) - 1)
        )
        if not spread_left or not spread_right:
            return float("nan")
        return covariance / (spread_left * spread_right)

    counts = [
        sum(1 for closes in members.values() if day in closes)
        for day in calendar
    ] if members else []

    return {
        "basket_volatility_annualised": volatility(basket_returns),
        "index_volatility_annualised": volatility(index_returns),
        "basket_correlation_with_index": correlation(basket_returns, index_returns),
        "basket_members_min": min(counts) if counts else 0,
        "basket_members_max": max(counts) if counts else 0,
        "basket_days": len(basket_returns),
    }


def b4_equal_weight(
    lookup,
    days: list[str],
    *,
    horizon: int,
    rule: str = "next",
) -> dict:
    """An equal-weighted basket of the watchlist over the same window.

    **What this baseline is for.** B0 and B1 both come out ahead of the index,
    and B0 — a *random* name from the ones mentioned — comes out just as far
    ahead as B1 — *every* name mentioned. That pattern is what a weighting
    effect looks like rather than an event effect: an equal-weighted basket
    beats a cap-weighted index over the same years, and both baselines are
    equal-weighted baskets of the same names.

    This measures that explanation instead of leaving it as a guess. Its excess
    is the basket's return minus the index's over the same window, so if it
    lands near the baselines' number, the baselines' number was about the
    weighting and not about the events.

    It is built from the store's own bars, so it needs no new data source.

    The basket is bought at the close and held, so it makes no directional
    call and ranks nothing. It is measured with neither.
    """
    picks: list[PoolPick] = []
    for day in days:
        move = lookup.forward(EQUAL_WEIGHT_TICKER, day, horizon, rule=rule)
        if move is None:
            continue
        picks.append(
            PoolPick(
                day=day,
                ticker=EQUAL_WEIGHT_TICKER,
                ret=move.ret,
                bench_ret=move.bench_ret,
                sentiment=0.0,
                score=0.0,
                predicted_sign=0,
            )
        )
    return {"picks": picks, "days": days, "rule": rule}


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
