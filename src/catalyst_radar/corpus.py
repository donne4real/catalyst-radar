"""The durable corpus: the headline record and the extraction record.

The news window decays. A headline that was not collected yesterday cannot be
collected tomorrow — both headline sources only look back a bounded distance
— so the corpus has to be written down on the day it is seen.

The SQLite store is a working copy: it can be thrown away and rebuilt from
these files. The files are the record, and they are committed to the
repository so the daily collection keeps running even when the laptop is off.

**The extraction record is what makes the daily job affordable.** An
extraction row is keyed by `(source key, extractor)` — the headline's
`title_hash` for news, the accession number for filings. Row ids are not
stable across stores, so they cannot be the key: a fresh checkout has
different article ids for the same headlines. With the file in place, a run
imports it, reads *only the headlines that have no extraction row yet*, and
appends the new rows. Without it, every daily run would re-read the entire
history and the free-tier request budget would be gone in a fortnight.
"""
from __future__ import annotations

import json
from pathlib import Path

from .dedupe import significant_tokens, title_hash, token_signature
from .storage import EventReturn, ExtractionRecord, InsiderTrade, SecSignal, Store


def corpus_path(settings) -> Path:
    """Where the headline corpus file lives."""
    return settings.root / settings.raw.get("corpus_file", "corpus/headlines.jsonl")


def extractions_path(settings) -> Path:
    """Where the extraction record lives."""
    return settings.root / settings.raw.get(
        "extractions_file", "corpus/extractions.jsonl"
    )


def returns_path(settings) -> Path:
    """Where the measured returns live."""
    return settings.root / settings.raw.get("returns_file", "corpus/returns.jsonl")


def sec_signals_path(settings) -> Path:
    """Where durable Form 4 insider buys & 13D/dilution signals live."""
    return settings.root / settings.raw.get("sec_signals_file", "corpus/sec_signals.jsonl")


def _records_in(path: Path) -> list[dict]:
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


