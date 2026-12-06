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
    collect.add_argument("--no-history", action="store_true",
                         help="Skip the older filing shards. A daily run does "
                              "not need them and they cost hundreds of requests.")
    collect.add_argument("--json", action="store_true", help="Print the result as JSON.")

    report = sub.add_parser("report", help="Render the daily digest.")
    report.add_argument("--out", type=Path, default=None,
                        help="Write to this file instead of stdout.")
    report.add_argument("--limit", type=int, default=25)

    extract = sub.add_parser("extract", help="Run an extractor over the corpus.")
    extract.add_argument("--extractor", default="gemini",
                         help="gemini (extractor A) | hf-local | hf-zero (extractor B)")
    extract.add_argument("--model", default=None,
                         help="Model id, e.g. gemini-3.8-flash.")
    extract.add_argument("--space", default=None,
                         help="Hugging Face Space id, for the hf-zero extractor.")
    extract.add_argument("--channel", default="news",
                         choices=["news", "filing", "both"],
                         help="Which channel to run.")
    extract.add_argument("--limit", type=int, default=None,
                         help="Only look at the first N items.")
    extract.add_argument("--source", action="append", dest="sources", default=None,
                         choices=["google_news", "gdelt"],
                         help="Restrict to one news source. Repeatable.")
    extract.add_argument("--since-days", type=int, default=None,
                         help="Only items published in the last N days.")
    extract.add_argument("--keep-raw", action="store_true",
                         help="Keep the model's raw reply alongside the row.")
    extract.add_argument("--workers", type=int, default=4,
                         help="How many headlines to read at once.")
    extract.add_argument("--json", action="store_true", help="Print the result as JSON.")

    status = sub.add_parser("extract-status",
                            help="Show what each extractor has produced.")
    status.add_argument("--extractor", default=None,
                         help="Limit the ticker breakdown to one extractor.")
    status.add_argument("--json", action="store_true", help="Print the result as JSON.")

    corpus = sub.add_parser("corpus", help="The durable headline corpus.")
    corpus_sub = corpus.add_subparsers(dest="corpus_command", required=True)
    corpus_export = corpus_sub.add_parser(
        "export", help="Append headlines that are not in the corpus file yet.")
    corpus_export.add_argument("--path", type=Path, default=None,
                                help="Corpus file. Defaults to corpus/headlines.jsonl.")
    corpus_import = corpus_sub.add_parser(
        "import", help="Rebuild the headline store from the corpus file.")
    corpus_import.add_argument("--path", type=Path, default=None,
                                help="Corpus file. Defaults to corpus/headlines.jsonl.")

    extractions = sub.add_parser(
        "extractions", help="The durable extraction record.")
    extractions_sub = extractions.add_subparsers(dest="extractions_command", required=True)
    extractions_export = extractions_sub.add_parser(
        "export", help="Append extraction rows that are not in the file yet.")
    extractions_export.add_argument(
        "--path", type=Path, default=None,
        help="Extraction file. Defaults to corpus/extractions.jsonl.")
    extractions_import = extractions_sub.add_parser(
        "import", help="Rebuild the extraction rows from the file.")
    extractions_import.add_argument(
        "--path", type=Path, default=None,
        help="Extraction file. Defaults to corpus/extractions.jsonl.")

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
            include_history=False if args.no_history else None,
        )
        if args.json:
            print(json.dumps(result.as_dict(), indent=2, default=str))
        return 0

    if args.command == "corpus":
        from .corpus import corpus_path, export_corpus, import_corpus

        path = args.path or corpus_path(settings)
        with Store(settings.db_path()) as store:
            if args.corpus_command == "export":
                result = export_corpus(store, path)
            else:
                result = import_corpus(store, path)
        print(json.dumps(result, indent=2, default=str))
        return 0

    if args.command == "extractions":
        from .corpus import export_extractions, extractions_path, import_extractions

        path = args.path or extractions_path(settings)
        with Store(settings.db_path()) as store:
            if args.extractions_command == "export":
                result = export_extractions(store, path)
            else:
                result = import_extractions(store, path)
        print(json.dumps(result, indent=2, default=str))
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

    if args.command == "extract":
        from .extract.providers import build_extractor
        from .extract.runner import extract_filings, extract_news

        kwargs = {}
        if args.model:
            kwargs["model"] = args.model
        if args.space:
            kwargs["space_id"] = args.space
        extractor = build_extractor(args.extractor, **kwargs)

        results: dict = {}
        with Store(settings.db_path()) as store:
            run_id = store.start_run()
            if args.channel in ("news", "both"):
                results["news"] = extract_news(
                    settings, store, extractor,
                    limit=args.limit, sources=args.sources,
                    since_days=args.since_days, run_id=run_id,
                    keep_raw=args.keep_raw, max_workers=args.workers,
                ).as_dict()
            if args.channel in ("filing", "both"):
                results["filing"] = extract_filings(
                    settings, store, extractor,
                    limit=args.limit, since_days=args.since_days or 7,
                    run_id=run_id, keep_raw=args.keep_raw,
                    max_workers=max(1, args.workers // 2),
                ).as_dict()
            store.finish_run(
                run_id, articles_new=0, articles_dupes=0, filings_new=0,
                notes=f"extract {extractor.name} channel={args.channel}",
            )

        if args.json:
            print(json.dumps(results, indent=2, default=str))
        else:
            for channel, stats in results.items():
                print(f"{channel}: {stats['extractor']}")
                print(f"  attempted      : {stats['attempted']}")
                print(f"  relevant       : {stats['relevant']}")
                print(f"  usable         : {stats['usable']}")
                print(f"  guard rejected : {stats['guard_rejected']} {stats['guard_breakdown']}")
                print(f"  unusable reply : {stats['invalid']}")
                print(f"  errors         : {stats['errors']}")
                print(f"  tokens         : {stats['prompt_tokens']} in / "
                      f"{stats['output_tokens']} out / {stats['thought_tokens']} thinking")
        return 0

    if args.command == "extract-status":
        from .extract.runner import extraction_status, extraction_tickers

        with Store(settings.db_path()) as store:
            rows = extraction_status(store)
            if args.json:
                print(json.dumps(rows, indent=2, default=str))
                return 0
            if not rows:
                print("No extractions yet. Run: catalyst-radar extract")
                return 0
            print(f"{'extractor':<32} {'channel':<8} {'rows':>7} {'relevant':>9} "
                  f"{'usable':>7} {'rejected':>9}")
            for row in rows:
                print(f"{row['extractor']:<32} {row['channel']:<8} {row['rows']:>7} "
                      f"{row['relevant']:>9} {row['passed']:>7} {row['guard_rejected']:>9}")
            if args.extractor:
                print(f"\nMost flagged by {args.extractor}:")
                for row in extraction_tickers(store, args.extractor):
                    print(f"  {row['ticker']:<8} {row['events']}")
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
