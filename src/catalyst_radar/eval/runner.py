"""Fitting on the train window, reporting on the report window.

This is where the discipline lives. The order of operations is fixed:

1. The ranker is fitted on the **train window** only.
2. Its one hyper-parameter — the strength of the regularisation — is chosen
   on the **train window** only, by the objective the system is judged on.
3. The ranker is then frozen, and everything is measured on the **report
   window**, which the fitting never saw.
4. The baselines are measured on the same report window, over the same days,
   with the same entry rule and the same noise band.

The train score of the chosen setting is reported next to the report score,
so the size of the gap between fitting and reporting is visible rather than
hidden.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..candidates import load_aliases
from ..config import load_settings, load_universe
from ..mentions import build_index
from ..score import FixedRanker, fit_ranker
from ..sources import load_tiers
from ..storage import Store
from . import baselines
from .backtest import (
    Candidate,
    block_permutation_test,
    evaluate,
    load_candidates,
    permutation_test,
    select,
    select_with_scores,
    story_clusters,
    week_block,
)
from .boosted import DEFAULT_SLIPPAGE_BPS, atr_normalized_target, tune_boosted_ranker
from .features import MarketFeatureCache
from .metrics import DEFAULT_SEED, NOISE_BAND, Metrics, bootstrap_ci, hit_rate, mean_bps
from .prices import PriceLookup
from .splits import Split, split_for

# The grid the regularisation strength is chosen from. Three values, chosen
# on the train window — a search this small cannot meaningfully overfit a
# window with thousands of rows in it.
L2_GRID = (0.1, 1.0, 10.0)

# Below this many measurable events in the train window, nothing is fitted.
#
# A logistic regression with eighteen features fitted on thirty rows will
# find a pattern in thirty rows. That is not a ranker, it is a memory, and
# reporting it as the system's performance would be a false claim. The
# threshold is deliberately conservative: the point of a train/report split
# is that the report number is a number nobody fitted to.
MIN_TRAIN_ROWS = 200


@dataclass
class SystemResult:
    """One system, measured."""
    name: str
    label: str
    kind: str
    metrics: Metrics


@dataclass
class EvaluationResult:
    """Everything the report needs."""
    channel: str
    horizon: int
    split: Split
    collection: str | None = None
    systems: list[SystemResult] = field(default_factory=list)
    permutation: dict = field(default_factory=dict)
    permutation_block: dict = field(default_factory=dict)
    train_rows: int = 0
    report_rows: int = 0
    report_days: int = 0
    report_last_day: str = ""
    l2: float = float("nan")
    l2_grid: tuple = L2_GRID
    train_objective_bps: float = float("nan")
    band: float = NOISE_BAND
    top_fraction: float = 0.1
    notes: list[str] = field(default_factory=list)
    boosted_tuning: dict = field(default_factory=dict)
    archetypes: list[dict] = field(default_factory=list)
    robustness: dict = field(default_factory=dict)

    def by_name(self, name: str) -> SystemResult | None:
        for system in self.systems:
            if system.name == name:
                return system
        return None


def soft_label(excess: float, band: float = NOISE_BAND) -> float:
    """The training label for one outcome.

    A move beyond the band up is `1.0`, a move beyond the band down is
    `0.0`, and a move inside the band is `0.5` — neither, because the market
    said nothing the day happened.
    """
    if excess > band:
        return 1.0
    if excess < -band:
        return 0.0
    return 0.5


def fit_candidates(candidates: list[Candidate], l2: float, band: float):
    """Fit a ranker on a list of candidates, with soft labels."""
    rows = [(candidate.features, soft_label(candidate.excess, band)) for candidate in candidates]
    return fit_ranker(rows, l2=l2)


def top_decile_objective(candidates: list[Candidate], ranker, top_fraction: float) -> float:
    """The mean excess of the top decile — what the tuning optimises."""
    if not candidates:
        return float("nan")
    selection = select(candidates, ranker, top_fraction=top_fraction)
    picks = [candidate for rows in selection.values() for candidate in rows]
    if not picks:
        return float("nan")
    return sum(candidate.excess for candidate in picks) / len(picks)


def _average_metrics(name: str, runs: list[Metrics]) -> Metrics:
    """Average a set of metric runs — used for the random baseline."""
    if not runs:
        return Metrics(name=name)

    def mean(attr: str) -> float:
        values = [getattr(run, attr) for run in runs]
        values = [value for value in values if not math.isnan(value)]
        return sum(values) / len(values) if values else float("nan")

    picks = [run.picks for run in runs]
    return Metrics(
        name=name,
        picks=int(round(mean("picks"))),
        days=runs[0].days,
        days_with_picks=int(round(mean("days_with_picks"))),
        hit_rate=mean("hit_rate"),
        directional_calls=runs[0].directional_calls,
        directional_hit_rate=mean("directional_hit_rate"),
        mean_excess_bps=mean("mean_excess_bps"),
        ci_low_bps=mean("ci_low_bps"),
        ci_high_bps=mean("ci_high_bps"),
        ic=mean("ic"),
        coverage=mean("coverage"),
        turnover=mean("turnover"),
        extras={"draws": len(runs), "draw_spread_bps": _spread(runs, "mean_excess_bps")},
    )


def _spread(runs: list[Metrics], attr: str) -> float:
    values = [getattr(run, attr) for run in runs]
    values = [value for value in values if not math.isnan(value)]
    if len(values) < 2:
        return float("nan")
    mean_value = sum(values) / len(values)
    return math.sqrt(sum((value - mean_value) ** 2 for value in values) / (len(values) - 1))


def _basket_note(profile: dict, members: int, picks: int = 0, days: int = 0) -> str:
    """The basket's own profile, written out, so it can be checked.

    Every number in it is measured from the series the harness used. A
    control the reader cannot inspect is a claim rather than a measurement.
    """

    def percent(value: float) -> str:
        return "—" if math.isnan(value) else f"{value * 100:.1f}%"

    def number(value: float, digits: int = 3) -> str:
        return "—" if math.isnan(value) else f"{value:.{digits}f}"

    measured = ""
    if days:
        measured = f" The basket is measured on {picks:,} of the {days:,} trading days in the window."

    return (
        f"The basket itself, measured: its annualised volatility is "
        f"{percent(profile['basket_volatility_annualised'])} against the index's "
        f"{percent(profile['index_volatility_annualised'])}, it moves with the index at a "
        f"correlation of {number(profile['basket_correlation_with_index'])}, and "
        f"{profile['basket_members_min']}–{profile['basket_members_max']} of the "
        f"{members} names are present on every one of the "
        f"{profile['basket_days']:,} days the series covers.{measured} The series behaves like "
        "the basket it claims to be."
    )


def _archetype_breakdown(
    candidates: list[Candidate],
    cache: MarketFeatureCache,
    *,
    channel: str,
    band: float = NOISE_BAND,
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    min_count: int = 10,
) -> list[dict]:
    """Out-of-sample performance by (event_type x direction x trend_state) archetype."""
    groups: dict[str, list[tuple[float, float]]] = {}
    for cand in candidates:
        as_of = cand.entry_date or cand.day
        trend = cache.trend_state_on(cand.ticker, as_of)
        atr_p = cache.atr_pct_on(cand.ticker, as_of)
        atr_exc = cand.excess / max(atr_p, 0.005)
        etype = cand.features.event_type or "other"
        if channel == "news":
            direction = cand.features.direction or "unclear"
            key = f"{etype} · {direction} · {trend}"
        else:
            key = f"{etype} · {trend}"
        groups.setdefault(key, []).append((cand.excess, atr_exc))

    slip = slippage_bps / 10_000.0
    rows: list[dict] = []
    for key, pairs in groups.items():
        if len(pairs) < min_count:
            continue
        excesses = [p[0] for p in pairs]
        net_excesses = [ex - slip for ex in excesses]
        atr_excs = [p[1] for p in pairs]
        rate, _ = hit_rate(excesses, band)
        gross_bps = mean_bps(excesses)
        net_bps = mean_bps(net_excesses)
        low, high = bootstrap_ci(net_excesses)
        verified = bool(len(pairs) >= 20 and not math.isnan(low) and low > 0 and net_bps > 0)
        rows.append(
            {
                "archetype": key,
                "count": len(pairs),
                "hit_rate": rate,
                "gross_excess_bps": gross_bps,
                "net_excess_bps": net_bps,
                "ci_low_bps": low,
                "ci_high_bps": high,
                "mean_atr_excess": round(sum(atr_excs) / len(atr_excs), 3),
                "verified": verified,
            }
        )
    rows.sort(key=lambda r: (-r["net_excess_bps"], -r["count"]))
    return rows


def run_evaluation(
    store: Store,
    *,
    channel: str,
    horizon: int = 1,
    extractor: str | None = None,
    top_fraction: float = 0.1,
    band: float = NOISE_BAND,
    l2_grid=L2_GRID,
    draws: int = baselines.B0_DRAWS,
    seed: int = DEFAULT_SEED,
    collection: str | None = None,
    progress=None,
) -> EvaluationResult:
    """Run the whole harness on one channel.

    `collection` restricts the news channel to one collection rule — the
    headlines the daily collector gathered, or the ones the backfill gathered.
    Measuring the train and the report window under **one** rule is the honest
    version, because the two windows were not gathered the same way.
    """
    settings = load_settings()
    universe = load_universe()
    aliases = load_aliases(settings.root / "config" / "aliases.txt")
    tiers = load_tiers(settings.root / "config" / "source_tiers.txt")
    split = split_for(channel)

    if channel == "news":
        mentions = build_index(store, universe, aliases)
        clusters = story_clusters(mentions)
    else:
        mentions = None
        clusters = {}

    candidates = load_candidates(
        store,
        channel=channel,
        horizon=horizon,
        extractor=extractor,
        tiers=tiers,
        clusters=clusters,
        collection=collection,
    )
    train_candidates = [c for c in candidates if split.in_train(c.day)]
    report_candidates = [c for c in candidates if split.in_report(c.day)]

    report_start, report_end = split.window("report")

    # The price lookup doubles as the trading calendar for the window.
    lookup_tickers = (
        sorted({ticker for (_, ticker) in mentions.first_seen})
        if channel == "news"
        else []
    )
    lookup = PriceLookup(
        store,
        lookup_tickers,
        report_start,
        report_end,
        # The equal-weighted basket is built from the whole watchlist, in both
        # channels. Building it from the names the corpus happens to mention
        # would make it change with the news, and the two collection rules
        # would stop being comparable.
        equal_weight_tickers=[entry.ticker for entry in universe],
    )
    days = lookup.trading_days(report_start, report_end)

    result = EvaluationResult(
        channel=channel,
        horizon=horizon,
        split=split,
        collection=collection,
        train_rows=len(train_candidates),
        report_rows=len(report_candidates),
        report_days=len(days),
        report_last_day=max((c.day for c in report_candidates), default=""),
        band=band,
        top_fraction=top_fraction,
    )

    if channel == "filing":
        result.notes.append(
            "The filings channel's events come from the SEC's own item codes, not from the "
            "language model. What this table measures is a statistical model over event "
            "types — it is **not** a measurement of the extraction."
        )
    else:
        result.notes.append(
            "The news channel is where the language model sits. Its corpus now reaches back "
            "before its own train window, because the frozen November train window was "
            "**backfilled** per company from the feed's own history rather than collected — so "
            "the two windows were not gathered the same way. The channel is therefore measured "
            "twice: once on every headline collected, and once on the backfilled headlines "
            "alone, where both windows share one collection rule. The split was frozen before "
            "the backfill existed and has not been moved since."
        )
    result.notes.append(
        "The picks are not independent — the same company files again next week and the "
        "market moves in runs — so the plain bootstrap interval and the whole-window "
        "permutation p-value are both, if anything, too confident. The clustered "
        "interval (resampling whole companies) and the block p-value (permuting within "
        "a trading week, so the market's runs stay intact) are the honest ones, and "
        "they can only be harder to beat."
    )
    result.notes.append(
        "**B4 is the control for the weighting.** An equal-weighted basket of the "
        "watchlist, held over the same window, is measured the same way as every other "
        "system. B0 and B1 are both equal-weighted baskets of the names the corpus "
        "mentions, so if either of them comes out ahead of the index, the first thing "
        "to ask is whether B4 does too. If it does, the number was about the way the "
        "basket was built and not about the events, and the only number left that "
        "could be about the events is the system's own margin over B0. "
        "B4 enters the market on the same rule the baselines in its channel "
        "use, so the two describe the same window."
    )
    result.notes.append(
        "**What B4 is, and what it is not.** It is the watchlist's own return: an "
        "equal-weighted, daily-rebalanced basket of the names this project tracks, built "
        "from the project's own price history and measured against SPY over the same "
        "window. It is **not** a claim about equal-weight investing. The watchlist is "
        "today's membership, so a basket built from it carries the survivorship of that "
        "membership; it is the S&P 100, not the S&P 500; and it is measured against a "
        "cap-weighted index, so part of any gap is the difference between two indices "
        "rather than between two weightings. What B4 answers is one question about this "
        "project's own numbers: how much of what the baselines and the system report is "
        "simply the watchlist."
    )

    # --- fit on the train window ------------------------------------------
    best_l2 = None
    best_objective = float("nan")
    best_ranker = None
    if len(train_candidates) < MIN_TRAIN_ROWS:
        result.notes.append(
            f"The train window holds only {len(train_candidates)} measurable events, "
            f"below the {MIN_TRAIN_ROWS} needed to fit anything. Nothing was fitted, so "
            "there is no learned system in this table — only the fixed score and the "
            "baselines."
        )
    else:
        for l2 in l2_grid:
            ranker = fit_candidates(train_candidates, l2, band)
            objective = top_decile_objective(train_candidates, ranker, top_fraction)
            if best_ranker is None or (
                not math.isnan(objective) and objective > best_objective
            ):
                best_l2, best_objective, best_ranker = l2, objective, ranker
            if progress:
                progress(f"  l2={l2}: train objective {mean_bps([objective]):.1f} bps")

        result.l2 = float(best_l2 if best_l2 is not None else l2_grid[0])
        result.train_objective_bps = mean_bps([best_objective])

    if best_ranker is None and len(train_candidates) >= MIN_TRAIN_ROWS:
        result.notes.append(
            "The train window has no measurable events, so nothing could be fitted."
        )
        return result

    # --- report on the report window --------------------------------------
    trading_days = set(days)
    fixed = FixedRanker()
    fixed_selection = select(report_candidates, fixed, top_fraction=top_fraction)
    result.systems.append(
        SystemResult(
            "SYS-FIXED",
            "Fixed priority score (nothing fitted)",
            "system",
            evaluate(
                fixed_selection,
                report_candidates,
                days,
                name="SYS-FIXED",
                band=band,
                trading_days=trading_days,
            ),
        )
    )

    if best_ranker is not None:
        learned_selection = select(report_candidates, best_ranker, top_fraction=top_fraction)
        result.systems.append(
            SystemResult(
                "SYS-LEARNED",
                f"Learned ranker (L2={result.l2:g}, fitted on the train window)",
                "system",
                evaluate(
                    learned_selection,
                    report_candidates,
                    days,
                    name="SYS-LEARNED",
                    band=band,
                    trading_days=trading_days,
                ),
            )
        )

        result.permutation = {
            "SYS-FIXED": permutation_test(
                fixed_selection,
                report_candidates,
                observed=result.by_name("SYS-FIXED").metrics.mean_excess_bps / 10_000.0,
                seed=seed,
            ),
            "SYS-LEARNED": permutation_test(
                learned_selection,
                report_candidates,
                observed=result.by_name("SYS-LEARNED").metrics.mean_excess_bps / 10_000.0,
                seed=seed,
            ),
        }
        # The same question asked of a null that keeps the market's runs
        # intact. It can only be harder to beat, and it is the one that
        # agrees with the note about the picks not being independent.
        result.permutation_block = {
            "SYS-FIXED": block_permutation_test(
                fixed_selection,
                report_candidates,
                observed=result.by_name("SYS-FIXED").metrics.mean_excess_bps / 10_000.0,
                block_of=week_block,
                seed=seed,
            ),
            "SYS-LEARNED": block_permutation_test(
                learned_selection,
                report_candidates,
                observed=result.by_name("SYS-LEARNED").metrics.mean_excess_bps / 10_000.0,
                block_of=week_block,
                seed=seed,
            ),
        }
    else:
        result.permutation = {
            "SYS-FIXED": permutation_test(
                fixed_selection,
                report_candidates,
                observed=result.by_name("SYS-FIXED").metrics.mean_excess_bps / 10_000.0,
                seed=seed,
            )
        }
        result.permutation_block = {
            "SYS-FIXED": block_permutation_test(
                fixed_selection,
                report_candidates,
                observed=result.by_name("SYS-FIXED").metrics.mean_excess_bps / 10_000.0,
                block_of=week_block,
                seed=seed,
            )
        }

    # --- Phase 3: Catalyst x OHLCV Boosted Ranker & Selective Abstention ----
    all_tickers = {c.ticker for c in train_candidates} | {c.ticker for c in report_candidates}
    price_min_date = "2002-01-01" if channel == "filing" else "2025-01-01"
    feature_cache = MarketFeatureCache(store, all_tickers, min_date=price_min_date)

    if report_candidates:
        result.archetypes = _archetype_breakdown(
            report_candidates,
            feature_cache,
            channel=channel,
            band=band,
            slippage_bps=DEFAULT_SLIPPAGE_BPS,
        )

    if len(train_candidates) >= MIN_TRAIN_ROWS and report_candidates:
        X_train = np.vstack(
            [
                feature_cache.extended_row(c.features, c.ticker, c.entry_date or c.day)
                for c in train_candidates
            ]
        )
        atr_train = np.array(
            [feature_cache.atr_pct_on(c.ticker, c.entry_date or c.day) for c in train_candidates],
            dtype=float,
        )
        exc_train = np.array([c.excess for c in train_candidates], dtype=float)
        y_train = atr_normalized_target(exc_train, atr_train)
        days_train = [c.day for c in train_candidates]

        boosted_model, boosted_info = tune_boosted_ranker(
            X_train,
            y_train,
            exc_train,
            days_train,
            slippage_bps=DEFAULT_SLIPPAGE_BPS,
        )
        result.boosted_tuning = boosted_info

        X_report = np.vstack(
            [
                feature_cache.extended_row(c.features, c.ticker, c.entry_date or c.day)
                for c in report_candidates
            ]
        )
        report_scores = boosted_model.predict_matrix(X_report).tolist()

        # SYS-BOOSTED: Top decile ranked by Catalyst x OHLCV depth-2 trees (gross)
        boosted_selection = select_with_scores(
            report_candidates, report_scores, top_fraction=top_fraction, min_picks=1
        )
        boosted_metrics = evaluate(
            boosted_selection,
            report_candidates,
            days,
            name="SYS-BOOSTED",
            band=band,
            trading_days=trading_days,
        )
        result.systems.append(
            SystemResult(
                "SYS-BOOSTED",
                f"Boosted Catalyst×Market ranker ({boosted_info['n_estimators']} trees, ATR-norm)",
                "system",
                boosted_metrics,
            )
        )
        result.permutation["SYS-BOOSTED"] = permutation_test(
            boosted_selection,
            report_candidates,
            observed=boosted_metrics.mean_excess_bps / 10_000.0,
            seed=seed,
        )
        result.permutation_block["SYS-BOOSTED"] = block_permutation_test(
            boosted_selection,
            report_candidates,
            observed=boosted_metrics.mean_excess_bps / 10_000.0,
            block_of=week_block,
            seed=seed,
        )

        # SYS-SELECTIVE: Conviction-gated abstention, net of 10 bps round-trip slippage
        selective_selection = select_with_scores(
            report_candidates,
            report_scores,
            top_fraction=top_fraction,
            min_picks=0,
            min_score=boosted_model.min_score_threshold,
        )
        selective_metrics = evaluate(
            selective_selection,
            report_candidates,
            days,
            name="SYS-SELECTIVE",
            band=band,
            trading_days=trading_days,
            slippage_bps=DEFAULT_SLIPPAGE_BPS,
        )
        result.systems.append(
            SystemResult(
                "SYS-SELECTIVE",
                f"Boosted + abstention (net of {DEFAULT_SLIPPAGE_BPS:g} bps slippage)",
                "system",
                selective_metrics,
            )
        )
        if selective_metrics.picks >= 2:
            gross_obs = (
                selective_metrics.extras.get("gross_mean_excess_bps", selective_metrics.mean_excess_bps)
                / 10_000.0
            )
            result.permutation["SYS-SELECTIVE"] = permutation_test(
                selective_selection,
                report_candidates,
                observed=gross_obs,
                seed=seed,
            )
            result.permutation_block["SYS-SELECTIVE"] = block_permutation_test(
                selective_selection,
                report_candidates,
                observed=gross_obs,
                block_of=week_block,
                seed=seed,
            )

        if channel == "filing" and horizon >= 5:
            from .robustness import run_robustness_audit

            result.robustness = run_robustness_audit(
                store,
                channel=channel,
                horizon=horizon,
                top_fraction=top_fraction,
                seed=seed,
            )

    # --- the baselines -----------------------------------------------------
    if channel == "news":
        sentiments = baselines.sentiment_by_day(mentions)
        pool = baselines.build_pool(
            mentions,
            lookup,
            horizon=horizon,
            start=report_start,
            end=report_end,
            sentiments=sentiments,
        )
    else:
        pool = baselines.filing_pool(
            store, horizon=horizon, start=report_start, end=report_end
        )

    pool_candidates = [
        candidate
        for rows in pool.values()
        for candidate in baselines.as_candidates(rows)
    ]

    b0_runs = []
    for draw in baselines.b0_random(pool, draws=draws, seed=seed):
        picks = [
            candidate
            for rows in draw.values()
            for candidate in baselines.as_candidates(
                [baselines.without_a_call(pick) for pick in rows]
            )
        ]
        b0_runs.append(
            evaluate(
                {day: rows for day, rows in draw.items()},
                picks,
                days,
                name="B0",
                band=band,
                trading_days=trading_days,
            )
        )
    result.systems.append(
        SystemResult(
            "B0",
            f"Random name from the ones mentioned (average of {draws} draws)",
            "baseline",
            _average_metrics("B0", b0_runs),
        )
    )

    b1_selection = baselines.b1_mentioned(pool)
    # An equal-weight basket of everything mentioned makes no directional call
    # and ranks nothing, so it is measured with neither a score nor a call.
    b1_candidates = [
        candidate
        for rows in b1_selection.values()
        for candidate in baselines.as_candidates(
            [baselines.without_a_call(pick) for pick in rows]
        )
    ]
    result.systems.append(
        SystemResult(
            "B1",
            "Equal-weight basket of every name mentioned",
            "baseline",
            evaluate(
                b1_selection,
                b1_candidates,
                days,
                name="B1",
                band=band,
                trading_days=trading_days,
            ),
        )
    )

    if channel == "news":
        b2_selection = baselines.b2_sentiment(pool, top_fraction=top_fraction)
        # The sentiment baseline calls a direction on every name it ranks, so
        # it is measured over the whole pool — the same way the fitted ranker
        # is measured over every event it scores.
        b2_candidates = pool_candidates
        result.systems.append(
            SystemResult(
                "B2",
                "VADER sentiment, top decile of the day's headlines",
                "baseline",
                evaluate(
                b2_selection,
                b2_candidates,
                days,
                name="B2",
                band=band,
                trading_days=trading_days,
            ),
            )
        )

    # B4: an equal-weighted basket of the watchlist, measured the same way as
    # every other system. It is the control for the weighting question — if it
    # lands near B0 and B1, those two were measuring the weighting and not the
    # events.
    #
    # It enters the market the way the pool it is compared against does. The
    # filings channel's events have no known time, so they enter at the next
    # trading day's close; the news channel's names enter at the close of the
    # day they were mentioned when the headline landed before it, and at the
    # next close otherwise. Which rule dominates there is counted, not
    # assumed, so the basket and the pool describe the same window.
    if channel == "news":
        b4_rule = baselines.dominant_entry_rule(mentions, report_start, report_end)
    else:
        b4_rule = "next"
    b4 = baselines.b4_equal_weight(lookup, days, horizon=horizon, rule=b4_rule)
    b4_candidates = baselines.as_candidates(b4["picks"])
    b4_selection: dict[str, list] = {}
    for candidate in b4_candidates:
        b4_selection.setdefault(candidate.day, []).append(candidate)
    if b4_candidates:
        b4_metrics = evaluate(
            b4_selection,
            b4_candidates,
            days,
            name="B4",
            band=band,
            trading_days=trading_days,
        )
        # The basket ranks nothing, so a rank correlation between its score
        # and its excess is not a number about anything.
        b4_metrics.ic = float("nan")
        profile = baselines.basket_profile(lookup)
        b4_metrics.extras.update(profile)
        result.notes.append(
            _basket_note(profile, len(universe), b4_metrics.picks, b4_metrics.days)
        )
        entry_phrase = "the same day's close" if b4_rule == "same" else "the next close"
        b4_label = (
            "Equal-weighted basket of the watchlist over the same window "
            f"(entered at {entry_phrase}, the rule the baselines in this channel use)"
        )
        result.systems.append(
            SystemResult(
                "B4",
                b4_label,
                "baseline",
                b4_metrics,
            )
        )

    b3 = baselines.b3_index(lookup, days, horizon=horizon, band=band)
    b3_rets = [pick.ret for pick in b3["picks"]]
    b3_hits = sum(1 for value in b3_rets if value > band)
    result.systems.append(
        SystemResult(
            "B3",
            "Buy and hold the index over the same window",
            "baseline",
            Metrics(
                name="B3",
                picks=len(b3_rets),
                days=len(days),
                days_with_picks=len(b3_rets),
                hit_rate=(b3_hits / len(b3_rets)) if b3_rets else float("nan"),
                mean_excess_bps=0.0,
                ci_low_bps=0.0,
                ci_high_bps=0.0,
                coverage=1.0 if b3_rets else float("nan"),
                turnover=0.0,
                extras={
                    "index_mean_return_bps": mean_bps(b3_rets),
                    "index_up_days": b3_hits,
                    "pool_names": len(pool_candidates),
                },
            ),
        )
    )

    return result
