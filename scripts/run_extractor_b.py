"""Run extractor B over the shared sample, and measure what it cost.

The pilot exists to measure, not to assume. Before a full run, this answers
three questions with numbers instead of estimates:

* how long one headline takes on the Space,
* how often the model answers with usable JSON rather than prose,
* how much of the ZeroGPU quota that consumes.

The run is resumable: a headline that has already been read is not read
again, so an interrupted run continues where it stopped instead of starting
over and burning the quota twice.

**The pilot measures; it does not choose.** The model and the sample size are
picked from the pilot's timing and its JSON-validity rate, never from its
accuracy. The 50 hand labels are the evaluation set, so choosing a model on
them and then reporting their accuracy would be choosing on the answer. A
pilot over labelled headlines is a smoke test — it shows whether the model
answers with usable JSON about real events — and a bad result there means
"fix the contract and run again", not "try another model".

    python scripts/run_extractor_b.py --dry-run
    python scripts/run_extractor_b.py --pilot 10
    python scripts/run_extractor_b.py --pilot 12 --labelled 12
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
from catalyst_radar.eval.ablation import load_labels  # noqa: E402
from catalyst_radar.eval.sample import labelled_subset, read_sample_keys  # noqa: E402
from catalyst_radar.extract.providers import build_extractor  # noqa: E402
from catalyst_radar.extract.runner import extract_news  # noqa: E402
from catalyst_radar.storage import Store  # noqa: E402

SAMPLE = PROJECT / "labels" / "ab_sample.txt"
LABELS = PROJECT / "labels" / "labelled.jsonl"

# The model the Space's own code loads when nothing is set. The measurement
# names the model, so this has to agree with `space/app.py`.
SPACE_DEFAULT_MODEL = "Qwen/Qwen2.5-7B-Instruct"


def space_model(space_id: str | None) -> str | None:
    """The model the Space is actually running.

    A measurement that does not name the model is a measurement about
    nothing. The Space's own `MODEL_ID` variable wins; the Space's code
    default is the fallback. It is read from the Hub rather than typed in, so
    the record cannot claim a model the Space was not running.
    """
    if not space_id:
        return None
    try:
        from huggingface_hub import HfApi
        variables = HfApi().get_space_variables(space_id) or {}
    except Exception:
        return SPACE_DEFAULT_MODEL
    value = variables.get("MODEL_ID")
    if value is None:
        return SPACE_DEFAULT_MODEL
    # The Hub returns a variable object, not a string, so its value has to be
    # taken off it. A measurement that recorded the object would record
    # nothing a reader could use.
    value = getattr(value, "value", value)
    return value or SPACE_DEFAULT_MODEL


def preview(settings, keys: list[str], limit: int | None, space_id: str | None) -> int:
    """Show what a run would read, without reading anything.

    The pilot costs GPU minutes, and the Space has to be built and billed
    before the first headline comes back. So before any of that, this answers
    the questions that can be answered for free: does the sample resolve to
    real headlines in the store, which headlines would the pilot read, and how
    many of them are hand-labelled — because a pilot that includes labelled
    headlines also gives a first accuracy reading rather than only a timing.

    No network call is made and no quota is spent.
    """
    extractor_name = f"hf-zero:{space_id}" if space_id else "hf-zero:dry-run"
    with Store(settings.db_path()) as store:
        rows = store.pending_articles(
            extractor_name, limit=limit, article_keys=keys
        )

    labels = load_labels(LABELS)
    headlines = []
    for row in rows:
        label = labels.get(row["title_hash"])
        headlines.append(
            {
                "title": row["title"],
                "source": row["source"],
                "published_at": row["published_at"],
                "title_hash": row["title_hash"],
                "hand_labelled": bool(label),
                "label": (label or {}).get("relevant"),
            }
        )

    labelled = sum(1 for h in headlines if h["hand_labelled"])
    preview_doc = {
        "sample_file": str(SAMPLE),
        "sample_keys": len(keys),
        "offered": len(rows),
        "hand_labelled_in_the_offered_set": labelled,
        "note": (
            "the gap between sample_keys and offered is the headlines that are "
            "syndicated copies or that this extractor has already read"
        ),
        "headlines": headlines,
    }
    print(json.dumps(preview_doc, indent=2, default=str))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--space", default=None,
                        help="The Space id, e.g. owner/name.")
    parser.add_argument("--model", default=None, help="The model the Space is running.")
    parser.add_argument("--pilot", type=int, default=None,
                        help="Only read this many headlines — the pilot run.")
    parser.add_argument("--labelled", type=int, default=None,
                        help="Read this many hand-labelled headlines instead of "
                             "the newest ones. The pilot then shows accuracy as "
                             "well as timing.")
    parser.add_argument("--full", action="store_true", help="Read the whole sample.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what the run would read. No calls, no quota.")
    parser.add_argument("--workers", type=int, default=1,
                        help="How many headlines to read at once. One keeps the "
                             "Space's queue short and the measurement clean.")
    parser.add_argument("--out", type=Path, default=None,
                        help="Write the measurement to this file.")
    args = parser.parse_args()

    if not args.pilot and not args.full and not args.dry_run:
        parser.print_help()
        return 1
    if not args.dry_run and not args.space:
        parser.error("--space is required unless --dry-run is given")

    settings = load_settings(PROJECT / "config" / "settings.yaml")
    keys = read_sample_keys(SAMPLE)
    if not keys:
        raise SystemExit(f"{SAMPLE} has no headlines in it")

    limit = args.pilot if args.pilot else None

    if args.labelled is not None:
        # The pilot would otherwise read the newest headlines, and those are
        # almost never hand-labelled, so it would measure the time and the
        # JSON validity and say nothing about accuracy.
        wanted = args.labelled
        if args.pilot:
            wanted = min(wanted, args.pilot)
        keys = labelled_subset(keys, load_labels(LABELS), wanted)
        if not keys:
            raise SystemExit(
                "no hand-labelled headline is inside the sample — the labels "
                "and the sample have to describe the same corpus"
            )
        limit = None

    if args.dry_run:
        return preview(settings, keys, limit, args.space)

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
        "model": args.model or space_model(args.space),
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
