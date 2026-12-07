"""The shared sample — the headlines both extractors read.

An A/B comparison is only meaningful when both models answer the *same*
sources. Reading the whole corpus twice would work, but a second extractor on
a free endpoint is expensive and slow, and the corpus keeps growing under
both of them.

So the sample is drawn once, from the headlines extractor A has already read,
and it is drawn with a seed: the same sample every time, from a file, so the
two runs are comparable and a reader can check that they were.

**The sample is drawn from extractor A's rows, not from the corpus.** That
means the headlines are ones the system has already judged, so the comparison
is over sources both models have a chance at — and it keeps the drawing
independent of what extractor B would have been asked to read, which would
otherwise let the choice of sample favour one model.
"""
from __future__ import annotations

import random
from pathlib import Path


def read_sample_keys(path: Path | str) -> list[str]:
    """The title hashes in a sample file, in the order they were written.

    One per line, optionally followed by a tab and the headline. A line
    without a hash is ignored, so a comment line does not silently become a
    headline nobody can find.
    """
    p = Path(path)
    if not p.exists():
        return []
    keys: list[str] = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key = line.split("\t", 1)[0].strip()
        if key:
            keys.append(key)
    return keys


def write_sample(path: Path | str, rows: list[tuple[str, str]]) -> int:
    """Write a sample file. Returns how many headlines were written."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{key}\t{title}" for key, title in rows]
    p.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return len(lines)


def draw_sample(
    keys: list[str],
    size: int,
    seed: int,
    *,
    titles: dict[str, str] | None = None,
) -> list[tuple[str, str]]:
    """A seeded, reproducible draw from a pool of source keys.

    The pool is sorted before the draw, so the same seed gives the same
    sample whatever order the keys arrived in.
    """
    pool = sorted(set(keys))
    if not pool:
        return []
    size = max(0, min(int(size), len(pool)))
    chosen = random.Random(int(seed)).sample(pool, size)
    titles = titles or {}
    return [(key, titles.get(key, "")) for key in chosen]
