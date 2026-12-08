"""Why did the scheduled run start so late?

GitHub's API records two times for a run: `created_at` (when the run was
queued) and `run_started_at` (when a runner picked it up). A gap between the
cron time and `created_at` means the scheduler delivered the event late; a
gap between `created_at` and `run_started_at` means the job sat in the queue
waiting for capacity. They need different fixes.
"""
from __future__ import annotations

import json
import subprocess

REPO = "donne4real/catalyst-radar"

runs = json.loads(subprocess.run(
    ["gh", "api", f"repos/{REPO}/actions/runs?per_page=20"],
    capture_output=True,
).stdout.decode("utf-8"))["workflow_runs"]

for run in runs:
    if run["event"] != "schedule":
        continue
    created = run["created_at"]
    started = run["run_started_at"]
    print(f"{run['name']}")
    print(f"  queued  (created_at)     : {created}")
    print(f"  started (run_started_at) : {started}")
    print(f"  queue wait               : {run.get('run_started_at')} minus {created}")
    print(f"  conclusion               : {run['conclusion']}")
    print()
