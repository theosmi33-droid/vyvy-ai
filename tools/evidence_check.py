#!/usr/bin/env python3
"""Evidence chain of one claimed change: is it really in the commit, on the remote main, and did a cloud run execute a commit that contains it? (After commit d3f244f named a correction it did not contain.)

Stages, each only if the one before holds: COMMITTED (the commit exists and changes every named path; with --contains also the given text is added in one of them), PUSHED (the commit is an ancestor of
origin/main), CI_EXECUTED (the named run's head commit contains the commit). Whether the relevant code path was REACHED and the test FAILS against the old version is the job of the test itself (see
tests/test_contract_answer.py: path test plus negative control); this tool does not claim VERIFIED or QUALIFIED.

    python tools/evidence_check.py <commit> <path> [<path> ...] [--contains TEXT] [--run RUN_ID]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True)


def stages(commit: str, paths: list[str], contains: str = "", run_head: str | None = None) -> dict:
    out: dict = {"commit": commit, "paths": paths, "COMMITTED": False, "PUSHED": False, "CI_EXECUTED": None, "why": []}
    full = git("rev-parse", "--verify", f"{commit}^{{commit}}")
    if full.returncode:
        out["why"].append("commit unknown")
        return out
    sha = full.stdout.strip()
    out["commit"] = sha
    changed = set(git("show", "--name-only", "--format=", sha).stdout.split())
    missing = [p for p in paths if p not in changed]
    if missing:
        out["why"].append(f"not changed in the commit: {', '.join(missing)}")
        return out
    if contains:
        added = [line[1:] for line in git("show", "--format=", sha, "--", *paths).stdout.splitlines() if line.startswith("+") and not line.startswith("+++")]
        if not any(contains in line for line in added):
            out["why"].append(f"text not added by the commit: {contains!r}")
            return out
    out["COMMITTED"] = True
    out["PUSHED"] = git("merge-base", "--is-ancestor", sha, "origin/main").returncode == 0
    if not out["PUSHED"]:
        out["why"].append("not on origin/main")
        return out
    if run_head is not None:
        out["CI_EXECUTED"] = git("merge-base", "--is-ancestor", sha, run_head).returncode == 0
        if not out["CI_EXECUTED"]:
            out["why"].append(f"run head {run_head[:9]} does not contain the commit")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("commit")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--contains", default="")
    ap.add_argument("--run", default="")
    a = ap.parse_args(argv)
    head = None
    if a.run:
        r = subprocess.run(["gh", "run", "view", a.run, "--json", "headSha"], capture_output=True, text=True)
        head = json.loads(r.stdout)["headSha"] if r.returncode == 0 else ""
    res = stages(a.commit, a.paths, a.contains, head)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res["COMMITTED"] and res["PUSHED"] and res["CI_EXECUTED"] is not False else 1


if __name__ == "__main__":
    sys.exit(main())
