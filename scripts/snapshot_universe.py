"""Snapshot the S&P 100 constituents into `config/universe.txt`.

Index membership changes, so the watchlist is *versioned* with an as-of date
rather than hard-coded. The source is the Wikipedia S&P 100 article, whose
constituents table is maintained against the index.

Usage:
    python scripts/snapshot_universe.py            # write config/universe.txt
    python scripts/snapshot_universe.py --dry-run   # print, do not write
"""
from __future__ import annotations

import argparse
import html as html_lib
import re
import sys
from datetime import date
from pathlib import Path

import requests

API_URL = "https://en.wikipedia.org/w/api.php"
# The article title is "S&P 100"; requests percent-encodes the ampersand and space.
PAGE = "S&P 100"
SOURCE_PAGE = "https://en.wikipedia.org/wiki/S%26P_100"
USER_AGENT = "CatalystRadar/0.1 (https://github.com/donne4real/catalyst-radar; leyeajibola@gmail.com)"

PROJECT_ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_PATH = PROJECT_ROOT / "config" / "universe.txt"
SNAPSHOT_DIR = PROJECT_ROOT / "config" / "universe-snapshots"

TABLE_RE = re.compile(r"<table\b[^>]*class=\"[^\"]*wikitable[^\"]*\"[^>]*>(.*?)</table>", re.S | re.I)
ROW_RE = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
CELL_RE = re.compile(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", re.S | re.I)
TAG_RE = re.compile(r"<[^>]+>")

# Wikipedia sometimes lists two share classes in one cell, e.g. "GOOGL GOOG".
# It also decorates names with "(Class B)" / "(The)" — neither helps a search.
CLASS_SUFFIX_RE = re.compile(r"\s*\((?:Class\s+[A-Z]|The)\)\s*", re.I)


def fetch_table_html(session: requests.Session) -> str:
    params = {
        "action": "parse",
        "page": PAGE,
        "prop": "text",
        "format": "json",
        "formatversion": "2",
    }
    resp = session.get(API_URL, params=params, timeout=45)
    resp.raise_for_status()
    payload = resp.json()
    if "error" in payload:
        raise RuntimeError(f"Wikipedia API error: {payload['error']}")
    return payload["parse"]["text"]


def clean_cell(raw: str) -> str:
    text = TAG_RE.sub(" ", raw)
    text = html_lib.unescape(text)
    text = text.replace(" ", " ")
    return re.sub(r"\s+", " ", text).strip()


def parse_constituents(table_html: str) -> list[tuple[str, str]]:
    """Return `(ticker, company name)` pairs from the constituents table."""
    rows: list[list[str]] = []
    for rm in ROW_RE.finditer(table_html):
        cells = [clean_cell(c.group(1)) for c in CELL_RE.finditer(rm.group(1))]
        if cells:
            rows.append(cells)

    out: list[tuple[str, str]] = []
    for cells in rows:
        if len(cells) < 2:
            continue
        ticker = cells[0].strip()
        name = cells[1].strip()
        if not ticker or not name:
            continue
        # Skip the header row.
        if ticker.lower() in ("symbol", "ticker") or name.lower() == "company":
            continue
        # "GOOGL GOOG" -> "GOOGL"
        ticker = ticker.split()[0].strip().upper()
        name = CLASS_SUFFIX_RE.sub("", name).strip()
        if not ticker.isalnum() and not any(ch.isalnum() for ch in ticker):
            continue
        out.append((ticker, name))

    seen: set[str] = set()
    unique: list[tuple[str, str]] = []
    for ticker, name in out:
        if ticker in seen:
            continue
        seen.add(ticker)
        unique.append((ticker, name))
    return unique


def render(constituents: list[tuple[str, str]], as_of: str) -> str:
    lines = [
        "# S&P 100 constituents — Catalyst Radar watchlist",
        f"# as-of: {as_of}",
        f"# source: {SOURCE_PAGE}",
        "# snapshot taken by scripts/snapshot_universe.py — do not edit by hand",
        "# format: ticker<TAB>company name",
        "",
    ]
    lines.extend(f"{ticker}\t{name}" for ticker, name in constituents)
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Snapshot the S&P 100 constituents.")
    parser.add_argument("--dry-run", action="store_true", help="print instead of writing")
    parser.add_argument("--out", type=Path, default=UNIVERSE_PATH)
    args = parser.parse_args(argv)

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    page_html = fetch_table_html(session)

    tables = TABLE_RE.findall(page_html)
    if not tables:
        print("error: no wikitable found on the S&P 100 page", file=sys.stderr)
        return 1

    constituents: list[tuple[str, str]] = []
    for table in tables:
        constituents = parse_constituents(table)
        if len(constituents) >= 90:  # the constituents table is the big one
            break

    if len(constituents) < 90:
        print(
            f"error: parsed only {len(constituents)} constituents — "
            "the table layout may have changed; refusing to write a short watchlist",
            file=sys.stderr,
        )
        return 1

    as_of = date.today().isoformat()
    content = render(constituents, as_of)

    if args.dry_run:
        print(content)
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(content, encoding="utf-8")

    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    (SNAPSHOT_DIR / f"universe-{as_of}.txt").write_text(content, encoding="utf-8")

    print(f"wrote {len(constituents)} constituents to {args.out}")
    print(f"as-of {as_of}; snapshot archived at {SNAPSHOT_DIR / f'universe-{as_of}.txt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
