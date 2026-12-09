"""Snapshot S&P index constituents into a versioned watchlist file.

Supports:
  - `sp100` (default): S&P 100 mega-caps -> `config/universe.txt`
  - `sp400`: S&P 400 MidCap (higher catalyst drift, thinner HFT coverage)
  - `sp500`: S&P 500 large-caps
  - `sp900`: S&P 500 + S&P 400 MidCap combined (deduplicated)

Usage:
    python scripts/snapshot_universe.py                       # S&P 100 -> config/universe.txt
    python scripts/snapshot_universe.py --index sp400 --out config/universe-sp400.txt
    python scripts/snapshot_universe.py --index sp900 --dry-run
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
INDEX_PAGES: dict[str, list[tuple[str, str, int]]] = {
    "sp100": [("S&P 100", "https://en.wikipedia.org/wiki/S%26P_100", 90)],
    "sp400": [("List of S&P 400 companies", "https://en.wikipedia.org/wiki/List_of_S%26P_400_companies", 350)],
    "sp500": [("List of S&P 500 companies", "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", 450)],
    "sp900": [
        ("List of S&P 500 companies", "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", 450),
        ("List of S&P 400 companies", "https://en.wikipedia.org/wiki/List_of_S%26P_400_companies", 350),
    ],
}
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


def fetch_table_html(session: requests.Session, page: str = PAGE) -> str:
    params = {
        "action": "parse",
        "page": page,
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


def render(
    constituents: list[tuple[str, str]],
    as_of: str,
    *,
    index_name: str = "sp100",
    source_urls: list[str] | None = None,
) -> str:
    sources = ", ".join(source_urls or [SOURCE_PAGE])
    lines = [
        f"# {index_name.upper()} constituents — Catalyst Radar watchlist",
        f"# as-of: {as_of}",
        f"# source: {sources}",
        "# snapshot taken by scripts/snapshot_universe.py — do not edit by hand",
        "# format: ticker<TAB>company name",
        "",
    ]
    lines.extend(f"{ticker}\t{name}" for ticker, name in constituents)
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Snapshot S&P index constituents.")
    parser.add_argument(
        "--index",
        default="sp100",
        choices=sorted(INDEX_PAGES.keys()),
        help="Which S&P index to snapshot (sp100, sp400, sp500, or sp900).",
    )
    parser.add_argument("--dry-run", action="store_true", help="print instead of writing")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    out_path = args.out or (
        UNIVERSE_PATH if args.index == "sp100" else PROJECT_ROOT / "config" / f"universe-{args.index}.txt"
    )

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    seen: set[str] = set()
    combined: list[tuple[str, str]] = []
    source_urls: list[str] = []

    for page_title, source_url, min_rows in INDEX_PAGES[args.index]:
        source_urls.append(source_url)
        page_html = fetch_table_html(session, page=page_title)
        tables = TABLE_RE.findall(page_html)
        if not tables:
            print(f"error: no wikitable found on {page_title}", file=sys.stderr)
            return 1

        constituents: list[tuple[str, str]] = []
        for table in tables:
            constituents = parse_constituents(table)
            if len(constituents) >= min_rows:
                break

        if len(constituents) < min_rows:
            print(
                f"error: parsed only {len(constituents)} constituents for {page_title} "
                f"(expected >= {min_rows}); refusing to write a short watchlist",
                file=sys.stderr,
            )
            return 1

        for ticker, name in constituents:
            if ticker not in seen:
                seen.add(ticker)
                combined.append((ticker, name))

    combined.sort(key=lambda pair: pair[0])
    as_of = date.today().isoformat()
    content = render(combined, as_of, index_name=args.index, source_urls=source_urls)

    if args.dry_run:
        print(content)
        return 0

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")

    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    archive = SNAPSHOT_DIR / f"universe-{args.index}-{as_of}.txt"
    archive.write_text(content, encoding="utf-8")

    print(f"wrote {len(combined)} constituents ({args.index.upper()}) to {out_path}")
    print(f"as-of {as_of}; snapshot archived at {archive}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
