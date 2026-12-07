"""List the recent GitHub Actions runs for a repository, one per line.

    python scripts/list_runs.py donne4real/catalyst-radar

The daily job is scheduled, so a failure is usually noticed a day late, and
the run list is the first thing to check. The failure itself is in
`run_failure.py`.
"""
from __future__ import annotations

import json
import subprocess
import sys


def main() -> int:
    repo = sys.argv[1] if len(sys.argv) > 1 else "donne4real/catalyst-radar"
    out = subprocess.run(
        [
            "gh", "run", "list", "--repo", repo, "--limit", "10",
            "--json",
            "databaseId,displayTitle,status,conclusion,workflowName,createdAt,headSha",
        ],
        capture_output=True,
    ).stdout.decode("utf-8")

    for run in json.loads(out):
        sha = (run.get("headSha") or "")[:8]
        print(
            f"{run['createdAt']}  {run.get('conclusion') or run.get('status'):9}  "
            f"{sha}  id={run['databaseId']}  {run.get('workflowName')}  |  "
            f"{run.get('displayTitle')}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
