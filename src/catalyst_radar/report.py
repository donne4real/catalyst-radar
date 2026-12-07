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

from .storage import Store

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
        "SELECT e.ticker, e.company, e.event_type, e.direction, e.confidence,"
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


def render_digest(store: Store, limit: int = 25, since_days: int | None = 1,
                  horizon: int = 1) -> str:
    """The daily digest, in plain English."""
    counts = store.counts()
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

    lines = [
        "# Catalyst Radar — daily digest",
        "",
        f"_Generated {datetime.now(timezone.utc).isoformat(timespec='seconds')}"
        f" · covering {window} · measured over the next {horizon} trading day(s)_",
        "",
    ]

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
            "| When | Company | What happened | Which way | Confidence | The stock |",
            "|---|---|---|---|---|---|",
        ]
        for row in events:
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
            lines.append(
                f"| {when} | **{row['ticker']}** — {company} | {summary} | {direction} "
                f"| {confidence_text} | {_plain_money(row['ret'], row['benchmark_ret'])} |"
            )
        lines.append("")
        lines += [
            "Every row links to the headline it came from, and every row was checked twice before",
            "it was allowed in: the ticker has to be on the S&P 100 list the system holds, and the",
            "sentence the model quoted has to appear word for word in the headline.",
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
