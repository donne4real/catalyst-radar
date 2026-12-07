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

# Counts that only ever go up. A published count is a fact about the project,
# so a publish from a runner whose store holds a fraction of the real corpus
# must not lower a number the page is already showing.
_COUNT_FIELDS = (
    "filings", "runs", "extractions", "extractions_passed",
    "prices", "event_returns",
)

# The headline triple has an identity — unique + syndicated == articles — so
# it is taken whole from one side rather than field by field.
_HEADLINE_FIELDS = ("articles", "articles_unique", "articles_syndicated")


def _corpus_lines(path: Path | str | None) -> int:
    """How many headlines the durable corpus file holds."""
    if path is None:
        return 0
    path = Path(path)
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def _published_counts(out: Path) -> dict | None:
    """The counts the page is already showing."""
    path = out / SUMMARY_FILE
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    counts = payload.get("counts")
    return counts if isinstance(counts, dict) else None


def _merge_counts(published: dict | None, runner: dict) -> tuple[dict, dict]:
    """The counts to publish, which never go down.

    Only the headlines, the extractions and the returns are in the durable
    corpus, so a runner that restores the corpus has a *complete* view of the
    news channel and a *partial* view of everything else: the filing history
    and the full price history are pulled locally and are not in the
    repository. A runner's own counts are therefore not the project's counts,
    and publishing them as such would tell the reader the project has 9,613
    filings when it has 35,982.

    The published summary is the floor. Each count is published as the larger
    of what the runner holds and what is already published, which is true
    either way, because these counts only ever grow.

    Returns the merged counts and the fields whose published value is higher
    than the runner's, so the difference is visible rather than silent.
    """
    if not published:
        return dict(runner), {}

    merged: dict = {}
    carried: dict = {}
    for field in _COUNT_FIELDS:
        old = int(published.get(field, 0) or 0)
        new = int(runner.get(field, 0) or 0)
        merged[field] = max(old, new)
        if old > new:
            carried[field] = old

    # The headline triple comes whole from whichever side holds more headlines,
    # so `unique + syndicated == articles` still holds.
    if int(published.get("articles", 0) or 0) > int(runner.get("articles", 0) or 0):
        for field in _HEADLINE_FIELDS:
            old = int(published.get(field, 0) or 0)
            merged[field] = old
            if old > int(runner.get(field, 0) or 0):
                carried[field] = old
    else:
        for field in _HEADLINE_FIELDS:
            merged[field] = int(runner.get(field, 0) or 0)

    return merged, carried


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

    **The published counts never go down.** Only the headlines, the extractions
    and the returns are in the durable corpus, so a runner that restores it has
    a complete view of the news channel and a partial view of the filing
    history and the price history. The published summary is therefore the
    floor: each count is published as the larger of the runner's and the one
    already published. Both are true — these counts only grow — and the
    difference is recorded in the file rather than hidden.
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
    merged, carried = _merge_counts(_published_counts(out), counts)

    summary_doc = {
        "generated_at": now,
        "counts": merged,
        "news": {
            "headlines": merged.get("articles_unique", 0),
            "syndicated_copies": merged.get("articles_syndicated", 0),
            "headlines_read": merged.get("extractions", 0),
            "events_flagged": merged.get("extractions_passed", 0),
        },
        "filings": {
            "filings": merged.get("filings", 0),
            "measured_outcomes": merged.get("event_returns", 0),
            "daily_price_bars": merged.get("prices", 0),
        },
    }
    if carried:
        # This runner's store holds less than the project has, so the counts
        # above are the ones already published. Both views are recorded: the
        # page shows the project's counts, and the difference is on the record
        # rather than hidden.
        summary_doc["counts_carried_over"] = carried
        summary_doc["runner_counts"] = counts

    summary_bytes = write_json(out / SUMMARY_FILE, summary_doc)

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
        "counts_carried_over": carried,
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
