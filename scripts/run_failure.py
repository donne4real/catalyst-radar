"""Show why a GitHub Actions run failed.

    python scripts/run_failure.py donne4real/catalyst-radar 47856102957

The daily collection is scheduled, so when it fails the run is usually days
old and the reason is buried in a long log. This prints the run's metadata and
the tail of the failing step's output.
"""
from __future__ import annotations

import json
import subprocess
import sys


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 1
    repo, run_id = sys.argv[1], sys.argv[2]

    meta = subprocess.run(
        [
            "gh", "run", "view", run_id, "--repo", repo,
            "--json", "conclusion,workflowName,headSha,displayTitle,createdAt",
        ],
        capture_output=True,
    ).stdout.decode("utf-8")
    if meta.strip():
        print(json.dumps(json.loads(meta), indent=2))

    log = subprocess.run(
        ["gh", "run", "view", run_id, "--repo", repo, "--log-failed"],
        capture_output=True,
    ).stdout.decode("utf-8", errors="replace")

    lines = [line for line in log.splitlines() if line.strip()]
    print("\n".join(lines[-60:] if lines else ["(no failed-step output)"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
