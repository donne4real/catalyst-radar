"""Show each step of a GitHub Actions run and its conclusion."""
from __future__ import annotations

import json
import subprocess
import sys

repo = sys.argv[1]
run_id = sys.argv[2]

payload = json.loads(subprocess.run(
    ["gh", "run", "view", run_id, "--repo", repo, "--json", "conclusion,status,workflowName,jobs"],
    capture_output=True,
).stdout.decode("utf-8"))

print(f"{payload.get('workflowName')}: {payload.get('status')} / {payload.get('conclusion')}")
for job in payload.get("jobs", []):
    print(f"  job: {job.get('name')} — {job.get('conclusion')}")
    for step in job.get("steps", []):
        print(f"    {str(step.get('conclusion') or step.get('status')):10} {step.get('name')}")
