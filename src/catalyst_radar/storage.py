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

from .dedupe import (
    is_market_data_widget,
    is_near_duplicate,
    significant_tokens,
    title_hash,
    token_signature,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id              INTEGER PRIMARY KEY,
    title_hash      TEXT NOT NULL UNIQUE,
    token_signature TEXT,
    tokens          TEXT,
    title           TEXT NOT NULL,
    url             TEXT NOT NULL,
    domain          TEXT,
    source          TEXT NOT NULL,
    language        TEXT,
    source_country  TEXT,
    published_at    TEXT,
    first_seen_at   TEXT NOT NULL,
    duplicate_of    INTEGER REFERENCES articles(id),
    run_id          TEXT
);
CREATE INDEX IF NOT EXISTS idx_articles_seen ON articles(first_seen_at);
CREATE INDEX IF NOT EXISTS idx_articles_sig  ON articles(token_signature);
CREATE INDEX IF NOT EXISTS idx_articles_pub  ON articles(published_at);

CREATE TABLE IF NOT EXISTS filings (
    id               INTEGER PRIMARY KEY,
    accession_number TEXT NOT NULL UNIQUE,
    cik              TEXT NOT NULL,
    ticker           TEXT,
    form             TEXT NOT NULL,
    filing_date      TEXT NOT NULL,
    accepted_at      TEXT,
    items            TEXT,
    event_type       TEXT,
    primary_document TEXT,
    source_url       TEXT,
    first_seen_at    TEXT NOT NULL,
    run_id           TEXT
);
CREATE INDEX IF NOT EXISTS idx_filings_date   ON filings(filing_date);
CREATE INDEX IF NOT EXISTS idx_filings_ticker ON filings(ticker);

CREATE TABLE IF NOT EXISTS runs (
    run_id         TEXT PRIMARY KEY,
    started_at     TEXT NOT NULL,
    finished_at    TEXT,
    articles_new   INTEGER DEFAULT 0,
    articles_dupes INTEGER DEFAULT 0,
    filings_new    INTEGER DEFAULT 0,
    notes          TEXT
);

-- One row per (source, extractor). The same article gets one row per
-- extractor, which is what makes the head-to-head comparison possible: the
-- two rows differ only in what the two models said.
CREATE TABLE IF NOT EXISTS extractions (
    id              INTEGER PRIMARY KEY,
    source_kind     TEXT NOT NULL,
    source_id       INTEGER NOT NULL,
    extractor       TEXT NOT NULL,
    run_id          TEXT,
    relevant        INTEGER NOT NULL DEFAULT 0,
    ticker          TEXT,
    company         TEXT,
    event_type      TEXT,
    direction       TEXT,
    confidence      REAL,
    quoted_sentence TEXT,
    summary         TEXT,
    guard_status    TEXT NOT NULL DEFAULT 'pass',
    guard_reason    TEXT,
    raw_response    TEXT,
    created_at      TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_extractions_source
    ON extractions(source_kind, source_id, extractor);
CREATE INDEX IF NOT EXISTS idx_extractions_ticker ON extractions(ticker);
CREATE INDEX IF NOT EXISTS idx_extractions_guard ON extractions(guard_status);
"""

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


# A failed attempt is not an answer. It is kept — the failure rate is worth
# measuring — but it does not stop the item from being tried again.
ERROR_STATUSES = ("error", "invalid_json", "invalid_schema")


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
            " language, source_country, published_at, first_seen_at, duplicate_of, run_id)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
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
        )

        if existing:
            self.conn.execute(
                "UPDATE extractions SET run_id=?, relevant=?, ticker=?, company=?,"
                " event_type=?, direction=?, confidence=?, quoted_sentence=?, summary=?,"
                " guard_status=?, guard_reason=?, raw_response=?, created_at=?"
                " WHERE id=?",
                values + (existing["id"],),
            )
            if commit:
                self.conn.commit()
            return existing["id"], True

        cur = self.conn.execute(
            "INSERT INTO extractions (source_kind, source_id, extractor, run_id, relevant,"
            " ticker, company, event_type, direction, confidence, quoted_sentence, summary,"
            " guard_status, guard_reason, raw_response, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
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
    ) -> list[sqlite3.Row]:
        """Articles this extractor has not looked at yet.

        Syndicated copies are skipped: they are the same story told by another
        outlet, and paying for a second reading of it buys nothing.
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
        sql += " ORDER BY COALESCE(a.published_at, a.first_seen_at) DESC, a.id DESC"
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
