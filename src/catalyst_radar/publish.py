"""Publishing the dashboard's data.

The dashboard is a static site: no server, no database, no build step. It
reads four JSON files the pipeline writes, and it is deployed to Cloudflare
Pages the same way the portfolio hub is.

| File | What it holds | How often it changes |
|---|---|---|
| `events.json` | the events the extractor flagged, newest first | every day |
| `summary.json` | what is in the corpus, and when it was published | every day |
| `evaluation.json` | the measurement, with the baselines | once a week |
| `extraction.json` | how accurate the extraction is on the hand-labelled sample | every day |

They are separate on purpose. The events change every day and the
measurement changes once a week, so a failed weekly job cannot leave the
day's events unpublished, and a busy news day cannot disturb the published
measurement.

**The site is never the place a number is computed.** Everything here is
already in the store, already measured, already written down in
`results.md`. The dashboard reads those numbers; it does not derive them.
"""
from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .brief import enrich_board_with_briefs
from .eval.ablation import load_labels, precision_recall
from .jsonio import write_json
from .market import LiquidityFloor
from .paper import mark_paper_trades, paper_ledger_payload, record_board_trades
from .report import report_events, report_follow_through
from .setups import MAX_ACTIONABLE_LONGS, build_action_board
from .storage import Store

EVENTS_FILE = "events.json"
BOARD_FILE = "board.json"
PAPER_FILE = "paper.json"
SUMMARY_FILE = "summary.json"
EVALUATION_FILE = "evaluation.json"
EXTRACTION_FILE = "extraction.json"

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


def _news_extractors(store: Store, channel: str = "news") -> list[str]:
    """The extractors that have read this channel."""
    rows = store.conn.execute(
        "SELECT DISTINCT extractor FROM extractions WHERE source_kind = ? "
        "ORDER BY extractor",
        (channel,),
    ).fetchall()
    return [row["extractor"] for row in rows]


def extraction_quality(
    store: Store,
    labels_path: Path | str | None,
    *,
    channel: str = "news",
    extractors: list[str] | None = None,
) -> dict:
    """How accurate the extraction is, on the hand-labelled sample.

    **Why this is published at all.** The headline measurement is the filings
    channel, and its events come from the SEC's own item codes — the language
    model is not in that loop, and the published notes say so. So the one
    measurement that *is* about the model is the one that scores the extractor
    against human labels. Without it the dashboard shows a null about a
    statistical model over event types, and the accuracy of the thing that
    actually reads the headlines is invisible.

    **Why the counts are published next to the rates.** The sample is small:
    50 headlines, 11 of them real events. One headline being judged
    differently moves the rate by several points, so the rate is a statement
    about the extractor being roughly right, not about it being right to the
    decimal place. The counts are what make that visible.
    """
    if labels_path is None:
        return {}
    labels = load_labels(labels_path)
    if not labels:
        return {}

    true_events = sum(1 for label in labels.values() if label.get("relevant"))
    names = extractors if extractors is not None else _news_extractors(store, channel)
    scored: list[dict] = []
    for name in names:
        result = precision_recall(store, name, labels, channel=channel)
        if not result.get("scored"):
            continue
        scored.append({"extractor": name, **result})

    return {
        "channel": channel,
        "label_sample": {
            "labelled": len(labels),
            "true_events": true_events,
        },
        "extractors": scored,
        "note": (
            "Read the counts, not the percentages. The sample is small, so one "
            "headline being judged differently moves the rate by several "
            "points."
        ),
    }


