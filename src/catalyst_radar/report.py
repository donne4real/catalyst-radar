"""Plain-English digests of what has been collected.

No scores and no recommendations yet — this is the raw corpus, described in a
way a human can check. Every row keeps the link back to its source, which is
the rule that makes the later claims auditable.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from .storage import Store

EVENT_PLAIN_ENGLISH = {
    "mna": "a deal — merger, acquisition or disposal",
    "earnings": "results or a change to the financial outlook",
    "regulatory": "a regulatory or listing problem",
    "management": "a change in control or leadership",
    "other": "an event worth noting",
}


def _plain_event(event_type: str | None) -> str:
    return EVENT_PLAIN_ENGLISH.get(event_type or "other", EVENT_PLAIN_ENGLISH["other"])


def render_digest(store: Store, limit: int = 25) -> str:
    """A Markdown summary of the most recent filings and headlines."""
    counts = store.counts()
    filings = store.recent_filings(limit=limit)
    articles = store.recent_articles(limit=limit)

    lines = [
        "# Catalyst Radar — daily digest",
        "",
        f"_Generated {datetime.now(timezone.utc).isoformat(timespec='seconds')}_",
        "",
        "## What has been collected so far",
        "",
        f"- **{counts['articles_unique']}** distinct news headlines "
        f"({counts['articles_syndicated']} syndicated copies flagged)",
        f"- **{counts['filings']}** SEC filings",
        f"- **{counts['runs']}** collection runs",
        "",
    ]

    lines += ["## Most recent SEC filings", ""]
    if not filings:
        lines.append("_No filings collected yet._")
    else:
        lines += ["| Filed | Company | What happened | Items | Source |",
                  "|---|---|---|---|---|"]
        for row in filings:
            ticker = row["ticker"] or row["cik"]
            items = row["items"] or "—"
            link = (
                f"[8-K]({row['source_url']})" if row["source_url"] else "—"
            )
            lines.append(
                f"| {row['filing_date']} | {ticker} | {_plain_event(row['event_type'])} "
                f"| {items} | {link} |"
            )
    lines.append("")

    lines += ["## Most recent headlines", ""]
    if not articles:
        lines.append("_No headlines collected yet._")
    else:
        for row in articles:
            domain = row["domain"] or "—"
            stamp = (row["published_at"] or "")[:10]
            lines.append(f"- **{stamp}** · {domain} · [{row['title']}]({row['url']})")
    lines.append("")

    event_counts = Counter(
        r["event_type"] or "other" for r in store.conn.execute(
            "SELECT event_type FROM filings"
        ).fetchall()
    )
    if event_counts:
        lines += ["## Filing types collected", ""]
        for event_type, n in event_counts.most_common():
            lines.append(f"- {_plain_event(event_type)}: **{n}**")
        lines.append("")

    lines += [
        "---",
        "",
        "_Not investment advice. These are news and filing events, not recommendations._",
        "",
    ]
    return "\n".join(lines)
