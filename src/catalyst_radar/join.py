"""Joining events to prices.

This is where the pipeline becomes a backtest: every event the extractor
flagged gets a measured return, and the benchmark's return over the same
window, so the question "did the stock it flagged actually move?" has an
answer somebody can check.

**The entry rule is the decision that matters.** A headline published at
10:00 on a trading day is tradable at that day's close; a headline published
at 22:00, or on a Sunday, is not. So the entry is chosen from the
publication timestamp, not from the date alone:

| Published | Entry |
|---|---|
| before 16:00 ET, on a trading day | that day's close |
| at or after 16:00 ET | the next trading day's close |
| on a weekend or holiday | the next trading day's close |
| a filing (no time known) | the next trading day's close |

The `same` and `next` variants are available for comparison, because the
honest answer depends on how the entry rule is chosen, and a backtest that
only reports the flattering rule is not a measurement.

**Two channels, two event sets.** The news channel's events are the ones
the extractor flagged. The filings channel's events come from the SEC's own
item codes — deterministic, available back to 1994, and measurable today
rather than in three months' time.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from .config import Settings
from .prices import PriceBar, PriceSeries
from .storage import EventReturn, Store

MARKET_TZ = ZoneInfo("America/New_York")

# The hour after which a headline is treated as "known tomorrow".
CLOSE_HOUR = 16

# The filing event types worth measuring. "other" is left out: it is a
# catch-all — Regulation FD, shareholder votes, other events — and it is two
# thirds of the corpus.
MATERIAL_EVENT_TYPES = ("earnings", "mna", "management", "regulatory")

# The filings channel is classified by the SEC's own item codes, so its
# extractor name is not a model but the rule that produced the event.
FILINGS_EXTRACTOR = "sec:item-codes"


def closed_bars(store: Store, ticker: str) -> list[PriceBar]:
    """The stored bars for a ticker, without today's unfinished session.

    The market is open for part of every trading day, and the price source
    publishes the day's bar as it goes. Measuring an exit against a partial
    bar would make the result depend on what time you happened to run.
    """
    today = datetime.now(MARKET_TZ).strftime("%Y-%m-%d")
    return [bar for bar in store.price_bars(ticker) if bar.date < today]


@dataclass
class JoinStats:
    events: int = 0
    measured: int = 0
    unmatched: int = 0
    no_price: int = 0
    missing_publish_time: int = 0
    horizons: tuple = ()
    channel: str = "news"

    def as_dict(self) -> dict:
        return {
            "channel": self.channel,
            "events": self.events,
            "measured": self.measured,
            "unmatched": self.unmatched,
            "no_price": self.no_price,
            "missing_publish_time": self.missing_publish_time,
            "horizons": list(self.horizons),
        }


def publication_et(stamp: str | None) -> tuple[str | None, str | None]:
    """The `(date, HH:MM)` of a publication timestamp, in Eastern time.

    The feed stamps in UTC, so a headline published at 02:07 UTC is the
    previous evening in New York — and the previous evening is what the stock
    market saw.
    """
    if not stamp:
        return None, None
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None, None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    local = moment.astimezone(MARKET_TZ)
    return local.strftime("%Y-%m-%d"), local.strftime("%H:%M")


def entry_rule(event_date: str, event_time: str | None, source_kind: str) -> str:
    """Which entry the event gets — `same` or `next`."""
    if source_kind == "filing" or not event_time:
        # No time is known for a filing, so the conservative reading stands.
        return "next"
    return "same" if event_time < f"{CLOSE_HOUR:02d}:00" else "next"


def event_rows(store: Store, extractor: str | None = None, limit: int | None = None):
    """The flagged events, with the moment each was published."""
    sql = (
        "SELECT e.id AS extraction_id, e.source_kind, e.source_id, e.extractor,"
        " e.ticker, e.event_type, e.direction, e.confidence, e.summary,"
        " a.published_at, a.first_seen_at, a.title, f.filing_date"
        " FROM extractions e"
        " LEFT JOIN articles a ON a.id = e.source_id AND e.source_kind = 'news'"
        " LEFT JOIN filings f ON f.id = e.source_id AND e.source_kind = 'filing'"
        " WHERE e.relevant = 1 AND e.guard_status = 'pass' AND e.ticker IS NOT NULL"
    )
    params: list = []
    if extractor:
        sql += " AND e.extractor = ?"
        params.append(extractor)
    sql += " ORDER BY COALESCE(a.published_at, f.filing_date) DESC"
    if limit:
        sql += " LIMIT ?"
        params.append(int(limit))
    return store.conn.execute(sql, params).fetchall()


def filing_event_rows(store: Store, event_types=MATERIAL_EVENT_TYPES, limit: int | None = None):
    """The filings that carry a material event, read straight from the item codes."""
    placeholders = ",".join("?" for _ in event_types)
    sql = (
        "SELECT id, ticker, cik, form, filing_date, items, event_type, source_url"
        f" FROM filings WHERE event_type IN ({placeholders}) AND ticker IS NOT NULL"
    )
    params = list(event_types)
    sql += " ORDER BY filing_date DESC, id DESC"
    if limit:
        sql += " LIMIT ?"
        params.append(int(limit))
    return store.conn.execute(sql, params).fetchall()


def _measure(store, events, stats: JoinStats, horizons, benchmark: str, progress=None) -> None:
    """Measure a list of events against the prices.

    Each event is `(source kind, source id, extractor, ticker, date, entry)`.
    """
    series_cache: dict[str, PriceSeries] = {}

    def series_for(ticker: str) -> PriceSeries:
        if ticker not in series_cache:
            series_cache[ticker] = PriceSeries(closed_bars(store, ticker))
        return series_cache[ticker]

    benchmark_series = series_for(benchmark)

    for source_kind, source_id, extractor, ticker, event_date, rule in events:
        series = series_for(ticker)
        if not len(series):
            stats.no_price += 1
            continue

        for horizon in horizons:
            measured = series.forward_return(event_date, horizon, entry=rule)
            if measured is None:
                stats.unmatched += 1
                continue

            bench_ret = None
            entry_close = benchmark_series.close_on(measured["entry_date"])
            exit_close = benchmark_series.close_on(measured["exit_date"])
            if entry_close and exit_close:
                bench_ret = exit_close / entry_close - 1.0

            store.upsert_event_return(
                EventReturn(
                    source_kind=source_kind,
                    source_id=source_id,
                    extractor=extractor,
                    event_date=event_date,
                    horizon=horizon,
                    ticker=ticker,
                    entry_date=measured["entry_date"],
                    entry_close=measured["entry_close"],
                    exit_date=measured["exit_date"],
                    exit_close=measured["exit_close"],
                    ret=measured["return"],
                    benchmark=benchmark,
                    benchmark_ret=bench_ret,
                ),
                commit=False,
            )
            stats.measured += 1

        if progress and stats.measured % 100 == 0:
            progress(f"  measured {stats.measured} event-returns")

    store.conn.commit()


def join_events(
    settings: Settings,
    store: Store,
    *,
    extractor: str | None = None,
    horizons: tuple[int, ...] = (1, 5),
    benchmark: str = "SPY",
    limit: int | None = None,
    progress=None,
) -> JoinStats:
    """Measure what each flagged stock did after its event."""
    stats = JoinStats(horizons=horizons, channel="news")
    rows = event_rows(store, extractor=extractor, limit=limit)
    stats.events = len(rows)

    events = []
    for row in rows:
        if row["source_kind"] == "news":
            event_date, event_time = publication_et(row["published_at"] or row["first_seen_at"])
        else:
            event_date, event_time = row["filing_date"], None
        if not event_date:
            stats.missing_publish_time += 1
            continue
        rule = entry_rule(event_date, event_time, row["source_kind"])
        events.append(
            (row["source_kind"], row["source_id"], row["extractor"],
             row["ticker"], event_date, rule)
        )

    _measure(store, events, stats, horizons, benchmark, progress)
    return stats


def join_filings(
    settings: Settings,
    store: Store,
    *,
    horizons: tuple[int, ...] = (1, 5),
    benchmark: str = "SPY",
    event_types=MATERIAL_EVENT_TYPES,
    limit: int | None = None,
    progress=None,
) -> JoinStats:
    """Measure what each stock did after a material filing."""
    stats = JoinStats(horizons=horizons, channel="filing")
    rows = filing_event_rows(store, event_types=event_types, limit=limit)
    stats.events = len(rows)

    events = [
        ("filing", row["id"], FILINGS_EXTRACTOR, row["ticker"], row["filing_date"], "next")
        for row in rows
    ]

    _measure(store, events, stats, horizons, benchmark, progress)
    return stats
