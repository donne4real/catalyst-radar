"""Tests for OHLCV market context and broad-market regime computation."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from catalyst_radar.market import compute_market_regime, compute_ticker_context
from catalyst_radar.prices import PriceBar
from catalyst_radar.storage import Store


def _series(closes: list[float], *, start: date = date(2026, 9, 1), volume: float = 1_000_000.0):
    bars = []
    day = start
    for idx, close in enumerate(closes):
        while day.weekday() >= 5:
            day += timedelta(days=1)
        vol = volume * (2.5 if idx == len(closes) - 1 else 1.0)
        bars.append(
            PriceBar(
                date=day.isoformat(),
                open=close * 0.995,
                high=close * 1.01,
                low=close * 0.99,
                close=close,
                volume=vol,
            )
        )
        day += timedelta(days=1)
    return bars


def test_uptrend_stock_computes_smas_atr_rvol_and_rsi():
    closes = [100.0 + i * 0.5 for i in range(60)]
    bars = _series(closes)
    ctx = compute_ticker_context("ABBV", bars, spy_ret_5d=0.01)

    assert ctx is not None
    assert ctx.ticker == "ABBV"
    assert ctx.trend_state == "uptrend"
    assert ctx.above_sma20 is True
    assert ctx.above_sma50 is True
    assert ctx.atr_14 is not None and ctx.atr_14 > 0
    assert ctx.rvol == pytest.approx(2.5, rel=0.05)
    assert ctx.rsi_14 is not None and ctx.rsi_14 > 70


def test_downtrend_stock_is_classified_as_downtrend():
    closes = [150.0 - i * 0.6 for i in range(60)]
    bars = _series(closes)
    ctx = compute_ticker_context("BA", bars)

    assert ctx is not None
    assert ctx.trend_state == "downtrend"
    assert ctx.above_sma20 is False
    assert ctx.above_sma50 is False


def test_as_of_date_prevents_future_lookahead():
    closes = [100.0] * 25 + [200.0] * 5
    bars = _series(closes)
    cutoff = bars[24].date
    ctx = compute_ticker_context("AAPL", bars, as_of_date=cutoff)

    assert ctx is not None
    assert ctx.as_of_date == cutoff
    assert ctx.last_close == pytest.approx(100.0)


def test_partial_intraday_volume_falls_back_to_prior_completed_bar():
    closes = [100.0 + i * 0.2 for i in range(30)]
    bars = _series(closes, volume=1_000_000.0)
    # Replace the last bar with a partial 5% volume bar; prior bar had 1.0x normal volume.
    bars[-1] = PriceBar(
        date=bars[-1].date,
        open=bars[-1].open,
        high=bars[-1].high,
        low=bars[-1].low,
        close=bars[-1].close,
        volume=50_000.0,
    )
    ctx = compute_ticker_context("VZ", bars)
    assert ctx is not None
    assert ctx.rvol is not None and ctx.rvol >= 0.9


def test_market_regime_detects_risk_on_and_defensive(tmp_path):
    with Store(tmp_path / "up.sqlite") as store:
        up_bars = _series([500.0 + i * 0.4 for i in range(60)])
        store.upsert_prices("SPY", up_bars)
        regime = compute_market_regime(store)
        assert regime.stance == "risk_on"
        assert regime.spy_close is not None

    with Store(tmp_path / "down.sqlite") as store:
        down_bars = _series([600.0 - i * 2.0 for i in range(60)])
        store.upsert_prices("SPY", down_bars)
        regime = compute_market_regime(store)
        assert regime.stance == "defensive"