def export_corpus(store: Store, path: Path) -> dict:
    """Append every headline that is not in the file yet."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    known = {record.get("title_hash") for record in _records_in(path)}
    known.discard(None)

    rows = store.conn.execute(
        "SELECT a.*, c.title_hash AS canonical_hash FROM articles a"
        " LEFT JOIN articles c ON c.id = a.duplicate_of"
    ).fetchall()

    written = 0
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            if row["title_hash"] in known:
                continue
            record = {
                "title_hash": row["title_hash"],
                "title": row["title"],
                "url": row["url"],
                "publisher": row["domain"],
                "source": row["source"],
                "published_at": row["published_at"],
                "first_seen_at": row["first_seen_at"],
                "duplicate_of": row["canonical_hash"],
                "collection": row["collection"] or "daily",
            }
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            known.add(row["title_hash"])
            written += 1

    return {"path": str(path), "written": written, "total": len(known)}


def import_corpus(store: Store, path: Path) -> dict:
    """Rebuild the headline store from the corpus file."""
    path = Path(path)
    records = _records_in(path)
    if not records:
        return {"path": str(path), "imported": 0, "skipped": 0, "syndicated": 0}

    # Canonical articles first, so the syndicated copies can point at them.
    ordered = sorted(records, key=lambda record: 0 if not record.get("duplicate_of") else 1)

    imported = skipped = syndicated = 0
    ids: dict[str, int] = {}
    for record in ordered:
        digest = record.get("title_hash") or title_hash(record.get("title", ""))
        if digest in ids:
            skipped += 1
            continue
        title = record.get("title") or ""
        canonical = record.get("duplicate_of")
        duplicate_of = ids.get(canonical) if canonical else None
        if duplicate_of:
            syndicated += 1

        cur = store.conn.execute(
            "INSERT OR IGNORE INTO articles (title_hash, token_signature, tokens, title, url,"
            " domain, source, language, source_country, published_at, first_seen_at,"
            " duplicate_of, run_id, collection) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                digest,
                token_signature(title),
                " ".join(significant_tokens(title)),
                title,
                record.get("url") or "",
                record.get("publisher"),
                record.get("source") or "google_news",
                "english",
                None,
                record.get("published_at"),
                record.get("first_seen_at"),
                duplicate_of,
                record.get("run_id"),
                record.get("collection") or "daily",
            ),
        )
        if cur.lastrowid:
            ids[digest] = int(cur.lastrowid)
            imported += 1
        else:
            skipped += 1

    store.conn.commit()
    return {
        "path": str(path),
        "imported": imported,
        "skipped": skipped,
        "syndicated": syndicated,
    }


# --------------------------------------------------------------- extractions


def export_extractions(store: Store, path: Path) -> dict:
    """Append every extraction row that is not in the file yet.

    The row is keyed by `(source key, extractor)` — the headline's
    `title_hash`, or the filing's accession number — because that is the only
    part of a row that survives being read back into a different store.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    known = {
        (record.get("source_key"), record.get("extractor"))
        for record in _records_in(path)
    }

    rows = store.conn.execute(
        "SELECT e.*, a.title_hash AS article_hash, f.accession_number AS accession"
        " FROM extractions e"
        " LEFT JOIN articles a ON a.id = e.source_id AND e.source_kind = 'news'"
        " LEFT JOIN filings f ON f.id = e.source_id AND e.source_kind = 'filing'"
    ).fetchall()

    written = 0
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            source_key = row["article_hash"] or row["accession"]
            if not source_key:
                continue
            key = (source_key, row["extractor"])
            if key in known:
                continue
            record = {
                "source_kind": row["source_kind"],
                "source_key": source_key,
                "extractor": row["extractor"],
                "relevant": bool(row["relevant"]),
                "ticker": row["ticker"],
                "company": row["company"],
                "event_type": row["event_type"],
                "direction": row["direction"],
                "confidence": row["confidence"],
                "quoted_sentence": row["quoted_sentence"],
                "summary": row["summary"],
                "guard_status": row["guard_status"],
                "guard_reason": row["guard_reason"],
                "created_at": row["created_at"],
                "is_recap": bool(row["is_recap"]) if "is_recap" in row.keys() and row["is_recap"] is not None else False,
                "materiality": row["materiality"] if "materiality" in row.keys() else None,
                "surprise": row["surprise"] if "surprise" in row.keys() else None,
                "time_horizon": row["time_horizon"] if "time_horizon" in row.keys() else None,
            }
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            known.add(key)
            written += 1

    return {"path": str(path), "written": written, "total": len(known)}


def import_extractions(store: Store, path: Path) -> dict:
    """Rebuild the extraction rows from the file.

    A row whose source is not in this store is skipped, not an error: the
    headlines and the filings arrive in the same run, and a row for a headline
    that has not been collected yet has nothing to attach to.
    """
    path = Path(path)
    records = _records_in(path)
    if not records:
        return {"path": str(path), "imported": 0, "skipped": 0, "orphans": 0}

    imported = skipped = orphans = 0
    for record in records:
        source_kind = record.get("source_kind") or "news"
        source_key = record.get("source_key")
        if not source_key:
            skipped += 1
            continue

        if source_kind == "news":
            source = store.conn.execute(
                "SELECT id FROM articles WHERE title_hash = ?", (source_key,)
            ).fetchone()
        else:
            source = store.conn.execute(
                "SELECT id FROM filings WHERE accession_number = ?", (source_key,)
            ).fetchone()
        if source is None:
            orphans += 1
            continue

        _, is_new = store.insert_extraction(
            ExtractionRecord(
                source_kind=source_kind,
                source_id=source["id"],
                extractor=record.get("extractor") or "",
                relevant=bool(record.get("relevant")),
                ticker=record.get("ticker"),
                company=record.get("company"),
                event_type=record.get("event_type"),
                direction=record.get("direction"),
                confidence=record.get("confidence"),
                quoted_sentence=record.get("quoted_sentence"),
                summary=record.get("summary"),
                guard_status=record.get("guard_status") or "pass",
                guard_reason=record.get("guard_reason"),
                is_recap=bool(record.get("is_recap", False)),
                materiality=record.get("materiality"),
                surprise=record.get("surprise"),
                time_horizon=record.get("time_horizon"),
            ),
            commit=False,
        )
        if is_new:
            imported += 1
        else:
            skipped += 1

    store.conn.commit()
    return {
        "path": str(path),
        "imported": imported,
        "skipped": skipped,
        "orphans": orphans,
    }


