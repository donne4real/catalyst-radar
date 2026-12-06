#!/usr/bin/env python
"""Run a collection.

A thin wrapper so the project runs from a clone without being installed:
it puts `src/` on the path and hands over to the CLI.

    python scripts/run_daily.py
    python scripts/run_daily.py --limit 5 --skip-gdelt
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from catalyst_radar.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(["collect", *sys.argv[1:]]))
