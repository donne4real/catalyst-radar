#!/usr/bin/env python
"""Run any Catalyst Radar command from a clone, without installing.

    python scripts/cr.py collect
    python scripts/cr.py report
    python scripts/cr.py counts

`scripts/run_daily.py` is the shorthand for `cr.py collect`.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from catalyst_radar.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
