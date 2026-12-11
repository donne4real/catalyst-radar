"""Signal-integrity robustness tests: leakage audit, sector/beta benchmarks, and placebos.

Answers three critical questions about `SYS-SELECTIVE` (or any boosted catalyst model)
that a plain SPY benchmark cannot answer on its own:

1. **Leakage / Same-Bar Execution Sensitivity (`strict_prior_bar`):**
   Re-runs the exact same train->report pipeline using strictly prior-day bars
   (`t < entry_date`) instead of `t <= entry_date`. Because returns are measured
   close-to-close from `entry_date`, any large drop under `t < entry_date` exposes
   same-bar close/bid-ask bounce sensitivity.

2. **Sector- & Beta-Matched Benchmarks:**
   Measures `SYS-SELECTIVE` picks against:
   - trailing 60-day causal OLS beta-adjusted SPY (`r_i - beta_i * r_spy`),
   - same-date same-sector equal-weight peer return (`r_i - r_sector_peers`),
   - same-date equal-weight universe return (`r_i - r_universe`).

3. **Placebo (Zero-Catalyst) Controls:**
   - **Date-Shift Placebo (-20 trading days):** shifts every filing date backward
     by 20 trading days on the same ticker, recomputes genuine market features and
     5d returns at the non-catalyst date, and refits the identical GBDT + abstention
     pipeline. If the catalyst itself drives the edge, the placebo should collapse
     near zero (or well below the real signal).
   - **Within-Date Ticker-Shuffle Placebo:** preserves exact pick dates and daily
     counts (same macro/SPY regime) while sampling random tickers from the universe
     on each pick date (`n_draws` Monte Carlo draws).
"""
from __future__ import annotations

import bisect
import math
import random
from dataclasses import dataclass

import numpy as np

from ..config import load_universe
from ..storage import Store
from .backtest import Candidate, load_candidates, select_with_scores
from .boosted import DEFAULT_SLIPPAGE_BPS, atr_normalized_target, tune_boosted_ranker
from .features import MarketFeatureCache
from .metrics import DEFAULT_SEED, bootstrap_ci, cluster_bootstrap_ci, mean_bps
from .splits import split_for

# Compact GICS sector map for S&P 100 tickers so historical filings get true
# sector-matched peer returns without external API calls.
SP100_SECTORS: dict[str, str] = {
    # Technology
    "AAPL": "Technology", "ACN": "Technology", "ADBE": "Technology", "AMD": "Technology",
    "AVGO": "Technology", "CRM": "Technology", "CSCO": "Technology", "IBM": "Technology",
    "INTC": "Technology", "INTU": "Technology", "MSFT": "Technology", "NVDA": "Technology",
    "ORCL": "Technology", "PLTR": "Technology", "QCOM": "Technology", "TXN": "Technology",
    # Communication Services
    "CHTR": "Communication", "CMCSA": "Communication", "DIS": "Communication",
    "GOOG": "Communication", "GOOGL": "Communication", "META": "Communication",
    "NFLX": "Communication", "T": "Communication", "TMUS": "Communication", "VZ": "Communication",
    # Consumer Discretionary
    "AMZN": "Consumer Disc", "BKNG": "Consumer Disc", "F": "Consumer Disc", "GM": "Consumer Disc",
    "HD": "Consumer Disc", "LOW": "Consumer Disc", "MCD": "Consumer Disc", "NKE": "Consumer Disc",
    "SBUX": "Consumer Disc", "TGT": "Consumer Disc", "TSLA": "Consumer Disc",
    # Consumer Staples
    "CL": "Consumer Staples", "COST": "Consumer Staples", "KHC": "Consumer Staples",
    "KO": "Consumer Staples", "MDLZ": "Consumer Staples", "MO": "Consumer Staples",
    "PEP": "Consumer Staples", "PG": "Consumer Staples", "PM": "Consumer Staples", "WMT": "Consumer Staples",
    # Healthcare
    "ABBV": "Healthcare", "ABT": "Healthcare", "AMGN": "Healthcare", "BMY": "Healthcare",
    "CVS": "Healthcare", "DHR": "Healthcare", "GILD": "Healthcare", "ISRG": "Healthcare",
    "JNJ": "Healthcare", "LLY": "Healthcare", "MDT": "Healthcare", "MRK": "Healthcare",
    "PFE": "Healthcare", "TMO": "Healthcare", "UNH": "Healthcare",
    # Financials
    "AIG": "Financials", "AXP": "Financials", "BAC": "Financials", "BK": "Financials",
    "BLK": "Financials", "BRK-B": "Financials", "BRK.B": "Financials", "C": "Financials",
    "COF": "Financials", "GS": "Financials", "JPM": "Financials", "MA": "Financials",
    "MET": "Financials", "MS": "Financials", "PYPL": "Financials", "SCHW": "Financials",
    "USB": "Financials", "V": "Financials", "WFC": "Financials",
    # Industrials
    "BA": "Industrials", "CAT": "Industrials", "DE": "Industrials", "EMR": "Industrials",
    "FDX": "Industrials", "GD": "Industrials", "GE": "Industrials", "HON": "Industrials",
    "LMT": "Industrials", "MMM": "Industrials", "RTX": "Industrials", "UBER": "Industrials",
    "UNP": "Industrials", "UPS": "Industrials",
    # Energy
    "COP": "Energy", "CVX": "Energy", "XOM": "Energy",
    # Utilities / Materials / Real Estate
    "AMT": "Real Estate", "SPG": "Real Estate", "DUK": "Utilities", "NEE": "Utilities",
    "SO": "Utilities", "LIN": "Materials", "DOW": "Materials",
}


