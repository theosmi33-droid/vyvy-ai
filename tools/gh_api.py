#!/usr/bin/env python3
"""GitHub reads that survive a missing `gh`: the CLI when it is there and answers, else the REST API (token from GH_TOKEN or GITHUB_TOKEN, anonymous for a public repository).

The monitor that failed on 05.12.2026 called `gh` in a shell where it was not available and every line came back "err". Here a failure of one route falls through to
the next, and when none answers the caller gets None - the state "UNKNOWN", never a guess.

    python tools/gh_api.py runs [--workflow research-gpu.yml] [--limit 10]
    python tools/gh_api.py watch RUN_ID [RUN_ID ...]      # one line per change, ends when every run has ended (UNKNOWN does not end it)
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO = os.environ.get("GITHUB_REPOSITORY", "theosmi33-droid/vyvy-ai")


def via_gh(path: str) -> object | None:
    if not shutil.which("gh"):
        return None
    done = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=60)
    return json.loads(done.stdout) if done.returncode == 0 and done.stdout.strip() else None


def via_rest(path: str) -> object | None:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(f"https://api.github.com/{path.lstrip('/')}", headers=headers), timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None


def api(path: str) -> tuple[object | None, str]:
    """(answer, route). The route is "gh", "rest" or "none"."""
    for name, fn in (("gh", via_gh), ("rest", via_rest)):
        try:
            got = fn(path)
        except (OSError, subprocess.SubprocessError, ValueError):
            got = None
        if got is not None:
            return got, name
    return None, "none"


def runs(workflow: str | None = None, limit: int = 10) -> list[dict] | None:
    path = f"repos/{REPO}/actions/workflows/{workflow}/runs?per_page={limit}" if workflow else f"repos/{REPO}/actions/runs?per_page={limit}"
    got, _ = api(path)
    if not isinstance(got, dict):
        return None
    return [{"id": r["id"], "name": r.get("name"), "title": r.get("display_title"), "status": r.get("status"), "conclusion": r.get("conclusion"), "created": r.get("created_at")}
            for r in got.get("workflow_runs", [])]


def run_state(run_id: int | str) -> str:
    got, _ = api(f"repos/{REPO}/actions/runs/{run_id}")
    if not isinstance(got, dict):
        return "UNKNOWN"
    return got["status"] if got.get("status") != "completed" else f"completed:{got.get('conclusion')}"


def watch(ids: list[str], every: int = 45, limit_min: int = 28) -> int:
    last: dict[str, str] = {}
    deadline = time.time() + limit_min * 60
    while time.time() < deadline:
        for i in ids:
            s = run_state(i)
            if last.get(i) != s:
                last[i] = s
                print(f"{i} {s}", flush=True)
        if all(v.startswith("completed") for v in last.values()) and len(last) == len(ids):
            return 0
        time.sleep(every)
    return 1


def main(argv: list[str]) -> int:
    if argv[:1] == ["runs"]:
        wf = argv[argv.index("--workflow") + 1] if "--workflow" in argv else None
        limit = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else 10
        got = runs(wf, limit)
        print("UNKNOWN" if got is None else json.dumps(got, indent=1))
        return 0 if got is not None else 1
    if argv[:1] == ["watch"] and len(argv) > 1:
        return watch(argv[1:])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
