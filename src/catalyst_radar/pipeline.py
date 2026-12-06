"""Daily pipeline orchestration.

One run does, in order:

1. read the versioned watchlist,
2. pull SEC 8-K filings for every watched company (with full history),
3. pull news headlines from GDELT,
4. record what happened in the `runs` table.

Nothing is extracted or scored yet — that is the next stage. What this stage
guarantees is that the corpus exists and keeps growing, because the GDELT
window cannot be reconstructed later.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import requests

from .config import Settings, load_settings, load_universe, universe_as_of
from .entities import fetch_ticker_map
from .ingest.edgar import ingest_edgar
from .ingest.gdelt import ingest_gdelt
from .ingest.google_news import ingest_google_news
from .storage import Store


@dataclass
class RunResult:
    run_id: str
    universe_size: int
    universe_as_of: str
    edgar: dict = field(default_factory=dict)
    gdelt: dict = field(default_factory=dict)
    google_news: dict = field(default_factory=dict)
    counts: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "universe_size": self.universe_size,
            "universe_as_of": self.universe_as_of,
            "edgar": self.edgar,
            "gdelt": self.gdelt,
            "google_news": self.google_news,
            "counts": self.counts,
        }


def run_daily(
    settings: Settings | None = None,
    *,
    limit: int | None = None,
    skip_edgar: bool = False,
    skip_gdelt: bool = False,
    skip_google_news: bool = False,
    sources: list[str] | None = None,
    timespan: str | None = None,
    include_history: bool | None = None,
    verbose: bool = True,
) -> RunResult:
    settings = settings or load_settings()
    universe = load_universe(settings.universe_path())
    as_of = universe_as_of(settings.universe_path())
    sources = sources if sources is not None else settings.raw.get("news_sources", ["google_news"])

    def log(message: str) -> None:
        if verbose:
            print(message, flush=True)

    log(f"Catalyst Radar — daily run")
    log(f"  watchlist : {len(universe)} securities (as-of {as_of or 'unknown'})")
    log(f"  database  : {settings.db_path()}")

    session = requests.Session()
    store = Store(settings.db_path())
    run_id = store.start_run()
    log(f"  run id    : {run_id}")

    result = RunResult(run_id=run_id, universe_size=len(universe), universe_as_of=as_of)

    try:
        if not skip_edgar:
            log("  EDGAR  — pulling 8-K filings")
            ticker_map = fetch_ticker_map(
                url=settings.sec["ticker_map_url"],
                cache_dir=settings.cache_dir(),
                user_agent=settings.user_agent,
                session=session,
            )
            log(f"    SEC ticker map: {len(ticker_map)} registrants")
            result.edgar = ingest_edgar(
                universe, ticker_map, settings, store, run_id,
                session=session, limit=limit, progress=log,
                include_history=include_history,
            )
            log(
                f"    EDGAR: {result.edgar.get('filings_new', 0)} new filings "
                f"across {result.edgar.get('companies', 0)} companies"
            )
            for error in result.edgar.get("errors", [])[:10]:
                log(f"    EDGAR error: {error}")

        if "google_news" in sources and not skip_google_news:
            log("  Google News — pulling headlines")
            result.google_news = ingest_google_news(
                universe, settings, store, run_id,
                session=session, limit=limit, progress=log,
            )
            log(
                f"    Google News: {result.google_news.get('articles_new', 0)} new headlines "
                f"from {result.google_news.get('queries', 0)} queries"
            )
            for error in result.google_news.get("errors", [])[:10]:
                log(f"    Google News error: {error}")

        if "gdelt" in sources and not skip_gdelt:
            log("  GDELT  — pulling news headlines")
            result.gdelt = ingest_gdelt(
                universe, settings, store, run_id,
                session=session, limit=limit, timespan=timespan, progress=log,
            )
            log(
                f"    GDELT: {result.gdelt.get('articles_new', 0)} new headlines, "
                f"{result.gdelt.get('syndicated', 0)} syndicated copies flagged"
            )
            for error in result.gdelt.get("errors", [])[:10]:
                log(f"    GDELT error: {error}")

        result.counts = store.counts()
        articles_new = (
            result.gdelt.get("articles_new", 0)
            + result.google_news.get("articles_new", 0)
        )
        syndicated = (
            result.gdelt.get("syndicated", 0)
            + result.google_news.get("syndicated", 0)
        )
        filtered = (
            result.gdelt.get("filtered", 0)
            + result.google_news.get("filtered", 0)
        )
        store.finish_run(
            run_id,
            articles_new=articles_new,
            articles_dupes=syndicated,
            filings_new=result.edgar.get("filings_new", 0),
            notes=f"universe={len(universe)} as-of={as_of} sources={','.join(sources)}",
            articles_filtered=filtered,
        )
    finally:
        store.close()

    log(f"  totals    : {result.counts}")
    return result
