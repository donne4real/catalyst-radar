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
from datetime import datetime
from pathlib import Path

from .config import load_settings, load_universe, universe_as_of
from .jsonio import dump_json, write_json
from .pipeline import run_daily
from .report import render_digest, report_events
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
    report.add_argument("--since-days", type=int, default=1,
                        help="How many days of events to cover. 0 for everything.")
    report.add_argument("--horizon", type=int, default=1,
                        help="Which measured horizon to show: 1 day, 5 days.")
    report.add_argument("--live-quotes", action="store_true",
                        help="Fetch live pre-market/intraday quotes for Action Board tickers.")
    report.add_argument("--json", action="store_true",
                        help="Print the events as JSON, for the dashboard.")

    board = sub.add_parser("board", help="Show the Morning Action Board (clustered setups + OHLCV context).")
    board.add_argument("--since-days", type=int, default=2,
                       help="How many days of events to cluster. 0 for everything.")
    board.add_argument("--max-actionable", type=int, default=5,
                       help="Maximum actionable long setups to surface.")
    board.add_argument("--live-quotes", action="store_true",
                       help="Fetch live pre-market/intraday quotes for shortlisted tickers.")
    board.add_argument("--deep-brief", action="store_true",
                       help="Run Stage-2 Gemini Deep Catalyst Brief on shortlisted setups only.")
    board.add_argument("--brief-model", default=None,
                       help="Model for Stage-2 Deep Catalyst Brief (default: gemini-3.8-flash).")
    board.add_argument("--min-price", type=float, default=3.0,
                       help="Minimum share price floor (default: $3.00).")
    board.add_argument("--min-dollar-vol", type=float, default=2_000_000.0,
                       help="Minimum 20d avg dollar volume floor (default: $2M).")
    board.add_argument("--min-market-cap", type=float, default=150_000_000.0,
                       help="Minimum market cap floor when known (default: $150M).")
    board.add_argument("--json", action="store_true",
                       help="Print the Action Board as JSON.")

    discover = sub.add_parser(
        "discover",
        help="Market-wide event-first discovery (SEC EFTS 8-K/Form 4/13D/dilution firehose + primary wire RSS).",
    )
    discover.add_argument("--since-days", type=int, default=2,
                          help="Lookback window in days for the SEC firehose (default: 2).")
    discover.add_argument("--max-pages", type=int, default=3,
                          help="Max EFTS pages (100 hits/page) per SEC stream (default: 3).")
    discover.add_argument("--max-form4", type=int, default=80,
                          help="Max Form 4 XML documents to parse per run (default: 80).")
    discover.add_argument("--skip-sec", action="store_true",
                          help="Skip the SEC EDGAR market-wide firehose.")
    discover.add_argument("--skip-wires", action="store_true",
                          help="Skip primary press-release RSS wires (GlobeNewswire + FDA).")
    discover.add_argument("--json", action="store_true",
                          help="Print discovery stats as JSON.")

    notify_cmd = sub.add_parser(
        "notify",
        help="Send morning mobile push alert (ntfy.sh / Telegram / Discord) when actionable setups or holdings risks appear.",
    )
    notify_cmd.add_argument("--board", type=Path, default=Path("site/data/board.json"),
                            help="Path to published board.json (default: site/data/board.json).")
    notify_cmd.add_argument("--site-url", default="https://radar.leyesapps.com",
                            help="Dashboard URL linked in the push notification.")
    notify_cmd.add_argument("--force", action="store_true",
                            help="Send even on quiet mornings with 0 actionable setups.")
    notify_cmd.add_argument("--dry-run", action="store_true",
                            help="Print formatted notification without sending.")
    notify_cmd.add_argument("--failure", action="store_true",
                            help="Send an urgent workflow-failure alert instead of a board summary.")
    notify_cmd.add_argument("--workflow", default="Daily collection",
                            help="Workflow name reported in --failure alerts.")
    notify_cmd.add_argument("--run-url", default="https://github.com/donne4real/catalyst-radar/actions",
                            help="GitHub Actions run URL linked in --failure alerts.")
    notify_cmd.add_argument("--reason", default="Pipeline step failed — dashboard data may be stale.",
                            help="Failure message body for --failure alerts.")
    notify_cmd.add_argument("--json", action="store_true",
                            help="Print notification result as JSON.")

    sec_sig = sub.add_parser(
        "sec-signals",
        help="SEC Form 4 insider buys, Schedule 13D activists, and S-3/424B5 dilution alerts.",
    )
    sec_sig_sub = sec_sig.add_subparsers(dest="sec_signals_command", required=True)
    sec_collect = sec_sig_sub.add_parser("collect", help="Ingest recent Form 4, 13D, and dilution filings.")
    sec_collect.add_argument("--since-days", type=int, default=14,
                             help="How many days of SEC signals to check.")
    sec_collect.add_argument("--limit", type=int, default=None,
                             help="Only process the first N watchlist entries.")
    sec_collect.add_argument("--json", action="store_true")
    sec_export = sec_sig_sub.add_parser("export", help="Export Form 4 & SEC signals to corpus/sec_signals.jsonl.")
    sec_export.add_argument("--path", type=Path, default=None)
    sec_import = sec_sig_sub.add_parser("import", help="Import Form 4 & SEC signals from corpus/sec_signals.jsonl.")
    sec_import.add_argument("--path", type=Path, default=None)

    paper = sub.add_parser(
        "paper",
        help="Simulated paper-trade ledger (next-open entry, 1.5x ATR stop, 2:1 target, 10 bps slippage).",
    )
    paper_sub = paper.add_subparsers(dest="paper_command", required=True)
    paper_rec = paper_sub.add_parser("record", help="Record today's Action Board actionable longs.")
    paper_rec.add_argument("--since-days", type=int, default=2)
    paper_sub.add_parser("mark", help="Mark open/pending paper trades against subsequent OHLC bars.")
    paper_rep = paper_sub.add_parser("replay", help="Zero-lookahead replay of Action Board setups over recent days.")
    paper_rep.add_argument("--days", type=int, default=30)
    paper_rep.add_argument("--horizon", type=int, default=5)
    paper_sum = paper_sub.add_parser("summary", help="Print paper-trade ledger metrics.")
    paper_sum.add_argument("--json", action="store_true")
    paper_exp = paper_sub.add_parser("export", help="Export paper trades to corpus/paper_trades.jsonl.")
    paper_exp.add_argument("--path", type=Path, default=None)
    paper_imp = paper_sub.add_parser("import", help="Import paper trades from corpus/paper_trades.jsonl.")
    paper_imp.add_argument("--path", type=Path, default=None)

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
    extract.add_argument("--sample", type=Path, default=None,
                         help="A sample file: read only the headlines listed in it.")
    extract.add_argument("--keep-raw", action="store_true",
                         help="Keep the model's raw reply alongside the row.")
    extract.add_argument("--workers", type=int, default=4,
                         help="How many headlines to read at once.")
    extract.add_argument("--triage", action="store_true",
                         help="Run deterministic upstream pre-LLM triage (skip SEO churn/recaps/listicles).")
    extract.add_argument("--market-wide", action="store_true",
                         help="Accept any valid US exchange ticker from SEC company_tickers.json.")
    extract.add_argument("--json", action="store_true", help="Print the result as JSON.")

    sample = sub.add_parser(
        "sample", help="Draw the shared sample of headlines both extractors read.")
    sample.add_argument("--extractor", default=None,
                        help="Whose reading to draw from. Defaults to the busiest one.")
    sample.add_argument("--size", type=int, default=300,
                        help="How many headlines to draw.")
    sample.add_argument("--seed", type=int, default=20261207,
                        help="The draw's seed. The same seed gives the same sample.")
    sample.add_argument("--out", type=Path, default=None,
                        help="Write the sample here instead of stdout.")
    sample.add_argument("--json", action="store_true", help="Print the result as JSON.")

    score_labels = sub.add_parser(
        "score-labels", help="Score one extractor against the hand-labelled sample.")
    score_labels.add_argument("--extractor", default=None,
                              help="Which extractor. Defaults to the busiest one.")
    score_labels.add_argument("--labels", type=Path, default=None,
                              help="The hand-labelled sample. JSONL, one object per line.")
    score_labels.add_argument("--channel", default="news",
                              choices=["news", "filing", "both"],
                              help="Which channel to score.")
    score_labels.add_argument("--out", type=Path, default=None,
                              help="Write the report to this file instead of stdout.")
    score_labels.add_argument("--json-out", type=Path, default=None,
                              help="Write the report as JSON to this file.")

    status = sub.add_parser("extract-status",
                            help="Show what each extractor has produced.")
    status.add_argument("--extractor", default=None,
                         help="Limit the ticker breakdown to one extractor.")
    status.add_argument("--json", action="store_true", help="Print the result as JSON.")

    ablate = sub.add_parser(
        "ablate", help="Compare two extractors on the sources they both read.")
    ablate.add_argument("--extractor-a", default=None,
                        help="Extractor A's name. Defaults to the busiest one.")
    ablate.add_argument("--extractor-b", default=None,
                        help="Extractor B's name. Defaults to the next busiest one.")
    ablate.add_argument("--channel", default="news",
                        choices=["news", "filing", "both"],
                        help="Which channel to compare.")
    ablate.add_argument("--labels", type=Path, default=None,
                        help="The hand-labelled sample. JSONL, one object per line.")
    ablate.add_argument("--out", type=Path, default=None,
                        help="Write the report to this file instead of stdout.")
    ablate.add_argument("--json-out", type=Path, default=None,
                        help="Write the report as JSON to this file.")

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

    prices = sub.add_parser("prices", help="Daily price bars and the forward-return join.")
    prices_sub = prices.add_subparsers(dest="prices_command", required=True)
    fetch = prices_sub.add_parser("fetch", help="Fetch and store daily bars.")
    fetch.add_argument("--ticker", action="append", dest="tickers", default=None,
                       help="A ticker to fetch. Repeatable.")
    fetch.add_argument("--all", action="store_true",
                       help="Every watchlist ticker, plus the benchmarks.")
    fetch.add_argument("--active", action="store_true",
                       help="On-demand fetch ONLY for active catalyst tickers + SPY + config/my_watchlist.txt.")
    fetch.add_argument("--since-days", type=int, default=3,
                       help="Lookback window for --active catalyst tickers (default: 3).")
    fetch.add_argument("--limit", type=int, default=None,
                       help="Only fetch the first N tickers.")
    fetch.add_argument("--recent", action="store_true",
                       help="Only the last --days days. The daily job's window.")
    fetch.add_argument("--days", type=int, default=45,
                       help="How many days back a --recent fetch reaches.")
    fetch.add_argument("--auto", action="store_true",
                       help="Reach back as far as the corpus does, plus a margin. "
                            "The daily job's window: every event it might "
                            "measure has to have prices behind it.")
    show = prices_sub.add_parser("show", help="Show the stored bars for one ticker.")
    show.add_argument("ticker")
    show.add_argument("--days", type=int, default=10)
    join = prices_sub.add_parser(
        "join", help="Measure what each flagged stock did after its event.")
    join.add_argument("--channel", default="news", choices=["news", "filing"],
                      help="news = the extractor's events; filing = the SEC's item codes.")
    join.add_argument("--extractor", default=None,
                      help="Limit the join to one extractor.")
    join.add_argument("--horizons", default="1,5",
                      help="Trading-day horizons, e.g. 1,5,20.")
    join.add_argument("--benchmark", default="SPY")
    join.add_argument("--limit", type=int, default=None)
    join.add_argument("--json", action="store_true")

    returns = sub.add_parser("returns", help="The durable record of measured returns.")
    returns_sub = returns.add_subparsers(dest="returns_command", required=True)
    returns_export = returns_sub.add_parser(
        "export", help="Append measured returns that are not in the file yet.")
    returns_export.add_argument("--path", type=Path, default=None,
                                 help="Returns file. Defaults to corpus/returns.jsonl.")
    returns_import = returns_sub.add_parser(
        "import", help="Rebuild the measured returns from the file.")
    returns_import.add_argument("--path", type=Path, default=None,
                                 help="Returns file. Defaults to corpus/returns.jsonl.")

    evaluate = sub.add_parser(
        "eval", help="Measure the ranking against the baselines on a held-out window.")
    evaluate.add_argument("--channel", default="filing", choices=["news", "filing", "both"],
                          help="news = the extractor's events; filing = the SEC's item codes.")
    features = sub.add_parser(
        "features",
        help="Decompose the learned ranker feature by feature, on the train window only.")
    features.add_argument("--channel", default="filing", choices=["news", "filing", "both"],
                          help="news = the extractor's events; filing = the SEC's item codes.")
    features.add_argument("--horizon", default="1",
                          help="Trading-day horizons to decompose over, e.g. 1 or 1,5.")
    features.add_argument("--extractor", default=None,
                          help="Limit the news channel to one extractor.")
    features.add_argument("--collection", default=None,
                          choices=["daily", "backfill"],
                          help="Restrict the news channel to one collection rule.")
    features.add_argument("--top-fraction", type=float, default=0.1,
                          help="What share of each day's candidates is taken.")
    features.add_argument("--band", type=float, default=0.003,
                          help="The noise band. A move inside it is not a call.")
    features.add_argument("--out", type=Path, default=None,
                          help="Write the decomposition to this file instead of stdout.")
    features.add_argument("--json-out", type=Path, default=None,
                          help="Write the decomposition as JSON to this file, for the dashboard.")

    publish = sub.add_parser(
        "publish", help="Write the dashboard's data files.")
    publish.add_argument("--out", type=Path, default=Path("site/data"),
                         help="Directory to write the data files into.")
    publish.add_argument("--limit", type=int, default=60,
                         help="How many events to publish.")
    publish.add_argument("--since-days", type=int, default=2,
                         help="How many days of events to publish.")
    publish.add_argument("--horizon", type=int, default=1,
                         help="Which measured horizon to publish: 1 day, 5 days.")
    publish.add_argument("--labels", type=Path, default=None,
                         help="The hand-labelled sample to score the extraction "
                              "against. No labels, no extraction-quality file.")
    publish.add_argument("--live-quotes", action="store_true",
                         help="Fetch live pre-market/intraday quotes for Action Board tickers.")
    publish.add_argument("--max-actionable", type=int, default=5,
                         help="Maximum actionable long setups to surface (default: 5; use 8 for market-wide).")
    publish.add_argument("--deep-brief", action="store_true",
                         help="Run Stage-2 Gemini Deep Catalyst Brief on shortlisted setups only.")
    publish.add_argument("--brief-model", default=None,
                         help="Model for Stage-2 Deep Catalyst Brief (default: gemini-3.8-flash).")

    evaluate.add_argument("--horizon", default="1",
                          help="Trading-day horizons to measure over, e.g. 1 or 1,5.")
    evaluate.add_argument("--extractor", default=None,
                          help="Limit the news channel to one extractor.")
    evaluate.add_argument("--top-fraction", type=float, default=0.1,
                          help="What share of each day's candidates is taken.")
    evaluate.add_argument("--band", type=float, default=0.003,
                          help="The noise band. A move inside it is not a call.")
    evaluate.add_argument("--draws", type=int, default=200,
                          help="How many random baskets B0 is averaged over.")
    evaluate.add_argument("--out", type=Path, default=None,
                          help="Write the results to this file instead of stdout.")
    evaluate.add_argument("--json-out", type=Path, default=None,
                          help="Write the results as JSON to this file, for the dashboard.")
    evaluate.add_argument("--collection", default=None,
                          choices=["daily", "backfill"],
                          help="Restrict the news channel to one collection rule. "
                               "'backfill' measures the train and report windows "
                               "under the same rule, which is the honest version.")
    evaluate.add_argument("--json", action="store_true",
                          help="Print the results as JSON as well.")

    sub.add_parser("counts", help="Show what is in the store.")

    universe = sub.add_parser("universe", help="Show the watchlist.")
    universe.add_argument("--limit", type=int, default=None)
    return parser


