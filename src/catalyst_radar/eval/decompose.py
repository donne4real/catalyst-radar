"""What each feature of the learned ranker is actually doing.

**Everything in this file is measured on the train window.** The report window
is never touched here — not to fit, not to measure, not to choose. That is the
point of the exercise: a decomposition computed on the window the model was
fitted on says what the model is *doing*, and a decomposition computed on the
report window would be a second look at the only window that counts, spent on
a picture rather than on a measurement.

**How a feature's contribution is measured.** Leave one out: refit the whole
model on the train window with that feature removed from the design matrix
entirely, and measure how far the train-window objective falls. The feature's
contribution is that fall. A feature the model cannot do without shows up as a
large positive number; a feature the model was never using shows up as zero.

The fitted coefficient is published beside the contribution. The coefficient
says which way the feature pushes (in standardised units, so features on
different scales can be compared); the contribution says how much the
objective depends on it. A large coefficient with a zero contribution is a
feature the model leans on and does not need.
"""
from __future__ import annotations

import math

from ..candidates import load_aliases
from ..config import load_settings, load_universe
from ..mentions import build_index
from ..score import FEATURE_NAMES, fit_ranker
from ..sources import load_tiers
from ..storage import Store
from .backtest import Candidate, load_candidates, select, story_clusters
from .metrics import DEFAULT_SEED, NOISE_BAND
from .runner import fit_candidates, soft_label, top_decile_objective
from .splits import split_for

# The grid the regularisation strength is chosen from — the harness's own grid,
# so the decomposition describes the model that was actually reported.
L2_GRID = (0.1, 1.0, 10.0)


def _bps(value: float) -> float:
    return float("nan") if math.isnan(value) else value * 10_000.0


def _daily_sums(selection: dict[str, list]) -> tuple[list[float], list[int], list[str]]:
    """Each day's total excess and pick count, in the selection's own days."""
    days = sorted(selection)
    sums = []
    counts = []
    for day in days:
        rows = selection[day]
        sums.append(sum(row.excess for row in rows))
        counts.append(len(rows))
    return sums, counts, days


def _paired_interval(
    with_selection: dict[str, list],
    without_selection: dict[str, list],
    *,
    draws: int = 1000,
    seed: int = DEFAULT_SEED,
    alpha: float = 0.05,
) -> tuple[float, float]:
    """How uncertain the difference between two selections is.

    The two selections are scored on the same days, so the honest interval is
    a **paired** one: resample whole days, score both selections on the
    resampled days, and take the difference. Resampling days rather than picks
    keeps the picks within a day together, because they are not independent —
    the same company appears twice in a week and the market moves in runs.

    A contribution whose interval straddles zero is not a contribution the
    train window can establish, and it is published that way.
    """
    import numpy as np

    with_sums, with_counts, days = _daily_sums(with_selection)
    without_by_day = {
        day: (sum(row.excess for row in rows), len(rows))
        for day, rows in without_selection.items()
    }
    without_sums = [without_by_day.get(day, (0.0, 0))[0] for day in days]
    without_counts = [without_by_day.get(day, (0.0, 0))[1] for day in days]

    if not days:
        return float("nan"), float("nan")

    with_sums = np.array(with_sums, dtype=float)
    with_counts = np.array(with_counts, dtype=float)
    without_sums = np.array(without_sums, dtype=float)
    without_counts = np.array(without_counts, dtype=float)

    rng = np.random.default_rng(seed)
    n_days = len(days)
    differences = np.empty(int(draws), dtype=float)
    for index in range(int(draws)):
        sample = rng.integers(0, n_days, size=n_days)
        weights = np.bincount(sample, minlength=n_days).astype(float)
        with_total = float(np.sum(weights * with_sums))
        with_n = float(np.sum(weights * with_counts))
        without_total = float(np.sum(weights * without_sums))
        without_n = float(np.sum(weights * without_counts))
        if not with_n or not without_n:
            differences[index] = float("nan")
            continue
        differences[index] = (with_total / with_n) - (without_total / without_n)

    clean = differences[~np.isnan(differences)]
    if len(clean) < 2:
        return float("nan"), float("nan")
    low = float(np.percentile(clean, 100 * alpha / 2)) * 10_000.0
    high = float(np.percentile(clean, 100 * (1 - alpha / 2))) * 10_000.0
    return low, high


