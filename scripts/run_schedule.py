"""Show when each run was triggered, and how late a scheduled run was.

A scheduled workflow that starts twelve hours after its cron time is a
different fact from one that starts on time, and the difference decides
whether the fix belongs in the workflow or in the platform.
"""
from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone

REPO = "donne4real/catalyst-radar"

runs = json.loads(subprocess.run(
    ["gh", "api", f"repos/{REPO}/actions/runs?per_page=20"],
    capture_output=True,
).stdout.decode("utf-8"))["workflow_runs"]

print(f"{'started':20} {'event':16} {'conclusion':10} name")
for run in runs:
    started = run["run_started_at"] or run["created_at"]
    try:
        when = datetime.fromisoformat(started.replace("Z", "+00:00"))
    except ValueError:
        when = None
    note = ""
    if run["event"] == "schedule" and when:
        delay = when - when.replace(hour=6, minute=17, second=0, microsecond=0)
        note = f"   (cron was 06:17 UTC, {delay})"
    print(f"{started:20} {run['event']:16} {str(run['conclusion']):10} {run['name']}{note}")
