"""Tests for Steps 1-5 hardening: failure alerts, HTML prerendering, causal beta/robustness, and UI contracts."""
from __future__ import annotations

from pathlib import Path

from catalyst_radar.eval.robustness import _PricePanel, _summarize_excess
from catalyst_radar.notify import send_failure_alert
from catalyst_radar.prices import PriceBar
from catalyst_radar.publish import prerender_index_html
from catalyst_radar.storage import Store


class _FakeResp:
    def __init__(self, status_code: int = 200):
        self.status_code = status_code


class _FakeSession:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return _FakeResp(200)


def test_send_failure_alert_silent_when_unconfigured(monkeypatch):
    for key in (
        "CATALYST_NTFY_URL",
        "CATALYST_DISCORD_WEBHOOK",
        "CATALYST_NOTIFY_URL",
        "CATALYST_TELEGRAM_BOT_TOKEN",
        "CATALYST_TELEGRAM_CHAT_ID",
    ):
        monkeypatch.delenv(key, raising=False)
    res = send_failure_alert(workflow="Daily collection", run_url="https://example.com/run/1")
    assert res.sent is False
    assert res.reason == "no_notification_channel_configured"


def test_send_failure_alert_dispatches_urgent_ntfy(monkeypatch):
    monkeypatch.setenv("CATALYST_NTFY_URL", "https://ntfy.sh/test-topic")
    monkeypatch.delenv("CATALYST_DISCORD_WEBHOOK", raising=False)
    monkeypatch.delenv("CATALYST_NOTIFY_URL", raising=False)
    monkeypatch.delenv("CATALYST_TELEGRAM_BOT_TOKEN", raising=False)
    sess = _FakeSession()
    res = send_failure_alert(
        workflow="Daily collection",
        run_url="https://github.com/donne4real/catalyst-radar/actions/runs/42",
        session=sess,
    )
    assert res.sent is True
    assert res.channels == ["ntfy"]
    assert len(sess.calls) == 1
    url, kwargs = sess.calls[0]
    assert url == "https://ntfy.sh/test-topic"
    assert kwargs["headers"]["Priority"] == "urgent"
    assert "FAILED" in kwargs["headers"]["Title"]


def test_prerender_index_html_injects_and_is_idempotent(tmp_path: Path):
    idx = tmp_path / "index.html"
    idx.write_text(
        "<html><body>"
        "<!-- PRERENDER:STAMP:START --><span id='published'>Loading</span><!-- PRERENDER:STAMP:END -->"
        "<!-- PRERENDER:SNAPSHOT:START --><div>old</div><!-- PRERENDER:SNAPSHOT:END -->"
        "</body></html>",
        encoding="utf-8",
    )
    board = {
        "regime": {"stance_label": "Defensive", "spy_close": 724.75},
        "counts": {"unique_tickers": 254, "insider_clusters": 10},
        "actionable_long": [{"ticker": "LUMN"}],
        "watchlist": [{"ticker": "AAPL"}, {"ticker": "MSFT"}],
        "avoid": [],
    }
    paper = {
        "summary": {
            "closed_trades": 56,
            "total_trades": 77,
            "avg_net_excess_bps": 57.3,
            "beat_spy_rate": 0.5179,
        }
    }
    evaluation = {
        "channels": [
            {
                "channel": "filing",
                "horizon": 5,
                "systems": {
                    "SYS-SELECTIVE": {
                        "mean_excess_bps": 30.0,
                        "picks": 490,
                        "p_value_block": 0.031,
                    }
                },
            },
            {
                "channel": "filing",
                "horizon": 1,
                "systems": {
                    "SYS-LEARNED": {
                        "mean_excess_bps": 6.0,
                        "picks": 800,
                        "p_value_block": 0.214,
                    }
                },
            },
        ]
    }

    ok1 = prerender_index_html(
        idx,
        generated_at="2026-12-10T14:30:00+00:00",
        board=board,
        paper=paper,
        evaluation=evaluation,
    )
    first = idx.read_text(encoding="utf-8")
    assert ok1 is True
    assert "Defensive · SPY $724.75" in first
    assert "1 Actionable · 2 Watch · 0 Avoid" in first
    assert "+57.3 bps avg vs SPY" in first
    assert "5d SYS-SELECTIVE +30.0 bps net (490 picks, block p = 0.031)" in first
    assert "1d null +6.0 bps, block p = 0.214" in first
    assert 'data-generated-at="2026-12-10T14:30:00+00:00"' in first

    # Re-running is idempotent
    ok2 = prerender_index_html(
        idx,
        generated_at="2026-12-10T14:30:00+00:00",
        board=board,
        paper=paper,
        evaluation=evaluation,
    )
    assert ok2 is True
    assert idx.read_text(encoding="utf-8") == first


def test_trailing_beta_is_strictly_causal(tmp_path: Path):
    """Future prices on or after as_of_date must never change trailing_beta."""
    db = tmp_path / "t.sqlite"
    spy_bars = []
    abc_bars = []
    spy_px = 100.0
    abc_px = 50.0
    # 70 trading days where ABC moves ~1.5x SPY
    for i in range(70):
        day = f"2024-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}"
        r = 0.01 if i % 2 == 0 else -0.008
        spy_px *= 1.0 + r
        abc_px *= 1.0 + 1.5 * r
        spy_bars.append(PriceBar(date=day, open=spy_px, high=spy_px, low=spy_px, close=spy_px, volume=1000))
        abc_bars.append(PriceBar(date=day, open=abc_px, high=abc_px, low=abc_px, close=abc_px, volume=1000))

    with Store(db) as store:
        store.upsert_prices("SPY", spy_bars)
        store.upsert_prices("ABC", abc_bars)
        panel1 = _PricePanel(store, {"ABC"}, benchmark="SPY", min_date="2024-01-01")
        as_of = spy_bars[50].date
        beta_before = panel1.trailing_beta("ABC", as_of, window=40)
        assert 1.35 <= beta_before <= 1.65

        # Mutate prices ON and AFTER as_of wildly — causal beta must remain identical
        wild_abc = list(abc_bars[:50])
        for j in range(50, 70):
            b = abc_bars[j]
            wild_abc.append(
                PriceBar(date=b.date, open=b.close * 3, high=b.close * 3, low=b.close * 3, close=b.close * 3, volume=1000)
            )
        store.upsert_prices("ABC", wild_abc)
        panel2 = _PricePanel(store, {"ABC"}, benchmark="SPY", min_date="2024-01-01")
        beta_after = panel2.trailing_beta("ABC", as_of, window=40)
        assert beta_after == beta_before


def test_summarize_excess_subtracts_slippage():
    res = _summarize_excess([0.005, 0.005, 0.005], ["AAPL", "MSFT", "NVDA"], slippage_bps=10.0)
    assert res["picks"] == 3
    assert res["gross_mean_bps"] == 50.0
    assert res["net_mean_bps"] == 40.0


def test_site_and_trading_rules_contracts():
    root = Path(__file__).resolve().parents[1]
    assert (root / "TRADING-RULES.md").exists()
    rules = (root / "TRADING-RULES.md").read_text(encoding="utf-8")
    assert "2026-12-10" in rules
    assert "5 open positions" in rules

    idx = (root / "site" / "index.html").read_text(encoding="utf-8")
    for marker in (
        "PRERENDER:STAMP:START",
        "PRERENDER:SNAPSHOT:START",
        "freshness-banner",
        "freshness-pill",
        "my-trades-panel",
        "TRADING-RULES.md",
    ):
        assert marker in idx