def decompose(
    candidates: list[Candidate],
    *,
    l2: float,
    band: float = NOISE_BAND,
    top_fraction: float = 0.1,
    progress=None,
) -> dict:
    """Every feature's contribution, measured on the train window.

    `candidates` must be the **train window's** candidates. The function does
    not check which window they came from — it cannot — so the caller has to
    be right, and the report has to say which window was used.
    """
    if not candidates:
        return {
            "rows": 0,
            "l2": float(l2),
            "base_objective_bps": float("nan"),
            "features": [],
            "note": "There were no measurable events in the train window, so nothing "
            "could be fitted and nothing could be decomposed.",
        }

    rows = [
        (candidate.features, soft_label(candidate.excess, band))
        for candidate in candidates
    ]
    full = fit_ranker(rows, l2=l2)
    full_selection = select(candidates, full, top_fraction=top_fraction)
    base = top_decile_objective(candidates, full, top_fraction)

    features = []
    for name in FEATURE_NAMES:
        if name == "bias":
            continue
        # Refit with this one feature removed from the design matrix entirely.
        without = fit_ranker(rows, l2=l2, drop=(name,))
        without_selection = select(candidates, without, top_fraction=top_fraction)
        objective = top_decile_objective(candidates, without, top_fraction)
        low, high = _paired_interval(full_selection, without_selection)
        coefficient = full.weights[full.feature_names.index(name)]
        contribution = _bps(base) - _bps(objective)
        features.append(
            {
                "feature": name,
                "coefficient": coefficient,
                "objective_without_bps": _bps(objective),
                "contribution_bps": contribution,
                "ci_low_bps": low,
                "ci_high_bps": high,
                # A contribution whose interval straddles zero is not one the
                # train window can establish.
                "established": not (math.isnan(low) or math.isnan(high))
                and (low > 0.0 or high < 0.0),
            }
        )
        if progress:
            progress(f"  {name}: {contribution:+.2f} bps [{low:+.2f}, {high:+.2f}]")

    features.sort(key=lambda row: (-row["contribution_bps"], row["feature"]))
    return {
        "rows": len(candidates),
        "l2": float(l2),
        "base_objective_bps": _bps(base),
        "features": features,
    }


def channel_report(
    store: Store,
    *,
    channel: str,
    horizon: int = 1,
    extractor: str | None = None,
    collection: str | None = None,
    top_fraction: float = 0.1,
    band: float = NOISE_BAND,
    l2_grid=L2_GRID,
    progress=None,
) -> dict:
    """The decomposition for one channel and horizon, on the train window.

    The regularisation strength is chosen on the train window, by the same
    objective and from the same grid the evaluation harness uses, so the model
    that is decomposed is the model that was reported.
    """
    settings = load_settings()
    universe = load_universe()
    aliases = load_aliases(settings.root / "config" / "aliases.txt")
    tiers = load_tiers(settings.root / "config" / "source_tiers.txt")
    split = split_for(channel)

    mentions = build_index(store, universe, aliases)
    clusters = story_clusters(mentions)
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

    if len(train_candidates) < 200:
        return {
            "channel": channel,
            "horizon": horizon,
            "collection": collection,
            "window": {
                "train_start": split.train_start,
                "train_end": split.train_end,
            },
            "rows": len(train_candidates),
            "fitted": False,
            "features": [],
            "note": (
                f"The train window holds only {len(train_candidates)} measurable events, "
                "below the 200 the harness needs before it will fit anything, so there is "
                "no model to decompose."
            ),
        }

    # The same choice the harness makes: the best train-window objective.
    best_l2 = l2_grid[0]
    best_objective = float("nan")
    for l2 in l2_grid:
        ranker = fit_candidates(train_candidates, l2, band)
        objective = top_decile_objective(train_candidates, ranker, top_fraction)
        if math.isnan(best_objective) or (not math.isnan(objective) and objective > best_objective):
            best_l2, best_objective = l2, objective
        if progress:
            progress(f"  l2={l2}: train objective {objective * 10000:+.2f} bps")

    decomposition = decompose(
        train_candidates,
        l2=best_l2,
        band=band,
        top_fraction=top_fraction,
        progress=progress,
    )
    return {
        "channel": channel,
        "horizon": horizon,
        "collection": collection,
        "window": {
            "train_start": split.train_start,
            "train_end": split.train_end,
        },
        "rows": decomposition["rows"],
        "fitted": True,
        "l2": decomposition["l2"],
        "base_objective_bps": decomposition["base_objective_bps"],
        "features": decomposition["features"],
    }


