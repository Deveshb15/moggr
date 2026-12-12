"""Hermes cron script (no_agent): GitHub Actions runs that failed since the last check, on GITHUB_OWNER's public repos.
Uses the public API without a token (60 calls an hour; about 11 a run), so no GitHub credential lives on the droplet.
Private repos need a token and aren't covered. Prints nothing (a silent run) when there's nothing new."""
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

OWNER = os.environ.get("GITHUB_OWNER") or sys.exit("set GITHUB_OWNER to your GitHub user or org")
home = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
seen_file = home / "scripts/.ci_failures_seen.json"


def get(path):
    req = urllib.request.Request(f"https://api.github.com{path}", headers={"Accept": "application/vnd.github+json",
                                                                          "User-Agent": "zoro-ci-check"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


try:
    repos = get(f"/users/{OWNER}/repos?sort=pushed&per_page=10")
    week = datetime.now(timezone.utc) - timedelta(days=7)
    active = [r["name"] for r in repos if datetime.fromisoformat(r["pushed_at"].replace("Z", "+00:00")) > week]
except (OSError, ValueError, KeyError):
    sys.exit(0)  # GitHub down or rate-limited: try again next hour
runs = []
for name in active:
    try:
        runs += get(f"/repos/{OWNER}/{name}/actions/runs?per_page=5").get("workflow_runs", [])
    except (OSError, ValueError):
        continue  # e.g. a repo without Actions
first = not seen_file.exists()
seen = set(json.loads(seen_file.read_text())) if not first else set()
failed = [r for r in runs if r.get("conclusion") == "failure" and r["id"] not in seen]
seen_file.write_text(json.dumps(sorted(seen | {r["id"] for r in runs})[-1000:]))
if failed and not first:  # the first run only records what's already there
    print("CI failed:")
    for r in failed[:10]:
        print(f"- {r['repository']['name']}: {r['name']} on {r['head_branch']} — {r['html_url']}")