# ----------------------------------------------------------- SEC signals


def export_sec_signals(store: Store, path: Path) -> dict:
    """Append Form 4 insider purchases and 13D/dilution signals to the durable JSONL."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    known: set[tuple] = set()
    for rec in _records_in(path):
        kind = rec.get("record_type")
        if kind == "insider_trade":
            known.add(("insider_trade", rec.get("accession_number"), rec.get("insider_name"), rec.get("trade_date")))
        elif kind == "sec_signal":
            known.add(("sec_signal", rec.get("accession_number")))

    written = 0
    with path.open("a", encoding="utf-8") as handle:
        for row in store.conn.execute("SELECT * FROM insider_trades").fetchall():
            key = ("insider_trade", row["accession_number"], row["insider_name"], row["trade_date"])
            if key in known:
                continue
            handle.write(
                json.dumps(
                    {
                        "record_type": "insider_trade",
                        "accession_number": row["accession_number"],
                        "cik": row["cik"],
                        "ticker": row["ticker"],
                        "filing_date": row["filing_date"],
                        "trade_date": row["trade_date"],
                        "insider_name": row["insider_name"],
                        "insider_title": row["insider_title"],
                        "is_officer": bool(row["is_officer"]),
                        "is_director": bool(row["is_director"]),
                        "shares": row["shares"],
                        "price": row["price"],
                        "value_usd": row["value_usd"],
                        "source_url": row["source_url"],
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            known.add(key)
            written += 1

        for row in store.conn.execute("SELECT * FROM sec_signals").fetchall():
            key = ("sec_signal", row["accession_number"])
            if key in known:
                continue
            handle.write(
                json.dumps(
                    {
                        "record_type": "sec_signal",
                        "accession_number": row["accession_number"],
                        "cik": row["cik"],
                        "ticker": row["ticker"],
                        "form": row["form"],
                        "signal_kind": row["signal_kind"],
                        "filing_date": row["filing_date"],
                        "source_url": row["source_url"],
                        "summary": row["summary"],
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            known.add(key)
            written += 1

    return {"path": str(path), "written": written, "total": len(known)}


def import_sec_signals(store: Store, path: Path) -> dict:
    """Restore Form 4 insider purchases and 13D/dilution signals from JSONL."""
    path = Path(path)
    records = _records_in(path)
    if not records:
        return {"path": str(path), "imported": 0, "skipped": 0}

    imported = skipped = 0
    for rec in records:
        kind = rec.get("record_type")
        if kind == "insider_trade":
            _, is_new = store.insert_insider_trade(
                InsiderTrade(
                    accession_number=rec["accession_number"],
                    cik=str(rec.get("cik") or "0"),
                    ticker=rec["ticker"],
                    filing_date=rec["filing_date"],
                    trade_date=rec["trade_date"],
                    insider_name=rec["insider_name"],
                    insider_title=rec.get("insider_title") or "",
                    is_officer=bool(rec.get("is_officer", False)),
                    is_director=bool(rec.get("is_director", False)),
                    shares=float(rec.get("shares") or 0.0),
                    price=float(rec.get("price") or 0.0),
                    value_usd=float(rec.get("value_usd") or 0.0),
                    source_url=rec.get("source_url"),
                ),
                commit=False,
            )
        elif kind == "sec_signal":
            _, is_new = store.insert_sec_signal(
                SecSignal(
                    accession_number=rec["accession_number"],
                    cik=str(rec.get("cik") or "0"),
                    ticker=rec["ticker"],
                    form=rec["form"],
                    signal_kind=rec["signal_kind"],
                    filing_date=rec["filing_date"],
                    source_url=rec.get("source_url"),
                    summary=rec.get("summary"),
                ),
                commit=False,
            )
        else:
            skipped += 1
            continue
        if is_new:
            imported += 1
        else:
            skipped += 1

    store.conn.commit()
    return {"path": str(path), "imported": imported, "skipped": skipped}


# ----------------------------------------------------------------- returns


def export_returns(store: Store, path: Path) -> dict:
    """Append every measured return that is not in the file yet.

    Keyed the same way as the extraction record — the headline's `title_hash`
    or the filing's accession number, plus the extractor and the horizon —
    because the row id is not stable across stores.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    known = {
        (record.get("source_key"), record.get("extractor"), record.get("horizon"))
        for record in _records_in(path)
    }

    rows = store.conn.execute(
        "SELECT r.*, a.title_hash AS article_hash, f.accession_number AS accession"
        " FROM event_returns r"
        " LEFT JOIN articles a ON a.id = r.source_id AND r.source_kind = 'news'"
        " LEFT JOIN filings f ON f.id = r.source_id AND r.source_kind = 'filing'"
    ).fetchall()

    written = 0
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            source_key = row["article_hash"] or row["accession"]
            if not source_key:
                continue
            key = (source_key, row["extractor"], row["horizon"])
            if key in known:
                continue
            record = {
                "source_kind": row["source_kind"],
                "source_key": source_key,
                "extractor": row["extractor"],
                "ticker": row["ticker"],
                "event_date": row["event_date"],
                "horizon": row["horizon"],
                "entry_date": row["entry_date"],
                "entry_close": row["entry_close"],
                "exit_date": row["exit_date"],
                "exit_close": row["exit_close"],
                "ret": row["ret"],
                "benchmark": row["benchmark"],
                "benchmark_ret": row["benchmark_ret"],
            }
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            known.add(key)
            written += 1

    return {"path": str(path), "written": written, "total": len(known)}


