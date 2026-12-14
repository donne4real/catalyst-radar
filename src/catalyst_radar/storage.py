"""SQLite store for articles, filings and run bookkeeping.

The database is the system's memory: the collector appends to it daily, and the
evaluation harness later replays it. Nothing is deleted, so the backtest window
only ever grows.
"""
from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .storage_schema import SCHEMA

from .dedupe import (
    is_market_data_widget,
    is_near_duplicate,
    significant_tokens,
    title_hash,
    token_signature,
)
from .prices import PriceBar

# SQLite caps the number of parameters one statement may bind. The default
# limit has been 999 for most of SQLite's life and is higher in newer
# versions; 500 is safely under both, so a long list of keys is split.
_MAX_BINDINGS = 500


def _chunks(items: list, size: int):
    """Split a list into pieces of at most `size`."""
    for start in range(0, len(items), size):
        yield items[start:start + size]


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Article:
    title: str
    url: str
    domain: str | None = None
    source: str = "gdelt"
    language: str | None = None
    source_country: str | None = None
    published_at: str | None = None
    collection: str = "daily"


@dataclass
class Filing:
    accession_number: str
    cik: str
    form: str
    filing_date: str
    ticker: str | None = None
    accepted_at: str | None = None
    items: str | None = None
    event_type: str | None = None
    primary_document: str | None = None
    source_url: str | None = None


@dataclass
class ExtractionRecord:
    """One extractor's answer about one source."""

    source_kind: str          # "news" or "filing"
    source_id: int            # the article id or the filing id
    extractor: str            # e.g. "gemini:gemini-3.8-flash"
    relevant: bool = False
    ticker: str | None = None
    company: str | None = None
    event_type: str | None = None
    direction: str | None = None
    confidence: float | None = None
    quoted_sentence: str | None = None
    summary: str | None = None
    guard_status: str = "pass"
    guard_reason: str | None = None
    raw_response: str | None = None
    run_id: str | None = None
    is_recap: bool = False
    materiality: str | None = None
    surprise: str | None = None
    time_horizon: str | None = None


# A failed attempt is not an answer. It is kept — the failure rate is worth
# measuring — but it does not stop the item from being tried again.
ERROR_STATUSES = ("error", "invalid_json", "invalid_schema")


@dataclass
class EventReturn:
    """What one stock did after one event."""

    source_kind: str          # "news" or "filing"
    source_id: int
    extractor: str
    event_date: str           # the day the event was published
    horizon: int              # trading days after the entry
    ticker: str | None = None
    entry_date: str | None = None
    entry_close: float | None = None
    exit_date: str | None = None
    exit_close: float | None = None
    ret: float | None = None
    benchmark: str | None = None
    benchmark_ret: float | None = None


@dataclass
class InsiderTrade:
    """One SEC Form 4 open-market purchase (`transactionCode == 'P'`)."""

    accession_number: str
    cik: str
    ticker: str
    filing_date: str
    trade_date: str
    insider_name: str
    insider_title: str = ""
    is_officer: bool = False
    is_director: bool = False
    shares: float = 0.0
    price: float = 0.0
    value_usd: float = 0.0
    source_url: str | None = None


@dataclass
class SecSignal:
    """A structural SEC filing signal (Schedule 13D activist or S-3/424B5 dilution)."""

    accession_number: str
    cik: str
    ticker: str
    form: str
    signal_kind: str          # "activist_13d" | "dilution_offering"
    filing_date: str
    source_url: str | None = None
    summary: str | None = None


