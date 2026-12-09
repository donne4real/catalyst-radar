"""Point-in-time OHLCV market-structure and interaction features for evaluation.

Every feature for a candidate is computed strictly from daily bars on or before
`candidate.entry_date` (or `candidate.day`), so zero future price data ever
leaks into training or scoring. Vectorised in NumPy per ticker so 20+ years of
events enrich in well under a second.
"""
from __future__ import annotations

import bisect
import math
from dataclasses import dataclass

import numpy as np

from ..score import EVENT_TYPES, EventFeatures, feature_vector
from ..storage import Store

MARKET_FEATURE_NAMES: tuple[str, ...] = (
    "trend_above_sma20",
    "trend_above_sma50",
    "trend_uptrend",
    "atr_pct",
    "rvol_log",
    "rsi_centered",
    "rs_5d_vs_spy",
    "dist_52w_high",
    "ret_1d_atr",
    "spy_above_sma20",
    "spy_above_sma50",
    "spy_vol_20d",
    # Explicit pairwise interactions (help both linear and tree models)
    "pos_x_uptrend",
    "pos_x_rvol",
    "pos_x_high_sev",
    "pos_x_risk_on",
    "neg_x_downtrend",
)

# Drop "bias" from base feature_vector (index 0) when building tree matrices.
BASE_BODY_NAMES: tuple[str, ...] = (
    "direction_positive",
    "direction_negative",
    "confidence",
    "severity",
    "source_weight",
    "log_outlets",
) + tuple(f"type_{name}" for name in EVENT_TYPES)

EXTENDED_FEATURE_NAMES: tuple[str, ...] = BASE_BODY_NAMES + MARKET_FEATURE_NAMES


@dataclass
class _TickerIndicators:
    dates: list[str]
    above_sma20: np.ndarray
    above_sma50: np.ndarray
    uptrend: np.ndarray
    atr_pct: np.ndarray
    rvol_log: np.ndarray
    rsi_centered: np.ndarray
    ret_5d: np.ndarray
    dist_52w_high: np.ndarray
    ret_1d_atr: np.ndarray
    vol_20d: np.ndarray


def _rolling_mean(arr: np.ndarray, window: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=float)
    if n < window:
        return out
    csum = np.cumsum(np.insert(arr, 0, 0.0))
    out[window - 1 :] = (csum[window:] - csum[:-window]) / window
    return out


