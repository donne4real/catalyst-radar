"""Tests for Phase 3: point-in-time market features, BoostedRanker interaction
recovery, conviction-threshold abstention, slippage accounting, and paper-trade ledger.
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from catalyst_radar.eval.backtest import Candidate, evaluate, select_with_scores
from catalyst_radar.eval.boosted import (
    atr_normalized_target,
    fit_boosted_ranker,
    tune_boosted_ranker,
)
from catalyst_radar.eval.features import EXTENDED_FEATURE_NAMES, MarketFeatureCache
from catalyst_radar.paper import (
    export_paper_trades,
    import_paper_trades,
    mark_paper_trades,
    paper_ledger_payload,
    record_board_trades,
)
from catalyst_radar.prices import PriceBar
from catalyst_radar.score import EventFeatures
from catalyst_radar.storage import Store


def _make_bars(closes: list[float], start: date = date(2026, 6, 1)):
    bars = []
    d = start
    for c in closes:
        while d.weekday() >= 5:
            d += timedelta(days=1)
        bars.append(
            PriceBar(
                date=d.isoformat(),
                open=c * 0.998,
                high=c * 1.01,
                low=c * 0.99,
                close=c,
                volume=1_000_000.0,
            )
        )
        d += timedelta(days=1)
    return bars


def test_market_feature_cache_is_point_in_time_with_zero_lookahead(tmp_path):
    with Store(tmp_path / "feat.sqlite") as store:
        # 55 days flat at 100, then jumps to 200 on day 56+
        bars = _make_bars([100.0] * 55 + [200.0] * 10)
        spy = _make_bars([500.0 + i * 0.2 for i in range(65)])
        store.upsert_prices("AAPL", bars)
        store.upsert_prices("SPY", spy)

        cache = MarketFeatureCache(store, ["AAPL"])
        cutoff = bars[54].date
        row = cache.extended_row(
            EventFeatures(event_type="earnings", direction="positive", confidence=0.9, severity=3.0),
            "AAPL",
            cutoff,
        )
        assert len(row) == len(EXTENDED_FEATURE_NAMES)
        # Before the jump, 5d return vs SPY cannot reflect the future 200 price
        rs_idx = EXTENDED_FEATURE_NAMES.index("rs_5d_vs_spy")
        assert abs(row[rs_idx]) < 0.05
        assert cache.atr_pct_on("AAPL", cutoff) == pytest.approx(0.02, abs=0.01)


def test_boosted_ranker_recovers_nonlinear_interaction_edge():
    """Planted-edge sanity check: ONLY (f0 > 0.5 AND f1 > 0.5) generates positive return."""
    rng = np.random.default_rng(42)
    n = 800
    X = rng.uniform(0.0, 1.0, size=(n, 6))
    # Pure XOR-like interaction: neither f0 nor f1 alone is as strong as both together
    signal = np.where((X[:, 0] > 0.5) & (X[:, 1] > 0.5), 1.5, -0.3)
    y = signal + rng.normal(0.0, 0.3, size=n)

    names = tuple(f"f{i}" for i in range(6))
    model = fit_boosted_ranker(X[:600], y[:600], n_estimators=40, max_depth=2, feature_names=names)
    preds = model.predict_matrix(X[600:])

    both_high = (X[600:, 0] > 0.5) & (X[600:, 1] > 0.5)
    assert float(np.mean(preds[both_high])) > float(np.mean(preds[~both_high])) + 0.8
    top_feat_names = {k for k, _ in model.top_features(2)}
    assert top_feat_names == {"f0", "f1"}


def test_tune_boosted_ranker_and_selective_abstention_with_slippage():
    rng = np.random.default_rng(7)
    n = 400
    X = rng.normal(0.0, 1.0, size=(n, 5))
    atr = np.full(n, 0.02)
    excess = np.where(X[:, 0] > 1.0, 0.025, -0.002) + rng.normal(0.0, 0.005, size=n)
    y = atr_normalized_target(excess, atr)
    days = [f"2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}" for i in range(n)]

    model, info = tune_boosted_ranker(
        X, y, excess, days, n_estimators_grid=(15, 30), feature_names=("a", "b", "c", "d", "e")
    )
    assert info["n_estimators"] in (15, 30)
    assert model.min_score_threshold >= 0.0

    # Test abstention: days where all scores are below min_score produce 0 picks
    cands = [
        Candidate("2026-12-01", "AAA", "news", 1, "g", EventFeatures(), ret=0.03, bench_ret=0.0),
        Candidate("2026-12-02", "BBB", "news", 2, "g", EventFeatures(), ret=-0.02, bench_ret=0.0),
    ]
    sel = select_with_scores(cands, [0.9, -0.5], top_fraction=0.5, min_picks=0, min_score=0.2)
    assert len(sel["2026-12-01"]) == 1
    assert len(sel["2026-12-02"]) == 0

    m_gross = evaluate(sel, cands, ["2026-12-01", "2026-12-02"], slippage_bps=0.0)
    m_net = evaluate(sel, cands, ["2026-12-01", "2026-12-02"], slippage_bps=10.0)
    assert m_gross.picks == 1
    assert m_gross.coverage == pytest.approx(0.5)
    assert m_net.mean_excess_bps == pytest.approx(m_gross.mean_excess_bps - 10.0, abs=0.2)


def test_paper_trade_ledger_marks_target_hit_stop_hit_and_roundtrips_jsonl(tmp_path):
    with Store(tmp_path / "paper.sqlite") as store:
        # SPY flat at 500
        spy_bars = [
            PriceBar(date=f"2026-12-0{d}", open=500.0, high=501.0, low=499.0, close=500.0, volume=1e6)
            for d in range(1, 8)
        ]
        # WINR opens at 100 on Dec 2, hits 2:1 target (106+) on Dec 4
        win_bars = [
            PriceBar(date="2026-12-01", open=99.0, high=100.0, low=98.0, close=100.0, volume=1e6),
            PriceBar(date="2026-12-02", open=100.0, high=102.0, low=99.5, close=101.5, volume=1e6),
            PriceBar(date="2026-12-03", open=101.5, high=104.0, low=101.0, close=103.5, volume=1e6),
            PriceBar(date="2026-12-04", open=104.0, high=108.0, low=103.5, close=107.0, volume=1e6),
        ]
        # STOP opens at 100 on Dec 2, drops through 3% stop (97) on Dec 3
        stop_bars = [
            PriceBar(date="2026-12-01", open=100.0, high=101.0, low=99.0, close=100.0, volume=1e6),
            PriceBar(date="2026-12-02", open=100.0, high=100.5, low=98.5, close=99.0, volume=1e6),
            PriceBar(date="2026-12-03", open=98.0, high=98.5, low=95.0, close=95.5, volume=1e6),
        ]
        store.upsert_prices("SPY", spy_bars)
        store.upsert_prices("WINR", win_bars)
        store.upsert_prices("STOP", stop_bars)

        fake_board = {
            "generated_at": "2026-12-01T13:00:00+00:00",
            "regime": {"stance": "risk_on"},
            "actionable_long": [
                {
                    "ticker": "WINR",
                    "company": "Winner Inc.",
                    "archetype": "Earnings / Guidance Catalyst",
                    "conviction": 88,
                    "lead_summary": "Beat and raised.",
                    "lead_url": "https://example.com/winr",
                    "trade_plan": {"stop_pct": 0.03},
                },
                {
                    "ticker": "STOP",
                    "company": "Stopped Corp.",
                    "archetype": "Product Catalyst",
                    "conviction": 76,
                    "lead_summary": "Product launch.",
                    "lead_url": "https://example.com/stop",
                    "trade_plan": {"stop_pct": 0.03},
                },
            ],
        }
        rec = record_board_trades(store, fake_board, signal_date="2026-12-01", horizon_days=5)
        assert rec["inserted"] == 2

        marked = mark_paper_trades(store)
        assert marked["closed"] == 2

        payload = paper_ledger_payload(store)
        s = payload["summary"]
        assert s["closed_trades"] == 2
        assert s["target_hits"] == 1
        assert s["stop_hits"] == 1
        assert s["win_rate"] == pytest.approx(0.5)
        assert s["avg_r_multiple"] > 0.3  # +2R target minus -1R stop averages ~+0.5R minus slippage

        jsonl = tmp_path / "paper_trades.jsonl"
        export_paper_trades(store, jsonl)

    with Store(tmp_path / "restored.sqlite") as restored:
        imp = import_paper_trades(restored, jsonl)
        assert imp["imported"] == 2
