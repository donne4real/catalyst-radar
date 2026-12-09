"""Local Pre-Market / Post-Open Action Board runner (bypasses GitHub cron delays).

Designed to be run directly at 08:15 ET (pre-market brief) and 09:45 ET
(post-open confirmation) via terminal or Windows Task Scheduler.

Usage:
    python scripts/run_premarket.py                 # full refresh + live quotes
    python scripts/run_premarket.py --quick         # skip full SEC signals sweep
    python scripts/run_premarket.py --universe config/universe-sp400.txt
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(cmd: list[str], env: dict[str, str], *, allow_fail: bool = False) -> None:
    print(f"\n>>> {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd=ROOT, env=env)
    if proc.returncode != 0 and not allow_fail:
        raise SystemExit(proc.returncode)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the local Pre-Market Action Board pipeline.")
    parser.add_argument("--quick", action="store_true",
                        help="Skip Form 4/13D sweep and price history fetch; refresh news + live quotes only.")
    parser.add_argument("--since-days", type=int, default=2,
                        help="Action Board window in days (default: 2).")
    parser.add_argument("--universe", type=str, default=None,
                        help="Optional universe file override (e.g. config/universe-sp400.txt).")
    parser.add_argument("--skip-extract", action="store_true",
                        help="Skip Gemini extraction (use existing extractions + live quotes).")
    args = parser.parse_args(argv)

    env = dict(os.environ)
    if args.universe:
        env["CATALYST_UNIVERSE_FILE"] = args.universe

    py = sys.executable
    _run([py, "-m", "catalyst_radar", "discover", "--since-days", str(args.since_days), "--max-pages", "3", "--max-form4", "100"], env, allow_fail=True)
    _run([py, "-m", "catalyst_radar", "collect", "--no-history", "--skip-gdelt"], env)
    if not args.universe:
        mid_env = dict(env, CATALYST_UNIVERSE_FILE="config/universe-sp400.txt")
        _run([py, "-m", "catalyst_radar", "collect", "--no-history", "--skip-edgar", "--skip-gdelt"], mid_env, allow_fail=True)

    if not args.quick:
        _run([py, "-m", "catalyst_radar", "sec-signals", "collect", "--since-days", "14"], env, allow_fail=True)

    if not args.skip_extract:
        _run([py, "-m", "catalyst_radar", "extract", "--channel", "news", "--extractor", "gemini", "--triage", "--market-wide", "--limit", "500", "--workers", "8"], env, allow_fail=True)
        _run([py, "-m", "catalyst_radar", "extract", "--channel", "filing", "--extractor", "gemini", "--market-wide", "--since-days", "2", "--limit", "30", "--workers", "2"], env, allow_fail=True)

    if not args.quick:
        _run([py, "-m", "catalyst_radar", "prices", "fetch", "--all", "--auto"], env, allow_fail=True)
        _run([py, "-m", "catalyst_radar", "prices", "fetch", "--active", "--since-days", "3", "--recent", "--days", "120"], env, allow_fail=True)
        _run([py, "-m", "catalyst_radar", "prices", "join", "--channel", "news", "--horizons", "1,5"], env, allow_fail=True)

    _run([py, "-m", "catalyst_radar", "report", "--since-days", str(args.since_days), "--live-quotes", "--out", "digest.md"], env)
    _run([py, "-m", "catalyst_radar", "publish", "--since-days", str(args.since_days), "--live-quotes", "--deep-brief", "--max-actionable", "8", "--out", "site/data"], env)
    _run([py, "-m", "catalyst_radar", "notify", "--board", "site/data/board.json"], env, allow_fail=True)
    _run([py, "-m", "catalyst_radar", "board", "--since-days", str(args.since_days), "--live-quotes", "--max-actionable", "8"], env)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