class _PricePanel:
    """Fast point-in-time close/return lookup for beta and peer benchmarks."""

    def __init__(self, store: Store, tickers: set[str], benchmark: str = "SPY", min_date: str = "2002-01-01"):
        self.benchmark = benchmark
        self.dates: dict[str, list[str]] = {}
        self.closes: dict[str, np.ndarray] = {}
        self.date_to_idx: dict[str, dict[str, int]] = {}

        wanted = set(tickers) | {benchmark, "^GSPC"}
        for ticker in sorted(wanted):
            rows = store.conn.execute(
                "SELECT date, close FROM prices WHERE ticker = ? AND date >= ? AND close IS NOT NULL AND close > 0 ORDER BY date",
                (ticker, min_date),
            ).fetchall()
            if not rows:
                continue
            ds = [r["date"] for r in rows]
            cs = np.array([float(r["close"]) for r in rows], dtype=float)
            self.dates[ticker] = ds
            self.closes[ticker] = cs
            self.date_to_idx[ticker] = {d: i for i, d in enumerate(ds)}

    def prev_trading_day(self, ticker: str, day: str) -> str | None:
        ds = self.dates.get(ticker)
        if not ds:
            return None
        idx = bisect.bisect_left(ds, day) - 1
        return ds[idx] if idx >= 0 else None

    def shift_trading_days(self, ticker: str, day: str, offset: int) -> str | None:
        ds = self.dates.get(ticker)
        if not ds:
            return None
        idx = bisect.bisect_right(ds, day) - 1
        if idx < 0:
            return None
        target = idx + offset
        if target < 0 or target >= len(ds):
            return None
        return ds[target]

    def forward_return_from(self, ticker: str, entry_date: str, horizon: int) -> tuple[float, str] | None:
        idx_map = self.date_to_idx.get(ticker)
        if not idx_map or entry_date not in idx_map:
            return None
        i = idx_map[entry_date]
        j = i + int(horizon)
        cs = self.closes[ticker]
        if j >= len(cs) or cs[i] <= 0:
            return None
        return float(cs[j] / cs[i] - 1.0), self.dates[ticker][j]

    def trailing_beta(self, ticker: str, as_of_date: str, window: int = 60) -> float:
        """Strictly causal OLS beta vs benchmark using bars strictly `< as_of_date`."""
        bench = self.benchmark if self.benchmark in self.dates else "^GSPC"
        if ticker not in self.dates or bench not in self.dates:
            return 1.0
        t_ds = self.dates[ticker]
        t_cs = self.closes[ticker]
        b_map = self.date_to_idx[bench]
        b_cs = self.closes[bench]

        end_idx = bisect.bisect_left(t_ds, as_of_date)  # strictly prior bars: 0 .. end_idx-1
        start_idx = max(1, end_idx - window)
        if end_idx - start_idx < 20:
            return 1.0

        stock_r: list[float] = []
        bench_r: list[float] = []
        for i in range(start_idx, end_idx):
            d_cur = t_ds[i]
            d_prev = t_ds[i - 1]
            bi = b_map.get(d_cur)
            bi_prev = b_map.get(d_prev)
            if bi is None or bi_prev is None or t_cs[i - 1] <= 0 or b_cs[bi_prev] <= 0:
                continue
            stock_r.append(float(t_cs[i] / t_cs[i - 1] - 1.0))
            bench_r.append(float(b_cs[bi] / b_cs[bi_prev] - 1.0))

        if len(stock_r) < 20:
            return 1.0
        sr = np.array(stock_r, dtype=float)
        br = np.array(bench_r, dtype=float)
        var_b = float(np.var(br))
        if var_b <= 1e-10:
            return 1.0
        cov = float(np.mean((sr - np.mean(sr)) * (br - np.mean(br))))
        beta = cov / var_b
        return float(max(0.2, min(2.5, beta)))