def _number(value: float, digits: int = 2) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "—"
    return f"{value:,.{digits}f}"


def render(report: dict, title_level: int = 1) -> str:
    """One channel's decomposition, as markdown."""
    marker = "#" * title_level
    channel_label = "news" if report["channel"] == "news" else "SEC filings"
    lines: list[str] = []
    add = lines.append

    add(f"{marker} Catalyst Radar — what the learned ranker is doing ({channel_label}, "
        f"{report['horizon']}-day)")
    add("")
    add(
        f"_Train window {report['window']['train_start']} → {report['window']['train_end']}. "
        "The report window is not touched by this measurement._"
    )
    add("")
    if not report.get("fitted"):
        add(report.get("note", "Nothing was fitted, so there is nothing to decompose."))
        add("")
        return "\n".join(lines) + "\n"

    add(
        f"**{report['rows']:,}** measurable events in the train window. The full model scores "
        f"**{_number(report['base_objective_bps'])} bps** on the train window's top decile "
        f"(L2 = {report['l2']:g}, chosen on the train window, from the same grid the "
        "evaluation harness uses)."
    )
    add("")
    add("| | Feature | Coefficient | Train objective without it | Contribution (bps) | "
        "95% interval | Established? |")
    add("|---|---|---:|---:|---:|---|---|")
    for row in report["features"]:
        add(
            f"| | `{row['feature']}` | {_number(row['coefficient'], 3)} | "
            f"{_number(row['objective_without_bps'])} | "
            f"{_number(row['contribution_bps'])} | "
            f"[{_number(row.get('ci_low_bps'))}, {_number(row.get('ci_high_bps'))}] | "
            f"{'yes' if row.get('established') else 'no'} |"
        )
    add("")
    add(
        "**How to read it.** The contribution is measured by **leaving the feature out**: the "
        "whole model is refitted on the train window without it, and the fall in the train "
        "window's top-decile excess return is the feature's contribution. A positive number "
        "means the model does worse without it; zero means the model was not using it. The "
        "coefficient says which way the feature pushes, in standardised units, so features on "
        "different scales can be compared."
    )
    add("")
    add(
        "**The interval is a paired one.** The two selections are scored on the same days, so "
        "the interval resamples whole days and scores both on the resampled days — picks "
        "within a day are not independent, because the same company appears twice in a week "
        "and the market moves in runs. **Established** means the interval sits on one side of "
        "zero."
    )
    add("")
    add(
        "**What this is not.** This is a picture of the model on the window it was fitted on — "
        "it describes what the ranker *does*, not whether it works. Two things follow. A "
        "**negative** contribution means the model does *better* without the feature on its own "
        "training data, which usually means the feature was helping it memorise rather than "
        "generalise; it does not mean the feature is useless on data the model has not seen. "
        "And the only window that answers whether the ranker works is the held-out report "
        "window, where the measurement in [`results.md`](../results.md) lives. Nothing here was "
        "computed on it, and nothing here was chosen with it."
    )
    add("")
    return "\n".join(lines) + "\n"


def render_all(reports: list[dict]) -> str:
    """Every channel's decomposition in one document."""
    lines: list[str] = []
    add = lines.append

    add("# Catalyst Radar — what the learned ranker is doing")
    add("")
    add(
        "The learned ranker has eighteen features. This is what each one is worth to it, "
        "measured by leaving the feature out and refitting on the **train window**. The "
        "report window is never touched: this is a description of the model, not a "
        "measurement of it."
    )
    add("")
    for report in reports:
        body = render(report, title_level=2).rstrip()
        add("---")
        add("")
        add(body)
        add("")
    return "\n".join(lines) + "\n"


def decomposition_payload(reports: list[dict]) -> dict:
    """The decomposition as JSON — the shape the dashboard reads."""
    return {"channels": reports}
