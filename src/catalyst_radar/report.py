"""The daily digest — the product's face.

The previous version of this report led with the raw feed: the filings that
had arrived and the headlines that had been collected. That was honest, and
it was useless — it is the same information the database already holds, and
it showed the reader the noise the whole pipeline exists to remove. A
headline about a delivery driver singing at a doorbell was sitting above a
filing about a merger.

So the digest now leads with the output:

1. **What the system flagged** — the events the model read, the guards
   accepted, and what the stock did next.
2. **Filings worth reading** — the material ones, in plain English.
3. **What was set aside** — how much was filtered out, with examples. The
   filter working is part of the result, not a footnote.
4. **What has been collected** — the counts.

Plain language changes the *label*, never the *value*: a move of 1.2% is
still 1.2%, whether it is called "up 1.2%" or "a 1.2% gain".
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import load_settings
from .score import EventFeatures, severity_for
from .setups import build_action_board
from .sources import load_tiers, source_weight
from .storage import Store

# How many days back the digest looks for events whose follow-through now
# exists. The window the digest itself covers is a day or two — too fresh for
# the market to have answered — so the follow-through is reported separately,
# over a fortnight.
FOLLOW_THROUGH_DAYS = 14

# The vocabulary, in plain English. The technical values stay in the repo and
# in the results document.
EVENT_PLAIN_ENGLISH = {
    "mna": "a deal — merger, acquisition or disposal",
    "earnings": "results, or a change to the financial outlook",
    "guidance": "results, or a change to the financial outlook",
    "regulatory": "a regulatory or listing problem",
    "management": "a change in control or leadership",
    "product": "a product or launch",
    "litigation": "a legal problem",
    "financing": "a financing or debt event",
    "macro": "a market-wide event",
    "other": "an event worth noting",
}

DIRECTION_PLAIN_ENGLISH = {
    "positive": "good news for the business",
    "negative": "bad news for the business",
    "neutral": "no clear direction",
    "unclear": "no clear direction",
}

# A move smaller than this is not a directional call.
NOISE_BAND = 0.003

# The filing event types worth reading. "other" is a catch-all — Regulation
# FD, shareholder votes, other events — and it is two thirds of the corpus.
MATERIAL_FILING_TYPES = ("earnings", "guidance", "mna", "management", "regulatory")


def _plain_event(event_type: str | None) -> str:
    return EVENT_PLAIN_ENGLISH.get(event_type or "other", EVENT_PLAIN_ENGLISH["other"])


def _plain_money(move: float | None, excess: float | None) -> str:
    """One sentence about what the stock did.

    A move inside the noise band is reported as too small to call, because
    calling it would be the whole point of the band.
    """
    if move is None:
        return "waiting for the close"
    percent = move * 100
    if abs(move) <= NOISE_BAND:
        return f"moved less than {NOISE_BAND:.1%} — too small to call"
    direction = "up" if move > 0 else "down"
    phrase = f"{direction} {abs(percent):.1f}%"
    if excess is not None:
        if excess > 0:
            phrase += " (the index did better over the same days)"
        elif excess < 0:
            phrase += " (the index did worse over the same days)"
        else:
            phrase += " (the index moved the same amount)"
    return phrase


def _flagged_events(store: Store, limit: int, since_days: int | None,
                    horizon: int = 1) -> list:
    """The events the system flagged and the guards accepted."""
    sql = (
        "SELECT e.source_id AS source_id, e.ticker, e.company, e.event_type, e.direction,"
        " e.confidence,"
        " e.quoted_sentence, e.summary, e.extractor, a.title, a.url, a.domain,"
        " a.published_at, r.ret AS ret, r.benchmark_ret AS benchmark_ret"
        " FROM extractions e"
        " JOIN articles a ON a.id = e.source_id AND e.source_kind = 'news'"
        " LEFT JOIN event_returns r ON r.source_kind = 'news'"
        "   AND r.source_id = e.source_id AND r.extractor = e.extractor"
        f"   AND r.horizon = {int(horizon)}"
        " WHERE e.relevant = 1 AND e.guard_status = 'pass'"
    )
    params: list = []
    if since_days:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=int(since_days))).isoformat()
        sql += " AND (a.published_at IS NULL OR a.published_at >= ?)"
        params.append(cutoff)
    sql += " ORDER BY COALESCE(a.published_at, a.first_seen_at) DESC LIMIT ?"
    params.append(int(limit))
    return store.conn.execute(sql, params).fetchall()


def _outlet_counts(store: Store) -> dict[int, int]:
    """How many copies of each story the store holds.

    The store links a syndicated copy to the article it copies, so the count
    of copies is the cheapest honest measure of how many outlets carried the
    story. It is not the full story-cluster count the evaluation harness
    computes — that one clusters by headline wording across every article in
    the corpus — but it is the same idea, and it costs one query instead of a
    pass over the whole corpus.
    """
    counts: dict[int, int] = {}
    rows = store.conn.execute(
        "SELECT duplicate_of, COUNT(*) AS copies FROM articles"
        " WHERE duplicate_of IS NOT NULL GROUP BY duplicate_of"
    ).fetchall()
    for row in rows:
        counts[int(row["duplicate_of"])] = int(row["copies"])
    return counts


def _priority(row, tiers, outlets: int) -> float:
    """The system's own priority score for one event.

    It is the design document's formula, unfitted: severity × direction ×
    source weight × log(1 + outlets). The sign matters — a negative event
    scores negative — so the digest orders by how *material* an event is
    rather than by which way it points, and shows the sign in the column.
    """
    features = EventFeatures(
        event_type=row["event_type"] or "unknown",
        direction=row["direction"] or "unclear",
        confidence=float(row["confidence"] or 0.0),
        severity=severity_for(row["event_type"]),
        source_weight=source_weight(row["domain"], tiers),
        outlets=max(1, outlets),
    )
    return features.priority


def _measured_events(store: Store, limit: int, since_days: int | None) -> list:
    """The flagged events whose follow-through the market has already given.

    This is the part of the digest that closes the loop. The window the
    digest covers is a day or two old, so nothing in it can be scored yet;
    these are the events from the last fortnight whose one-day and five-day
    moves now exist.
    """
    sql = (
        "SELECT e.source_id AS source_id, e.ticker, e.company, e.event_type, e.direction,"
        " e.confidence,"
        " e.summary, e.quoted_sentence, a.title, a.url, a.domain, a.published_at,"
        " r1.ret AS ret1, r1.benchmark_ret AS bench1,"
        " r5.ret AS ret5, r5.benchmark_ret AS bench5"
        " FROM extractions e"
        " JOIN articles a ON a.id = e.source_id AND e.source_kind = 'news'"
        " LEFT JOIN event_returns r1 ON r1.source_kind = 'news'"
        "   AND r1.source_id = e.source_id AND r1.extractor = e.extractor AND r1.horizon = 1"
        " LEFT JOIN event_returns r5 ON r5.source_kind = 'news'"
        "   AND r5.source_id = e.source_id AND r5.extractor = e.extractor AND r5.horizon = 5"
        " WHERE e.relevant = 1 AND e.guard_status = 'pass'"
        "   AND (r1.ret IS NOT NULL OR r5.ret IS NOT NULL)"
    )
    params: list = []
    if since_days:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=int(since_days))).isoformat()
        sql += " AND (a.published_at IS NULL OR a.published_at >= ?)"
        params.append(cutoff)
    sql += " ORDER BY COALESCE(a.published_at, a.first_seen_at) DESC LIMIT ?"
    params.append(int(limit))
    return store.conn.execute(sql, params).fetchall()


def _against_index(excess: float | None) -> str:
    """One phrase about how the stock did against the index."""
    if excess is None:
        return "—"
    if abs(excess) <= NOISE_BAND:
        return "level with the index"
    if excess > 0:
        return f"ahead of the index by {excess * 100:.1f}%"
    return f"behind the index by {abs(excess) * 100:.1f}%"


def _follow_through_scorecard(one_day: list[float], five_days: list[float]) -> list[str]:
    """What the system's own calls have actually done so far.

    The number is published whatever it is, and the count is published with it
    — a rate over a handful of events is not a track record, and the sentence
    says how many events it is over.
    """
    def describe(excesses: list[float], label: str) -> str:
        if not excesses:
            return ""
        beats = sum(1 for value in excesses if value > NOISE_BAND)
        behind = sum(1 for value in excesses if value < -NOISE_BAND)
        inside = len(excesses) - beats - behind
        mean = sum(excesses) / len(excesses) * 10_000
        return (
            f"- Over {label}: **{beats}** of {len(excesses)} beat the index by more than the "
            f"noise band, **{behind}** fell behind it, and **{inside}** moved less than the band "
            f"can call. The average excess against the index was **{mean:+,.1f} bps**."
        )

    lines = ["**The scorecard, on what the market has already answered.**", ""]
    for text in (
        describe(one_day, "one day"),
        describe(five_days, "five days"),
    ):
        if text:
            lines.append(text)
    if not one_day and not five_days:
        lines.append("Nothing can be scored yet.")
    lines.append("")
    lines.append(
        "This is the system's own track record on the events it flagged — not a backtest, and not "
        "the same measurement as the evaluation harness, which scores the *ranking* on a held-out "
        "window. It is the number that tells a reader whether the pipeline is worth reading. Two "
        "things about how to read it: every **flagged event** counts separately, so a story that "
        "several headlines carried is counted several times; and it covers every event the "
        "system flagged, not the ones it would have ranked at the top."
    )
    return lines


def _rejected_examples(store: Store, limit: int = 4) -> list:
    """A few headlines the model judged to be not events."""
    return store.conn.execute(
        "SELECT a.title, a.domain, e.summary FROM extractions e"
        " JOIN articles a ON a.id = e.source_id AND e.source_kind = 'news'"
        " WHERE e.guard_status = 'not_relevant'"
        " ORDER BY e.id DESC LIMIT ?",
        (int(limit),),
    ).fetchall()


def _material_filings(store: Store, limit: int, since_days: int | None) -> list:
    """The filings worth reading, in plain English."""
    placeholders = ",".join("?" for _ in MATERIAL_FILING_TYPES)
    sql = (
        "SELECT ticker, filing_date, items, event_type, source_url FROM filings"
        f" WHERE event_type IN ({placeholders})"
    )
    params: list = list(MATERIAL_FILING_TYPES)
    if since_days:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=int(since_days))).date().isoformat()
        sql += " AND filing_date >= ?"
        params.append(cutoff)
    sql += " ORDER BY filing_date DESC, id DESC LIMIT ?"
    params.append(int(limit))
    return store.conn.execute(sql, params).fetchall()


def report_events(store: Store, limit: int = 25, since_days: int | None = 1,
                  horizon: int = 1) -> list[dict]:
    """The flagged events as JSON — what the dashboard will render.

    Both the technical value and the plain-language label travel together,
    so nothing downstream has to translate one into the other.
    """
    events = []
    for row in _flagged_events(store, limit, since_days, horizon):
        events.append(
            {
                "published_at": row["published_at"],
                "ticker": row["ticker"],
                "company": row["company"],
                "event_type": row["event_type"],
                "event_plain": _plain_event(row["event_type"]),
                "direction": row["direction"],
                "direction_plain": DIRECTION_PLAIN_ENGLISH.get(
                    row["direction"] or "unclear", ""
                ),
                "confidence": row["confidence"],
                "summary": row["summary"],
                "quoted_sentence": row["quoted_sentence"],
                "headline": row["title"],
                "url": row["url"],
                "publisher": row["domain"],
                "ret": row["ret"],
                "benchmark_ret": row["benchmark_ret"],
                "outcome_plain": _plain_money(row["ret"], row["benchmark_ret"]),
            }
        )
    return events


def report_follow_through(
    store: Store,
    limit: int = 25,
    since_days: int | None = FOLLOW_THROUGH_DAYS,
) -> list[dict]:
    """The flagged events the market has already answered, as JSON.

    The same numbers the digest prints, in the shape the dashboard renders:
    the move itself and the difference between it and the index's, at both
    horizons. A move inside the noise band is reported as too small to call,
    which is the same rule the evaluation harness uses.
    """
    events = []
    for row in _measured_events(store, limit, since_days):
        move1 = row["ret1"]
        move5 = row["ret5"]
        excess1 = (
            move1 - row["bench1"]
            if move1 is not None and row["bench1"] is not None
            else None
        )
        excess5 = (
            move5 - row["bench5"]
            if move5 is not None and row["bench5"] is not None
            else None
        )
        events.append(
            {
                "published_at": row["published_at"],
                "ticker": row["ticker"],
                "company": row["company"],
                "event_plain": _plain_event(row["event_type"]),
                "summary": row["summary"],
                "headline": row["title"],
                "url": row["url"],
                "ret_1d": move1,
                "excess_1d": excess1,
                "ret_5d": move5,
                "excess_5d": excess5,
                "outcome_1d_plain": _plain_money(move1, None),
                "outcome_5d_plain": _plain_money(move5, None),
                "against_index_1d_plain": _against_index(excess1),
                "against_index_5d_plain": _against_index(excess5),
            }
        )
    return events


def _fmt_pct(value: float | None, signed: bool = True) -> str:
    if value is None:
        return "—"
    return f"{value * 100:+.1f}%" if signed else f"{value * 100:.1f}%"


def _render_action_board(board: dict) -> list[str]:
    """Render the Morning Action Board — deduplicated setups with OHLCV context."""
    regime = board.get("regime") or {}
    counts = board.get("counts") or {}
    actionable = board.get("actionable_long") or []
    watchlist = board.get("watchlist") or []
    avoid = board.get("avoid") or []
    filtered = board.get("filtered_noise") or []

    lines = ["## Morning Action Board", ""]

    # Market regime strip
    stance = regime.get("stance_label") or "Unknown"
    spy_close = regime.get("spy_close")
    if spy_close is not None:
        spy_1d = _fmt_pct(regime.get("spy_ret_1d"))
        spy_5d = _fmt_pct(regime.get("spy_ret_5d"))
        vol = _fmt_pct(regime.get("realized_vol_20d"), signed=False)
        sma20 = regime.get("spy_sma20")
        sma50 = regime.get("spy_sma50")
        sma_note = ""
        if sma20 and sma50:
            sma_note = f" · 20-SMA ${sma20:.2f} · 50-SMA ${sma50:.2f}"
        lines.append(
            f"**Market Regime: {stance}** — {regime.get('benchmark', 'SPY')} `${spy_close:.2f}` "
            f"(1d {spy_1d}, 5d {spy_5d}, 20d vol {vol}{sma_note}). {regime.get('guidance', '')}"
        )
    else:
        lines.append(f"**Market Regime: {stance}** — {regime.get('guidance', '')}")
    lines.append("")
    lines.append(
        f"Clustered **{counts.get('raw_headlines', 0)}** flagged headline(s) into "
        f"**{counts.get('unique_tickers', 0)}** unique ticker(s): "
        f"**{len(actionable)}** actionable long, **{len(watchlist)}** watchlist, "
        f"**{len(avoid)}** avoid/bearish, **{len(filtered)}** filtered recap/noise."
    )
    lines.append("")

    # 1. Actionable Long Setups
    lines += ["### Actionable Long Setups", ""]
    if not actionable:
        lines += [
            "No high-conviction long setups qualified in this window. Staying selective or in cash is a valid decision.",
            "",
        ]
    else:
        for setup in actionable:
            market = setup.get("market") or {}
            live = setup.get("live_quote") or {}
            plan = setup.get("trade_plan") or {}
            close = market.get("last_close")
            price_bits = []
            if live.get("live_price") is not None:
                sess = live.get("session_state") or "live"
                gap_txt = f" ({_fmt_pct(live.get('gap_pct'))} {sess})" if live.get("gap_pct") is not None else ""
                price_bits.append(f"Live `${live['live_price']:.2f}`{gap_txt}")
            if close is not None:
                price_bits.append(f"Close `${close:.2f}`")
            if market.get("ret_1d") is not None:
                price_bits.append(f"1d {_fmt_pct(market.get('ret_1d'))}")
            if market.get("trend_state") and market.get("trend_state") != "unknown":
                price_bits.append(f"Trend: {market['trend_state']}")
            if market.get("rvol") is not None:
                price_bits.append(f"RVOL {market['rvol']:.2f}x")
            if market.get("atr_pct") is not None:
                price_bits.append(f"ATR {_fmt_pct(market['atr_pct'], signed=False)}")
            market_line = " · ".join(price_bits) if price_bits else "Daily bars unavailable"

            summary = (setup.get("lead_summary") or "").replace("|", "/")
            if setup.get("lead_url"):
                summary = f"[{summary}]({setup['lead_url']})"

            lines.append(
                f"#### {setup['ticker']} — {setup['company']} "
                f"(Conviction **{setup['conviction']}/100** · {setup['archetype']} · {setup['materiality']} materiality)"
            )
            lines.append(f"- **Catalyst ({setup['story_count']} story / {setup['outlet_count']} outlet(s)):** {summary}")
            lines.append(f"- **Market Context:** {market_line}")
            if plan:
                lines.append(f"- **Entry Trigger:** {plan.get('entry_trigger', '—')}")
                lines.append(
                    f"- **Risk / Target ({plan.get('horizon', '1–5d')}):** "
                    f"Stop {plan.get('stop_label', '—')} · Target {plan.get('target_label', '—')}"
                )
            if setup.get("why_now"):
                lines.append(f"- **Confirmations:** {'; '.join(setup['why_now'])}")
            if setup.get("risk_flags"):
                lines.append(f"- **Cautions:** {'; '.join(setup['risk_flags'])}")
            lines.append("")

    # 2. Watchlist — Needs Confirmation
    lines += ["### Watchlist — Needs Confirmation", ""]
    if not watchlist:
        lines += ["No tickers on watch.", ""]
    else:
        lines += [
            "| Ticker | Conviction | Catalyst | Market | What's Missing |",
            "|---|---:|---|---|---|",
        ]
        for setup in watchlist[:10]:
            market = setup.get("market") or {}
            m_text = (
                f"${market['last_close']:.2f} ({market.get('trend_state', '—')})"
                if market.get("last_close") is not None
                else "—"
            )
            summary = (setup.get("lead_summary") or "").replace("|", "/")
            if len(summary) > 110:
                summary = summary[:107] + "..."
            if setup.get("lead_url"):
                summary = f"[{summary}]({setup['lead_url']})"
            reason = "; ".join(setup.get("missing_confirmations") or ["Needs confirmation"]).replace("|", "/")
            lines.append(
                f"| **{setup['ticker']}** | {setup['conviction']} | {summary} | {m_text} | {reason} |"
            )
        lines.append("")

    # 3. Avoid / Negative Catalysts
    lines += ["### Avoid / Negative Catalysts", ""]
    if not avoid:
        lines += ["No negative catalysts flagged in this window.", ""]
    else:
        lines += [
            "| Ticker | Stories | Catalyst | Materiality | Market |",
            "|---|---:|---|---|---|",
        ]
        for setup in avoid[:10]:
            market = setup.get("market") or {}
            m_text = (
                f"${market['last_close']:.2f} ({_fmt_pct(market.get('ret_1d'))}, {market.get('trend_state', '—')})"
                if market.get("last_close") is not None
                else "—"
            )
            summary = (setup.get("lead_summary") or "").replace("|", "/")
            if len(summary) > 120:
                summary = summary[:117] + "..."
            if setup.get("lead_url"):
                summary = f"[{summary}]({setup['lead_url']})"
            lines.append(
                f"| **{setup['ticker']}** | {setup['story_count']} | {summary} | {setup['materiality']} | {m_text} |"
            )
        lines.append("")

    sec_sig = board.get("sec_signals") or {}
    clusters = sec_sig.get("insider_clusters") or []
    activists = sec_sig.get("activist_13d") or []
    dilutions = sec_sig.get("dilution_alerts") or []
    if clusters or activists or dilutions:
        lines += ["### SEC Structural Signals (Last 14 Days)", ""]
        for c in clusters[:8]:
            link = f" ([Form 4]({c['source_url']}))" if c.get("source_url") else ""
            lines.append(
                f"- **Insider Cluster Buy — {c['ticker']}:** {c['distinct_insiders']} insider(s) "
                f"bought **${c['total_value_usd']:,.0f}** on the open market (latest {c['latest_date']}){link}"
            )
        for a in activists[:5]:
            link = f" ([{a['form']}]({a['source_url']}))" if a.get("source_url") else ""
            lines.append(
                f"- **Activist Stake — {a['ticker']}:** {a.get('summary') or a['form']}{link}"
            )
        for d in dilutions[:5]:
            link = f" ([{d['form']}]({d['source_url']}))" if d.get("source_url") else ""
            lines.append(
                f"- **Dilution Alert — {d['ticker']}:** {d.get('summary') or d['form']}{link}"
            )
        lines.append("")

    if filtered:
        names = ", ".join(s["ticker"] for s in filtered[:12])
        lines += [
            f"_Filtered out {len(filtered)} ticker(s) with only price-recap, ex-dividend, or non-directional headlines: {names}._",
            "",
        ]

    return lines


def render_digest(store: Store, limit: int = 25, since_days: int | None = 1,
                  horizon: int = 1, fetch_quotes: bool = False) -> str:
    """The daily digest, in plain English."""
    counts = store.counts()
    board = build_action_board(store, since_days=since_days, fetch_quotes=fetch_quotes)
    events = _flagged_events(store, limit, since_days, horizon)
    filings = _material_filings(store, limit, since_days)
    rejected = _rejected_examples(store)

    considered = store.conn.execute(
        "SELECT COUNT(*) FROM extractions WHERE source_kind = 'news'"
    ).fetchone()[0]
    rejected_count = store.conn.execute(
        "SELECT COUNT(*) FROM extractions WHERE guard_status = 'not_relevant'"
    ).fetchone()[0]
    guard_rejected = store.conn.execute(
        "SELECT COUNT(*) FROM extractions WHERE guard_status IN"
        " ('ticker_rejected', 'quote_rejected')"
    ).fetchone()[0]

    window = f"the last {since_days} day(s)" if since_days else "everything"

    tiers = load_tiers(load_settings().root / "config" / "source_tiers.txt")
    copies = _outlet_counts(store)
    measured = _measured_events(store, limit, FOLLOW_THROUGH_DAYS)

    lines = [
        "# Catalyst Radar — daily digest",
        "",
        f"_Generated {datetime.now(timezone.utc).isoformat(timespec='seconds')}"
        f" · covering {window} · measured over the next {horizon} trading day(s)_",
        "",
    ]

    # ------------------------------------------------- morning action board
    lines += _render_action_board(board)

    # ------------------------------------------------------------ the output
    lines += ["## What the system flagged", ""]
    if not events:
        lines += [
            "Nothing was flagged in this window. That is a valid answer — a system that says",
            "\"nothing material happened\" is more credible than one that always returns ten names.",
            "",
        ]
    else:
        scored = sum(1 for row in events if row["ret"] is not None)
        lines += [
            f"**{len(events)}** event(s) in this window — **{scored}** of them can be scored"
            " already; the rest are waiting for the market to close on the days they point at.",
            "",
            "| When | Company | What happened | Which way | Confidence | Priority | The stock |",
            "|---|---|---|---|---|---|---|",
        ]
        ranked = sorted(
            events,
            key=lambda row: -abs(_priority(row, tiers, copies.get(row["source_id"], 0) + 1)),
        )
        for row in ranked:
            when = (row["published_at"] or "")[:10] or "—"
            company = row["company"] or row["ticker"] or "—"
            summary = (row["summary"] or _plain_event(row["event_type"])).replace("|", "/")
            if len(summary) > 160:
                summary = summary[:157] + "..."
            if row["url"]:
                summary = f"[{summary}]({row['url']})"
            direction = DIRECTION_PLAIN_ENGLISH.get(row["direction"] or "unclear", "")
            confidence = row["confidence"]
            confidence_text = f"{confidence:.2f}" if confidence is not None else "—"
            priority = _priority(row, tiers, copies.get(row["source_id"], 0) + 1)
            lines.append(
                f"| {when} | **{row['ticker']}** — {company} | {summary} | {direction} "
                f"| {confidence_text} | {priority:+.2f} | "
                f"{_plain_money(row['ret'], row['benchmark_ret'])} |"
            )
        lines.append("")
        lines += [
            "Every row links to the headline it came from, and every row was checked twice before",
            "it was allowed in: the ticker has to be on the S&P 100 list the system holds, and the",
            "sentence the model quoted has to appear word for word in the headline.",
            "",
            "**Priority** is the system's own score — severity × direction × the publisher's weight",
            "× how many outlets carried the story. It is signed, so a negative score means bad news;",
            "the rows are ordered by how *material* each event is, so bad news is not buried at the",
            "bottom. It is the design document's formula, unfitted.",
            "",
        ]

    # ------------------------------------------------- what the stocks did
    lines += ["## What the stocks did", ""]
    if not measured:
        lines += [
            "Nothing the system flagged in the last fortnight has a measured move yet. The market",
            "has not had the days it needs, and a move that has not happened is not a result.",
            "",
        ]
    else:
        lines += [
            f"The last **{len(measured)}** flagged event(s) the market has had time to answer, with",
            "the move measured from the close the event was tradable at:",
            "",
            "| When | Company | What happened | 1 day | vs index (1 day) | 5 days | vs index (5 days) |",
            "|---|---|---|---|---|---|---|",
        ]
        one_day = []
        five_days = []
        rows: list[tuple[float, str]] = []
        for row in measured:
            when = (row["published_at"] or "")[:10] or "—"
            company = row["company"] or row["ticker"] or "—"
            summary = (row["summary"] or _plain_event(row["event_type"])).replace("|", "/")
            if len(summary) > 90:
                summary = summary[:87] + "..."
            if row["url"]:
                summary = f"[{summary}]({row['url']})"
            move1 = row["ret1"]
            move5 = row["ret5"]
            excess1 = None
            excess5 = None
            if move1 is not None and row["bench1"] is not None:
                excess1 = move1 - row["bench1"]
                one_day.append(excess1)
            if move5 is not None and row["bench5"] is not None:
                excess5 = move5 - row["bench5"]
                five_days.append(excess5)
            line = (
                f"| {when} | **{row['ticker']}** — {company} | {summary} | "
                f"{_plain_money(move1, None) if move1 is not None else '—'} | "
                f"{_against_index(excess1)} | "
                f"{_plain_money(move5, None) if move5 is not None else '—'} | "
                f"{_against_index(excess5)} |"
            )
            rows.append((abs(_priority(row, tiers, copies.get(row["source_id"], 0) + 1)), line))
        # The most material outcome comes first, so the reader does not have to
        # hunt for it.
        rows.sort(key=lambda item: -item[0])
        lines.extend(line for _, line in rows)
        lines.append("")
        lines += _follow_through_scorecard(one_day, five_days)
        lines.append("")
        lines += [
            "**Against the index** is the difference between the stock's move and the index's over",
            "the same days. A move inside the 0.3% band is not a call, in either direction — the",
            "band is the same one the evaluation harness uses, so the digest and the measurement",
            "cannot disagree about what counts as a move.",
            "",
        ]

    # ---------------------------------------------------------- the filings
    lines += ["## Filings worth reading", ""]
    if not filings:
        lines += ["No material filings in this window.", ""]
    else:
        lines += ["| Filed | Company | What happened | Items | Source |", "|---|---|---|---|---|"]
        for row in filings:
            link = f"[8-K]({row['source_url']})" if row["source_url"] else "—"
            lines.append(
                f"| {row['filing_date']} | {row['ticker']} | {_plain_event(row['event_type'])} "
                f"| {row['items'] or '—'} | {link} |"
            )
        lines.append("")

    # ------------------------------------------------------- what was cut
    lines += ["## What was read and set aside", ""]
    lines += [
        f"The model read **{considered}** headlines. **{rejected_count}** were judged to be not",
        f"events, and **{guard_rejected}** were rejected by the checks — a ticker that is not on",
        "the watchlist, or a quotation that is not in the headline.",
        "",
    ]
    if rejected:
        lines += ["A few of the ones it set aside:", ""]
        for row in rejected:
            title = (row["title"] or "").replace("|", "/")
            if len(title) > 110:
                title = title[:107] + "..."
            lines.append(f"- _{row['domain'] or 'unknown'}_ — {title}")
        lines.append("")

    # ------------------------------------------------------------ the counts
    lines += ["## What has been collected so far", ""]
    lines += [
        f"- **{counts['articles_unique']}** distinct news headlines "
        f"({counts['articles_syndicated']} syndicated copies flagged)",
        f"- **{counts['filings']}** SEC filings",
        f"- **{counts['extractions']}** headlines read, "
        f"**{counts['extractions_passed']}** flagged as events",
        f"- **{counts['event_returns']}** measured outcomes",
        f"- **{counts['runs']}** collection runs",
        "",
    ]

    lines += [
        "---",
        "",
        "_Not investment advice. These are news and filing events, not recommendations._",
        "",
    ]
    return "\n".join(lines)
