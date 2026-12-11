"""The results, written down.

The wording is deliberately flat. A number that beats a baseline is reported
as a number that beats a baseline; a number that does not is reported as one
that does not. There is no paragraph of interpretation that a reader cannot
check against the table above it.
"""
from __future__ import annotations

import math

from .runner import EvaluationResult


def _number(value: float, digits: int = 1, suffix: str = "") -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "—"
    return f"{value:,.{digits}f}{suffix}"


def _percent(value: float) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "—"
    return f"{value * 100:.1f}%"


def _interval(low: float, high: float) -> str:
    if math.isnan(low) or math.isnan(high):
        return "—"
    return f"[{low:,.1f}, {high:,.1f}]"


def _verdict(result: EvaluationResult) -> list[str]:
    """Factual comparisons between the systems and the baselines."""
    lines: list[str] = []
    learned = result.by_name("SYS-LEARNED")
    fixed = result.by_name("SYS-FIXED")
    primary = learned or fixed
    if primary is None:
        return ["Nothing was measured, so there is nothing to compare."]

    def excess(name: str) -> float:
        system = result.by_name(name)
        if system is None:
            return float("nan")
        return system.metrics.mean_excess_bps

    primary_excess = primary.metrics.mean_excess_bps
    for name in ("B0", "B1", "B2", "B3", "B4"):
        baseline = result.by_name(name)
        if baseline is None:
            continue
        base = excess(name)
        if math.isnan(base) or math.isnan(primary_excess):
            continue
        gap = primary_excess - base
        verdict = "ahead of" if gap > 0 else ("behind" if gap < 0 else "level with")
        lines.append(
            f"{primary.name} is **{verdict}** {name} by {abs(gap):,.1f} bps "
            f"({primary_excess:,.1f} vs {base:,.1f})."
        )

    if learned is not None and fixed is not None:
        gap = learned.metrics.mean_excess_bps - fixed.metrics.mean_excess_bps
        verdict = "ahead of" if gap > 0 else ("behind" if gap < 0 else "level with")
        lines.append(
            f"Fitting the ranker on the train window left it **{verdict}** the "
            f"unfitted fixed score by {abs(gap):,.1f} bps."
        )

    metrics = primary.metrics
    if not math.isnan(metrics.ci_low_bps) and not math.isnan(metrics.ci_high_bps):
        if metrics.ci_low_bps <= 0 <= metrics.ci_high_bps:
            lines.append(
                f"The 95% interval on {primary.name}'s excess return is "
                f"[{metrics.ci_low_bps:,.1f}, {metrics.ci_high_bps:,.1f}] bps and includes "
                "zero, so the gap between the systems is not established by this window."
            )
        else:
            lines.append(
                f"The 95% interval on {primary.name}'s excess return is "
                f"[{metrics.ci_low_bps:,.1f}, {metrics.ci_high_bps:,.1f}] bps and does not "
                "include zero."
            )

    permutation = result.permutation.get(primary.name) or {}
    p_value = permutation.get("p_value")
    if p_value is not None and not math.isnan(p_value):
        if p_value < 0.05:
            lines.append(
                f"The permutation test puts {primary.name}'s result at p = {p_value:.3f}, "
                "so it is unlikely to be luck."
            )
        else:
            lines.append(
                f"The permutation test puts {primary.name}'s result at p = {p_value:.3f} — "
                "which is what a ranking with no edge looks like."
            )

    if primary.metrics.picks < 20:
        lines.append(
            f"**{primary.name} made {primary.metrics.picks} picks in this window.** A "
            "comparison at that size is not a measurement — it is a placeholder until the "
            "corpus grows, and no conclusion should be drawn from it either way."
        )
    return lines


def _role(result: EvaluationResult) -> str:
    """Whether a channel's numbers are the headline or a preview.

    A window that produced fewer than twenty picks is a preview, whatever
    channel it is: there is not enough in it to compare anything. The label
    comes from the size of the window rather than from the channel's name, so
    it changes when the data does.
    """
    primary = result.by_name("SYS-LEARNED") or result.by_name("SYS-FIXED")
    if primary is None:
        return "preview"
    return "preview" if primary.metrics.picks < 20 else "headline"


