"""Backfill the news corpus so the evaluation's train window holds real events.

**Why this exists.** The daily collector asks Google News for `when:1d`, so the
corpus is one day wide per run and it starts on the day the job starts. The
evaluation's news split is frozen at November 2026 (train) and December 2026
(report), and the harness refuses to fit a ranker below 200 measurable train
events. The corpus began in December, so the November train window held 65
headlines and 32 measurable events — and because the window is in the past and
nothing collects history, it could never have reached 200. The channel where
the language model actually does the work was therefore unmeasurable, and the
published result was the filings channel alone.

**How the backfill works.** Google News' `when:` operator widens the window,
but the RSS feed caps each query at 100 items and the collector batches ~25
company names into one OR-query — so a batched query returns 100 items for 25
companies *combined*. Asking **per company** gives each company its own 100
items across the same window. Measured on ten companies, `when:45d` per
company returned ~44 November headlines each, against 65 for the whole corpus.

**What it does not claim.** A backfill is a *sample*, not a complete history:
Google returns its most relevant 100 items per company per window. So the
backfilled headlines are stored with `collection = 'backfill'` and the daily
ones with `collection = 'daily'`, which lets the evaluation report the train
and report windows under **one collection rule** as well as under the mixed
corpus. The split itself is not touched — it was pre-registered before any of
this data existed.

    python scripts/backfill_news.py --when 45d
    python scripts/backfill_news.py --when 45d --limit 10     # a trial run
    python scripts/backfill_news.py --when 45d --report
"""
from __future__ import annotations

import argparse
import sys
import time
from collections import Counter
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))

import requests  # noqa: E402

from catalyst_radar.config import load_settings, load_universe  # noqa: E402
from catalyst_radar.ingest.google_news import build_query, fetch_feed  # noqa: E402
from catalyst_radar.storage import Article, Store  # noqa: E402

COLLECTION = "backfill"


def month_counts(store: Store) -> Counter:
    rows = store.conn.execute(
        "SELECT substr(published_at,1,7) AS m, COUNT(*) FROM articles "
        "GROUP BY m ORDER BY m"
    ).fetchall()
    return Counter({row[0]: row[1] for row in rows})


def collection_counts(store: Store) -> Counter:
    rows = store.conn.execute(
        "SELECT COALESCE(collection,'daily') AS c, COUNT(*) FROM articles GROUP BY c"
    ).fetchall()
    return Counter({row[0]: row[1] for row in rows})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--when", default="45d",
                        help="Google News window: 7d, 14d, 30d, 45d, 60d, 1y.")
    parser.add_argument("--limit", type=int, default=None,
                        help="Only the first N watchlist companies.")
    parser.add_argument("--report", action="store_true",
                        help="Only print what is in the corpus. Makes no requests.")
    parser.add_argument("--json", action="store_true", help="Print the result as JSON.")
    args = parser.parse_args()

    settings = load_settings()
    universe = load_universe(settings.universe_path())
    entries = universe[: args.limit] if args.limit else universe

    with Store(settings.db_path()) as store:
        before_months = month_counts(store)
        before_collections = collection_counts(store)

        if args.report:
            print("=== corpus by month ===")
            for month, count in sorted(before_months.items()):
                print(f"  {month}  {count}")
            print("=== corpus by collection rule ===")
            for name, count in sorted(before_collections.items()):
                print(f"  {name:<12} {count}")
            return 0

        # The run id records the window, so a backfill is traceable in the store.
        run_id = f"backfill-{args.when}"
        store.start_run(run_id)

        session = requests.Session()
        stats = Counter()
        months_seen = Counter()
        errors: list[str] = []
        started = time.monotonic()

        for index, entry in enumerate(entries, start=1):
            terms = [f'"{entry.name}"'] if entry.name else [f'"{entry.ticker}"']
            query = build_query(terms, when=args.when)
            try:
                articles = fetch_feed(query, session, when=args.when)
            except Exception as exc:
                errors.append(f"{entry.ticker}: {str(exc)[:120]}")
                stats["errors"] += 1
                continue

            stats["queries"] += 1
            stats["seen"] += len(articles)
            for raw in articles:
                months_seen[(raw.get("published_at") or "")[:7]] += 1
                article = Article(
                    title=raw["title"],
                    url=raw["url"],
                    domain=raw.get("publisher"),
                    source="google_news",
                    language="english",
                    published_at=raw.get("published_at"),
                    collection=COLLECTION,
                )
                _, status = store.insert_article(article, run_id)
                stats[status] += 1

            if index % 10 == 0 or index == len(entries):
                print(
                    f"  {index:>4}/{len(entries)} companies   seen {stats['seen']:>6}"
                    f"   new {stats['new']:>6}   dupes {stats['near_duplicate'] + stats['exact_duplicate']:>6}"
                    f"   {time.monotonic() - started:.0f}s",
                    flush=True,
                )

        store.finish_run(run_id, articles_new=stats["new"],
                         articles_dupes=stats["near_duplicate"] + stats["exact_duplicate"],
                         filings_new=0,
                         notes=f"google_news when:{args.when} per-company backfill")

        after_months = month_counts(store)
        after_collections = collection_counts(store)

        print()
        print(f"=== backfill (when:{args.when}, {len(entries)} companies, "
              f"{time.monotonic() - started:.0f}s) ===")
        print(f"  queries {stats['queries']}   seen {stats['seen']}   new {stats['new']}"
              f"   near-duplicate {stats['near_duplicate']}   exact-duplicate {stats['exact_duplicate']}"
              f"   filtered {stats['filtered']}   errors {stats['errors']}")
        for error in errors[:5]:
            print(f"  error: {error}")
        print()
        print("=== corpus by month, before -> after ===")
        for month in sorted(set(before_months) | set(after_months)):
            was, now = before_months.get(month, 0), after_months.get(month, 0)
            print(f"  {month}  {was:>6} -> {now:>6}   (+{now - was})")
        print("=== corpus by collection rule ===")
        for name in sorted(set(before_collections) | set(after_collections)):
            was = before_collections.get(name, 0)
            now = after_collections.get(name, 0)
            print(f"  {name:<12} {was:>6} -> {now:>6}")
        print()
        print("=== what the feed returned, by month ===")
        for month, count in sorted(months_seen.items()):
            print(f"  {month}  {count}")

        if args.json:
            import json
            print(json.dumps({
                "when": args.when,
                "companies": len(entries),
                "stats": dict(stats),
                "months": dict(after_months),
                "collections": dict(after_collections),
                "errors": errors[:20],
            }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
