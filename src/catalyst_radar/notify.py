"""Smart morning mobile push notifications (ntfy.sh, Telegram, Discord).

Silence-by-default rule:
  Only sends a push notification when the Morning Action Board has at least
  ONE `actionable_long` setup OR at least ONE `in_my_watchlist` risk alert
  (bearish catalyst, dilution filing, or sell-the-news live drop).

Supported channels via environment variables (configured in GitHub Secrets or locally):
  - `CATALYST_NTFY_URL` (e.g. `https://ntfy.sh/my-private-topic`)
  - `CATALYST_DISCORD_WEBHOOK` (Discord incoming webhook URL)
  - `CATALYST_TELEGRAM_BOT_TOKEN` + `CATALYST_TELEGRAM_CHAT_ID`
  - Or generic `CATALYST_NOTIFY_URL` (auto-detected: Discord webhook vs ntfy.sh)
"""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from urllib.parse import urlparse

import requests


@dataclass
class NotifyResult:
    sent: bool = False
    reason: str = ""
    channels: list[str] | None = None
    actionable_count: int = 0
    risk_alert_count: int = 0

    def as_dict(self) -> dict:
        d = asdict(self)
        d["channels"] = list(self.channels or [])
        return d


def find_watchlist_risk_alerts(board: dict) -> list[dict]:
    """Return any `in_my_watchlist` cards facing bearish, dilution, or sell-the-news risk."""
    alerts: list[dict] = []
    for bucket in ("avoid", "watchlist", "actionable_long"):
        for card in board.get(bucket) or []:
            if not card.get("in_my_watchlist"):
                continue
            reasons: list[str] = []
            if card.get("bucket") == "avoid":
                reasons.append("Bearish/Avoid")
            if card.get("has_dilution_risk"):
                reasons.append("Dilution Risk")
            lq = card.get("live_quote") or {}
            if lq.get("gap_guard") == "sell_the_news":
                reasons.append("Sell-the-news drop")
            if reasons:
                alerts.append(
                    {
                        "ticker": card.get("ticker", "?"),
                        "reasons": ", ".join(reasons),
                        "summary": card.get("lead_summary") or card.get("lead_headline") or "",
                    }
                )
    return alerts


def format_board_alert(board: dict, *, site_url: str = "https://radar.leyesapps.com") -> tuple[str, str]:
    """Build `(title, body)` for a concise mobile push alert."""
    regime = board.get("regime") or {}
    stance = regime.get("stance_label") or regime.get("stance") or "Unknown"
    longs = board.get("actionable_long") or []
    risks = find_watchlist_risk_alerts(board)

    parts_title: list[str] = []
    if longs:
        parts_title.append(f"{len(longs)} Actionable Long{'s' if len(longs) != 1 else ''}")
    if risks:
        parts_title.append(f"{len(risks)} Watchlist Risk Alert{'s' if len(risks) != 1 else ''}")
    title = f"Catalyst Radar ({stance}): " + (" · ".join(parts_title) or "Morning Update")

    lines: list[str] = [f"SPY Regime: {stance}"]
    if risks:
        lines.append("\n⚠ WATCHLIST RISK ALERTS:")
        for r in risks[:5]:
            lines.append(f"• {r['ticker']} ({r['reasons']}): {r['summary'][:120]}")

    if longs:
        lines.append("\n🟢 ACTIONABLE LONGS:")
        for card in longs[:8]:
            sym = card.get("ticker", "?")
            conv = card.get("conviction", 0)
            tier = card.get("cap_tier", "")
            mult = card.get("size_multiplier", 1.0)
            size_tag = " [0.5x]" if mult and float(mult) < 1.0 else ""
            plan = card.get("trade_plan") or {}
            stop = plan.get("stop_level")
            target = plan.get("target_level")
            levels = f" | Stop ${stop} / Tgt ${target}" if stop and target else ""
            brief = card.get("deep_brief") or {}
            grade = f" [Grade {brief['catalyst_quality']}]" if brief.get("catalyst_quality") else ""
            lines.append(f"• {sym} ({conv}/100, {tier}){grade}{size_tag}{levels}")
            why = brief.get("why_now") or card.get("lead_summary") or ""
            if why:
                lines.append(f"  {why[:140]}")

    warnings = board.get("sector_warnings") or []
    if warnings:
        lines.append("\nSector Note: " + "; ".join(w.get("warning", "") for w in warnings[:2]))

    lines.append(f"\nBoard: {site_url}")
    return title, "\n".join(lines)