def _compute_ticker_indicators(rows: list) -> _TickerIndicators | None:
    """Vectorised indicator arrays from `(date, open, high, low, close, volume)` rows."""
    usable = [r for r in rows if r["close"] is not None and float(r["close"]) > 0]
    if not usable:
        return None
    dates = [r["date"] for r in usable]
    n = len(dates)
    closes = np.array([float(r["close"]) for r in usable], dtype=float)
    highs = np.array(
        [float(r["high"]) if r["high"] is not None else float(r["close"]) for r in usable],
        dtype=float,
    )
    lows = np.array(
        [float(r["low"]) if r["low"] is not None else float(r["close"]) for r in usable],
        dtype=float,
    )
    vols = np.array(
        [float(r["volume"]) if r["volume"] is not None and float(r["volume"]) > 0 else np.nan for r in usable],
        dtype=float,
    )

    sma20 = _rolling_mean(closes, 20)
    sma50 = _rolling_mean(closes, 50)
    above20 = np.where(np.isnan(sma20), 0.5, (closes >= sma20).astype(float))
    above50 = np.where(np.isnan(sma50), 0.5, (closes >= sma50).astype(float))
    uptrend = ((above20 > 0.75) & (above50 > 0.75)).astype(float)

    # True Range & 14-day ATR%
    prev_close = np.empty(n, dtype=float)
    prev_close[0] = closes[0]
    prev_close[1:] = closes[:-1]
    tr = np.maximum(
        highs - lows,
        np.maximum(np.abs(highs - prev_close), np.abs(lows - prev_close)),
    )
    atr14 = _rolling_mean(tr, 14)
    atr_pct = np.where(np.isnan(atr14) | (closes <= 0), 0.02, np.clip(atr14 / closes, 0.002, 0.25))

    # 1-day return in ATR units & 5-day return
    ret1 = np.zeros(n, dtype=float)
    ret1[1:] = closes[1:] / np.maximum(prev_close[1:], 1e-9) - 1.0
    ret_1d_atr = np.clip(ret1 / np.maximum(atr_pct, 0.005), -5.0, 5.0)

    ret5 = np.zeros(n, dtype=float)
    if n > 5:
        ret5[5:] = closes[5:] / np.maximum(closes[:-5], 1e-9) - 1.0

    # Relative volume (against prior 20-day mean volume) — vectorised
    rvol_log = np.full(n, math.log1p(1.0), dtype=float)
    valid_vol = np.where(np.isnan(vols), 0.0, vols)
    valid_cnt = (~np.isnan(vols)).astype(float)
    v_csum = np.cumsum(np.insert(valid_vol, 0, 0.0))
    c_csum = np.cumsum(np.insert(valid_cnt, 0, 0.0))
    if n > 5:
        idx_arr = np.arange(5, n)
        starts = np.maximum(0, idx_arr - 20)
        cnts = c_csum[idx_arr] - c_csum[starts]
        sums = v_csum[idx_arr] - v_csum[starts]
        ok = (~np.isnan(vols[idx_arr])) & (cnts >= 3) & (sums > 0)
        if np.any(ok):
            ratios = np.zeros(len(idx_arr), dtype=float)
            ratios[ok] = vols[idx_arr[ok]] / (sums[ok] / cnts[ok])
            use = ok & (ratios >= 0.20)
            rvol_log[idx_arr[use]] = np.log1p(np.minimum(ratios[use], 10.0))

    # 14-day RSI centered to [-1, +1]
    deltas = np.diff(closes, prepend=closes[0])
    gains = np.maximum(deltas, 0.0)
    losses = np.maximum(-deltas, 0.0)
    avg_g = _rolling_mean(gains, 14)
    avg_l = _rolling_mean(losses, 14)
    rsi = np.full(n, 50.0, dtype=float)
    valid_rsi = ~np.isnan(avg_g) & ~np.isnan(avg_l)
    zero_l = valid_rsi & (avg_l == 0)
    pos_l = valid_rsi & (avg_l > 0)
    rsi[zero_l] = np.where(avg_g[zero_l] > 0, 100.0, 50.0)
    rs = avg_g[pos_l] / avg_l[pos_l]
    rsi[pos_l] = 100.0 - 100.0 / (1.0 + rs)
    rsi_centered = np.clip((rsi - 50.0) / 50.0, -1.0, 1.0)

    # Distance from rolling 252-day high — vectorised
    peaks = np.maximum.accumulate(highs)
    if n > 252:
        win = np.lib.stride_tricks.sliding_window_view(highs, 252)
        peaks = peaks.copy()
        peaks[251:] = np.max(win, axis=1)
    dist_52w = np.clip(closes / np.maximum(peaks, 1e-9) - 1.0, -0.8, 0.0)

    # 20-day annualised realised volatility
    log_rets = np.zeros(n, dtype=float)
    log_rets[1:] = np.log(np.maximum(closes[1:], 1e-9) / np.maximum(prev_close[1:], 1e-9))
    vol_20d = np.full(n, 0.16, dtype=float)
    if n >= 21:
        sq_mean = _rolling_mean(log_rets ** 2, 20)
        mean_r = _rolling_mean(log_rets, 20)
        var = np.maximum(0.0, sq_mean - mean_r ** 2)
        valid_v = ~np.isnan(var)
        vol_20d[valid_v] = np.clip(np.sqrt(var[valid_v]) * math.sqrt(252.0), 0.05, 1.2)

    return _TickerIndicators(
        dates=dates,
        above_sma20=above20,
        above_sma50=above50,
        uptrend=uptrend,
        atr_pct=atr_pct,
        rvol_log=rvol_log,
        rsi_centered=rsi_centered,
        ret_5d=ret5,
        dist_52w_high=dist_52w,
        ret_1d_atr=ret_1d_atr,
        vol_20d=vol_20d,
    )


