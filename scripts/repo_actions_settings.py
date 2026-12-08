"""The repository's Actions settings.

Other repositories on this account fire their crons on time. This one does
not: the daily collection's cron fires 9-13 hours late and the weekly
evaluation's never fired at all. That points at the repository's settings
rather than at the cron expressions, so this reads them.
"""
from __future__ import annotations

import json
import subprocess

REPO = "donne4real/catalyst-radar"


def gh(path: str):
    result = subprocess.run(["gh", "api", path], capture_output=True)
    if result.returncode != 0:
        return {"_error": result.stderr.decode("utf-8", "replace").strip()[:200]}
    try:
        return json.loads(result.stdout.decode("utf-8"))
    except json.JSONDecodeError:
        return {"_raw": result.stdout.decode("utf-8", "replace")[:200]}


print("=== repository ===")
repo = gh(f"repos/{REPO}")
for key in ("private", "fork", "archived", "disabled", "visibility", "default_branch",
            "pushed_at", "open_issues_count"):
    print(f"  {key:18} {repo.get(key)}")

print("\n=== actions permissions ===")
print(" ", json.dumps(gh(f"repos/{REPO}/actions/permissions"), indent=2)[:600])

print("\n=== workflow permissions ===")
print(" ", json.dumps(gh(f"repos/{REPO}/actions/permissions/workflow"), indent=2)[:400])

print("\n=== each workflow's state ===")
workflows = gh(f"repos/{REPO}/actions/workflows")
for workflow in workflows.get("workflows", []):
    print(f"  {workflow['name']:40} state={workflow['state']:20} id={workflow['id']}")
    detail = gh(f"repos/{REPO}/actions/workflows/{workflow['id']}")
    print(f"      path={detail.get('path')}  state={detail.get('state')}")
