"""Every scheduled run of the Catalyst Radar workflows, oldest first.

If the weekly evaluation's cron is on time while the daily collection's is
not, the cause is in the daily workflow. If both are late, it is the
repository.
"""
from __future__ import annotations

import json
import subprocess

REPO = "donne4real/catalyst-radar"

payload = json.loads(subprocess.run(
    ["gh", "api", f"repos/{REPO}/actions/runs?per_page=100"],
    capture_output=True,
).stdout.decode("utf-8"))["workflow_runs"]

for run in sorted(payload, key=lambda r: r["created_at"]):
    if run["event"] != "schedule":
        continue
    print(f"{run['created_at']}  {run['name']:40} {run['conclusion']}")
