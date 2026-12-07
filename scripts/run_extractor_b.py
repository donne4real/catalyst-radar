"""Run extractor B over the shared sample, and measure what it cost.

The pilot exists to measure, not to assume. Before a full run, this answers
three questions with numbers instead of estimates:

* how long one headline takes on the Space,
* how often the model answers with usable JSON rather than prose,
* how much of the ZeroGPU quota that consumes.

The run is resumable: a headline that has already been read is not read
again, so an interrupted run continues where it stopped instead of starting
over and burning the quota twice.

    python scripts/run_extractor_b.py --pilot 10
    python scripts/run_extractor_b.py --full
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))

from catalyst_radar.config import load_settings  # noqa: E402
from catalyst_radar.eval.sample import read_sample_keys  # noqa: E402
from catalyst_radar.extract.providers import build_extractor  # noqa: E402
from catalyst_radar.extract.runner import extract_news  # noqa: E402
from catalyst_radar.storage import Store  # noqa: E402

SAMPLE = PROJECT / "labels" / "ab_sample.txt"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--space", required=True, help="The Space id, e.g. owner/name.")
    parser.add_argument("--model", default=None, help="The model the Space is running.")
    parser.add_argument("--pilot", type=int, default=None,
                        help="Only read this many headlines — the pilot run.")
    parser.add_argument("--full", action="store_true", help="Read the whole sample.")
    parser.add_argument("--workers", type=int, default=1,
                        help="How many headlines to read at once. One keeps the "
                             "Space's queue short and the measurement clean.")
    parser.add_argument("--out", type=Path, default=None,
                        help="Write the measurement to this file.")
    args = parser.parse_args()

    if not args.pilot and not args.full:
        parser.print_help()
        return 1

    settings = load_settings(PROJECT / "config" / "settings.yaml")
    keys = read_sample_keys(SAMPLE)
    if not keys:
        raise SystemExit(f"{SAMPLE} has no headlines in it")

    limit = args.pilot if args.pilot else None
    extractor = build_extractor("hf-zero", space_id=args.space)

    started = time.perf_counter()
    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        stats = extract_news(
            settings, store, extractor,
            limit=limit, article_keys=keys,
            run_id=run_id, max_workers=args.workers,
        ).as_dict()
        store.finish_run(
            run_id, articles_new=0, articles_dupes=0, filings_new=0,
            notes=f"extract {extractor.name} channel=news sample",
        )
    elapsed = time.perf_counter() - started

    attempted = stats.get("attempted", 0)
    measurement = {
        "extractor": extractor.name,
        "space": args.space,
        "model": args.model,
        "mode": "pilot" if args.pilot else "full",
        "sample_size": len(keys),
        "attempted": attempted,
        "relevant": stats.get("relevant", 0),
        "usable": stats.get("usable", 0),
        "errors": stats.get("errors", 0),
        "invalid": stats.get("invalid", 0),
        "elapsed_seconds": round(elapsed, 2),
        "seconds_per_headline": (
            round(elapsed / attempted, 2) if attempted else None
        ),
        "stats": stats,
    }

    print(json.dumps(measurement, indent=2, default=str))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(measurement, indent=2, default=str), encoding="utf-8")
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
