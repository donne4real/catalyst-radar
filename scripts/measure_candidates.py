"""How many collected headlines actually name a watched company?

This is the measurement that justifies the model in the pipeline. The headline
feed is noisy on purpose: it holds local crime reports, consumer pieces and
retail stories that mention a watched company in passing. Two numbers matter:

* how many headlines name a company at all — the rest can only be market-wide
  events, and
* how many of the named ones are a mention rather than an event — which is
  exactly what only a model can tell apart.

Run: ``python scripts/measure_candidates.py``
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from catalyst_radar.candidates import load_aliases, match_candidates  # noqa: E402
from catalyst_radar.config import load_settings, load_universe  # noqa: E402
from catalyst_radar.storage import Store  # noqa: E402


def main() -> int:
    settings = load_settings()
    universe = load_universe(settings.universe_path())
    aliases = load_aliases(settings.root / "config" / "aliases.txt")

    with Store(settings.db_path()) as store:
        rows = store.conn.execute(
            "SELECT id, title, domain FROM articles WHERE duplicate_of IS NULL"
            " ORDER BY id"
        ).fetchall()

    total = len(rows)
    with_candidates = 0
    without_candidates = 0
    ticker_hits: Counter = Counter()
    examples: list[tuple[str, str]] = []

    for row in rows:
        candidates = match_candidates(row["title"], universe, aliases)
        if not candidates:
            without_candidates += 1
            continue
        with_candidates += 1
        for candidate in candidates:
            ticker_hits[candidate.ticker] += 1
        if len(examples) < 25:
            examples.append((row["title"], ", ".join(c.ticker for c in candidates)))

    print(f"headlines (unique)          : {total}")
    print(f"naming a watched company    : {with_candidates}")
    print(f"naming none                 : {without_candidates}")
    if total:
        print(f"share that name a company   : {with_candidates / total:.1%}")
    print()
    print("most mentioned companies:")
    for ticker, count in ticker_hits.most_common(15):
        print(f"  {ticker:<8} {count}")
    print()
    print("sample of candidate matches:")
    for title, tickers in examples:
        print(f"  [{tickers}] {title}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