def _valid_http_url(value: str) -> bool:
    """Defence-in-depth: only treat well-formed http(s) URLs as channels."""
    if not value:
        return False
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _resolve_channels() -> tuple[str, str, str, str]:
    """Read configured push channels from environment variables."""
    ntfy_url = (os.environ.get("CATALYST_NTFY_URL") or "").strip()
    discord_url = (os.environ.get("CATALYST_DISCORD_WEBHOOK") or "").strip()
    generic_url = (os.environ.get("CATALYST_NOTIFY_URL") or "").strip()
    tg_token = (os.environ.get("CATALYST_TELEGRAM_BOT_TOKEN") or "").strip()
    tg_chat = (os.environ.get("CATALYST_TELEGRAM_CHAT_ID") or "").strip()

    if generic_url:
        if "discord.com/api/webhooks" in generic_url or "discordapp.com/api/webhooks" in generic_url:
            discord_url = discord_url or generic_url
        else:
            ntfy_url = ntfy_url or generic_url

    # Drop malformed / non-http(s) channel URLs so a misconfigured secret
    # cannot turn into an SSRF or a confusing failed delivery.
    if not _valid_http_url(ntfy_url):
        ntfy_url = ""
    if not _valid_http_url(discord_url):
        discord_url = ""
    return ntfy_url, discord_url, tg_token, tg_chat


def _dispatch_to_channels(
    title: str,
    body: str,
    *,
    click_url: str,
    priority: str = "default",
    tags: str = "chart_with_upwards_trend",
    session: requests.Session | None = None,
    timeout: int = 15,
) -> tuple[list[str], str]:
    ntfy_url, discord_url, tg_token, tg_chat = _resolve_channels()
    if not any((ntfy_url, discord_url, tg_token and tg_chat)):
        return [], "no_notification_channel_configured"

    sess = session or requests.Session()
    sent_channels: list[str] = []

    if ntfy_url:
        try:
            r = sess.post(
                ntfy_url,
                data=body.encode("utf-8"),
                headers={
                    "Title": title,
                    "Priority": priority,
                    "Tags": tags,
                    "Click": click_url,
                },
                timeout=timeout,
            )
            if 200 <= r.status_code < 300:
                sent_channels.append("ntfy")
        except requests.RequestException:
            pass

    if discord_url:
        try:
            content = f"**{title}**\n{body}"[:1950]
            r = sess.post(discord_url, json={"content": content}, timeout=timeout)
            if 200 <= r.status_code < 300:
                sent_channels.append("discord")
        except requests.RequestException:
            pass

    if tg_token and tg_chat:
        try:
            url = f"https://api.telegram.org/bot{tg_token}/sendMessage"
            r = sess.post(
                url,
                json={"chat_id": tg_chat, "text": f"{title}\n\n{body}"[:4000]},
                timeout=timeout,
            )
            if 200 <= r.status_code < 300:
                sent_channels.append("telegram")
        except requests.RequestException:
            pass

    return sent_channels, ("sent" if sent_channels else "delivery_failed")


def send_failure_alert(
    *,
    workflow: str = "Daily collection",
    run_url: str = "https://github.com/donne4real/catalyst-radar/actions",
    reason: str = "Pipeline step failed — dashboard data may be stale.",
    site_url: str = "https://radar.leyesapps.com",
    session: requests.Session | None = None,
    timeout: int = 15,
) -> NotifyResult:
    """Send a high-priority pipeline failure alert to all configured channels."""
    title = f"Catalyst Radar FAILED: {workflow}"
    body = (
        f"Workflow '{workflow}' failed.\n"
        f"{reason}\n\n"
        f"Do not trade off stale pre-market quotes until a fresh run completes.\n"
        f"Run logs: {run_url}\n"
        f"Dashboard: {site_url}"
    )
    sent_channels, status = _dispatch_to_channels(
        title,
        body,
        click_url=run_url,
        priority="urgent",
        tags="rotating_light,warning",
        session=session,
        timeout=timeout,
    )
    return NotifyResult(
        sent=bool(sent_channels),
        reason=status,
        channels=sent_channels,
        actionable_count=0,
        risk_alert_count=0,
    )


