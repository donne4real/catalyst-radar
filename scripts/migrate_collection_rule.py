"""One-off: write the collection rule into the headlines collected before it existed.

The `collection` column says which rule a headline came under — `daily` for the
ones the daily collector gathered, `backfill` for the ones the per-company
backfill gathered. The import reads a row without the key as `daily`, so the
corpus rebuilds correctly either way; this makes the **file** say so as well,
which matters because the file is the durable record and anyone reading it
should not have to know that a missing key means "daily".

Only the key is added. Every other field is rewritten in the order the export
writes it, so the file stays homogeneous and a later export appends to it
without reformatting anything.

Run it once: `python scripts/migrate_collection_rule.py`. It verifies the
result before it replaces the original, and it does not touch the store.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CORPUS = REPO / "corpus" / "headlines.jsonl"

# The order `catalyst_radar corpus export` writes.
FIELDS = (
    "title_hash", "title", "url", "publisher", "source",
    "published_at", "first_seen_at", "duplicate_of", "collection",
)


def migrate(path: Path) -> dict:
    original = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    out: list[str] = []
    changed = 0
    for line in original:
        record = json.loads(line)
        if record.get("collection"):
            out.append(json.dumps(record, ensure_ascii=False))
            continue
        record["collection"] = "daily"
        ordered = {field: record.get(field) for field in FIELDS}
        out.append(json.dumps(ordered, ensure_ascii=False))
        changed += 1

    # The check: the same lines, the same order, the same content, and one
    # extra key on the rows that lacked it. If this fails, nothing is written.
    assert len(out) == len(original), "line count changed"
    for before, after in zip(original, out):
        old = json.loads(before)
        new = json.loads(after)
        for field in FIELDS:
            if field == "collection":
                continue
            assert old.get(field) == new.get(field), "a field changed: %s" % field
        expected = old.get("collection") or "daily"
        assert new["collection"] == expected, "the collection rule changed"

    tmp = path.with_suffix(path.suffix + ".migrating")
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return {"path": str(path), "rows": len(out), "changed": changed}


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else CORPUS
    print(json.dumps(migrate(target), indent=2))
