"""SQLite schema for Catalyst Radar's store."""
from __future__ import annotations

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
    run_id          TEXT,
    collection      TEXT DEFAULT 'daily'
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
    created_at      TEXT NOT NULL,
    is_recap        INTEGER DEFAULT 0,
    materiality     TEXT,
    surprise        TEXT,
    time_horizon    TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_extractions_source
    ON extractions(source_kind, source_id, extractor);
CREATE INDEX IF NOT EXISTS idx_extractions_ticker ON extractions(ticker);
CREATE INDEX IF NOT EXISTS idx_extractions_guard ON extractions(guard_status);

-- Daily bars. One row per ticker per trading day. The table is a working
-- copy: the bars are re-fetchable from the price source at any time.
CREATE TABLE IF NOT EXISTS prices (
    ticker  TEXT NOT NULL,
    date    TEXT NOT NULL,
    open    REAL,
    high    REAL,
    low     REAL,
    close   REAL,
    volume  REAL,
    PRIMARY KEY (ticker, date)
);
CREATE INDEX IF NOT EXISTS idx_prices_date ON prices(date);

-- One row per event per horizon: what the stock did next. This is the
-- research output, small enough to commit.
CREATE TABLE IF NOT EXISTS event_returns (
    id           INTEGER PRIMARY KEY,
    source_kind  TEXT NOT NULL,
    source_id    INTEGER NOT NULL,
    extractor    TEXT NOT NULL,
    ticker       TEXT,
    event_date   TEXT NOT NULL,
    horizon      INTEGER NOT NULL,
    entry_date   TEXT,
    entry_close  REAL,
    exit_date    TEXT,
    exit_close   REAL,
    ret          REAL,
    benchmark    TEXT,
    benchmark_ret REAL,
    created_at   TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_event_returns_unique
    ON event_returns(source_kind, source_id, extractor, horizon);
CREATE INDEX IF NOT EXISTS idx_event_returns_ticker ON event_returns(ticker);
CREATE INDEX IF NOT EXISTS idx_event_returns_date ON event_returns(event_date);

-- SEC Form 4 open-market insider purchases (transactionCode = 'P').
CREATE TABLE IF NOT EXISTS insider_trades (
    id               INTEGER PRIMARY KEY,
    accession_number TEXT NOT NULL,
    cik              TEXT NOT NULL,
    ticker           TEXT NOT NULL,
    filing_date      TEXT NOT NULL,
    trade_date       TEXT NOT NULL,
    insider_name     TEXT NOT NULL,
    insider_title    TEXT,
    is_officer       INTEGER DEFAULT 0,
    is_director      INTEGER DEFAULT 0,
    shares           REAL NOT NULL,
    price            REAL NOT NULL,
    value_usd        REAL NOT NULL,
    source_url       TEXT,
    first_seen_at    TEXT NOT NULL,
    run_id           TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_insider_unique
    ON insider_trades(accession_number, insider_name, trade_date);
CREATE INDEX IF NOT EXISTS idx_insider_ticker_date ON insider_trades(ticker, filing_date);

-- Structural SEC signals: Schedule 13D activist stakes & S-3/424B5 dilution alerts.
CREATE TABLE IF NOT EXISTS sec_signals (
    id               INTEGER PRIMARY KEY,
    accession_number TEXT NOT NULL UNIQUE,
    cik              TEXT NOT NULL,
    ticker           TEXT NOT NULL,
    form             TEXT NOT NULL,
    signal_kind      TEXT NOT NULL,
    filing_date      TEXT NOT NULL,
    source_url       TEXT,
    summary          TEXT,
    first_seen_at    TEXT NOT NULL,
    run_id           TEXT
);
CREATE INDEX IF NOT EXISTS idx_sec_signals_ticker_date ON sec_signals(ticker, filing_date);

-- Simulated paper-trade ledger for Action Board setups (net of slippage & ATR stops).
CREATE TABLE IF NOT EXISTS paper_trades (
    id              INTEGER PRIMARY KEY,
    signal_date     TEXT NOT NULL,
    ticker          TEXT NOT NULL,
    company         TEXT,
    archetype       TEXT,
    conviction      INTEGER,
    regime_stance   TEXT,
    stop_pct        REAL,
    horizon_days    INTEGER NOT NULL DEFAULT 5,
    status          TEXT NOT NULL DEFAULT 'pending',
    entry_date      TEXT,
    entry_price     REAL,
    stop_level      REAL,
    target_level    REAL,
    exit_date       TEXT,
    exit_price      REAL,
    gross_ret       REAL,
    net_ret         REAL,
    benchmark_ret   REAL,
    net_excess_bps  REAL,
    r_multiple      REAL,
    lead_summary    TEXT,
    lead_url        TEXT,
    created_at      TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_paper_trades_unique
    ON paper_trades(signal_date, ticker);
CREATE INDEX IF NOT EXISTS idx_paper_trades_status ON paper_trades(status);
"""
