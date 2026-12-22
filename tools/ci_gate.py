#!/usr/bin/env python3
"""Release gate for the remote main: which commit did the public checks really test, did they pass, are they still running, how many tests were skipped?

Background: from faf1858 on the public Tests run was red for twelve landings and nobody read it. A green local run says nothing about the remote; a green run of an OLDER commit says nothing about the
head. This tool answers for the head of origin/main and for each REQUIRED workflow separately:

  GREEN    the newest relevant run succeeded and no later commit changed a file that the workflow listens to
  RED      the newest relevant run failed (or a later commit that the workflow listens to has a failed run)
  PENDING  a run that covers the head is queued or in progress (never counted as green)
  UNKNOWN  no run covers the head (path filter, run missing, GitHub unreachable): not green either

A workflow with a path filter (Tests) is only run for pushes that touch those paths; a bot commit that changes only research/state.json starts no Tests run. A run of an ancestor therefore covers the head
exactly when no file between the run's commit and the head matches the filter. A cancelled run is ignored (the newer run that cancelled it is the one that counts).

The verdict is the worst of the required workflows: RED > PENDING > UNKNOWN > GREEN. Exit code 0 only for GREEN. Nothing is rewritten, no protection rule is changed.

    python3 tools/ci_gate.py check [--ref origin/main] [--base-only]   # the gate; --base-only: the state before the next landing (a red base must be repaired first)
    python3 tools/ci_gate.py summarize JUNIT.xml [...] [--sha SHA]     # counts of one test run as JSON, the parts of tests.yml added up (uploaded there as artifact tests-result)

Where it belongs in the landing process: `python3 tools/ci_gate.py check --base-only` BEFORE every push to main (the push step is not part of this repository and is not changed here; a red or unknown base is repaired first), and
`.github/workflows/main-red-alert.yml` on the provider side opens an issue as soon as a required run of main fails.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {"tests.yml": "Tests", "protected-data.yml": "Protected data"}
ORDER = {"GREEN": 0, "UNKNOWN": 1, "PENDING": 2, "RED": 3}


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)


def path_filter(workflow_text: str) -> list[str] | None:
    """The `paths:` of the push trigger when it is written as one flow list; None when the workflow has no filter (every push starts it)."""
    on = workflow_text.split("\njobs:", 1)[0]
    push = re.search(r"(?m)^  push:\n((?:    .*\n)+)", on)
    if not push:
        return None
    m = re.search(r"paths:\s*(\[.*\])", push.group(1))
    return json.loads(m.group(1)) if m else None


def matches(path: str, patterns: list[str] | None) -> bool:
    if patterns is None:
        return True
    for p in patterns:
        if p.endswith("/**") and path.startswith(p[:-2]):
            return True
        if fnmatch.fnmatchcase(path, p):
            return True
    return False


def judge(head: str, runs: list[dict], is_ancestor, changed_between, patterns: list[str] | None) -> dict:
    """Verdict of ONE workflow for `head`. runs: newest first, each {id, sha, status, conclusion}. is_ancestor(sha, head) and changed_between(sha, head) -> list of paths come from git."""
    relevant = [r for r in runs if r.get("conclusion") != "cancelled" and (r["sha"] == head or is_ancestor(r["sha"], head))]
    if not relevant:
        return {"state": "UNKNOWN", "why": "kein Lauf für diesen Stand oder einen Vorgänger gefunden", "run": None}
    run = relevant[0]
    touched = [] if run["sha"] == head else [p for p in changed_between(run["sha"], head) if matches(p, patterns)]
    covered = not touched
    if run["status"] != "completed":
        return {"state": "PENDING", "why": "Lauf läuft noch" if covered else "Lauf eines Vorgängers läuft noch, später geänderte Dateien sind nicht abgedeckt", "run": run["id"], "tested": run["sha"]}
    if run["conclusion"] != "success":
        return {"state": "RED", "why": f"Lauf endete mit {run['conclusion']}", "run": run["id"], "tested": run["sha"]}
    if not covered:
        return {"state": "UNKNOWN", "why": f"nach dem grünen Lauf von {run['sha'][:7]} änderten Commits {len(touched)} Datei(en) im Auslösebereich, ohne neuen Lauf", "run": run["id"], "tested": run["sha"]}
    return {"state": "GREEN", "why": "grüner Lauf deckt den Stand ab" + ("" if run["sha"] == head else f" (Lauf auf {run['sha'][:7]}, danach keine Datei im Auslösebereich geändert)"), "run": run["id"], "tested": run["sha"]}


def combine(parts: dict[str, dict]) -> str:
    return max((p["state"] for p in parts.values()), key=lambda s: ORDER[s], default="UNKNOWN")


def summarize(junit_paths: str | list[str], sha: str = "") -> dict:
    """Counts of one pytest junit file, or of the files of all parts together: passed, failed, errors, skipped (with the reasons that are named most often)."""
    suites = []
    for path in [junit_paths] if isinstance(junit_paths, str) else junit_paths:
        root = ET.parse(path).getroot()
        suites += [root] if root.tag == "testsuite" else list(root)
    total = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    reasons: dict[str, int] = {}
    skipped: list[dict] = []
    for s in suites:
        for k in total:
            total[k] += int(s.get(k, 0))
        for case in s.iter("testcase"):
            sk = case.find("skipped")
            if sk is not None:
                msg = (sk.get("message") or "ohne Grund")[:100]
                reasons[msg] = reasons.get(msg, 0) + 1
                skipped.append({"classname": case.get("classname", ""), "name": case.get("name", ""), "reason": msg})
    passed = total["tests"] - total["failures"] - total["errors"] - total["skipped"]
    by_class, unclassified = classify_skips(skipped)
    return {"sha": sha, **total, "passed": passed, "skip_reasons": dict(sorted(reasons.items(), key=lambda kv: -kv[1])[:5]), "skipped_by_class": by_class, "unclassified_skips": unclassified}


SKIP_CLASSES = ROOT / "tests" / "skip_classes.json"


def classify_skips(skipped: list[dict], mapping: dict | None = None) -> tuple[dict[str, int], list[str]]:
    """Skipped tests counted by the class of their module (tests/skip_classes.json); a module that is not in the file is named: a skip must not disappear into a green run."""
    mapping = mapping if mapping is not None else (json.loads(SKIP_CLASSES.read_text(encoding="utf-8"))["modules"] if SKIP_CLASSES.exists() else {})
    counts: dict[str, int] = {}
    unknown: list[str] = []
    for sk in skipped:
        module = (sk["classname"].split(".")[1] if sk["classname"].startswith("tests.") and "." in sk["classname"][6:] else sk["classname"].replace("tests.", "")) + ".py"
        cls = mapping.get(module)
        if cls is None:
            unknown.append(module) if module not in unknown else None
            cls = "unclassified"
        counts[cls] = counts.get(cls, 0) + 1
    return counts, unknown


def _runs(workflow: str) -> list[dict] | None:
    """Runs of one workflow on main, newest first, with the commit each one executed (gh_api.runs leaves it out, so the raw answer is read)."""
    sys.path.insert(0, str(ROOT / "tools"))
    import gh_api

    got, _ = gh_api.api(f"repos/{gh_api.REPO}/actions/workflows/{workflow}/runs?branch=main&per_page=30")
    if not isinstance(got, dict):
        return None
    return [{"id": r.get("id"), "sha": r.get("head_sha", ""), "status": r.get("status", ""), "conclusion": r.get("conclusion") or "", "event": r.get("event", "")} for r in got.get("workflow_runs", [])]


def test_counts(run_id: int) -> dict | None:
    """The counts that tests.yml uploads as artifact `tests-result` (passed, failed, skipped with reasons); None when the run has none (older runs) or the download fails."""
    import tempfile

    dest = Path(tempfile.mkdtemp(prefix="ci_gate_")) / "a"
    done = subprocess.run(["gh", "run", "download", str(run_id), "-n", "tests-result", "-D", str(dest)], capture_output=True, text=True, timeout=120)
    f = dest / "tests-result.json"
    return json.loads(f.read_text(encoding="utf-8")) if done.returncode == 0 and f.exists() else None


def check(ref: str = "origin/main", base_only: bool = False) -> dict:
    head = git("rev-parse", "--verify", f"{ref}^{{commit}}").stdout.strip()
    if not head:
        return {"verdict": "UNKNOWN", "why": f"{ref} unbekannt (git fetch fehlt?)", "workflows": {}}
    ahead = git("rev-list", "--count", f"{ref}..HEAD").stdout.strip()
    parts: dict[str, dict] = {}
    for wf, name in REQUIRED.items():
        text = git("show", f"{head}:.github/workflows/{wf}").stdout
        runs = _runs(wf)
        if runs is None or not text:
            parts[name] = {"state": "UNKNOWN", "why": "GitHub nicht erreichbar oder Workflow fehlt", "run": None}
            continue
        parts[name] = judge(head, runs, lambda sha, h: git("merge-base", "--is-ancestor", sha, h).returncode == 0,
                            lambda a, b: git("diff", "--name-only", f"{a}..{b}").stdout.split(), path_filter(text))
    tests = parts.get("Tests", {})
    if tests.get("run"):
        tests["counts"] = test_counts(tests["run"]) or "nicht verfügbar (Lauf vor Einführung des Ergebnisartefakts)"
    verdict = combine(parts)
    out = {"remote_head": head, "ref": ref, "local_commits_not_on_remote": int(ahead or 0), "verdict": verdict, "workflows": parts, "release_state": "freigabefähig" if verdict == "GREEN" else "nicht freigabefähig"}
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--ref", default="origin/main")
    c.add_argument("--base-only", action="store_true", help="state before the next landing: PENDING passes with a warning, RED and UNKNOWN stop")
    s = sub.add_parser("summarize")
    s.add_argument("junit", nargs="+")
    s.add_argument("--sha", default="")
    a = ap.parse_args(argv)
    if a.cmd == "summarize":
        print(json.dumps(summarize(a.junit, a.sha), ensure_ascii=False))
        return 0
    git("fetch", "-q", "origin")
    res = check(a.ref)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    if a.base_only:
        return 0 if res["verdict"] in ("GREEN", "PENDING") else 1
    return 0 if res["verdict"] == "GREEN" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
