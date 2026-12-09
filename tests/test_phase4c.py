"""Tests for Phase 4C: smart morning mobile push alerts (ntfy, Discord, Telegram)."""
from __future__ import annotations

from catalyst_radar.notify import (
    find_watchlist_risk_alerts,
    format_board_alert,
    send_board_notifications,
)


class _DummyResp:
    def __init__(self, status_code: int = 200):
        self.status_code = status_code


class _RecordingSession:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    def post(self, url: str, **kwargs):
        self.calls.append((url, kwargs))
        return _DummyResp(200)


def test_notify_stays_silent_on_quiet_mornings(monkeypatch):
    monkeypatch.setenv("CATALYST_NTFY_URL", "https://ntfy.sh/test-topic")
    sess = _RecordingSession()
    quiet_board = {
        "regime": {"stance": "defensive", "stance_label": "Defensive"},
        "actionable_long": [],
        "watchlist": [],
        "avoid": [{"ticker": "BAD", "bucket": "avoid", "in_my_watchlist": False, "lead_summary": "Drop"}],
    }
    res = send_board_notifications(quiet_board, session=sess)
    assert res.sent is False
    assert res.reason == "quiet_morning_no_actionable_or_risk_alerts"
    assert sess.calls == []


def test_notify_sends_ntfy_discord_and_telegram_with_risk_alerts(monkeypatch):
    monkeypatch.setenv("CATALYST_NTFY_URL", "https://ntfy.sh/test-topic")
    monkeypatch.setenv("CATALYST_DISCORD_WEBHOOK", "https://discord.com/api/webhooks/123/abc")
    monkeypatch.setenv("CATALYST_TELEGRAM_BOT_TOKEN", "bot123")
    monkeypatch.setenv("CATALYST_TELEGRAM_CHAT_ID", "999")

    board = {
        "regime": {"stance": "risk_on", "stance_label": "Risk-On"},
        "sector_warnings": [{"sector": "Biotech / Healthcare", "warning": "2 Biotech setups"}],
        "actionable_long": [
            {
                "ticker": "BIOA",
                "conviction": 86,
                "cap_tier": "discovery",
                "size_multiplier": 0.5,
                "trade_plan": {"stop_level": 10.5, "target_level": 15.0},
                "deep_brief": {"catalyst_quality": "A", "why_now": "FDA approved lead oncology therapy."},
                "lead_summary": "FDA approval.",
            }
        ],
        "avoid": [
            {
                "ticker": "MYHOLD",
                "bucket": "avoid",
                "in_my_watchlist": True,
                "has_dilution_risk": True,
                "lead_summary": "Announced $100M secondary offering.",
            }
        ],
    }

    risks = find_watchlist_risk_alerts(board)
    assert len(risks) == 1 and risks[0]["ticker"] == "MYHOLD"

    title, body = format_board_alert(board)
    assert "1 Actionable Long" in title
    assert "1 Watchlist Risk Alert" in title
    assert "BIOA (86/100, discovery) [Grade A] [0.5x]" in body
    assert "MYHOLD" in body

    sess = _RecordingSession()
    res = send_board_notifications(board, session=sess)
    assert res.sent is True
    assert set(res.channels) == {"ntfy", "discord", "telegram"}
    assert len(sess.calls) == 3
