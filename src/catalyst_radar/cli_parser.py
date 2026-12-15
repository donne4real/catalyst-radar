"""Command line interface.

    catalyst-radar collect            # run a collection
    catalyst-radar report             # render the digest
    catalyst-radar counts             # show what is in the store
    catalyst-radar universe           # show the watchlist
"""
from __future__ import annotations

import argparse
from pathlib import Path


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
    notify_cmd.add_argument("--weekly-recap", action="store_true",
                            help="Send a weekly recap of closed paper trades instead of a board summary.")
    notify_cmd.add_argument("--paper", type=Path, default=Path("site/data/paper.json"),
                            help="Path to published paper.json (default: site/data/paper.json).")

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
    corpus_compact = corpus_sub.add_parser(
        "compact", help="Remove exact duplicate lines from a corpus JSONL file.")
    corpus_compact.add_argument("--path", type=Path, default=None,
                                help="Corpus file. Defaults to corpus/headlines.jsonl.")
    corpus_compact.add_argument("--all", action="store_true",
                                help="Compact every corpus/*.jsonl file.")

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


