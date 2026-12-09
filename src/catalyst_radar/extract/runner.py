"""Running an extractor across the corpus.

Two channels, one loop each:

* **news** — a headline, matched against the watchlist first, then judged.
* **filing** — an 8-K's text, with the SEC's own item codes as a prior.

Both write one row per (source, extractor). Rows that fail a guard are stored
with the reason attached, because how often each extractor trips a guard is
one of the numbers the ablation reports.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import requests

from ..candidates import Candidate, load_aliases, match_candidates
from ..config import Settings, load_combined_universe, load_universe
from ..filing_text import fetch_filing_text
from ..ingest.wires import extract_exchange_tickers
from ..sources import load_tiers
from ..storage import ExtractionRecord, Store
from ..triage import should_skip_before_llm

_BRACKET_TICKER_RE = re.compile(r"\[([A-Z]{1,5}(?:[.-][A-Z])?)\]")
from .guards import apply_guards, quote_is_whole_source
from .prompts import FILING_SYSTEM, NEWS_SYSTEM, build_filing_prompt, build_news_prompt
from .providers.base import ProviderResult
from .schema import parse_extraction

GUARD_REJECTIONS = ("ticker_rejected", "quote_rejected")

# How many rows are written before the store is committed.
#
# The store lives in a OneDrive-synced folder, so a commit is an fsync as well
# as a write. It is *not* what limits the run: measured on this machine, a
# commit costs about 6 ms and the whole backfill wrote 200 rows in 1.1 s that
# way, which is under one per cent of the wall clock at the rate the run
# actually goes. (An earlier note in this file said the opposite — that the
# run was disk-bound and that a commit cost twelve seconds. That was wrong,
# and the measurement that contradicts it is recorded in DESIGN.md.)
#
# What limits the run is the model's latency per headline. Measured on the
# real corpus: 72 headlines a minute with six workers, 102 a minute with
# twelve — the free tier's own 0.35 s spacing would allow 171, so the run is
# waiting on the model, not on the quota and not on the disk.
#
# Batching the commits is still right, for two reasons: it keeps the write
# off the critical path, and it makes progress visible, because a reader
# watching the store saw the row count move every 200 headlines instead of
# every headline and read it as a stall. It is safe because the run is
# resumable — a headline with no extraction row is simply read again — so a
# crash loses the rows of the last batch and nothing else.
COMMIT_EVERY = 200


@dataclass
class ExtractStats:
    """What one extractor did over one channel."""

    extractor: str = ""
    channel: str = "news"
    attempted: int = 0
    relevant: int = 0
    usable: int = 0
    guard_rejected: int = 0
    invalid: int = 0
    errors: int = 0
    triaged_noise: int = 0
    requests: int = 0
    prompt_tokens: int = 0
    output_tokens: int = 0
    thought_tokens: int = 0
    echo_whole: int = 0
    guard_breakdown: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "extractor": self.extractor,
            "channel": self.channel,
            "attempted": self.attempted,
            "relevant": self.relevant,
            "usable": self.usable,
            "guard_rejected": self.guard_rejected,
            "invalid": self.invalid,
            "errors": self.errors,
            "triaged_noise": self.triaged_noise,
            "requests": self.requests,
            "prompt_tokens": self.prompt_tokens,
            "output_tokens": self.output_tokens,
            "thought_tokens": self.thought_tokens,
            "echo_whole": self.echo_whole,
            "guard_breakdown": dict(self.guard_breakdown),
        }


def extract_news(
    settings: Settings,
    store: Store,
    extractor,
    *,
    limit: int | None = None,
    sources: list[str] | None = None,
    since_days: int | None = None,
    article_keys: list[str] | None = None,
    run_id: str | None = None,
    progress=None,
    max_workers: int = 4,
    keep_raw: bool = False,
    pre_triage: bool = False,
    extra_tickers: set[str] | None = None,
    ticker_titles: dict[str, str] | None = None,
) -> ExtractStats:
    """Run an extractor over the collected headlines."""
    universe = load_combined_universe(settings, include_my_watchlist=True)
    # In market-wide mode, also match S&P 500 + S&P 400 MidCap company names
    # (from config/universe-sp900.txt if present) so MidCap headlines propose candidates.
    if extra_tickers:
        sp900_path = settings.root / "config" / "universe-sp900.txt"
        if sp900_path.exists():
            seen_u = {e.ticker.upper() for e in universe}
            for entry in load_universe(sp900_path):
                if entry.ticker.upper() not in seen_u:
                    seen_u.add(entry.ticker.upper())
                    universe.append(entry)
    aliases = load_aliases(settings.root / "config" / "aliases.txt")
    tiers = load_tiers(settings.root / "config" / "source_tiers.txt") if pre_triage else None
    watchlist_set: set[str] = {entry.ticker.upper() for entry in universe}
    if extra_tickers:
        watchlist_set.update(t.upper() for t in extra_tickers)
    titles_map = {k.upper(): v for k, v in (ticker_titles or {}).items()}
    for entry in universe:
        titles_map.setdefault(entry.ticker.upper(), entry.name)
    stats = ExtractStats(extractor=extractor.name, channel="news")

    rows = store.pending_articles(
        extractor.name, limit=limit, sources=sources, since_days=since_days,
        article_keys=article_keys,
    )
    if not rows:
        return stats

    if pre_triage:
        kept_rows = []
        pending_triage = 0
        for row in rows:
            skip, reason = should_skip_before_llm(row["title"], row["domain"], tiers)
            if skip:
                stats.attempted += 1
                stats.triaged_noise += 1
                stats.guard_breakdown["triaged_noise"] = (
                    stats.guard_breakdown.get("triaged_noise", 0) + 1
                )
                store.insert_extraction(
                    ExtractionRecord(
                        source_kind="news",
                        source_id=row["id"],
                        extractor=extractor.name,
                        run_id=run_id,
                        relevant=False,
                        guard_status="triaged_noise",
                        guard_reason=(reason or "pre_triage")[:300],
                    ),
                    commit=False,
                )
                pending_triage += 1
                if pending_triage >= COMMIT_EVERY:
                    store.conn.commit()
                    pending_triage = 0
                if progress:
                    progress(stats)
            else:
                kept_rows.append(row)
        if pending_triage:
            store.conn.commit()
        rows = kept_rows
        if not rows:
            return stats

    def _wire_candidates(headline: str) -> list[Candidate]:
        if not extra_tickers:
            return []
        found: list[Candidate] = []
        seen_c: set[str] = set()
        for sym in _BRACKET_TICKER_RE.findall(headline) + extract_exchange_tickers(headline):
            up = sym.upper()
            if up in watchlist_set and up not in seen_c:
                seen_c.add(up)
                found.append(Candidate(ticker=up, name=titles_map.get(up, up), matched_on=up))
        return found

    def work(row):
        headline = row["title"]
        candidates = match_candidates(headline, universe, aliases)
        existing_syms = {c.ticker.upper() for c in candidates}
        for wc in _wire_candidates(headline):
            if wc.ticker.upper() not in existing_syms:
                existing_syms.add(wc.ticker.upper())
                candidates.insert(0, wc)
        prompt = build_news_prompt(headline, candidates)
        try:
            result = extractor.extract(prompt, system=NEWS_SYSTEM)
        except Exception as exc:  # one bad reply must not kill the run
            result = ProviderResult(ok=False, error=f"extractor raised: {exc}")
        return row, candidates, result

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        pending = 0
        for row, candidates, result in pool.map(work, rows):
            stats.attempted += 1
            stats.requests += 1
            stats.prompt_tokens += result.prompt_tokens
            stats.output_tokens += result.output_tokens
            stats.thought_tokens += result.thought_tokens

            if not result.ok:
                stats.errors += 1
                store.insert_extraction(
                    ExtractionRecord(
                        source_kind="news",
                        source_id=row["id"],
                        extractor=extractor.name,
                        run_id=run_id,
                        guard_status="error",
                        guard_reason=result.error[:300],
                        raw_response=(result.text or "")[:2000],
                    ),
                    commit=False,
                )
                pending += 1
                if pending >= COMMIT_EVERY:
                    store.conn.commit()
                    pending = 0
                continue

            extraction, status = parse_extraction(result.text)
            if extraction is None:
                stats.invalid += 1
                store.insert_extraction(
                    ExtractionRecord(
                        source_kind="news",
                        source_id=row["id"],
                        extractor=extractor.name,
                        run_id=run_id,
                        guard_status=status,
                        guard_reason="the reply was not usable JSON",
                        raw_response=(result.text or "")[:2000],
                    ),
                    commit=False,
                )
                pending += 1
                if pending >= COMMIT_EVERY:
                    store.conn.commit()
                    pending = 0
                continue

            outcome = apply_guards(extraction, row["title"], watchlist_set)
            company = extraction.company or next(
                (c.name for c in candidates if c.ticker == extraction.ticker), None
            )
            if quote_is_whole_source(extraction.quoted_sentence, row["title"]):
                stats.echo_whole += 1
            store.insert_extraction(
                ExtractionRecord(
                    source_kind="news",
                    source_id=row["id"],
                    extractor=extractor.name,
                    run_id=run_id,
                    relevant=extraction.relevant,
                    ticker=extraction.ticker,
                    company=company,
                    event_type=extraction.event_type,
                    direction=extraction.direction,
                    confidence=extraction.confidence,
                    quoted_sentence=extraction.quoted_sentence,
                    summary=extraction.summary,
                    guard_status=outcome.status,
                    guard_reason=outcome.reason,
                    raw_response=(result.text or "")[:2000] if keep_raw else None,
                    is_recap=extraction.is_recap,
                    materiality=extraction.materiality,
                    surprise=extraction.surprise,
                    time_horizon=extraction.time_horizon,
                ),
                commit=False,
            )
            pending += 1
            if pending >= COMMIT_EVERY:
                store.conn.commit()
                pending = 0

            if extraction.relevant:
                stats.relevant += 1
            if outcome.status in GUARD_REJECTIONS:
                stats.guard_rejected += 1
                stats.guard_breakdown[outcome.status] = (
                    stats.guard_breakdown.get(outcome.status, 0) + 1
                )
            if outcome.ok:
                stats.usable += 1

            if progress and stats.attempted % 25 == 0:
                progress(
                    f"  {extractor.name}: {stats.attempted} headlines, "
                    f"{stats.relevant} relevant, {stats.usable} usable"
                )

    # Whatever is left over from the last batch.
    store.conn.commit()
    return stats


def extract_filings(
    settings: Settings,
    store: Store,
    extractor,
    *,
    limit: int | None = None,
    since_days: int = 7,
    run_id: str | None = None,
    progress=None,
    session: requests.Session | None = None,
    max_workers: int = 2,
    keep_raw: bool = False,
    extra_tickers: set[str] | None = None,
    ticker_titles: dict[str, str] | None = None,
) -> ExtractStats:
    """Run an extractor over recent 8-K filings."""
    universe = {
        entry.ticker.upper(): entry.name
        for entry in load_combined_universe(settings, include_my_watchlist=True)
    }
    if ticker_titles:
        for sym, title in ticker_titles.items():
            universe.setdefault(sym.upper(), title)
    watchlist: set[str] = set(universe)
    if extra_tickers:
        watchlist.update(t.upper() for t in extra_tickers)
    stats = ExtractStats(extractor=extractor.name, channel="filing")
    session = session or requests.Session()

    rows = store.pending_filings(extractor.name, limit=limit, since_days=since_days)
    if not rows:
        return stats

    def work(row):
        ticker = row["ticker"]
        if not ticker:
            return row, None, ProviderResult(ok=False, error="filing has no ticker")
        text = fetch_filing_text(
            row["source_url"], settings, session=session, cache_dir=settings.cache_dir()
        )
        if not text:
            return row, None, ProviderResult(ok=False, error="could not fetch the filing text")
        prompt = build_filing_prompt(
            ticker,
            universe.get(ticker, ticker),
            row["items"] or "none",
            row["event_type"] or "other",
            text,
        )
        try:
            result = extractor.extract(prompt, system=FILING_SYSTEM)
        except Exception as exc:
            result = ProviderResult(ok=False, error=f"extractor raised: {exc}")
        return row, text, result

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        pending = 0
        for row, text, result in pool.map(work, rows):
            stats.attempted += 1
            stats.requests += 1
            stats.prompt_tokens += result.prompt_tokens
            stats.output_tokens += result.output_tokens
            stats.thought_tokens += result.thought_tokens

            if not result.ok or text is None:
                stats.errors += 1
                store.insert_extraction(
                    ExtractionRecord(
                        source_kind="filing",
                        source_id=row["id"],
                        extractor=extractor.name,
                        run_id=run_id,
                        guard_status="error",
                        guard_reason=result.error[:300],
                        raw_response=(result.text or "")[:2000],
                    ),
                    commit=False,
                )
                pending += 1
                if pending >= COMMIT_EVERY:
                    store.conn.commit()
                    pending = 0
                continue

            extraction, status = parse_extraction(result.text)
            if extraction is None:
                stats.invalid += 1
                store.insert_extraction(
                    ExtractionRecord(
                        source_kind="filing",
                        source_id=row["id"],
                        extractor=extractor.name,
                        run_id=run_id,
                        guard_status=status,
                        guard_reason="the reply was not usable JSON",
                        raw_response=(result.text or "")[:2000],
                    ),
                    commit=False,
                )
                pending += 1
                if pending >= COMMIT_EVERY:
                    store.conn.commit()
                    pending = 0
                continue

            # The ticker comes from EDGAR, not from the model. The model may
            # only say what happened, not who it happened to.
            extraction.ticker = row["ticker"]
            outcome = apply_guards(extraction, text, watchlist)
            if quote_is_whole_source(extraction.quoted_sentence, text):
                stats.echo_whole += 1

            store.insert_extraction(
                ExtractionRecord(
                    source_kind="filing",
                    source_id=row["id"],
                    extractor=extractor.name,
                    run_id=run_id,
                    relevant=extraction.relevant,
                    ticker=extraction.ticker,
                    company=universe.get(extraction.ticker),
                    event_type=extraction.event_type,
                    direction=extraction.direction,
                    confidence=extraction.confidence,
                    quoted_sentence=extraction.quoted_sentence,
                    summary=extraction.summary,
                    guard_status=outcome.status,
                    guard_reason=outcome.reason,
                    raw_response=(result.text or "")[:2000] if keep_raw else None,
                    is_recap=extraction.is_recap,
                    materiality=extraction.materiality,
                    surprise=extraction.surprise,
                    time_horizon=extraction.time_horizon,
                ),
                commit=False,
            )
            pending += 1
            if pending >= COMMIT_EVERY:
                store.conn.commit()
                pending = 0

            if extraction.relevant:
                stats.relevant += 1
            if outcome.status in GUARD_REJECTIONS:
                stats.guard_rejected += 1
                stats.guard_breakdown[outcome.status] = (
                    stats.guard_breakdown.get(outcome.status, 0) + 1
                )
            if outcome.ok:
                stats.usable += 1

            if progress and stats.attempted % 10 == 0:
                progress(
                    f"  {extractor.name}: {stats.attempted} filings, "
                    f"{stats.usable} usable"
                )

    store.conn.commit()
    return stats


def extraction_status(store: Store) -> list[dict]:
    """What each extractor has produced so far."""
    rows = store.conn.execute(
        "SELECT extractor, source_kind, COUNT(*) AS n,"
        " SUM(CASE WHEN relevant = 1 THEN 1 ELSE 0 END) AS relevant,"
        " SUM(CASE WHEN guard_status = 'pass' THEN 1 ELSE 0 END) AS passed,"
        " SUM(CASE WHEN guard_status IN ('ticker_rejected', 'quote_rejected')"
        "   THEN 1 ELSE 0 END) AS rejected"
        " FROM extractions GROUP BY extractor, source_kind"
        " ORDER BY extractor, source_kind"
    ).fetchall()

    return [
        {
            "extractor": row["extractor"],
            "channel": row["source_kind"],
            "rows": row["n"],
            "relevant": row["relevant"] or 0,
            "passed": row["passed"] or 0,
            "guard_rejected": row["rejected"] or 0,
        }
        for row in rows
    ]


def extraction_tickers(store: Store, extractor: str, limit: int = 15) -> list[dict]:
    """The companies an extractor flagged most often."""
    rows = store.conn.execute(
        "SELECT ticker, COUNT(*) AS n FROM extractions"
        " WHERE extractor = ? AND guard_status = 'pass' AND ticker IS NOT NULL"
        " GROUP BY ticker ORDER BY n DESC LIMIT ?",
        (extractor, int(limit)),
    ).fetchall()
    return [{"ticker": row["ticker"], "events": row["n"]} for row in rows]