def publish(
    store: Store,
    out_dir: Path | str,
    *,
    since_days: int = 2,
    limit: int = 60,
    horizon: int = 1,
    corpus_path: Path | str | None = None,
    labels_path: Path | str | None = None,
    channel: str = "news",
    fetch_quotes: bool = False,
    max_actionable: int = MAX_ACTIONABLE_LONGS,
    deep_brief: bool = False,
    brief_model: str | None = None,
    cache_dir: Path | str | None = None,
    liquidity_floor: LiquidityFloor | None = None,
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
    action_board = build_action_board(
        store,
        since_days=since_days,
        max_actionable=max_actionable,
        fetch_quotes=fetch_quotes,
        liquidity_floor=liquidity_floor,
    )
    if deep_brief:
        enrich_board_with_briefs(
            action_board,
            model=brief_model,
            cache_dir=Path(cache_dir) if cache_dir else None,
        )
    # The follow-through: the flagged events the market has already answered.
    # The window the cards above cover is a day or two old, so nothing in it
    # can be scored yet — without this the page shows a list of events and no
    # idea whether any of them were right.
    follow_through = report_follow_through(store, limit=limit)
    board_bytes = write_json(out / BOARD_FILE, action_board)
    record_board_trades(store, action_board)
    mark_paper_trades(store)
    paper_payload = paper_ledger_payload(store)
    paper_bytes = write_json(out / PAPER_FILE, paper_payload)
    events_bytes = write_json(
        out / EVENTS_FILE,
        {
            "generated_at": now,
            "since_days": since_days,
            "count": len(events),
            "events": events,
            "follow_through": follow_through,
            "action_board": action_board,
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

    extraction_bytes = None
    quality = extraction_quality(store, labels_path, channel=channel)
    # Only publish a measurement. A file with no scored extractor in it is an
    # empty promise, and the page already has an honest empty state for it.
    if quality and quality["extractors"]:
        extraction_bytes = write_json(out / EXTRACTION_FILE, quality)

    evaluation_doc = read_evaluation(out)
    index_path = out.parent / "index.html"
    prerendered = False
    if index_path.exists():
        prerendered = prerender_index_html(
            index_path,
            generated_at=now,
            board=action_board,
            paper=paper_payload,
            summary=summary_doc,
            evaluation=evaluation_doc,
        )

    return {
        "generated_at": now,
        "events": len(events),
        "events_bytes": events_bytes,
        "board_bytes": board_bytes,
        "paper_bytes": paper_bytes,
        "actionable_long": len(action_board.get("actionable_long") or []),
        "summary_bytes": summary_bytes,
        "evaluation_present": evaluation_path.exists(),
        "extraction_present": extraction_bytes is not None,
        "prerendered_index": prerendered,
        "store_behind_corpus": behind,
        "counts_carried_over": carried,
        "out_dir": str(out),
    }


def _format_et_stamp(iso_stamp: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_stamp.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local = dt.astimezone(ZoneInfo("America/New_York"))
        tz = local.tzname() or "ET"
        return local.strftime(f"%b %d, %Y %I:%M %p {tz}")
    except ValueError:
        return iso_stamp


def _extract_eval_headlines(evaluation: dict | None) -> tuple[str, str]:
    """Return `(five_day_text, one_day_text)` from evaluation.json for static HTML."""
    if not evaluation:
        return "Pending weekly run", "Pending weekly run"
    channels = evaluation.get("channels") or []
    five_day = "No 5d filing measurement"
    one_day = "No 1d filing measurement"
    for ch in channels:
        if ch.get("channel") != "filing":
            continue
        horizon = ch.get("horizon")
        raw_sys = ch.get("systems") or {}
        systems = raw_sys if isinstance(raw_sys, dict) else {s.get("name"): s for s in raw_sys}
        if horizon == 5 and "SYS-SELECTIVE" in systems:
            s = systems["SYS-SELECTIVE"]
            m = s.get("metrics") or s
            bps = m.get("mean_excess_bps")
            picks = m.get("picks", 0)
            p_blk = s.get("p_value_block")
            if p_blk is None:
                p_blk = ((ch.get("permutation_block") or {}).get("SYS-SELECTIVE") or {}).get("p_value")
            if bps is not None:
                p_txt = f", block p = {p_blk:.3f}" if isinstance(p_blk, (int, float)) else ""
                five_day = f"5d SYS-SELECTIVE {bps:+.1f} bps net ({picks} picks{p_txt})"
        elif horizon == 1 and "SYS-LEARNED" in systems:
            s = systems["SYS-LEARNED"]
            m = s.get("metrics") or s
            bps = m.get("mean_excess_bps")
            p_blk = s.get("p_value_block")
            if p_blk is None:
                p_blk = ((ch.get("permutation_block") or {}).get("SYS-LEARNED") or {}).get("p_value")
            if bps is not None:
                p_txt = f", block p = {p_blk:.3f}" if isinstance(p_blk, (int, float)) else ""
                one_day = f"1d null {bps:+.1f} bps{p_txt}"
    return five_day, one_day


def _replace_marker_block(doc: str, marker: str, inner_html: str) -> tuple[str, bool]:
    start = f"<!-- PRERENDER:{marker}:START -->"
    end = f"<!-- PRERENDER:{marker}:END -->"
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.DOTALL)
    if not pattern.search(doc):
        return doc, False
    replacement = f"{start}{inner_html}{end}"
    return pattern.sub(lambda _m: replacement, doc, count=1), True


def prerender_index_html(
    index_path: Path | str,
    *,
    generated_at: str,
    board: dict | None = None,
    paper: dict | None = None,
    summary: dict | None = None,
    evaluation: dict | None = None,
) -> bool:
    """Inject static headline metrics and timestamp into `site/index.html`.

    Makes first paint instant on mobile and lets crawlers, link checkers, or
    non-JS readers verify the latest run timestamp, regime, paper-trade ledger,
    and 22-year backtest numbers directly from static HTML.
    """
    path = Path(index_path)
    if not path.exists():
        return False
    doc = path.read_text(encoding="utf-8")

    stamp_et = _format_et_stamp(generated_at)
    stamp_html = (
        f'<span id="published" data-generated-at="{html.escape(generated_at)}">'
        f"Published {html.escape(stamp_et)}</span>"
    )
    doc, ok_stamp = _replace_marker_block(doc, "STAMP", stamp_html)

    board = board or {}
    regime = board.get("regime") or {}
    stance = regime.get("stance_label") or regime.get("stance") or "Unknown"
    spy_close = regime.get("spy_close")
    regime_val = f"{stance}" + (f" · SPY ${float(spy_close):.2f}" if spy_close else "")

    counts = board.get("counts") or {}
    long_n = len(board.get("actionable_long") or [])
    watch_n = len(board.get("watchlist") or [])
    avoid_n = len(board.get("avoid") or [])
    tickers_n = int(counts.get("unique_tickers") or 0)
    insiders_n = int(counts.get("insider_clusters") or 0)
    board_val = f"{long_n} Actionable · {watch_n} Watch · {avoid_n} Avoid"
    board_sub = f"{tickers_n:,} tickers · {insiders_n} Form 4 insider clusters"

    ps = (paper or {}).get("summary") or {}
    p_closed = int(ps.get("closed_trades") or 0)
    p_total = int(ps.get("total_trades") or 0)
    p_excess = ps.get("avg_net_excess_bps")
    p_beat = ps.get("beat_spy_rate")
    if p_closed > 0 and p_excess is not None:
        paper_val = f"{float(p_excess):+.1f} bps avg vs SPY"
        beat_txt = f" · {float(p_beat) * 100:.1f}% beat SPY" if p_beat is not None else ""
        paper_sub = f"{p_closed} closed / {p_total} total (net of 10 bps){beat_txt}"
    else:
        paper_val = f"{p_total} tracked trades"
        paper_sub = "Forward audit accumulating (next-open, 10 bps slippage)"

    five_day, one_day = _extract_eval_headlines(evaluation)

    snapshot_html = (
        '\n    <div class="snapshot-grid" aria-label="Prerendered latest metrics">\n'
        '      <div class="snapshot-card">\n'
        '        <span class="snapshot-k">Market Regime</span>\n'
        f'        <strong class="snapshot-v">{html.escape(regime_val)}</strong>\n'
        f'        <span class="snapshot-s">As of {html.escape(stamp_et)}</span>\n'
        '      </div>\n'
        '      <div class="snapshot-card">\n'
        '        <span class="snapshot-k">Morning Action Board</span>\n'
        f'        <strong class="snapshot-v">{html.escape(board_val)}</strong>\n'
        f'        <span class="snapshot-s">{html.escape(board_sub)}</span>\n'
        '      </div>\n'
        '      <div class="snapshot-card">\n'
        '        <span class="snapshot-k">Forward Paper Ledger</span>\n'
        f'        <strong class="snapshot-v">{html.escape(paper_val)}</strong>\n'
        f'        <span class="snapshot-s">{html.escape(paper_sub)}</span>\n'
        '      </div>\n'
        '      <div class="snapshot-card">\n'
        '        <span class="snapshot-k">22-Year Backtest (2020–2026 Held-Out)</span>\n'
        f'        <strong class="snapshot-v">{html.escape(five_day)}</strong>\n'
        f'        <span class="snapshot-s">{html.escape(one_day)}</span>\n'
        '      </div>\n'
        '    </div>\n  '
    )
    doc, ok_snap = _replace_marker_block(doc, "SNAPSHOT", snapshot_html)

    if ok_stamp or ok_snap:
        path.write_text(doc, encoding="utf-8")
        return True
    return False


def read_evaluation(out_dir: Path | str) -> dict | None:
    """The published measurement, if the weekly job has written one."""
    path = Path(out_dir) / EVALUATION_FILE
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
