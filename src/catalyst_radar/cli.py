"""Command line interface.

    catalyst-radar collect            # run a collection
    catalyst-radar report             # render the digest
    catalyst-radar counts             # show what is in the store
    catalyst-radar universe           # show the watchlist
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import load_settings, load_universe, universe_as_of
from .pipeline import run_daily
from .report import render_digest
from .storage import Store


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="catalyst-radar",
        description="News and SEC filing events for the S&P 100.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    collect = sub.add_parser("collect", help="Run the daily collection.")
    collect.add_argument("--limit", type=int, default=None,
                         help="Only process the first N watchlist entries.")
    collect.add_argument("--skip-edgar", action="store_true")
    collect.add_argument("--skip-gdelt", action="store_true")
    collect.add_argument("--skip-google-news", action="store_true")
    collect.add_argument("--source", action="append", dest="sources", default=None,
                         choices=["google_news", "gdelt"],
                         help="Restrict to one news source. Repeatable.")
    collect.add_argument("--timespan", default=None,
                         help="GDELT window, e.g. 24h, 7d, 3m.")
    collect.add_argument("--json", action="store_true", help="Print the result as JSON.")

    report = sub.add_parser("report", help="Render the daily digest.")
    report.add_argument("--out", type=Path, default=None,
                        help="Write to this file instead of stdout.")
    report.add_argument("--limit", type=int, default=25)

    sub.add_parser("counts", help="Show what is in the store.")

    universe = sub.add_parser("universe", help="Show the watchlist.")
    universe.add_argument("--limit", type=int, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = load_settings()

    if args.command == "collect":
        result = run_daily(
            settings,
            limit=args.limit,
            skip_edgar=args.skip_edgar,
            skip_gdelt=args.skip_gdelt,
            skip_google_news=args.skip_google_news,
            sources=args.sources,
            timespan=args.timespan,
        )
        if args.json:
            print(json.dumps(result.as_dict(), indent=2, default=str))
        return 0

    if args.command == "report":
        with Store(settings.db_path()) as store:
            text = render_digest(store, limit=args.limit)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
            print(f"wrote {args.out}")
        else:
            print(text)
        return 0

    if args.command == "counts":
        with Store(settings.db_path()) as store:
            for key, value in store.counts().items():
                print(f"{key:>20}: {value}")
        return 0

    if args.command == "universe":
        entries = load_universe(settings.universe_path())
        print(f"# {len(entries)} securities, as-of {universe_as_of(settings.universe_path())}")
        for entry in entries[: args.limit] if args.limit else entries:
            print(f"{entry.ticker}\t{entry.name}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