class MarketFeatureCache:
    """Fast point-in-time market feature lookup backed by the SQLite `prices` table."""

    def __init__(
        self,
        store: Store,
        tickers: set[str] | list[str],
        benchmark: str = "SPY",
        min_date: str | None = None,
    ):
        self._indicators: dict[str, _TickerIndicators] = {}
        self._benchmark = benchmark
        wanted = set(tickers) | {benchmark, "^GSPC"}
        for ticker in sorted(wanted):
            if min_date:
                rows = store.conn.execute(
                    "SELECT date, open, high, low, close, volume FROM prices"
                    " WHERE ticker = ? AND date >= ? ORDER BY date",
                    (ticker, min_date),
                ).fetchall()
            else:
                rows = store.conn.execute(
                    "SELECT date, open, high, low, close, volume FROM prices"
                    " WHERE ticker = ? ORDER BY date",
                    (ticker,),
                ).fetchall()
            if rows:
                ind = _compute_ticker_indicators(rows)
                if ind is not None:
                    self._indicators[ticker] = ind

    def _idx_on_or_before(self, ind: _TickerIndicators, day: str) -> int | None:
        idx = bisect.bisect_right(ind.dates, day) - 1
        return idx if idx >= 0 else None

    def atr_pct_on(self, ticker: str, day: str) -> float:
        ind = self._indicators.get(ticker)
        if ind is None:
            return 0.02
        idx = self._idx_on_or_before(ind, day)
        if idx is None:
            return 0.02
        return float(ind.atr_pct[idx])

    def trend_state_on(self, ticker: str, day: str) -> str:
        ind = self._indicators.get(ticker)
        if ind is None:
            return "unknown"
        idx = self._idx_on_or_before(ind, day)
        if idx is None:
            return "unknown"
        a20 = ind.above_sma20[idx]
        a50 = ind.above_sma50[idx]
        if a20 > 0.75 and a50 > 0.75:
            return "uptrend"
        if a20 < 0.25 and a50 > 0.75:
            return "pullback"
        if a20 > 0.75 and a50 < 0.25:
            return "rebound"
        if a20 < 0.25 and a50 < 0.25:
            return "downtrend"
        return "unknown"

    def extended_row(
        self,
        features: EventFeatures,
        ticker: str,
        as_of_date: str,
    ) -> np.ndarray:
        """Build the full Catalyst × OHLCV × Regime feature row as of `as_of_date`."""
        base = feature_vector(features)[1:]  # drop leading bias term

        ind = self._indicators.get(ticker)
        idx = self._idx_on_or_before(ind, as_of_date) if ind is not None else None

        bench = self._indicators.get(self._benchmark) or self._indicators.get("^GSPC")
        b_idx = self._idx_on_or_before(bench, as_of_date) if bench is not None else None

        if ind is not None and idx is not None:
            a20 = float(ind.above_sma20[idx])
            a50 = float(ind.above_sma50[idx])
            up = float(ind.uptrend[idx])
            atr_p = float(ind.atr_pct[idx])
            rvol_l = float(ind.rvol_log[idx])
            rsi_c = float(ind.rsi_centered[idx])
            ret5 = float(ind.ret_5d[idx])
            d52 = float(ind.dist_52w_high[idx])
            r1_atr = float(ind.ret_1d_atr[idx])
        else:
            a20, a50, up = 0.5, 0.5, 0.0
            atr_p, rvol_l, rsi_c, ret5, d52, r1_atr = 0.02, math.log1p(1.0), 0.0, 0.0, -0.05, 0.0

        if bench is not None and b_idx is not None:
            spy_a20 = float(bench.above_sma20[b_idx])
            spy_a50 = float(bench.above_sma50[b_idx])
            spy_v20 = float(bench.vol_20d[b_idx])
            spy_ret5 = float(bench.ret_5d[b_idx])
        else:
            spy_a20, spy_a50, spy_v20, spy_ret5 = 0.5, 0.5, 0.16, 0.0

        rs5 = max(-0.5, min(0.5, ret5 - spy_ret5))

        pos = 1.0 if features.direction == "positive" else 0.0
        neg = 1.0 if features.direction == "negative" else 0.0
        high_sev = 1.0 if features.severity >= 2.5 else 0.0
        risk_on = 1.0 if (spy_a20 > 0.75 and spy_a50 > 0.75 and spy_v20 < 0.22) else 0.0
        downtrend = 1.0 if (a20 < 0.25 and a50 < 0.25) else 0.0

        market_part = [
            a20,
            a50,
            up,
            atr_p,
            rvol_l,
            rsi_c,
            rs5,
            d52,
            r1_atr,
            spy_a20,
            spy_a50,
            spy_v20,
            pos * up,
            pos * rvol_l,
            pos * high_sev,
            pos * risk_on,
            neg * downtrend,
        ]
        return np.array(base + market_part, dtype=float)
