"""Is the cron delay specific to this repository, or does the whole account
see it?

Every scheduled run of the Catalyst Radar daily collection has been created by
GitHub 9-13 hours after its cron time, and the job never waited in a queue -
so the scheduler itself delivered the event late. If the other repositories on
the account are on time, the cause is local to this one.
"""
from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone


def gh(*args) -> str:
    return subprocess.run(["gh", "api", *args], capture_output=True).stdout.decode("utf-8")


repos = json.loads(gh("user/repos?per_page=100&affiliation=owner"))
print(f"{len(repos)} repositories\n")

rows = []
for repo in repos:
    full = repo["full_name"]
    payload = json.loads(gh(f"repos/{full}/actions/runs?per_page=30") or "{}")
    for run in payload.get("workflow_runs", []):
        if run["event"] != "schedule":
            continue
        created = run["created_at"]
        rows.append((created, full, run["name"], run["conclusion"]))
        break  # the most recent scheduled run is enough

rows.sort(reverse=True)
print(f"{'created_at':22} {'repo':34} conclusion  workflow")
for created, full, name, conclusion in rows[:24]:
    print(f"{created:22} {full:34} {str(conclusion):10}  {name}")

print("\nThe most recent scheduled run on each repo, and how long ago it was:")
now = datetime.now(timezone.utc)
for created, full, name, conclusion in sorted(rows, key=lambda r: r[0], reverse=True):
    when = datetime.fromisoformat(created.replace("Z", "+00:00"))
    hours = (now - when).total_seconds() / 3600
    print(f"  {full:34} {created}  ({hours:5.1f} h ago)")
