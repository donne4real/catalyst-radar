"""OHLCV market context and broad-market regime.

A catalyst headline without price and volume context cannot separate a fresh,
underpriced move from a sell-the-news trap or a stock breaking down in a weak
tape. This module computes point-in-time technical context from the daily bars
already stored in `prices` — with zero lookahead when `as_of_date` is supplied.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from .prices import PriceBar
from .storage import Store


@dataclass(frozen=True)
class TickerContext:
    """Point-in-time price, trend, volatility and volume context for one stock."""

    ticker: str
    as_of_date: str
    last_close: float
    prev_close: float | None = None
    last_open: float | None = None
    last_high: float | None = None
    last_low: float | None = None
    ret_1d: float | None = None
    ret_5d: float | None = None
    gap_pct: float | None = None
    sma_20: float | None = None
    sma_50: float | None = None
    sma_200: float | None = None
    above_sma20: bool | None = None
    above_sma50: bool | None = None
    atr_14: float | None = None
    atr_pct: float | None = None
    rvol: float | None = None
    rsi_14: float | None = None
    dist_52w_high_pct: float | None = None
    rs_5d_vs_spy: float | None = None
    avg_dollar_vol_20d: float | None = None
    high_volatility: bool = False
    trend_state: str = "unknown"       # uptrend | pullback | rebound | downtrend | unknown
    extension_state: str = "normal"    # overextended | normal | oversold

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class LiquidityFloor:
    """Minimum price, dollar-volume, and market-cap guard (aggressive small-cap/biotech defaults)."""

    min_price: float = 3.0
    min_avg_dollar_vol: float = 2_000_000.0
    min_market_cap: float = 150_000_000.0


def check_liquidity(
    ctx: TickerContext | None,
    *,
    floor: LiquidityFloor | None = None,
    market_cap_usd: float | None = None,
) -> tuple[bool, str | None]:
    """Check whether a ticker meets the minimum price, dollar-volume, and market-cap floor."""
    fl = floor or LiquidityFloor()
    if ctx is not None:
        if ctx.last_close < fl.min_price:
            return False, f"Price ${ctx.last_close:.2f} below ${fl.min_price:.2f} floor"
        if ctx.avg_dollar_vol_20d is not None and ctx.avg_dollar_vol_20d < fl.min_avg_dollar_vol:
            return (
                False,
                f"20d avg dollar volume ${ctx.avg_dollar_vol_20d / 1e6:.2f}M below ${fl.min_avg_dollar_vol / 1e6:.1f}M floor",
            )
    if market_cap_usd is not None and market_cap_usd > 0 and market_cap_usd < fl.min_market_cap:
        return (
            False,
            f"Market cap ${market_cap_usd / 1e6:.0f}M below ${fl.min_market_cap / 1e6:.0f}M floor",
        )
    return True, None


@dataclass(frozen=True)
class MarketRegime:
    """Broad-market backdrop from SPY (or ^GSPC fallback)."""

    benchmark: str = "SPY"
    as_of_date: str | None = None
    spy_close: float | None = None
    spy_ret_1d: float | None = None
    spy_ret_5d: float | None = None
    spy_sma20: float | None = None
    spy_sma50: float | None = None
    spy_atr_pct: float | None = None
    realized_vol_20d: float | None = None
    stance: str = "unknown"  # risk_on | selective | defensive | unknown
    stance_label: str = "Market regime unavailable (no benchmark prices loaded)"
    guidance: str = "Fetch SPY daily bars to enable regime filtering."

    def as_dict(self) -> dict:
        return asdict(self)


def _clean_bars(bars: list[PriceBar], as_of_date: str | None = None) -> list[PriceBar]:
    usable = [
        bar for bar in bars
        if bar.close is not None and bar.close > 0
        and (as_of_date is None or bar.date <= as_of_date)
    ]
    usable.sort(key=lambda bar: bar.date)
    return usable


def _sma(values: list[float], period: int) -> float | None:
    if len(values) < period or period <= 0:
        return None
    window = values[-period:]
    return sum(window) / period


def _atr_14(bars: list[PriceBar], period: int = 14) -> float | None:
    if len(bars) < 2:
        return None
    trs: list[float] = []
    for idx in range(1, len(bars)):
        cur = bars[idx]
        prev_close = bars[idx - 1].close
        if cur.close is None or prev_close is None:
            continue
        high = cur.high if cur.high is not None else cur.close
        low = cur.low if cur.low is not None else cur.close
        tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
        trs.append(tr)
    if not trs:
        return None
    window = trs[-period:] if len(trs) >= period else trs
    return sum(window) / len(window)


def _rsi_14(closes: list[float], period: int = 14) -> float | None:
    if len(closes) < period + 1:
        return None
    gains: list[float] = []
    losses: list[float] = []
    for idx in range(len(closes) - period, len(closes)):
        delta = closes[idx] - closes[idx - 1]
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def _rvol(bars: list[PriceBar], lookback: int = 20) -> float | None:
    if len(bars) < 5:
        return None

    def _ratio_at(idx: int) -> float | None:
        vol = bars[idx].volume
        if vol is None or vol <= 0:
            return None
        start = max(0, idx - lookback)
        prior = [
            b.volume for b in bars[start:idx]
            if b.volume is not None and b.volume > 0
        ]
        if len(prior) < 3:
            return None
        avg_vol = sum(prior) / len(prior)
        return vol / avg_vol if avg_vol > 0 else None

    ratio = _ratio_at(len(bars) - 1)
    # A bar with < 20% of normal full-day volume is almost certainly an
    # unfinished intraday bar cached mid-session; fall back to the last
    # completed session rather than reporting a bogus ~0.08x RVOL.
    if ratio is not None and ratio < 0.20 and len(bars) >= 6:
        prev_ratio = _ratio_at(len(bars) - 2)
        if prev_ratio is not None and prev_ratio >= 0.20:
            return prev_ratio
        return None
    return ratio


def _realized_vol(closes: list[float], period: int = 20) -> float | None:
    if len(closes) < period + 1:
        return None
    rets = [
        math.log(closes[i] / closes[i - 1])
        for i in range(len(closes) - period, len(closes))
        if closes[i] > 0 and closes[i - 1] > 0
    ]
    if len(rets) < 5:
        return None
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / max(1, len(rets) - 1)
    return math.sqrt(var) * math.sqrt(252.0)


def _round_opt(value: float | None, digits: int = 4) -> float | None:
    if value is None or math.isnan(value) or math.isinf(value):
        return None
    return round(value, digits)


def compute_ticker_context(
    ticker: str,
    bars: list[PriceBar],
    *,
    as_of_date: str | None = None,
    spy_ret_5d: float | None = None,
) -> TickerContext | None:
    """Compute technical context from daily bars up to `as_of_date`."""
    usable = _clean_bars(bars, as_of_date=as_of_date)
    if not usable:
        return None

    last = usable[-1]
    closes = [b.close for b in usable if b.close is not None]
    last_close = float(last.close)  # type: ignore[arg-type]
    prev_close = float(usable[-2].close) if len(usable) >= 2 and usable[-2].close else None

    ret_1d = (last_close / prev_close - 1.0) if prev_close else None
    ret_5d = (
        (last_close / float(usable[-6].close) - 1.0)
        if len(usable) >= 6 and usable[-6].close
        else None
    )
    gap_pct = (
        (float(last.open) / prev_close - 1.0)
        if prev_close and last.open is not None and last.open > 0
        else None
    )

    sma_20 = _sma(closes, 20)
    sma_50 = _sma(closes, 50)
    sma_200 = _sma(closes, 200)
    above_sma20 = (last_close >= sma_20) if sma_20 is not None else None
    above_sma50 = (last_close >= sma_50) if sma_50 is not None else None

    atr_14 = _atr_14(usable, 14)
    atr_pct = (atr_14 / last_close) if (atr_14 is not None and last_close > 0) else None
    rvol = _rvol(usable, 20)
    rsi_14 = _rsi_14(closes, 14)

    dollar_vols = [
        float(b.close) * float(b.volume)
        for b in usable[-20:]
        if b.close is not None and b.close > 0 and b.volume is not None and b.volume > 0
    ]
    avg_dollar_vol_20d = (sum(dollar_vols) / len(dollar_vols)) if len(dollar_vols) >= 3 else None
    high_volatility = bool(atr_pct is not None and atr_pct > 0.10)

    window_52w = usable[-252:]
    highs_52w = [
        b.high if b.high is not None else b.close
        for b in window_52w
        if (b.high is not None or b.close is not None)
    ]
    high_52w = max(highs_52w) if highs_52w else None
    dist_52w_high_pct = (
        (last_close / float(high_52w) - 1.0) if high_52w and high_52w > 0 else None
    )

    rs_5d_vs_spy = (
        (ret_5d - spy_ret_5d)
        if ret_5d is not None and spy_ret_5d is not None
        else None
    )

    if above_sma20 is True and (above_sma50 is True or above_sma50 is None):
        trend_state = "uptrend"
    elif above_sma20 is False and above_sma50 is True:
        trend_state = "pullback"
    elif above_sma20 is True and above_sma50 is False:
        trend_state = "rebound"
    elif above_sma20 is False and (above_sma50 is False or above_sma50 is None):
        trend_state = "downtrend"
    else:
        trend_state = "unknown"

    extension_state = "normal"
    if (rsi_14 is not None and rsi_14 >= 75.0) or (
        ret_1d is not None and atr_pct is not None and atr_pct > 0 and ret_1d > 2.2 * atr_pct
    ):
        extension_state = "overextended"
    elif (rsi_14 is not None and rsi_14 <= 30.0) or (
        ret_1d is not None and atr_pct is not None and atr_pct > 0 and ret_1d < -2.2 * atr_pct
    ):
        extension_state = "oversold"

    return TickerContext(
        ticker=ticker,
        as_of_date=last.date,
        last_close=round(last_close, 2),
        prev_close=_round_opt(prev_close, 2),
        last_open=_round_opt(last.open, 2),
        last_high=_round_opt(last.high, 2),
        last_low=_round_opt(last.low, 2),
        ret_1d=_round_opt(ret_1d, 4),
        ret_5d=_round_opt(ret_5d, 4),
        gap_pct=_round_opt(gap_pct, 4),
        sma_20=_round_opt(sma_20, 2),
        sma_50=_round_opt(sma_50, 2),
        sma_200=_round_opt(sma_200, 2),
        above_sma20=above_sma20,
        above_sma50=above_sma50,
        atr_14=_round_opt(atr_14, 2),
        atr_pct=_round_opt(atr_pct, 4),
        rvol=_round_opt(rvol, 2),
        rsi_14=_round_opt(rsi_14, 1),
        dist_52w_high_pct=_round_opt(dist_52w_high_pct, 4),
        rs_5d_vs_spy=_round_opt(rs_5d_vs_spy, 4),
        avg_dollar_vol_20d=_round_opt(avg_dollar_vol_20d, 0),
        high_volatility=high_volatility,
        trend_state=trend_state,
        extension_state=extension_state,
    )


def _recent_bars(
    store: Store,
    ticker: str,
    *,
    as_of_date: str | None = None,
    limit: int = 300,
) -> list[PriceBar]:
    """Fetch only the most recent `limit` bars up to `as_of_date` (enough for 52w + 200-SMA)."""
    if as_of_date:
        rows = store.conn.execute(
            "SELECT date, open, high, low, close, volume FROM prices"
            " WHERE ticker = ? AND date <= ? ORDER BY date DESC LIMIT ?",
            (ticker, as_of_date, int(limit)),
        ).fetchall()
    else:
        rows = store.conn.execute(
            "SELECT date, open, high, low, close, volume FROM prices"
            " WHERE ticker = ? ORDER BY date DESC LIMIT ?",
            (ticker, int(limit)),
        ).fetchall()
    return [
        PriceBar(
            date=r["date"],
            open=r["open"],
            high=r["high"],
            low=r["low"],
            close=r["close"],
            volume=r["volume"],
        )
        for r in reversed(rows)
    ]


def compute_market_regime(
    store: Store,
    *,
    as_of_date: str | None = None,
    benchmark: str = "SPY",
) -> MarketRegime:
    """Assess broad market trend and realized volatility from SPY bars."""
    bars = _recent_bars(store, benchmark, as_of_date=as_of_date, limit=120)
    used_benchmark = benchmark
    if not bars and benchmark == "SPY":
        bars = _recent_bars(store, "^GSPC", as_of_date=as_of_date, limit=120)
        used_benchmark = "^GSPC"

    usable = _clean_bars(bars, as_of_date=as_of_date)
    if not usable:
        return MarketRegime(benchmark=used_benchmark)

    closes = [b.close for b in usable if b.close is not None]
    last_close = float(closes[-1])
    prev_close = float(closes[-2]) if len(closes) >= 2 else None
    ret_1d = (last_close / prev_close - 1.0) if prev_close else None
    ret_5d = (last_close / float(closes[-6]) - 1.0) if len(closes) >= 6 else None
    sma_20 = _sma(closes, 20)
    sma_50 = _sma(closes, 50)
    atr = _atr_14(usable, 14)
    atr_pct = (atr / last_close) if atr and last_close > 0 else None
    vol_20d = _realized_vol(closes, 20)

    above_20 = (last_close >= sma_20) if sma_20 is not None else None
    above_50 = (last_close >= sma_50) if sma_50 is not None else None
    high_vol = vol_20d is not None and vol_20d >= 0.25
    moderate_vol = vol_20d is not None and vol_20d >= 0.18

    if above_20 is True and above_50 is True and not moderate_vol:
        stance = "risk_on"
        stance_label = "Risk-On"
        guidance = "Broad trend is constructive and volatility is contained; standard sizing on confirmed setups."
    elif (above_20 is False and above_50 is False) or high_vol:
        stance = "defensive"
        stance_label = "Defensive"
        guidance = "Broad tape is weak or volatile; raise conviction bar, tighten stops, and avoid chasing breakouts."
    elif above_20 is not None or above_50 is not None:
        stance = "selective"
        stance_label = "Selective"
        guidance = "Mixed index trend or elevated volatility; favor high-materiality catalysts with clear volume confirmation."
    else:
        stance = "unknown"
        stance_label = "Insufficient History"
        guidance = "Need at least 20 daily bars of SPY to classify trend regime."

    return MarketRegime(
        benchmark=used_benchmark,
        as_of_date=usable[-1].date,
        spy_close=round(last_close, 2),
        spy_ret_1d=_round_opt(ret_1d, 4),
        spy_ret_5d=_round_opt(ret_5d, 4),
        spy_sma20=_round_opt(sma_20, 2),
        spy_sma50=_round_opt(sma_50, 2),
        spy_atr_pct=_round_opt(atr_pct, 4),
        realized_vol_20d=_round_opt(vol_20d, 4),
        stance=stance,
        stance_label=stance_label,
        guidance=guidance,
    )


def ticker_context_from_store(
    store: Store,
    ticker: str,
    *,
    as_of_date: str | None = None,
    spy_ret_5d: float | None = None,
) -> TickerContext | None:
    """Convenience helper loading recent bars for one ticker from the SQLite store."""
    bars = _recent_bars(store, ticker, as_of_date=as_of_date, limit=300)
    return compute_ticker_context(
        ticker, bars, as_of_date=as_of_date, spy_ret_5d=spy_ret_5d
    )


def active_catalyst_tickers(
    store: Store,
    *,
    since_days: int = 3,
    extra_tickers: list[str] | None = None,
) -> list[str]:
    """Return tickers with recent catalysts/signals + SPY + optional personal watchlist.

    Used by on-demand price fetching (`prices fetch --active`) so market-wide
    discovery only downloads Yahoo OHLCV bars for tickers actually in play.
    """
    from datetime import datetime, timedelta, timezone

    cutoff_iso = (datetime.now(timezone.utc) - timedelta(days=max(1, since_days))).isoformat()
    cutoff_date = cutoff_iso[:10]
    found: set[str] = {"SPY"}

    for query, params in (
        (
            "SELECT DISTINCT e.ticker FROM extractions e"
            " LEFT JOIN articles a ON e.source_kind = 'news' AND e.source_id = a.id"
            " LEFT JOIN filings f ON e.source_kind = 'filing' AND e.source_id = f.id"
            " WHERE e.guard_status = 'pass' AND e.relevant = 1 AND e.ticker IS NOT NULL"
            "   AND (COALESCE(a.published_at, a.first_seen_at) >= ? OR f.filing_date >= ?)",
            (cutoff_iso, cutoff_date),
        ),
        (
            "SELECT DISTINCT ticker FROM filings WHERE ticker IS NOT NULL AND filing_date >= ?",
            (cutoff_date,),
        ),
        (
            "SELECT DISTINCT ticker FROM insider_trades WHERE ticker IS NOT NULL AND filing_date >= ?",
            ((datetime.now(timezone.utc) - timedelta(days=max(14, since_days))).date().isoformat(),),
        ),
        (
            "SELECT DISTINCT ticker FROM sec_signals WHERE ticker IS NOT NULL AND filing_date >= ?",
            ((datetime.now(timezone.utc) - timedelta(days=max(14, since_days))).date().isoformat(),),
        ),
    ):
        for row in store.conn.execute(query, params).fetchall():
            sym = (row["ticker"] or "").strip().upper()
            if sym:
                found.add(sym)

    for sym in extra_tickers or ():
        clean = (sym or "").strip().upper()
        if clean:
            found.add(clean)

    return sorted(found)
