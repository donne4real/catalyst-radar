"""The durable headline corpus.

The news window decays. A headline that was not collected yesterday cannot be
collected tomorrow — both headline sources only look back a bounded distance
— so the corpus has to be written down on the day it is seen.

The SQLite store is a working copy: it can be thrown away and rebuilt from
this file. This file is the record, and it is committed to the repository so
the daily collection keeps running even when the laptop is off.
"""
from __future__ import annotations

import json
from pathlib import Path

from .dedupe import significant_tokens, title_hash, token_signature
from .storage import Store


def corpus_path(settings) -> Path:
    """Where the corpus file lives."""
    return settings.root / settings.raw.get("corpus_file", "corpus/headlines.jsonl")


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
            " duplicate_of, run_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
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