def send_board_notifications(
    board: dict,
    *,
    site_url: str = "https://radar.leyesapps.com",
    force: bool = False,
    session: requests.Session | None = None,
    timeout: int = 15,
) -> NotifyResult:
    """Send push notifications to all configured channels (silent when no actionable/risk items)."""
    longs = board.get("actionable_long") or []
    risks = find_watchlist_risk_alerts(board)
    res = NotifyResult(actionable_count=len(longs), risk_alert_count=len(risks), channels=[])

    if not force and not longs and not risks:
        res.reason = "quiet_morning_no_actionable_or_risk_alerts"
        return res

    title, body = format_board_alert(board, site_url=site_url)
    sent_channels, status = _dispatch_to_channels(
        title,
        body,
        click_url=site_url,
        priority="high" if risks else "default",
        tags="chart_with_upwards_trend",
        session=session,
        timeout=timeout,
    )
    res.channels = sent_channels
    res.sent = bool(sent_channels)
    res.reason = status
    return res


def format_weekly_recap(paper: dict) -> tuple[str, str]:
    """Build (title, body) summarising closed paper trades."""
    summary = paper.get("summary") or {}
    trades = paper.get("trades") or []
    closed = [t for t in trades if t.get("status") not in (None, "pending", "open")
              and t.get("net_ret") is not None]
    # Prefer most recent exits first.
    closed.sort(key=lambda t: (t.get("exit_date") or t.get("signal_date") or ""), reverse=True)
    recent = closed[:8]

    title = "Catalyst Radar — Weekly Paper-Trade Recap"
    lines = [
        f"Trades: {summary.get('total_trades', len(trades))} total, "
        f"{summary.get('closed_trades', len(closed))} closed, "
        f"{summary.get('open_trades', 0)} open",
        f"Win rate: {summary.get('win_rate', 0) * 100:.1f}%  |  "
        f"Beat-SPY: {summary.get('beat_spy_rate', 0) * 100:.1f}%",
        f"Avg net excess: {summary.get('avg_net_excess_bps', 0):+.1f} bps  |  "
        f"Avg R: {summary.get('avg_r_multiple', 0):+.2f}",
        f"Stops: {summary.get('stop_hits', 0)}  Targets: {summary.get('target_hits', 0)}  "
        f"Time exits: {summary.get('time_exits', 0)}",
    ]
    if recent:
        lines.append("\nRecent closed:")
        for t in recent:
            sym = t.get("ticker", "?")
            net = (t.get("net_excess_bps") or 0)
            r = t.get("r_multiple")
            r_txt = f"  R={r:+.2f}" if r is not None else ""
            lines.append(f"• {sym}: {net:+.0f} bps vs SPY{r_txt}")
    lines.append("\nFull ledger: https://radar.leyesapps.com")
    return title, "\n".join(lines)


def send_weekly_recap(
    paper: dict,
    *,
    site_url: str = "https://radar.leyesapps.com",
    session: requests.Session | None = None,
    timeout: int = 15,
) -> NotifyResult:
    """Push a weekly paper-trade recap to all configured channels."""
    title, body = format_weekly_recap(paper)
    sent_channels, status = _dispatch_to_channels(
        title, body, click_url=site_url, priority="default",
        tags="chart_with_upwards_trend", session=session, timeout=timeout,
    )
    closed = [t for t in (paper.get("trades") or [])
              if t.get("status") not in (None, "pending", "open") and t.get("net_ret") is not None]
    return NotifyResult(
        sent=bool(sent_channels),
        reason=status,
        channels=sent_channels,
        actionable_count=len(closed),
        risk_alert_count=0,
    )