class Store:
    def __init__(self, path: Path, near_duplicate_window_days: int = 7):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.commit()
        self._near_window_days = near_duplicate_window_days
        self._recent: list[tuple[int, str]] = []
        self._recent_loaded = False

    def _migrate(self) -> None:
        """Add columns introduced after a database was first created."""
        wanted = {
            "runs": {
                "articles_filtered": "INTEGER DEFAULT 0",
            },
            "articles": {
                "collection": "TEXT DEFAULT 'daily'",
            },
            "extractions": {
                "is_recap": "INTEGER DEFAULT 0",
                "materiality": "TEXT",
                "surprise": "TEXT",
                "time_horizon": "TEXT",
            },
            "paper_trades": {
                "cap_tier": "TEXT DEFAULT 'mega'",
                "sector": "TEXT DEFAULT 'Other'",
                "signal_source": "TEXT DEFAULT 'news'",
            },
        }
        for table, columns in wanted.items():
            existing = {
                row["name"] for row in self.conn.execute(f"PRAGMA table_info({table})")
            }
            for name, decl in columns.items():
                if name not in existing:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ---------------------------------------------------------------- runs

    def start_run(self, run_id: str | None = None) -> str:
        run_id = run_id or f"run-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:6]}"
        self.conn.execute(
            "INSERT OR REPLACE INTO runs (run_id, started_at) VALUES (?, ?)",
            (run_id, utcnow()),
        )
        self.conn.commit()
        return run_id

    def finish_run(self, run_id: str, articles_new: int, articles_dupes: int,
                   filings_new: int, notes: str = "", articles_filtered: int = 0) -> None:
        self.conn.execute(
            "UPDATE runs SET finished_at=?, articles_new=?, articles_dupes=?, filings_new=?,"
            " notes=?, articles_filtered=? WHERE run_id=?",
            (utcnow(), articles_new, articles_dupes, filings_new, notes,
             articles_filtered, run_id),
        )
        self.conn.commit()

    # ------------------------------------------------------------ articles

    def _load_recent(self) -> None:
        if self._recent_loaded:
            return
        cutoff = (datetime.now(timezone.utc) - timedelta(days=self._near_window_days)).isoformat()
        rows = self.conn.execute(
            "SELECT id, tokens FROM articles WHERE first_seen_at >= ? AND tokens IS NOT NULL AND tokens != ''",
            (cutoff,),
        ).fetchall()
        self._recent = [(r["id"], r["tokens"]) for r in rows]
        self._recent_loaded = True

    def insert_article(self, article: Article, run_id: str) -> tuple[int, str]:
        """Insert an article.

        Returns `(row_id, status)` where status is one of
        `new`, `exact_duplicate`, `near_duplicate`, `filtered`.

        Exact duplicates are skipped by the UNIQUE index on `title_hash`.
        Syndicated copies — the same story from another outlet, worded
        differently — are stored but flagged with `duplicate_of`, so they never
        inflate an event count.

        Generated market-data pages (options chains, quote widgets) are not
        news at all and are dropped before they reach the table.
        """
        if is_market_data_widget(article.title):
            return 0, "filtered"

        self._load_recent()
        th = title_hash(article.title)
        tokens = " ".join(significant_tokens(article.title))

        existing = self.conn.execute(
            "SELECT id FROM articles WHERE title_hash = ?", (th,)
        ).fetchone()
        if existing:
            return existing["id"], "exact_duplicate"

        duplicate_of = None
        if tokens:
            for row_id, other_tokens in self._recent:
                if is_near_duplicate(tokens, other_tokens):
                    duplicate_of = row_id
                    break

        cur = self.conn.execute(
            "INSERT INTO articles (title_hash, token_signature, tokens, title, url, domain, source,"
            " language, source_country, published_at, first_seen_at, duplicate_of, run_id,"
            " collection) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                th,
                token_signature(article.title),
                tokens,
                article.title,
                article.url,
                article.domain,
                article.source,
                article.language,
                article.source_country,
                article.published_at,
                utcnow(),
                duplicate_of,
                run_id,
                article.collection or "daily",
            ),
        )
        row_id = int(cur.lastrowid)
        if tokens:
            self._recent.append((row_id, tokens))
        status = "near_duplicate" if duplicate_of else "new"
        return row_id, status

    # ------------------------------------------------------------- filings

    def insert_filing(self, filing: Filing, run_id: str) -> tuple[int, bool]:
        """Insert a filing. Returns `(row_id, is_new)`."""
        existing = self.conn.execute(
            "SELECT id FROM filings WHERE accession_number = ?", (filing.accession_number,)
        ).fetchone()
        if existing:
            return existing["id"], False
        cur = self.conn.execute(
            "INSERT INTO filings (accession_number, cik, ticker, form, filing_date, accepted_at,"
            " items, event_type, primary_document, source_url, first_seen_at, run_id)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                filing.accession_number,
                filing.cik,
                filing.ticker,
                filing.form,
                filing.filing_date,
                filing.accepted_at,
                filing.items,
                filing.event_type,
                filing.primary_document,
                filing.source_url,
                utcnow(),
                run_id,
            ),
        )
        return int(cur.lastrowid), True

    # ----------------------------------------------------------- extractions

    def insert_extraction(self, record: ExtractionRecord, commit: bool = True) -> tuple[int, bool]:
        """Store one extractor's answer. Returns `(row_id, is_new)`.

        One row per (source, extractor). The first *answer* stands, so the
        ablation compares the first run of each extractor rather than the last
        one to finish. A failed attempt is replaced by the next real answer.

        `commit=False` lets a bulk import write many rows and commit once.
        """
        existing = self.conn.execute(
            "SELECT id, guard_status FROM extractions"
            " WHERE source_kind=? AND source_id=? AND extractor=?",
            (record.source_kind, record.source_id, record.extractor),
        ).fetchone()
        if existing and existing["guard_status"] not in ERROR_STATUSES:
            return existing["id"], False

        values = (
            record.run_id,
            1 if record.relevant else 0,
            record.ticker,
            record.company,
            record.event_type,
            record.direction,
            record.confidence,
            record.quoted_sentence,
            record.summary,
            record.guard_status,
            record.guard_reason,
            record.raw_response,
            utcnow(),
            1 if record.is_recap else 0,
            record.materiality,
            record.surprise,
            record.time_horizon,
        )

        if existing:
            self.conn.execute(
                "UPDATE extractions SET run_id=?, relevant=?, ticker=?, company=?,"
                " event_type=?, direction=?, confidence=?, quoted_sentence=?, summary=?,"
                " guard_status=?, guard_reason=?, raw_response=?, created_at=?,"
                " is_recap=?, materiality=?, surprise=?, time_horizon=?"
                " WHERE id=?",
                values + (existing["id"],),
            )
            if commit:
                self.conn.commit()
            return existing["id"], True

        cur = self.conn.execute(
            "INSERT INTO extractions (source_kind, source_id, extractor, run_id, relevant,"
            " ticker, company, event_type, direction, confidence, quoted_sentence, summary,"
            " guard_status, guard_reason, raw_response, created_at,"
            " is_recap, materiality, surprise, time_horizon)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (record.source_kind, record.source_id, record.extractor) + values,
        )
        if commit:
            self.conn.commit()
        return int(cur.lastrowid), True

    def pending_articles(
        self,
        extractor: str,
        limit: int | None = None,
        sources: list[str] | None = None,
        since_days: int | None = None,
        article_keys: list[str] | None = None,
    ) -> list[sqlite3.Row]:
        """Articles this extractor has not looked at yet.

        Syndicated copies are skipped: they are the same story told by another
        outlet, and paying for a second reading of it buys nothing.

        `article_keys` restricts the run to a fixed set of articles, given by
        their title hash. That is how the two extractors are put on the same
        sources: the second one reads exactly the headlines the first one
        read, and nothing else.

        A long list of keys is split into chunks rather than put in one `IN`
        clause: SQLite has a cap on the number of parameters a statement may
        bind, and a sample of a few thousand headlines would exceed it.
        """
        sql = (
            "SELECT a.* FROM articles a"
            " LEFT JOIN extractions e ON e.source_kind = 'news' AND e.source_id = a.id"
            "   AND e.extractor = ?"
            "   AND e.guard_status NOT IN ('error', 'invalid_json', 'invalid_schema')"
            " WHERE e.id IS NULL AND a.duplicate_of IS NULL"
        )
        params: list = [extractor]
        if sources:
            sql += f" AND a.source IN ({','.join('?' for _ in sources)})"
            params.extend(sources)
        if since_days:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=int(since_days))).isoformat()
            sql += " AND (a.published_at IS NULL OR a.published_at >= ?)"
            params.append(cutoff)

        order = (
            " ORDER BY CASE WHEN a.collection = 'wire' THEN 0 ELSE 1 END,"
            " COALESCE(a.published_at, a.first_seen_at) DESC, a.id DESC"
        )

        if article_keys:
            rows: list[sqlite3.Row] = []
            for chunk in _chunks(list(article_keys), _MAX_BINDINGS):
                chunk_sql = (
                    "SELECT a.* FROM articles a"
                    " LEFT JOIN extractions e ON e.source_kind = 'news' AND e.source_id = a.id"
                    "   AND e.extractor = ?"
                    "   AND e.guard_status NOT IN ('error', 'invalid_json', 'invalid_schema')"
                    " WHERE e.id IS NULL AND a.duplicate_of IS NULL"
                    f" AND a.title_hash IN ({','.join('?' for _ in chunk)})"
                    + order
                )
                rows.extend(self.conn.execute(chunk_sql, [extractor, *chunk]).fetchall())
            rows.sort(key=lambda row: (row["published_at"] or row["first_seen_at"] or "", row["id"]),
                      reverse=True)
            if limit:
                rows = rows[: int(limit)]
            return rows

        sql += order
        if limit:
            sql += " LIMIT ?"
            params.append(int(limit))
        return self.conn.execute(sql, params).fetchall()

    def pending_filings(
        self,
        extractor: str,
        limit: int | None = None,
        since_days: int | None = None,
    ) -> list[sqlite3.Row]:
        """Filings this extractor has not looked at yet."""
        sql = (
            "SELECT f.* FROM filings f"
            " LEFT JOIN extractions e ON e.source_kind = 'filing' AND e.source_id = f.id"
            "   AND e.extractor = ?"
            "   AND e.guard_status NOT IN ('error', 'invalid_json', 'invalid_schema')"
            " WHERE e.id IS NULL"
        )
        params: list = [extractor]
        if since_days:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=int(since_days))).isoformat()
            sql += " AND f.filing_date >= ?"
            params.append(cutoff)
        sql += " ORDER BY f.filing_date DESC, f.id DESC"
        if limit:
            sql += " LIMIT ?"
            params.append(int(limit))
        return self.conn.execute(sql, params).fetchall()

    # -------------------------------------------------------------- reads

    def read_articles(self, extractor: str) -> list[tuple[str, str]]:
        """The headlines one extractor has read, as `(title_hash, title)`.

        Only the articles it produced an answer for count: a row that ended
        in an error is not a reading. This is the pool the shared sample is
        drawn from, so both extractors answer the same sources.
        """
        rows = self.conn.execute(
            "SELECT a.title_hash, a.title FROM articles a"
            " JOIN extractions e ON e.source_kind = 'news' AND e.source_id = a.id"
            " WHERE e.extractor = ?"
            "   AND e.guard_status NOT IN ('error', 'invalid_json', 'invalid_schema')"
            "   AND a.duplicate_of IS NULL"
            " ORDER BY a.title_hash",
            (extractor,),
        ).fetchall()
        return [(row["title_hash"], row["title"]) for row in rows]

    def upsert_prices(self, ticker: str, bars) -> int:
        """Store daily bars for one ticker. Returns the number of rows written."""
        rows = [
            (ticker, bar.date, bar.open, bar.high, bar.low, bar.close, bar.volume)
            for bar in bars
        ]
        if not rows:
            return 0
        self.conn.executemany(
            "INSERT OR REPLACE INTO prices (ticker, date, open, high, low, close, volume)"
            " VALUES (?,?,?,?,?,?,?)",
            rows,
        )
        self.conn.commit()
        return len(rows)

    def price_bars(self, ticker: str, start: str | None = None,
                   end: str | None = None) -> list["PriceBar"]:
        """The stored bars for one ticker, oldest first."""
        sql = "SELECT date, open, high, low, close, volume FROM prices WHERE ticker = ?"
        params: list = [ticker]
        if start:
            sql += " AND date >= ?"
            params.append(start)
        if end:
            sql += " AND date <= ?"
            params.append(end)
        sql += " ORDER BY date"
        return [
            PriceBar(
                date=row["date"],
                open=row["open"],
                high=row["high"],
                low=row["low"],
                close=row["close"],
                volume=row["volume"],
            )
            for row in self.conn.execute(sql, params)
        ]

    def price_tickers(self) -> list[str]:
        return [
            row["ticker"]
            for row in self.conn.execute(
                "SELECT DISTINCT ticker FROM prices ORDER BY ticker"
            )
        ]

    def price_span(self, ticker: str) -> tuple[str | None, str | None]:
        """The first and last trading day stored for a ticker."""
        row = self.conn.execute(
            "SELECT MIN(date) AS first, MAX(date) AS last FROM prices WHERE ticker = ?",
            (ticker,),
        ).fetchone()
        return (row["first"], row["last"]) if row else (None, None)

    def upsert_event_return(self, record: "EventReturn", commit: bool = True) -> tuple[int, bool]:
        """Store one event's measured return. Returns `(row_id, is_new)`.

        `commit=False` lets a bulk join write many rows and commit once —
        a commit per row means a disk flush per row, and the filings channel
        measures tens of thousands of events at a time.
        """
        existing = self.conn.execute(
            "SELECT id FROM event_returns WHERE source_kind=? AND source_id=?"
            " AND extractor=? AND horizon=?",
            (record.source_kind, record.source_id, record.extractor, record.horizon),
        ).fetchone()
        if existing:
            return existing["id"], False
        cur = self.conn.execute(
            "INSERT INTO event_returns (source_kind, source_id, extractor, ticker, event_date,"
            " horizon, entry_date, entry_close, exit_date, exit_close, ret, benchmark,"
            " benchmark_ret, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                record.source_kind,
                record.source_id,
                record.extractor,
                record.ticker,
                record.event_date,
                record.horizon,
                record.entry_date,
                record.entry_close,
                record.exit_date,
                record.exit_close,
                record.ret,
                record.benchmark,
                record.benchmark_ret,
                utcnow(),
            ),
        )
        if commit:
            self.conn.commit()
        return int(cur.lastrowid), True

    def event_returns(self, extractor: str | None = None, horizon: int | None = None,
                      ticker: str | None = None) -> list[sqlite3.Row]:
        sql = "SELECT * FROM event_returns WHERE 1=1"
        params: list = []
        if extractor:
            sql += " AND extractor = ?"
            params.append(extractor)
        if horizon:
            sql += " AND horizon = ?"
            params.append(horizon)
        if ticker:
            sql += " AND ticker = ?"
            params.append(ticker)
        sql += " ORDER BY event_date, ticker"
        return self.conn.execute(sql, params).fetchall()

    # ------------------------------------------------- insider & SEC signals

    def insert_insider_trade(
        self, trade: InsiderTrade, run_id: str | None = None, commit: bool = True
    ) -> tuple[int, bool]:
        """Store a Form 4 open-market purchase. Returns `(row_id, is_new)`."""
        existing = self.conn.execute(
            "SELECT id FROM insider_trades"
            " WHERE accession_number=? AND insider_name=? AND trade_date=?",
            (trade.accession_number, trade.insider_name, trade.trade_date),
        ).fetchone()
        if existing:
            return existing["id"], False
        cur = self.conn.execute(
            "INSERT INTO insider_trades (accession_number, cik, ticker, filing_date,"
            " trade_date, insider_name, insider_title, is_officer, is_director,"
            " shares, price, value_usd, source_url, first_seen_at, run_id)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                trade.accession_number,
                trade.cik,
                trade.ticker,
                trade.filing_date,
                trade.trade_date,
                trade.insider_name,
                trade.insider_title,
                1 if trade.is_officer else 0,
                1 if trade.is_director else 0,
                trade.shares,
                trade.price,
                trade.value_usd,
                trade.source_url,
                utcnow(),
                run_id,
            ),
        )
        if commit:
            self.conn.commit()
        return int(cur.lastrowid), True

    def insert_sec_signal(
        self, signal: SecSignal, run_id: str | None = None, commit: bool = True
    ) -> tuple[int, bool]:
        """Store a Schedule 13D or dilution filing signal. Returns `(row_id, is_new)`."""
        existing = self.conn.execute(
            "SELECT id FROM sec_signals WHERE accession_number=?",
            (signal.accession_number,),
        ).fetchone()
        if existing:
            return existing["id"], False
        cur = self.conn.execute(
            "INSERT INTO sec_signals (accession_number, cik, ticker, form, signal_kind,"
            " filing_date, source_url, summary, first_seen_at, run_id)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                signal.accession_number,
                signal.cik,
                signal.ticker,
                signal.form,
                signal.signal_kind,
                signal.filing_date,
                signal.source_url,
                signal.summary,
                utcnow(),
                run_id,
            ),
        )
        if commit:
            self.conn.commit()
        return int(cur.lastrowid), True

    # -------------------------------------------------------------- reads

    def counts(self) -> dict:
        def one(sql: str) -> int:
            return int(self.conn.execute(sql).fetchone()[0])

        return {
            "articles": one("SELECT COUNT(*) FROM articles"),
            "articles_unique": one("SELECT COUNT(*) FROM articles WHERE duplicate_of IS NULL"),
            "articles_syndicated": one("SELECT COUNT(*) FROM articles WHERE duplicate_of IS NOT NULL"),
            "filings": one("SELECT COUNT(*) FROM filings"),
            "runs": one("SELECT COUNT(*) FROM runs"),
            "extractions": one("SELECT COUNT(*) FROM extractions"),
            "extractions_passed": one(
                "SELECT COUNT(*) FROM extractions WHERE guard_status = 'pass'"
            ),
            "prices": one("SELECT COUNT(*) FROM prices"),
            "event_returns": one("SELECT COUNT(*) FROM event_returns"),
            "insider_trades": one("SELECT COUNT(*) FROM insider_trades"),
            "sec_signals": one("SELECT COUNT(*) FROM sec_signals"),
            "paper_trades": one("SELECT COUNT(*) FROM paper_trades"),
        }

    def recent_filings(self, limit: int = 50) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM filings ORDER BY filing_date DESC, id DESC LIMIT ?", (limit,)
        ).fetchall()

    def recent_articles(self, limit: int = 50) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM articles WHERE duplicate_of IS NULL ORDER BY published_at DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