def import_returns(store: Store, path: Path) -> dict:
    """Rebuild the measured returns from the file."""
    path = Path(path)
    records = _records_in(path)
    if not records:
        return {"path": str(path), "imported": 0, "skipped": 0, "orphans": 0}

    imported = skipped = orphans = 0
    for record in records:
        source_kind = record.get("source_kind") or "news"
        source_key = record.get("source_key")
        if not source_key:
            skipped += 1
            continue

        if source_kind == "news":
            source = store.conn.execute(
                "SELECT id FROM articles WHERE title_hash = ?", (source_key,)
            ).fetchone()
        else:
            source = store.conn.execute(
                "SELECT id FROM filings WHERE accession_number = ?", (source_key,)
            ).fetchone()
        if source is None:
            orphans += 1
            continue

        _, is_new = store.upsert_event_return(
            EventReturn(
                source_kind=source_kind,
                source_id=source["id"],
                extractor=record.get("extractor") or "",
                event_date=record.get("event_date") or "",
                horizon=int(record.get("horizon") or 1),
                ticker=record.get("ticker"),
                entry_date=record.get("entry_date"),
                entry_close=record.get("entry_close"),
                exit_date=record.get("exit_date"),
                exit_close=record.get("exit_close"),
                ret=record.get("ret"),
                benchmark=record.get("benchmark"),
                benchmark_ret=record.get("benchmark_ret"),
            )
        )
        if is_new:
            imported += 1
        else:
            skipped += 1

    return {
        "path": str(path),
        "imported": imported,
        "skipped": skipped,
        "orphans": orphans,
    }


# ----------------------------------------------------------- SEC signals


