"""Run one live extraction and check the answer against the guards.

A smoke test with a real model. It prints the model's own reply, what the
parser made of it, the guards' verdict, and an independent check of the one
thing that matters most: whether the sentence the model quoted really is in
the headline.

Run it after changing a prompt or a model, and before trusting a batch.

    python scripts/verify_extraction.py
    python scripts/verify_extraction.py --limit 5
    python scripts/verify_extraction.py --headline "Apple beats earnings estimates"

The key comes from `GEMINI_API_KEY` or `~/.catalyst-radar/gemini_api_key.txt`.
It is never printed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from catalyst_radar.candidates import load_aliases, match_candidates  # noqa: E402
from catalyst_radar.config import load_settings, load_universe  # noqa: E402
from catalyst_radar.extract.guards import apply_guards  # noqa: E402
from catalyst_radar.extract.providers import build_extractor  # noqa: E402
from catalyst_radar.extract.prompts import NEWS_SYSTEM, build_news_prompt  # noqa: E402
from catalyst_radar.extract.schema import parse_extraction  # noqa: E402
from catalyst_radar.storage import Store  # noqa: E402


def pick_headlines(store, limit: int, explicit: list[str]) -> list[str]:
    if explicit:
        return explicit
    rows = store.conn.execute(
        "SELECT title FROM articles WHERE duplicate_of IS NULL"
        " ORDER BY COALESCE(published_at, first_seen_at) DESC, id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [row["title"] for row in rows]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headline", action="append", dest="headlines", default=None,
                        help="A headline to check. Repeatable.")
    parser.add_argument("--limit", type=int, default=3,
                        help="How many headlines to pull from the store.")
    parser.add_argument("--extractor", default="gemini")
    parser.add_argument("--model", default=None)
    args = parser.parse_args()

    settings = load_settings()
    universe = load_universe(settings.universe_path())
    aliases = load_aliases(settings.root / "config" / "aliases.txt")
    watchlist = [entry.ticker for entry in universe]

    extractor = build_extractor(args.extractor, **({"model": args.model} if args.model else {}))

    with Store(settings.db_path()) as store:
        headlines = pick_headlines(store, args.limit, args.headlines or [])

    failures = 0
    for headline in headlines:
        candidates = match_candidates(headline, universe, aliases)
        prompt = build_news_prompt(headline, candidates)
        result = extractor.extract(prompt, system=NEWS_SYSTEM)

        print("=" * 78)
        print(f"HEADLINE : {headline}")
        print(f"CANDIDATES: {', '.join(c.ticker for c in candidates) or '(none)'}")

        if not result.ok:
            failures += 1
            print(f"ERROR    : {result.error}")
            print()
            continue

        extraction, status = parse_extraction(result.text)
        print(f"REPLY    : {result.text.strip()[:400]}")
        print(f"TOKENS   : {result.prompt_tokens} in / {result.output_tokens} out")

        if extraction is None:
            failures += 1
            print(f"PARSED   : no — {status}")
            print()
            continue

        outcome = apply_guards(extraction, headline, watchlist)
        quoted = extraction.quoted_sentence
        # An independent check, not the guard's own normaliser.
        verbatim = bool(quoted) and quoted.casefold() in headline.casefold()

        print(f"PARSED   : relevant={extraction.relevant} ticker={extraction.ticker} "
              f"type={extraction.event_type} direction={extraction.direction} "
              f"confidence={extraction.confidence}")
        print(f"SUMMARY  : {extraction.summary}")
        print(f"QUOTE    : {quoted!r}")
        print(f"IN TEXT  : {'yes' if verbatim else 'NO — the model did not quote the source'}")
        print(f"GUARDS   : {outcome.status} ({outcome.reason})")

        if not verbatim:
            print("VERDICT  : FAIL — the model quoted something that is not in the source")
            failures += 1
        elif extraction.relevant and outcome.ok:
            print("VERDICT  : usable event")
        elif extraction.relevant:
            print("VERDICT  : FAIL — flagged as an event but the guards rejected it")
            failures += 1
        else:
            print("VERDICT  : judged not an event (a correct outcome for noise)")
        print()

    print("=" * 78)
    print(f"{len(headlines) - failures}/{len(headlines)} headlines passed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