def _extractor_names(store: Store, channel: str) -> list[str]:
    """The extractors that have rows in this channel, busiest first.

    The ablation needs two of them, and the two busiest are the two that
    have actually been run.
    """
    rows = store.conn.execute(
        "SELECT extractor, COUNT(*) AS rows FROM extractions WHERE source_kind = ?"
        " GROUP BY extractor ORDER BY rows DESC, extractor",
        (channel,),
    ).fetchall()
    return [row["extractor"] for row in rows]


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

    if args.command == "board":
        from .brief import enrich_board_with_briefs
        from .market import LiquidityFloor
        from .report import _render_action_board
        from .setups import build_action_board

        since = args.since_days or None
        floor = LiquidityFloor(
            min_price=args.min_price,
            min_avg_dollar_vol=args.min_dollar_vol,
            min_market_cap=args.min_market_cap,
        )
        with Store(settings.db_path()) as store:
            payload = build_action_board(
                store,
                since_days=since,
                max_actionable=args.max_actionable,
                fetch_quotes=args.live_quotes,
                liquidity_floor=floor,
            )
            if args.deep_brief:
                enrich_board_with_briefs(
                    payload,
                    model=args.brief_model,
                    cache_dir=settings.cache_dir(),
                )
        if args.json:
            print(dump_json(payload), end="")
        else:
            print("\n".join(_render_action_board(payload)))
        return 0

    if args.command == "discover":
        import requests
        from .entities import fetch_ticker_map
        from .ingest.sec_firehose import collect_market_wide_sec
        from .ingest.wires import collect_wire_feeds

        session = requests.Session()
        ticker_map = fetch_ticker_map(
            url=settings.sec["ticker_map_url"],
            cache_dir=settings.cache_dir(),
            user_agent=settings.user_agent,
            session=session,
        )
        out: dict = {}
        with Store(settings.db_path()) as store:
            run_id = store.start_run()
            if not args.skip_sec:
                out["sec_firehose"] = collect_market_wide_sec(
                    settings,
                    store,
                    since_days=args.since_days,
                    max_pages=args.max_pages,
                    max_form4_xml=args.max_form4,
                    ticker_map=ticker_map,
                    session=session,
                    run_id=run_id,
                ).as_dict()
            if not args.skip_wires:
                out["wires"] = collect_wire_feeds(
                    settings,
                    store,
                    ticker_map=ticker_map,
                    session=session,
                    run_id=run_id,
                ).as_dict()
            store.finish_run(
                run_id,
                articles_new=out.get("wires", {}).get("inserted", 0),
                articles_dupes=out.get("wires", {}).get("duplicates", 0),
                filings_new=out.get("sec_firehose", {}).get("filings_8k_inserted", 0),
                notes="discover market-wide",
            )
        if args.json:
            print(json.dumps(out, indent=2, default=str))
        else:
            sf = out.get("sec_firehose") or {}
            wr = out.get("wires") or {}
            print(
                f"Discovery: {sf.get('filings_8k_inserted', 0)} 8-Ks, "
                f"{sf.get('insider_trades_inserted', 0)} Form 4 buys, "
                f"{sf.get('activist_13d_inserted', 0)} 13Ds, "
                f"{sf.get('dilution_alerts_inserted', 0)} dilution alerts, "
                f"{wr.get('inserted', 0)} wire releases ({sf.get('discovered_count', 0)} SEC tickers)"
            )
        return 0

    if args.command == "notify":
        from .notify import format_board_alert, send_board_notifications, send_failure_alert

        if args.failure:
            res = send_failure_alert(
                workflow=args.workflow,
                run_url=args.run_url,
                reason=args.reason,
                site_url=args.site_url,
            )
            if args.json:
                print(json.dumps(res.as_dict(), indent=2))
            else:
                print(f"Failure alert: sent={res.sent} reason={res.reason} channels={res.channels}")
            return 0

        board_path = args.board if args.board.is_absolute() else settings.root / args.board
        if not board_path.exists():
            print(f"board file not found: {board_path}", file=sys.stderr)
            return 1
        board_data = json.loads(board_path.read_text(encoding="utf-8"))
        if args.dry_run:
            title, body = format_board_alert(board_data, site_url=args.site_url)
            print(f"=== {title} ===\n{body}")
            return 0
        res = send_board_notifications(
            board_data, site_url=args.site_url, force=args.force
        )
        if args.json:
            print(json.dumps(res.as_dict(), indent=2))
        else:
            print(f"Notify: sent={res.sent} reason={res.reason} channels={res.channels}")
        return 0

    if args.command == "sec-signals":
        from .corpus import export_sec_signals, import_sec_signals, sec_signals_path

        if args.sec_signals_command == "collect":
            import requests
            from .entities import fetch_ticker_map
            from .ingest.edgar_signals import ingest_edgar_signals

            universe = load_universe(settings.universe_path())
            session = requests.Session()
            ticker_map = fetch_ticker_map(
                url=settings.sec["ticker_map_url"],
                cache_dir=settings.cache_dir(),
                user_agent=settings.user_agent,
                session=session,
            )
            with Store(settings.db_path()) as store:
                run_id = store.start_run()
                stats = ingest_edgar_signals(
                    universe,
                    ticker_map,
                    settings,
                    store,
                    run_id,
                    since_days=args.since_days,
                    session=session,
                    limit=args.limit,
                    progress=None if args.json else print,
                )
            if args.json:
                print(json.dumps(stats, indent=2, default=str))
            else:
                print(
                    f"SEC signals: {stats['companies']} companies, "
                    f"{stats['insider_buys_new']} new Form 4 buys, "
                    f"{stats['activist_13d_new']} new 13D, "
                    f"{stats['dilution_new']} new dilution filings"
                )
            return 0

        path = args.path or sec_signals_path(settings)
        with Store(settings.db_path()) as store:
            if args.sec_signals_command == "export":
                result = export_sec_signals(store, path)
            else:
                result = import_sec_signals(store, path)
        print(json.dumps(result, indent=2, default=str))
        return 0

    if args.command == "paper":
        from .paper import (
            export_paper_trades,
            import_paper_trades,
            mark_paper_trades,
            paper_ledger_payload,
            record_board_trades,
            replay_paper_trades,
        )
        from .setups import build_action_board

        default_path = settings.root / "corpus" / "paper_trades.jsonl"
        with Store(settings.db_path()) as store:
            if args.paper_command == "record":
                board = build_action_board(store, since_days=args.since_days)
                res = record_board_trades(store, board)
                print(json.dumps(res, indent=2))
            elif args.paper_command == "mark":
                res = mark_paper_trades(store)
                print(json.dumps(res, indent=2))
            elif args.paper_command == "replay":
                res = replay_paper_trades(store, max_days=args.days, horizon_days=args.horizon)
                print(json.dumps(res, indent=2))
            elif args.paper_command == "summary":
                payload = paper_ledger_payload(store)
                if args.json:
                    print(dump_json(payload), end="")
                else:
                    s = payload["summary"]
                    print(
                        f"Paper Trades: {s['closed_trades']} closed, {s['open_trades']} open | "
                        f"Win rate: {s['win_rate']} | Avg net excess: {s['avg_net_excess_bps']} bps | "
                        f"Avg R: {s['avg_r_multiple']} | Targets: {s['target_hits']} / Stops: {s['stop_hits']}"
                    )
            elif args.paper_command == "export":
                res = export_paper_trades(store, args.path or default_path)
                print(json.dumps(res, indent=2))
            elif args.paper_command == "import":
                res = import_paper_trades(store, args.path or default_path)
                print(json.dumps(res, indent=2))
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
            if args.json:
                print(json.dumps(report_events(store, args.limit,
                                               args.since_days or None,
                                               args.horizon),
                                 indent=2, default=str))
                return 0
            text = render_digest(store, limit=args.limit,
                                 since_days=args.since_days or None,
                                 horizon=args.horizon,
                                 fetch_quotes=args.live_quotes)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
            print(f"wrote {args.out}")
        else:
            print(text)
        return 0

    if args.command == "eval":
        from .eval.report import evaluation_payload, render as render_evaluation, render_all
        from .eval.runner import run_evaluation

        channels = ["filing", "news"] if args.channel == "both" else [args.channel]
        horizons = []
        for part in str(args.horizon).split(","):
            part = part.strip()
            if part:
                horizons.append(int(part))
        if not horizons:
            horizons = [1]

        results = []
        with Store(settings.db_path()) as store:
            for channel in channels:
                for horizon in horizons:
                    results.append(
                        run_evaluation(
                            store,
                            channel=channel,
                            horizon=horizon,
                            extractor=args.extractor,
                            top_fraction=args.top_fraction,
                            band=args.band,
                            draws=args.draws,
                            collection=args.collection,
                        )
                    )
                    # The news channel's train window was backfilled and its
                    # report window was not, so it is measured a second time
                    # under one collection rule. Both are published: the
                    # one-rule measurement is the honest one, the wider one
                    # has more in it.
                    if channel == "news" and args.collection is None:
                        results.append(
                            run_evaluation(
                                store,
                                channel=channel,
                                horizon=horizon,
                                extractor=args.extractor,
                                top_fraction=args.top_fraction,
                                band=args.band,
                                draws=args.draws,
                                collection="backfill",
                            )
                        )
        text = render_all(results) if len(results) > 1 else render_evaluation(results[0])

        if args.json or args.json_out:
            payload = evaluation_payload(results)
            if args.json_out:
                write_json(args.json_out, payload)
                print(f"wrote {args.json_out}")
            if args.json:
                print(dump_json(payload), end="")
            # The document people read is written whether or not the JSON was
            # asked for. It used to be skipped whenever `--json-out` was
            # given, and the weekly job passes both — so `results.md` was
            # never regenerated by the job that produces it, and the numbers
            # a reader saw in the repository were months behind the numbers
            # on the dashboard.
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(text, encoding="utf-8")
                print(f"wrote {args.out}")
            return 0

        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
            print(f"wrote {args.out}")
        else:
            print(text)
        return 0

    if args.command == "features":
        from .eval.decompose import (
            channel_report,
            decomposition_payload,
            render_all as render_features,
        )

        channels = ["filing", "news"] if args.channel == "both" else [args.channel]
        horizons = []
        for part in str(args.horizon).split(","):
            part = part.strip()
            if part:
                horizons.append(int(part))
        if not horizons:
            horizons = [1]

        reports = []
        with Store(settings.db_path()) as store:
            for channel in channels:
                for horizon in horizons:
                    print(f"{channel} {horizon}-day:")
                    reports.append(
                        channel_report(
                            store,
                            channel=channel,
                            horizon=horizon,
                            extractor=args.extractor,
                            collection=args.collection,
                            top_fraction=args.top_fraction,
                            band=args.band,
                            progress=print,
                        )
                    )

        text = render_features(reports)
        if args.json_out:
            write_json(args.json_out, decomposition_payload(reports))
            print(f"wrote {args.json_out}")
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
            print(f"wrote {args.out}")
        else:
            print(text)
        return 0

    if args.command == "publish":
        from .corpus import corpus_path
        from .publish import publish as publish_data

        labels = args.labels
        if labels is None:
            candidate = settings.root / "labels" / "labelled.jsonl"
            labels = candidate if candidate.exists() else None

        with Store(settings.db_path()) as store:
            result = publish_data(
                store,
                args.out,
                since_days=args.since_days,
                limit=args.limit,
                horizon=args.horizon,
                corpus_path=corpus_path(settings),
                labels_path=labels,
                fetch_quotes=args.live_quotes,
                max_actionable=args.max_actionable,
                deep_brief=args.deep_brief,
                brief_model=args.brief_model,
                cache_dir=settings.cache_dir(),
            )
        print(dump_json(result), end="")
        behind = result.get("store_behind_corpus") or 0
        if behind:
            print(
                f"Warning: the store is {behind} headlines behind the corpus file. "
                "Run `catalyst-radar corpus import` before publishing, or the "
                "dashboard will under-count what has been collected."
            )
        return 0

    if args.command == "extract":
        from .extract.providers import build_extractor
        from .extract.runner import extract_filings, extract_news
        from .eval.sample import read_sample_keys

        kwargs = {}
        if args.model:
            kwargs["model"] = args.model
        if args.space:
            kwargs["space_id"] = args.space
        extractor = build_extractor(args.extractor, **kwargs)

        article_keys = read_sample_keys(args.sample) if args.sample else None
        if args.sample and not article_keys:
            print(
                f"Warning: {args.sample} has no headlines in it — nothing to read.",
                file=sys.stderr,
            )
            return 1

        extra_tickers: set[str] | None = None
        ticker_titles: dict[str, str] | None = None
        if args.market_wide:
            from .entities import fetch_ticker_map

            tmap = fetch_ticker_map(
                url=settings.sec["ticker_map_url"],
                cache_dir=settings.cache_dir(),
                user_agent=settings.user_agent,
            )
            extra_tickers = set(tmap.tickers)
            ticker_titles = {sym: (tmap.title_for(sym) or sym) for sym in tmap.tickers}

        results: dict = {}
        with Store(settings.db_path()) as store:
            run_id = store.start_run()
            if args.channel in ("news", "both"):
                results["news"] = extract_news(
                    settings, store, extractor,
                    limit=args.limit, sources=args.sources,
                    since_days=args.since_days, run_id=run_id,
                    article_keys=article_keys,
                    keep_raw=args.keep_raw, max_workers=args.workers,
                    pre_triage=args.triage,
                    extra_tickers=extra_tickers,
                    ticker_titles=ticker_titles,
                ).as_dict()
            if args.channel in ("filing", "both"):
                results["filing"] = extract_filings(
                    settings, store, extractor,
                    limit=args.limit, since_days=args.since_days or 7,
                    run_id=run_id, keep_raw=args.keep_raw,
                    max_workers=max(1, args.workers // 2),
                    extra_tickers=extra_tickers,
                    ticker_titles=ticker_titles,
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

    if args.command == "sample":
        from .eval.sample import draw_sample, write_sample

        with Store(settings.db_path()) as store:
            names = _extractor_names(store, "news")
            extractor = args.extractor or (names[0] if names else None)
            if not extractor:
                print("No extractor has read any headlines yet.", file=sys.stderr)
                return 1
            read = store.read_articles(extractor)
            titles = dict(read)
            rows = draw_sample(
                list(titles), args.size, args.seed, titles=titles
            )

        if args.out:
            written = write_sample(args.out, rows)
            print(f"wrote {written} headlines to {args.out}")
        elif args.json:
            print(json.dumps({
                "extractor": extractor,
                "seed": args.seed,
                "size": len(rows),
                "pool": len(read),
                "sample": [{"title_hash": k, "title": t} for k, t in rows],
            }, indent=2))
        else:
            for key, title in rows:
                print(f"{key}\t{title}")
        return 0

    if args.command == "score-labels":
        from .eval.ablation import (
            load_labels,
            precision_recall,
            render_label_score,
        )

        labels = load_labels(args.labels) if args.labels else {}
        if not labels:
            print(
                "No hand-labelled sample was given, so there is nothing to score "
                "against. Pass --labels <file>.",
                file=sys.stderr,
            )
            return 1

        channels = ["news", "filing"] if args.channel == "both" else [args.channel]
        reports = {}
        with Store(settings.db_path()) as store:
            for channel in channels:
                names = _extractor_names(store, channel)
                extractor = args.extractor or (names[0] if names else None)
                if not extractor:
                    reports[channel] = {
                        "channel": channel,
                        "note": f"no extractor has rows in the {channel} channel",
                    }
                    continue
                reports[channel] = {
                    "channel": channel,
                    "extractor": extractor,
                    "labelled": precision_recall(store, extractor, labels, channel),
                }

        if args.channel == "both":
            payload = {"channels": reports}
            text = "\n\n".join(
                render_label_score(report) if "note" not in report
                else f"# Catalyst Radar — labelled score ({channel})\n\n{report['note']}.\n"
                for channel, report in reports.items()
            )
        else:
            payload = reports[args.channel]
            text = (
                render_label_score(payload) if "note" not in payload
                else f"{payload['note']}.\n"
            )

        if args.json_out:
            write_json(args.json_out, payload)
            print(f"wrote {args.json_out}")
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
            print(f"wrote {args.out}")
        else:
            print(text, end="")
        return 0

    if args.command == "ablate":
        from .eval.ablation import ablation_report, load_labels, render_ablation

        channels = ["news", "filing"] if args.channel == "both" else [args.channel]

        with Store(settings.db_path()) as store:
            labels = load_labels(args.labels) if args.labels else {}
            reports = {}
            for channel in channels:
                names = _extractor_names(store, channel)
                a = args.extractor_a or (names[0] if names else None)
                b = args.extractor_b or (names[1] if len(names) > 1 else None)
                if not a or not b:
                    reports[channel] = {
                        "channel": channel,
                        "note": (
                            "only one extractor has rows in this channel — the ablation "
                            "needs two"
                        ),
                    }
                    continue
                reports[channel] = ablation_report(
                    store, a, b, channel=channel, labels=labels
                )

        if args.channel == "both":
            payload = {"channels": reports}
            text = "\n\n".join(
                render_ablation(report) if "note" not in report
                else f"# Catalyst Radar — extraction ablation ({channel})\n\n"
                     f"{report['note']}.\n"
                for channel, report in reports.items()
            )
        else:
            payload = reports[args.channel]
            text = (
                render_ablation(payload) if "note" not in payload
                else f"{payload['note']}.\n"
            )

        if args.json_out:
            write_json(args.json_out, payload)
            print(f"wrote {args.json_out}")
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
            print(f"wrote {args.out}")
        else:
            print(text, end="")
        return 0

    if args.command == "prices":
        if args.prices_command == "fetch":
            import requests
            from .prices import BENCHMARKS, fetch_bars

            if args.active:
                from .config import load_my_watchlist
                from .market import active_catalyst_tickers

                my_wl = [e.ticker for e in load_my_watchlist(settings.my_watchlist_path())]
                with Store(settings.db_path()) as store:
                    tickers = active_catalyst_tickers(
                        store, since_days=args.since_days, extra_tickers=my_wl
                    )
            elif args.all:
                from .config import load_combined_universe

                universe = load_combined_universe(settings, include_my_watchlist=True)
                tickers = [entry.ticker for entry in universe] + list(BENCHMARKS)
            else:
                tickers = args.tickers or []
            if args.limit:
                tickers = tickers[: args.limit]
            if not tickers:
                print("Give --ticker TICKER (repeatable), --active, or --all.")
                return 1

            session = requests.Session()
            written = 0
            failures: list[str] = []
            start_date = None
            if args.auto:
                from datetime import timedelta

                with Store(settings.db_path()) as store:
                    row = store.conn.execute(
                        "SELECT MIN(published_at) FROM articles WHERE published_at IS NOT NULL"
                    ).fetchone()
                oldest = (row[0] or "")[:10]
                # Ensure at least ~120 calendar days (~80 trading days) so 50-SMA,
                # ATR-14, and 20-day RVOL always compute on a fresh CI runner.
                min_tech_start = (datetime.now() - timedelta(days=120)).strftime("%Y-%m-%d")
                if oldest:
                    corpus_start = (
                        datetime.strptime(oldest, "%Y-%m-%d") - timedelta(days=10)
                    ).strftime("%Y-%m-%d")
                    start_date = min(corpus_start, min_tech_start)
                else:
                    start_date = min_tech_start
            elif args.recent:
                from datetime import timedelta

                start_date = (
                    datetime.now() - timedelta(days=args.days)
                ).strftime("%Y-%m-%d")
            with Store(settings.db_path()) as store:
                for ticker in tickers:
                    try:
                        bars = fetch_bars(
                            ticker, session=session, cache_dir=settings.cache_dir(),
                            start_date=start_date,
                        )
                    except Exception as exc:
                        failures.append(f"{ticker}: {exc}")
                        continue
                    if not bars:
                        failures.append(f"{ticker}: no bars returned")
                        continue
                    written += store.upsert_prices(ticker, bars)
                    print(f"  {ticker:<8} {len(bars)} bars")
            print(f"stored {written} bars")
            for failure in failures:
                print(f"  FAILED {failure}")
            return 0 if not failures else 1

        if args.prices_command == "show":
            with Store(settings.db_path()) as store:
                first, last = store.price_span(args.ticker)
                bars = store.price_bars(args.ticker)[-args.days :]
                if not bars:
                    print(f"no bars stored for {args.ticker}")
                    return 1
                print(f"{args.ticker}: {first} -> {last}")
                for bar in bars:
                    print(f"  {bar.date}  close={bar.close}  volume={bar.volume}")
            return 0

        if args.prices_command == "join":
            from .join import join_events, join_filings

            horizons = tuple(
                int(part) for part in args.horizons.split(",") if part.strip()
            )
            with Store(settings.db_path()) as store:
                if args.channel == "filing":
                    stats = join_filings(
                        settings, store, horizons=horizons,
                        benchmark=args.benchmark, limit=args.limit,
                    )
                else:
                    stats = join_events(
                        settings, store,
                        extractor=args.extractor, horizons=horizons,
                        benchmark=args.benchmark, limit=args.limit,
                    )
                if args.json:
                    print(json.dumps(stats.as_dict(), indent=2, default=str))
                else:
                    print(f"channel        : {stats.channel}")
                    print(f"events         : {stats.events}")
                    print(f"measured       : {stats.measured}")
                    print(f"no price       : {stats.no_price}")
                    print(f"unmatched      : {stats.unmatched}")
                    print(f"no publish date: {stats.missing_publish_time}")
            return 0

    if args.command == "returns":
        from .corpus import export_returns, import_returns, returns_path

        path = args.path or returns_path(settings)
        with Store(settings.db_path()) as store:
            if args.returns_command == "export":
                result = export_returns(store, path)
            else:
                result = import_returns(store, path)
        print(json.dumps(result, indent=2, default=str))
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