def _summarize_excess(
    values: list[float],
    tickers: list[str],
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    seed: int = DEFAULT_SEED,
) -> dict:
    if not values:
        return {
            "picks": 0,
            "net_mean_bps": float("nan"),
            "gross_mean_bps": float("nan"),
            "ci_low_bps": float("nan"),
            "ci_high_bps": float("nan"),
            "cluster_ci_low_bps": float("nan"),
            "cluster_ci_high_bps": float("nan"),
            "positive_rate": float("nan"),
        }
    slip = slippage_bps / 10_000.0
    net = [v - slip for v in values]
    lo, hi = bootstrap_ci(net, seed=seed)
    clusters: dict[str, list[float]] = {}
    for tk, val in zip(tickers, net):
        clusters.setdefault(tk, []).append(val)
    clo, chi = cluster_bootstrap_ci(clusters, seed=seed)
    pos = sum(1 for v in net if v > 0) / len(net)
    return {
        "picks": len(net),
        "gross_mean_bps": round(mean_bps(values), 1),
        "net_mean_bps": round(mean_bps(net), 1),
        "ci_low_bps": round(lo, 1) if not math.isnan(lo) else float("nan"),
        "ci_high_bps": round(hi, 1) if not math.isnan(hi) else float("nan"),
        "cluster_ci_low_bps": round(clo, 1) if not math.isnan(clo) else float("nan"),
        "cluster_ci_high_bps": round(chi, 1) if not math.isnan(chi) else float("nan"),
        "positive_rate": round(pos, 4),
    }


def _run_selective_pipeline(
    train_candidates: list[Candidate],
    report_candidates: list[Candidate],
    feature_cache: MarketFeatureCache,
    *,
    panel: _PricePanel | None = None,
    strict_prior_bar: bool = False,
    top_fraction: float = 0.1,
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
) -> tuple[list[Candidate], dict]:
    """Fit `SYS-SELECTIVE` on train and return `(picked_report_candidates, tuning_info)`."""
    def _as_of(c: Candidate) -> str:
        base = c.entry_date or c.day
        if strict_prior_bar and panel is not None:
            prev = panel.prev_trading_day(c.ticker, base)
            if prev:
                return prev
        return base

    X_train = np.vstack(
        [feature_cache.extended_row(c.features, c.ticker, _as_of(c)) for c in train_candidates]
    )
    atr_train = np.array(
        [feature_cache.atr_pct_on(c.ticker, _as_of(c)) for c in train_candidates],
        dtype=float,
    )
    exc_train = np.array([c.excess for c in train_candidates], dtype=float)
    y_train = atr_normalized_target(exc_train, atr_train)
    days_train = [c.day for c in train_candidates]

    model, info = tune_boosted_ranker(
        X_train, y_train, exc_train, days_train, slippage_bps=slippage_bps
    )

    X_report = np.vstack(
        [feature_cache.extended_row(c.features, c.ticker, _as_of(c)) for c in report_candidates]
    )
    scores = model.predict_matrix(X_report).tolist()
    selection = select_with_scores(
        report_candidates,
        scores,
        top_fraction=top_fraction,
        min_picks=0,
        min_score=model.min_score_threshold,
    )
    picks = [c for rows in selection.values() for c in rows]
    return picks, info