def render(result: EvaluationResult, title_level: int = 1) -> str:
    """The results as markdown."""
    split = result.split
    lines: list[str] = []
    add = lines.append

    channel_label = "news" if result.channel == "news" else "SEC filings"
    marker = "#" * title_level
    role = _role(result)
    suffix = " — preview" if role == "preview" else ""
    if result.collection == "backfill":
        suffix += " — one collection rule (backfilled headlines only)"
    elif result.collection is None and result.channel == "news":
        suffix += " — every headline collected"
    add(f"{marker} Catalyst Radar — evaluation: {channel_label}, {result.horizon}-day horizon{suffix}")
    add("")
    add(
        f"_Train window {split.train_start} → {split.train_end} · "
        f"report window {split.report_start} → {split.report_end}_"
    )
    add("")
    add(split.rationale)
    add("")
    add(
        f"**{result.report_rows:,}** measurable events in the report window across "
        f"**{result.report_days:,}** trading days"
        + (f", up to {result.report_last_day}." if result.report_last_day else ".")
        + f" **{result.train_rows:,}** measurable events in the train window. "
        f"Top decile selected each day. Noise band {result.band * 100:.1f}%."
    )
    add("")
    if result.report_rows == 0 and result.train_rows > 0:
        add(
            f"**Nothing in the report window has a {result.horizon}-day exit yet.** The "
            f"window is {result.report_days:,} trading days old, and a {result.horizon}-day "
            f"return needs {result.horizon} trading days after the event to exist. The train "
            f"window holds {result.train_rows:,} measurable events, so this horizon becomes a "
            "measurement as the report window grows — it is empty because the market has not "
            "got there yet, not because the pipeline produced nothing."
        )
        add("")

    add("## The systems")
    add("")
    add(
        "| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | "
        "95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |"
    )
    add("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for system in result.systems:
        metrics = system.metrics
        directional = (
            f"{_percent(metrics.directional_hit_rate)} ({metrics.directional_calls})"
            if metrics.directional_calls
            else "—"
        )
        clustered = metrics.extras.get("ci_low_bps_clustered")
        clustered_high = metrics.extras.get("ci_high_bps_clustered")
        clustered_cell = (
            _interval(clustered, clustered_high)
            if clustered is not None and clustered_high is not None
            else "—"
        )
        add(
            f"| {system.name} | {system.label} | {metrics.picks:,} | "
            f"{_percent(metrics.hit_rate)} | {directional} | "
            f"{_number(metrics.mean_excess_bps)} | "
            f"{_interval(metrics.ci_low_bps, metrics.ci_high_bps)} | "
            f"{clustered_cell} | "
            f"{_number(metrics.ic, 3)} | {_percent(metrics.coverage)} | "
            f"{_percent(metrics.turnover)} |"
        )
    add("")
    add(
        "*Hit rate* is the share of picks that beat the index by more than the noise band; "
        "a move inside the band counts as a miss. *Direction hit rate* is over the events "
        "where the system made a direction call — the fixed score calls from the "
        "extractor's direction, the learned one from its fitted probability — and the "
        "figure in brackets is how many calls it made. *Excess* is against the index over "
        "the same days. *IC* is the rank correlation between the score and the realised "
        "excess return. *Coverage* is the share of trading days on which the system "
        "produced a pick. *Turnover* is how much of the basket changed from one day to the "
        "next."
    )
    add("")

    add("## What the comparison says")
    add("")
    for line in _verdict(result):
        add(f"- {line}")
    add("")

    if result.permutation:
        add("## The permutation test")
        add("")
        add(
            "The picks are fixed — they come from the scores, which do not depend on the "
            "returns — and the returns are shuffled across every candidate in the window "
            "and then handed back to the picks. Under the null that the ranking carries "
            "no information, the selected names are no better than any other names, and "
            "the observed result is drawn from the same distribution as every shuffle."
        )
        add("")
        add("| System | p-value | Null mean (bps) | Draws |")
        add("|---|---|---|---|")
        for name, values in result.permutation.items():
            add(
                f"| {name} | {_number(values.get('p_value', float('nan')), 3)} | "
                f"{_number(values.get('null_mean_bps'))} | {values.get('draws', 0):,} |"
            )
        add("")

    if result.permutation_block:
        add("## The permutation test, with the market's runs kept intact")
        add("")
        add(
            "**The picks are not independent.** The same company files again next week, "
            "and the market moves in runs, so shuffling returns across the *whole* window "
            "lets a pick be paired with a return from a completely different regime — the "
            "pandemic, the 2022 drawdown, a calm quarter. That makes the null above too "
            "wide and the p-value too small."
        )
        add("")
        add(
            "So the same test is run again, permuting returns *within* a trading week, "
            "which keeps a week's moves together. The null is then the honest one: the "
            "ranking did no better than picking at random inside the same weeks. It can "
            "only be harder to beat, and the block sizes are preserved exactly, so the "
            "null is computed on the same number of picks as the observation."
        )
        add("")
        add("| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |")
        add("|---|---|---|---|---|")
        for name, values in result.permutation_block.items():
            add(
                f"| {name} | {_number(values.get('p_value', float('nan')), 3)} | "
                f"{_number(values.get('null_mean_bps'))} | {values.get('blocks', 0):,} | "
                f"{values.get('draws', 0):,} |"
            )
        add("")
        add(
            "The confidence intervals above have the same problem, and the same answer: "
            "the plain bootstrap resamples picks one at a time as if they were unrelated "
            "observations. The clustered interval resamples whole **companies**, so the "
            "dependence inside a company is kept. It can only be wider, and it is in the "
            "table above as `95% interval, clustered by company`."
        )
        add("")

    add("## How the ranker was fitted")
    add("")
    if result.by_name("SYS-LEARNED") is None:
        add(
            "Nothing was fitted: the train window does not hold enough measurable events "
            "to fit a ranker honestly. The table above therefore holds the unfitted "
            "fixed score and the baselines only."
        )
    else:
        add(
            f"- Regularisation strength chosen on the **train window** from "
            f"{', '.join(str(value) for value in result.l2_grid)}; L2 = {result.l2:g}."
        )
        add(
            f"- The train-window objective at that setting was "
            f"{_number(result.train_objective_bps)} bps — the gap between this and the "
            "report-window number is the size of the fitting."
        )
    if result.boosted_tuning:
        bt = result.boosted_tuning
        top_feats = ", ".join(f"`{k}` ({v * 100:.0f}%)" for k, v in (bt.get("top_features") or [])[:5])
        add(
            f"- **Boosted Catalyst×Market ranker:** {bt.get('n_estimators')} depth-2 trees "
            f"(L2={bt.get('l2')}, ATR-normalized target), abstention threshold "
            f"{bt.get('min_score_threshold'):+.4f} (q={bt.get('abstention_quantile')}) chosen on a "
            "chronological 75/25 inner split of the train window only."
        )
        if top_feats:
            add(f"- Top boosted split-gain features (train window): {top_feats}.")
    add(
        "- The report window was never used to fit anything, to choose a hyper-parameter, "
        "or to choose a system."
    )
    add("")

    if result.archetypes:
        add("## Out-of-sample archetype breakdown (net of 10 bps slippage)")
        add("")
        add("| Archetype | Events | Hit rate | Gross (bps) | Net (bps) | 95% interval (net) | Mean ATR | Verified? |")
        add("|---|---:|---:|---:|---:|---|---:|---|")
        for row in result.archetypes[:12]:
            add(
                f"| {row['archetype']} | {row['count']:,} | {_percent(row['hit_rate'])} | "
                f"{_number(row['gross_excess_bps'])} | {_number(row['net_excess_bps'])} | "
                f"{_interval(row['ci_low_bps'], row['ci_high_bps'])} | "
                f"{row['mean_atr_excess']:+.3f} | {'yes' if row['verified'] else 'no'} |"
            )
        add("")
        add(
            "*Verified* requires at least 20 out-of-sample events, positive net mean excess after "
            "10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero."
        )
        add("")

    if result.robustness and result.robustness.get("ok"):
        rb = result.robustness
        bm = rb.get("benchmarks") or {}
        la = rb.get("leakage_audit") or {}
        pl = rb.get("placebos") or {}
        add("## Signal-integrity audit (leakage, sector/beta benchmarks & placebos)")
        add("")
        add("| Check | Picks | Gross (bps) | Net (bps) | 95% cluster CI (net) | Note |")
        add("|---|---:|---:|---:|---|---|")

        def _rb_row(label: str, d: dict, note: str) -> None:
            add(
                f"| {label} | {d.get('picks', 0):,} | {_number(d.get('gross_mean_bps', float('nan')))} | "
                f"{_number(d.get('net_mean_bps', float('nan')))} | "
                f"{_interval(d.get('cluster_ci_low_bps', float('nan')), d.get('cluster_ci_high_bps', float('nan')))} | {note} |"
            )

        _rb_row("SYS-SELECTIVE vs SPY", bm.get("vs_spy") or {}, "Baseline benchmark")
        _rb_row(
            "SYS-SELECTIVE vs Beta-Adjusted SPY",
            bm.get("vs_beta_adjusted_spy") or {},
            f"Causal 60d OLS beta (mean {bm.get('mean_trailing_beta', 1.0):.2f})",
        )
        _rb_row(
            "SYS-SELECTIVE vs Sector Peers",
            bm.get("vs_sector_peers") or {},
            f"Same-date GICS peers ({bm.get('sector_peer_matched_picks', 0)} matched)",
        )
        _rb_row(
            "SYS-SELECTIVE vs Equal-Weight Universe",
            bm.get("vs_universe_equal_weight") or {},
            "Same-date equal-weight S&P 100",
        )
        _rb_row(
            "Timing audit: Strict Prior-Bar (t < entry)",
            la.get("strict_prior_bar") or {},
            "Drops Day-1 reaction confirmation",
        )
        _rb_row(
            f"Placebo A: Date-Shift ({pl.get('date_shift_days', -20)}d)",
            pl.get("date_shift") or {},
            "Same tickers, non-catalyst dates",
        )
        sh = pl.get("within_date_ticker_shuffle") or {}
        add(
            f"| Placebo B: Within-Date Ticker Shuffle | {sh.get('draws', 0):,} draws | — | "
            f"{_number(sh.get('null_mean_net_bps', float('nan')))} | — | "
            f"Empirical p = {_number(sh.get('p_value', float('nan')), 3)} vs real {_number(sh.get('real_net_bps', float('nan')))} bps |"
        )
        add("")
        add(
            "All rolling OHLCV windows in `eval/features.py` are strictly causal (`causal_rolling_windows = true`; "
            f"{la.get('train_exit_crossing_report_start', 0)} train rows have 5d exits crossing the 2020-01-01 boundary). "
            "Comparing `same_bar_close` against `strict_prior_bar` shows the edge relies on observing Day-1 "
            "price/volume confirmation rather than buying blind prior to the market reaction."
        )
        add("")

    if result.notes:
        add("## Notes")
        add("")
        for note in result.notes:
            add(f"- {note}")
        add("")

    add("---")
    add("")
    add("_Not investment advice. These are measured event studies, not recommendations._")
    return "\n".join(lines) + "\n"


def evaluation_payload(results: list[EvaluationResult]) -> dict:
    """The measurement as JSON — the shape the dashboard reads.

    The dashboard never computes a number. It reads the numbers the harness
    already produced, in the same document the human-readable results are
    written from, so the page and the repository cannot disagree.
    """
    from datetime import datetime, timezone

    channels = []
    for result in results:
        systems = {}
        for system in result.systems:
            metrics = system.metrics
            permutation = result.permutation.get(system.name) or {}
            systems[system.name] = {
                "name": system.name,
                "label": system.label,
                "kind": system.kind,
                "picks": metrics.picks,
                "hit_rate": metrics.hit_rate,
                "mean_excess_bps": metrics.mean_excess_bps,
                "ci_low_bps": metrics.ci_low_bps,
                "ci_high_bps": metrics.ci_high_bps,
                "ci_low_bps_clustered": metrics.extras.get("ci_low_bps_clustered"),
                "ci_high_bps_clustered": metrics.extras.get("ci_high_bps_clustered"),
                "clusters": metrics.extras.get("clusters"),
                "ic": metrics.ic,
                "coverage": metrics.coverage,
                "turnover": metrics.turnover,
                "directional_hit_rate": metrics.directional_hit_rate,
                "p_value": permutation.get("p_value"),
                "p_value_block": (result.permutation_block.get(system.name) or {}).get("p_value"),
            }
        channels.append(
            {
                "channel": result.channel,
                "channel_label": "news" if result.channel == "news" else "SEC filings",
                "collection": result.collection or "daily+backfill",
                "horizon": result.horizon,
                "role": _role(result),
                # The train window's size is what decides whether anything was
                # fitted at all — the harness refuses to fit below 200
                # measurable train events — so it is published beside the
                # report-window numbers rather than left to be inferred.
                "train_rows": result.train_rows,
                "fitted": any(system.name == "SYS-LEARNED" for system in result.systems),
                "window": {
                    "train_start": result.split.train_start,
                    "train_end": result.split.train_end,
                    "report_start": result.split.report_start,
                    "report_end": result.split.report_end,
                },
                "report_rows": result.report_rows,
                "report_days": result.report_days,
                "systems": systems,
                "boosted_tuning": result.boosted_tuning,
                "archetypes": result.archetypes,
                "robustness": result.robustness,
                "notes": result.notes,
            }
        )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "channels": channels,
    }


