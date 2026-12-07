"""Source weight — how much a publication is trusted.

Google News hands back a publisher *name* rather than a domain, and the names
are inconsistent: "Yahoo Finance", "Yahoo! Finance Canada", "Yahoo Tech",
"Yahoo". So the name is normalised — lowercased, punctuation dropped — and
matched against `config/source_tiers.txt`.

**An unknown publisher gets the aggregator weight, not the major-outlet one.**
The tier list is deliberately short: giving a publication a weight nobody
checked would make the ranking look more precise than it is, and the number
would be doing work it cannot support.
"""
from __future__ import annotations

import re
from pathlib import Path

# The three weights from the design document.
PRESS_RELEASE = 0.9
MAJOR_OUTLET = 0.7
AGGREGATOR = 0.3

_PUNCT = re.compile(r"[^0-9a-z]+")


def normalise(name: str) -> str:
    """Lowercase, drop punctuation, collapse whitespace."""
    return " ".join(_PUNCT.sub(" ", (name or "").casefold()).split())


def load_tiers(path: Path | str | None) -> dict[str, float]:
    """Read `config/source_tiers.txt` — one `publisher<TAB>weight` per line."""
    tiers: dict[str, float] = {}
    if path is None:
        return tiers
    p = Path(path)
    if not p.exists():
        return tiers
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t") if "\t" in line else line.split(None, 1)
        if len(parts) < 2:
            continue
        name, weight = parts[0].strip(), parts[1].strip()
        if not name:
            continue
        try:
            tiers[normalise(name)] = float(weight)
        except ValueError:
            continue
    return tiers


def source_weight(name: str, tiers: dict[str, float] | None = None) -> float:
    """The weight for a publisher.

    A listed name matches exactly, and also matches when it sits inside a
    longer one — so "Yahoo Finance UK" and "Investing.com Nigeria" both land
    on their parent. When two entries could match, the longest one wins.
    """
    tiers = tiers or {}
    key = normalise(name)
    if not key:
        return AGGREGATOR
    if key in tiers:
        return tiers[key]

    best: tuple[int, float] = (0, AGGREGATOR)
    for candidate, weight in tiers.items():
        if candidate and candidate in key and len(candidate) > best[0]:
            best = (len(candidate), weight)
    return best[1]