def run_robustness_audit(
    store: Store,
    *,
    channel: str = "filing",
    horizon: int = 5,
    top_fraction: float = 0.1,
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    placebo_shift_days: int = -20,
    shuffle_draws: int = 200,
    seed: int = DEFAULT_SEED,
) -> dict:
    """Run leakage audit, sector/beta benchmarks, and placebo controls on one channel."""
    split = split_for(channel)
    candidates = load_candidates(store, channel=channel, horizon=horizon)
    train_c = [c for c in candidates if split.in_train(c.day)]
    report_c = [c for c in candidates if split.in_report(c.day)]

    if len(train_c) < 200 or not report_c:
        return {"ok": False, "reason": "insufficient_candidates", "channel": channel, "horizon": horizon}

    universe_tickers = {e.ticker for e in load_universe()}
    all_tickers = {c.ticker for c in train_c} | {c.ticker for c in report_c} | universe_tickers
    min_date = "2002-01-01" if channel == "filing" else "2025-01-01"

    feature_cache = MarketFeatureCache(store, all_tickers, min_date=min_date)
    panel = _PricePanel(store, all_tickers, benchmark="SPY", min_date=min_date)

    # 1) Baseline SYS-SELECTIVE (as_of = entry_date close, matching close-to-close return)
    real_picks, real_info = _run_selective_pipeline(
        train_c, report_c, feature_cache, panel=panel,
        strict_prior_bar=False, top_fraction=top_fraction, slippage_bps=slippage_bps,
    )

    # 2) Strict Prior-Bar Leakage Audit (as_of < entry_date — zero same-bar close overlap)
    prior_picks, prior_info = _run_selective_pipeline(
        train_c, report_c, feature_cache, panel=panel,
        strict_prior_bar=True, top_fraction=top_fraction, slippage_bps=slippage_bps,
    )

    # 3) Sector- and Beta-Matched Benchmarks on real_picks
    spy_exc: list[float] = []
    beta_exc: list[float] = []
    sector_exc: list[float] = []
    univ_exc: list[float] = []
    betas_used: list[float] = []
    pick_tickers: list[str] = []
    sector_matched_count = 0

    # Pre-cache same-date forward returns across universe tickers for speed
    date_univ_rets: dict[str, dict[str, float]] = {}

    def _rets_on(entry_date: str) -> dict[str, float]:
        cached = date_univ_rets.get(entry_date)
        if cached is not None:
            return cached
        mapping: dict[str, float] = {}
        for t in sorted(all_tickers):
            res = panel.forward_return_from(t, entry_date, horizon)
            if res is not None:
                mapping[t] = res[0]
        date_univ_rets[entry_date] = mapping
        return mapping

    for p in real_picks:
        entry_d = p.entry_date or p.day
        beta = panel.trailing_beta(p.ticker, entry_d, window=60)
        betas_used.append(beta)
        pick_tickers.append(p.ticker)
        spy_exc.append(p.excess)
        beta_exc.append(p.ret - beta * p.bench_ret)

        peer_rets = _rets_on(entry_d)
        others = [r for tk, r in peer_rets.items() if tk != p.ticker]
        univ_mean = (sum(others) / len(others)) if others else p.bench_ret
        univ_exc.append(p.ret - univ_mean)

        sec = SP100_SECTORS.get(p.ticker)
        sec_others = [
            r for tk, r in peer_rets.items()
            if tk != p.ticker and sec is not None and SP100_SECTORS.get(tk) == sec
        ]
        if len(sec_others) >= 3:
            sector_matched_count += 1
            sec_mean = sum(sec_others) / len(sec_others)
        else:
            sec_mean = univ_mean
        sector_exc.append(p.ret - sec_mean)

    # 4) Placebo A: Date-Shift (-20 trading days) — same ticker, non-catalyst day
    bench_sym = "SPY" if "SPY" in panel.dates else "^GSPC"

    def _shift_candidates(cands: list[Candidate]) -> list[Candidate]:
        shifted: list[Candidate] = []
        for c in cands:
            base_entry = c.entry_date or c.day
            new_entry = panel.shift_trading_days(c.ticker, base_entry, placebo_shift_days)
            if not new_entry:
                continue
            r_stock = panel.forward_return_from(c.ticker, new_entry, horizon)
            r_bench = panel.forward_return_from(bench_sym, new_entry, horizon)
            if r_stock is None or r_bench is None:
                continue
            shifted.append(
                Candidate(
                    day=new_entry,
                    ticker=c.ticker,
                    source_kind=c.source_kind,
                    source_id=c.source_id,
                    extractor=c.extractor,
                    features=c.features,
                    ret=r_stock[0],
                    bench_ret=r_bench[0],
                    entry_date=new_entry,
                    exit_date=r_stock[1],
                )
            )
        return shifted

    placebo_train = _shift_candidates(train_c)
    placebo_report = _shift_candidates(report_c)
    placebo_picks, placebo_info = _run_selective_pipeline(
        placebo_train, placebo_report, feature_cache, panel=panel,
        strict_prior_bar=False, top_fraction=top_fraction, slippage_bps=slippage_bps,
    )

    # 5) Placebo B: Within-Date Ticker-Shuffle (same dates, same daily pick counts)
    rng = random.Random(seed)
    slip = slippage_bps / 10_000.0
    real_net_bps = mean_bps([v - slip for v in spy_exc]) if spy_exc else float("nan")
    shuffle_means_bps: list[float] = []
    if real_picks:
        by_entry_date: dict[str, list[Candidate]] = {}
        for p in real_picks:
            by_entry_date.setdefault(p.entry_date or p.day, []).append(p)
        for _ in range(int(shuffle_draws)):
            draw_vals: list[float] = []
            for entry_d, group in by_entry_date.items():
                peer_rets = _rets_on(entry_d)
                avail = list(peer_rets.keys())
                if not avail:
                    continue
                b_ret = group[0].bench_ret
                k = min(len(group), len(avail))
                chosen = rng.sample(avail, k)
                for tk in chosen:
                    draw_vals.append(peer_rets[tk] - b_ret - slip)
            if draw_vals:
                shuffle_means_bps.append(mean_bps(draw_vals))

    shuffle_mean = (
        round(sum(shuffle_means_bps) / len(shuffle_means_bps), 1) if shuffle_means_bps else float("nan")
    )
    shuffle_p = (
        round(
            (sum(1 for v in shuffle_means_bps if v >= real_net_bps) + 1)
            / (len(shuffle_means_bps) + 1),
            4,
        )
        if shuffle_means_bps and not math.isnan(real_net_bps)
        else float("nan")
    )

    # Boundary overlap check between train_end and report_start
    train_overlap_rows = sum(
        1 for c in train_c if c.exit_date and c.exit_date >= split.report_start
    )

    return {
        "ok": True,
        "channel": channel,
        "horizon": horizon,
        "slippage_bps": slippage_bps,
        "train_rows": len(train_c),
        "report_rows": len(report_c),
        "leakage_audit": {
            "causal_rolling_windows": True,
            "train_exit_crossing_report_start": train_overlap_rows,
            "same_bar_close": _summarize_excess(spy_exc, pick_tickers, slippage_bps, seed),
            "strict_prior_bar": _summarize_excess(
                [p.excess for p in prior_picks],
                [p.ticker for p in prior_picks],
                slippage_bps,
                seed,
            ),
            "strict_prior_tuning": {
                "n_estimators": prior_info.get("n_estimators"),
                "abstention_quantile": prior_info.get("abstention_quantile"),
                "min_score_threshold": prior_info.get("min_score_threshold"),
            },
        },
        "benchmarks": {
            "mean_trailing_beta": round(sum(betas_used) / len(betas_used), 3) if betas_used else 1.0,
            "sector_peer_matched_picks": sector_matched_count,
            "vs_spy": _summarize_excess(spy_exc, pick_tickers, slippage_bps, seed),
            "vs_beta_adjusted_spy": _summarize_excess(beta_exc, pick_tickers, slippage_bps, seed),
            "vs_sector_peers": _summarize_excess(sector_exc, pick_tickers, slippage_bps, seed),
            "vs_universe_equal_weight": _summarize_excess(univ_exc, pick_tickers, slippage_bps, seed),
        },
        "placebos": {
            "date_shift_days": placebo_shift_days,
            "date_shift": _summarize_excess(
                [p.excess for p in placebo_picks],
                [p.ticker for p in placebo_picks],
                slippage_bps,
                seed,
            ),
            "within_date_ticker_shuffle": {
                "draws": len(shuffle_means_bps),
                "null_mean_net_bps": shuffle_mean,
                "real_net_bps": round(real_net_bps, 1) if not math.isnan(real_net_bps) else float("nan"),
                "p_value": shuffle_p,
            },
        },
    }