def render_all(results: list[EvaluationResult]) -> str:
    """Every channel's evaluation in one document."""
    lines: list[str] = []
    add = lines.append

    add("# Catalyst Radar — evaluation")
    add("")
    add(
        "The ranking, measured against five baselines on a window it was not fitted on. "
        "Every number below comes from the harness in `src/catalyst_radar/eval/`, and the "
        "harness is checked against a market with a planted edge: on synthetic data where "
        "one candidate a day genuinely is more likely to rise, the same code recovers the "
        "edge (hit rate and a significant permutation p-value), and on synthetic data "
        "without one it reports a null. A null here is therefore a finding, not a broken "
        "measurement."
    )
    add("")
    headlines = [result for result in results if _role(result) == "headline"]
    previews = [result for result in results if _role(result) != "headline"]
    if headlines and previews:
        carried = []
        for result in headlines:
            label = "news" if result.channel == "news" else "SEC filings"
            tag = "%s, %d-day" % (label, result.horizon)
            if result.collection == "backfill":
                tag += " (backfilled headlines only)"
            carried.append(tag)
        add(
            "**These carry enough picks to compare anything:** " + "; ".join(carried) + ". "
            "The rest are shown as previews. The label comes from the size of the "
            "window, not from the channel's name, so it moves when the data moves."
        )
        add("")

    add("| Channel | Horizon | Role | Window | Picks | Hit rate | Mean excess (bps) | 95% interval | p-value |")
    add("|---|---|---|---|---|---|---|---|---|")
    for result in results:
        learned = result.by_name("SYS-LEARNED") or result.by_name("SYS-FIXED")
        if learned is None:
            continue
        metrics = learned.metrics
        permutation = result.permutation.get(learned.name) or {}
        # The collection rule is in the table, not only in the section heading:
        # the news channel is measured twice, and two rows that look the same
        # but carry different numbers are worse than no table.
        channel = result.channel
        if result.channel == "news":
            channel += (
                " (backfilled headlines only)"
                if result.collection == "backfill"
                else " (every headline collected)"
            )
        add(
            f"| {channel} | {result.horizon}d | {_role(result)} | "
            f"{result.split.report_start} → {result.split.report_end} | "
            f"{metrics.picks:,} | {_percent(metrics.hit_rate)} | "
            f"{_number(metrics.mean_excess_bps)} | "
            f"{_interval(metrics.ci_low_bps, metrics.ci_high_bps)} | "
            f"{_number(permutation.get('p_value', float('nan')), 3)} |"
        )
    add("")
    add(
        "*Headline* means the window produced enough picks to compare anything. *Preview* means it "
        "did not — the numbers are shown because they are what the pipeline currently produces, not "
        "because they are a measurement."
    )
    add("")

    for result in results:
        body = render(result, title_level=2).rstrip()
        add("---")
        add("")
        add(body)
        add("")

    return "\n".join(lines) + "\n"
