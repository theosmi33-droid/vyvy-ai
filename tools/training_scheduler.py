#!/usr/bin/env python3
"""The next planned cloud training that is due, from research/training_plan.json. One entry per call, every entry exactly once.

An entry is DUE when its status is `open`, its `not_before` time has passed and every entry it depends on is `done`. The workflow that calls this (.github/workflows/training-window.yml) marks the entry
`dispatched` and pushes the plan BEFORE it starts the target workflow, so that a second start sees the mark; the target workflow checks the Kaggle quota on its own and stops when it is not enough.
Only workflows and inputs of a short allow list are accepted: the plan is data, never a command.

    python tools/training_scheduler.py next [--plan research/training_plan.json] [--now 2026-12-12T00:20:00Z]    prints the due entry as JSON, or {}
    python tools/training_scheduler.py reconcile RUNS.json     entries whose start failed at a gate of the workflow go back to open (at most 3 starts)
    python tools/training_scheduler.py mark ID STATUS [--note TEXT]                                               sets the status (dispatched, done, failed, open, blocked)
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

PLAN = Path(__file__).resolve().parents[1] / "research" / "training_plan.json"
ALLOWED_WORKFLOWS = {"router-train.yml"}
ALLOWED_INPUTS = {"optim": r"adamw_torch|adafactor", "precision": r"fp16|fp32", "external": r"research/data/[A-Za-z0-9_.-]+\.jsonl", "mode": r"push|collect", "slug": r"[a-z0-9][a-z0-9-]{2,40}", "train_n": r"[0-9]{3,6}", "epochs": r"[0-9](\.[0-9])?", "base": r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", "base_rev": r"[0-9a-f]{40}"}
STATUSES = {"open", "dispatched", "done", "failed", "blocked"}  # blocked: held back on purpose (a decision of the owner or a license question), never due


def load(path: Path = PLAN) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def parse(ts: str) -> dt.datetime:
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))


def valid(entry: dict) -> list[str]:
    """Reasons why an entry must not be started (empty list = fine)."""
    why = []
    if entry.get("workflow") not in ALLOWED_WORKFLOWS:
        why.append(f"workflow not allowed: {entry.get('workflow')}")
    for k, v in (entry.get("inputs") or {}).items():
        if k not in ALLOWED_INPUTS or not re.fullmatch(ALLOWED_INPUTS[k], str(v)):
            why.append(f"input not allowed: {k}")
    for k in ("hypothesis", "success", "abort", "not_before"):
        if not entry.get(k):
            why.append(f"missing {k}")
    return why


def due(plan: dict, now: dt.datetime) -> dict | None:
    status = {e["id"]: e["status"] for e in plan["entries"]}
    for e in plan["entries"]:
        if e["status"] != "open" or parse(e["not_before"]) > now or any(status.get(d) != "done" for d in e.get("depends_on", [])):
            continue
        if valid(e):
            continue
        return e
    return None


def mark(plan: dict, entry_id: str, new: str, note: str = "", now: dt.datetime | None = None) -> dict:
    if new not in STATUSES:
        raise ValueError(new)
    for e in plan["entries"]:
        if e["id"] == entry_id:
            e["status"] = new
            e.setdefault("history", []).append({"at": (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"), "status": new, **({"note": note} if note else {})})
            return plan
    raise KeyError(entry_id)


MAX_ATTEMPTS = 3


def reconcile(plan: dict, runs: list[dict], now: dt.datetime | None = None) -> list[str]:
    """Recover entries whose START failed: an entry is marked `dispatched` BEFORE its workflow starts (so that no second start can happen); when that workflow then stops at one of its own gates (quota, busy slots,
    a broken input) the entry would stay `dispatched` for ever. `runs` are the runs of the target workflow: {"displayTitle", "status", "conclusion", "createdAt"}; a run belongs to an entry when its title names the slug of the
    entry and it began after the entry was dispatched. An entry goes back to `open` when at least one such run exists, every one of them is completed without success, and fewer than MAX_ATTEMPTS starts were made.
    A run that is still going, or one that succeeded (the kernel is on Kaggle then, the collector follows it), keeps the entry as it is. Returns the notes of the changes."""
    notes: list[str] = []
    for e in plan["entries"]:
        if e.get("status") != "dispatched":
            continue
        starts = [h for h in e.get("history", []) if h.get("status") == "dispatched"]
        if not starts:
            continue
        slug = (e.get("inputs") or {}).get("slug", "")
        since = starts[-1]["at"]
        mine = [r for r in runs if slug and slug in str(r.get("displayTitle", "")) and str(r.get("createdAt", "")) >= since]
        if not mine or any(r.get("status") != "completed" for r in mine) or any(r.get("conclusion") == "success" for r in mine):
            continue
        if len(starts) >= MAX_ATTEMPTS:
            mark(plan, e["id"], "failed", note=f"{len(starts)} Starts ohne Erfolg", now=now)
            notes.append(f"{e['id']}: failed nach {len(starts)} Starts")
        else:
            mark(plan, e["id"], "open", note=f"Start {len(starts)} scheiterte an einem Tor des Arbeitsablaufs: erneut fällig", now=now)
            notes.append(f"{e['id']}: wieder offen nach Start {len(starts)}")
    return notes


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("next")
    n.add_argument("--plan", type=Path, default=PLAN)
    n.add_argument("--now")
    rc = sub.add_parser("reconcile")
    rc.add_argument("runs", type=Path, help="JSON list of runs of the target workflow (gh run list --json displayTitle,status,conclusion,createdAt)")
    rc.add_argument("--plan", type=Path, default=PLAN)
    m = sub.add_parser("mark")
    m.add_argument("id")
    m.add_argument("status")
    m.add_argument("--plan", type=Path, default=PLAN)
    m.add_argument("--note", default="")
    a = ap.parse_args(argv)
    plan = load(a.plan)
    if a.cmd == "next":
        e = due(plan, parse(a.now) if a.now else dt.datetime.now(dt.timezone.utc))
        print(json.dumps({k: e[k] for k in ("id", "workflow", "inputs")} if e else {}, ensure_ascii=False))
        return 0
    if a.cmd == "reconcile":
        notes = reconcile(plan, json.loads(a.runs.read_text(encoding="utf-8")))
        if notes:
            a.plan.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(json.dumps({"changed": notes}, ensure_ascii=False))
        return 0
    a.plan.write_text(json.dumps(mark(plan, a.id, a.status, a.note), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
