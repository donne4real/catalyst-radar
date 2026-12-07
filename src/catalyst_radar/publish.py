"""Publishing the dashboard's data.

The dashboard is a static site: no server, no database, no build step. It
reads three JSON files the pipeline writes, and it is deployed to Cloudflare
Pages the same way the portfolio hub is.

| File | What it holds | How often it changes |
|---|---|---|
| `events.json` | the events the extractor flagged, newest first | every day |
| `summary.json` | what is in the corpus, and when it was published | every day |
| `evaluation.json` | the measurement, with the baselines | once a week |

They are separate on purpose. The events change every day and the
measurement changes once a week, so a failed weekly job cannot leave the
day's events unpublished, and a busy news day cannot disturb the published
measurement.

**The site is never the place a number is computed.** Everything here is
already in the store, already measured, already written down in
`results.md`. The dashboard reads those numbers; it does not derive them.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .jsonio import write_json
from .report import report_events
from .storage import Store

EVENTS_FILE = "events.json"
SUMMARY_FILE = "summary.json"
EVALUATION_FILE = "evaluation.json"


def _corpus_lines(path: Path | str | None) -> int:
    """How many headlines the durable corpus file holds."""
    if path is None:
        return 0
    path = Path(path)
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def publish(
    store: Store,
    out_dir: Path | str,
    *,
    since_days: int = 2,
    limit: int = 60,
    horizon: int = 1,
    corpus_path: Path | str | None = None,
) -> dict:
    """Write the dashboard's data files.

    Returns what was written, so the caller can say so.

    `corpus_path` is the durable headline file. The SQLite store is only a
    working copy of it, and a working copy can fall behind — the daily job
    commits new headlines from a runner this laptop never sees. So the store's
    headline count is checked against the corpus file, and a store that is
    behind is reported rather than published silently: a dashboard that
    under-counts its own corpus is worse than one that says it is out of date.
    """
    out = Path(out_dir)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    events = report_events(store, limit=limit, since_days=since_days, horizon=horizon)
    events_bytes = write_json(
        out / EVENTS_FILE,
        {
            "generated_at": now,
            "since_days": since_days,
            "count": len(events),
            "events": events,
        },
    )

    counts = store.counts()
    summary_bytes = write_json(
        out / SUMMARY_FILE,
        {
            "generated_at": now,
            "counts": counts,
            "news": {
                "headlines": counts.get("articles_unique", 0),
                "syndicated_copies": counts.get("articles_syndicated", 0),
                "headlines_read": counts.get("extractions", 0),
                "events_flagged": counts.get("extractions_passed", 0),
            },
            "filings": {
                "filings": counts.get("filings", 0),
                "measured_outcomes": counts.get("event_returns", 0),
                "daily_price_bars": counts.get("prices", 0),
            },
        },
    )

    behind = max(0, _corpus_lines(corpus_path) - int(counts.get("articles", 0)))
    if behind:
        summary = json.loads((out / SUMMARY_FILE).read_text(encoding="utf-8"))
        summary["store_behind_corpus"] = behind
        summary_bytes = write_json(out / SUMMARY_FILE, summary)

    evaluation_path = out / EVALUATION_FILE
    return {
        "generated_at": now,
        "events": len(events),
        "events_bytes": events_bytes,
        "summary_bytes": summary_bytes,
        "evaluation_present": evaluation_path.exists(),
        "store_behind_corpus": behind,
        "out_dir": str(out),
    }


def read_evaluation(out_dir: Path | str) -> dict | None:
    """The published measurement, if the weekly job has written one."""
    path = Path(out_dir) / EVALUATION_FILE
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