def export_sec_signals(store: Store, path: Path) -> dict:
    """Append Form 4 insider purchases and 13D/dilution signals to the durable JSONL."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    known: set[tuple] = set()
    for rec in _records_in(path):
        kind = rec.get("record_type")
        if kind == "insider_trade":
            known.add(("insider_trade", rec.get("accession_number"), rec.get("insider_name"), rec.get("trade_date")))
        elif kind == "sec_signal":
            known.add(("sec_signal", rec.get("accession_number")))

    written = 0
    with path.open("a", encoding="utf-8") as handle:
        for row in store.conn.execute("SELECT * FROM insider_trades").fetchall():
            key = ("insider_trade", row["accession_number"], row["insider_name"], row["trade_date"])
            if key in known:
                continue
            handle.write(
                json.dumps(
                    {
                        "record_type": "insider_trade",
                        "accession_number": row["accession_number"],
                        "cik": row["cik"],
                        "ticker": row["ticker"],
                        "filing_date": row["filing_date"],
                        "trade_date": row["trade_date"],
                        "insider_name": row["insider_name"],
                        "insider_title": row["insider_title"],
                        "is_officer": bool(row["is_officer"]),
                        "is_director": bool(row["is_director"]),
                        "shares": row["shares"],
                        "price": row["price"],
                        "value_usd": row["value_usd"],
                        "source_url": row["source_url"],
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            known.add(key)
            written += 1

        for row in store.conn.execute("SELECT * FROM sec_signals").fetchall():
            key = ("sec_signal", row["accession_number"])
            if key in known:
                continue
            handle.write(
                json.dumps(
                    {
                        "record_type": "sec_signal",
                        "accession_number": row["accession_number"],
                        "cik": row["cik"],
                        "ticker": row["ticker"],
                        "form": row["form"],
                        "signal_kind": row["signal_kind"],
                        "filing_date": row["filing_date"],
                        "source_url": row["source_url"],
                        "summary": row["summary"],
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            known.add(key)
            written += 1

    return {"path": str(path), "written": written, "total": len(known)}


def import_sec_signals(store: Store, path: Path) -> dict:
    """Restore Form 4 insider purchases and 13D/dilution signals from JSONL."""
    path = Path(path)
    records = _records_in(path)
    if not records:
        return {"path": str(path), "imported": 0, "skipped": 0}

    imported = skipped = 0
    for rec in records:
        kind = rec.get("record_type")
        if kind == "insider_trade":
            _, is_new = store.insert_insider_trade(
                InsiderTrade(
                    accession_number=rec["accession_number"],
                    cik=str(rec.get("cik") or "0"),
                    ticker=rec["ticker"],
                    filing_date=rec["filing_date"],
                    trade_date=rec["trade_date"],
                    insider_name=rec["insider_name"],
                    insider_title=rec.get("insider_title") or "",
                    is_officer=bool(rec.get("is_officer", False)),
                    is_director=bool(rec.get("is_director", False)),
                    shares=float(rec.get("shares") or 0.0),
                    price=float(rec.get("price") or 0.0),
                    value_usd=float(rec.get("value_usd") or 0.0),
                    source_url=rec.get("source_url"),
                ),
                commit=False,
            )
        elif kind == "sec_signal":
            _, is_new = store.insert_sec_signal(
                SecSignal(
                    accession_number=rec["accession_number"],
                    cik=str(rec.get("cik") or "0"),
                    ticker=rec["ticker"],
                    form=rec["form"],
                    signal_kind=rec["signal_kind"],
                    filing_date=rec["filing_date"],
                    source_url=rec.get("source_url"),
                    summary=rec.get("summary"),
                ),
                commit=False,
            )
        else:
            skipped += 1
            continue
        if is_new:
            imported += 1
        else:
            skipped += 1

    store.conn.commit()
    return {"path": str(path), "imported": imported, "skipped": skipped}


def compact_jsonl(path: Path) -> dict:
    """Remove exact duplicate lines from a JSONL file, keeping first occurrence.

    Returns counts of lines before/after and duplicates removed. The file is
    rewritten in place with LF line endings.
    """
    path = Path(path)
    if not path.exists():
        return {"path": str(path), "before": 0, "after": 0, "removed": 0}
    seen: set[str] = set()
    kept: list[str] = []
    before = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        before += 1
        if line in seen:
            continue
        seen.add(line)
        kept.append(line)
    path.write_text("".join(line + "\n" for line in kept), encoding="utf-8")
    return {"path": str(path), "before": before, "after": len(kept),
            "removed": before - len(kept)}
