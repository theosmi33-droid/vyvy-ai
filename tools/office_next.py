#!/usr/bin/env python3
"""The office lane of the Heartbeat chain: choose the next permitted run from research/office_queue.json and dispatch it, with no session open.

It follows the pattern of the research controller (tools/research_controller.py): the CLAIM is written into the state file and committed BEFORE anything is dispatched, a run is assigned to its entry by
workflow and time, a failed run is retried with a back-off and a limit, nothing starts twice. It does not replace the controller: that one keeps the research experiments (leases, GPU quota); this lane keeps
the evaluation runs of the product (quant-office, model-compare), which need no lease because they run on the free hosted runners.

Safety: only workflows of ALLOWED, only inputs of that workflow that match their pattern, values without newlines; the queue is a file in the repository, so only a commit on main (owner rules apply)
changes what is dispatched. Nothing here writes code, edits a workflow or approves anything.

    python tools/office_next.py plan --out plan.json [--max-dispatch 3]     read queue, state and the runs; write the claims into the state file and the plan
    python tools/office_next.py dispatch plan.json                            dispatch what the plan lists (after the state commit)
    python tools/office_next.py status
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUEUE = ROOT / "research" / "office_queue.json"
STATE = ROOT / "research" / "office_queue_state.json"
VALUE = r"[A-Za-z0-9._,:/=\-\[\]\" '+@]{0,400}"
ALLOWED = {
    "quant-office.yml": {"cases_suite": r"clean|human|external|lab|isolation", "cases_seed": r"[123]", "repeat": r"\d{1,2}", "files": r"\[(?:\"[A-Za-z0-9._-]+\.gguf\"(?:,\s*)?)+\]", "server_flags": r"[a-z0-9 _-]{0,200}", "shard": r"\d{1,2}/\d{1,2}",
                       "ab": r"fast|ctx|enum", "engine_parts": r"1|", "engine_ctx": r"1|", "engine_fast": r"1|", "route_run_id": r"\d{6,14}|", "route_file": r"[A-Za-z0-9._-]+\.gguf|", "quant_run_id": r"\d{6,14}", "needle": r"true|false"},
    "model-compare.yml": {"run_big": r"\d{6,14}", "file_big": r"[A-Za-z0-9._-]+\.gguf", "run_small": r"\d{6,14}", "file_small": r"[A-Za-z0-9._-]+\.gguf", "flags": r"[a-z0-9 _-]{0,200}", "suite": r"clean|human|lab|isolation", "n": r"\d{1,2}", "variants": r"[ABCD]{1,4}"},
}
BACKOFF_MINUTES = 90


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def iso(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(t: str) -> dt.datetime:
    return dt.datetime.fromisoformat(t.replace("Z", "+00:00"))


def validate_entry(e: dict) -> list[str]:
    bad = []
    spec = ALLOWED.get(e.get("workflow", ""))
    if spec is None:
        return [f"{e.get('id')}: Workflow {e.get('workflow')!r} nicht erlaubt"]
    if not re.fullmatch(r"[a-z0-9-]{1,60}", e.get("id", "")):
        bad.append(f"{e.get('id')}: ungültige Kennung")
    for k, v in (e.get("inputs") or {}).items():
        if k not in spec:
            bad.append(f"{e['id']}: Eingabe {k!r} gehört nicht zu {e['workflow']}")
        elif not isinstance(v, str) or not re.fullmatch(spec[k], v) or "\n" in v:
            bad.append(f"{e['id']}: Wert von {k} passt nicht zum Muster")
    return bad


def validate(queue: dict) -> list[str]:
    ids = [e.get("id") for e in queue.get("entries", [])]
    bad = [f"Kennung doppelt: {i}" for i in set(ids) if ids.count(i) > 1]
    for e in queue.get("entries", []):
        bad += validate_entry(e)
        bad += [f"{e['id']}: after verweist auf unbekannte Kennung {a}" for a in e.get("after", []) if a not in ids]
    return bad


def settle(state: dict, runs: list[dict], waited_for: frozenset = frozenset(), clock=now, order: list[str] | None = None) -> dict:
    """Assigns finished and running runs to the entries that claimed them (same workflow, created after the claim, not yet assigned), and records the outcome."""
    taken = {s.get("run_id") for s in state["entries"].values() if s.get("run_id")}
    ranked = sorted(state["entries"], key=lambda k: ((order or []).index(k) if k in (order or []) else 10**6, k))  # claims of one tick were dispatched in queue order: the earliest run belongs to the first
    for eid in ranked:
        s = state["entries"][eid]
        if s["status"] == "claimed" and not s.get("run_id"):
            cand = [r for r in runs if r["workflow"] == s["workflow"] and r["event"] == "workflow_dispatch" and r["createdAt"] >= s["claimed_at"] and r["id"] not in taken and r["id"] not in waited_for]
            if cand:
                r = min(cand, key=lambda r: r["createdAt"])
                s["run_id"] = r["id"]
                taken.add(r["id"])
            elif parse(s["claimed_at"]) < clock() - dt.timedelta(minutes=30):
                s["status"], s["note"] = "pending", "kein Lauf zum Anspruch gefunden, wird neu versucht"
        if s.get("run_id") and s["status"] in ("claimed", "running"):
            r = next((x for x in runs if x["id"] == s["run_id"]), None)
            if r is None:
                continue
            if r["status"] != "completed":
                s["status"] = "running"
            elif r["conclusion"] == "success":
                s["status"], s["finished_at"] = "done", r.get("updatedAt") or iso(clock())
            else:
                s["status"], s["finished_at"], s["note"] = "failed", iso(clock()), f"Lauf endete mit {r['conclusion']}"
    return state


def plan(queue: dict, state: dict, runs: list[dict], *, max_dispatch: int = 3, clock=now) -> tuple[dict, list[dict]]:
    """The next entries to dispatch. An entry is eligible when it is pending (or failed with attempts left and the back-off over), every entry it follows is done, every run it waits for is completed
    successfully, and fewer than `max_parallel` runs of this lane are active. Eligible entries are taken in queue order."""
    bad = validate(queue)
    if bad:
        raise ValueError("; ".join(bad[:5]))
    state.setdefault("entries", {})
    for e in queue["entries"]:
        state["entries"].setdefault(e["id"], {"status": "pending", "attempts": 0, "workflow": e["workflow"]})
    settle(state, runs, frozenset(int(r) for e in queue["entries"] for r in e.get("after_runs", [])), clock, [e["id"] for e in queue["entries"]])
    active = sum(1 for s in state["entries"].values() if s["status"] in ("claimed", "running"))
    free = max(0, queue.get("max_parallel", 4) - active)
    picked = []
    done_runs = {r["id"] for r in runs if r["status"] == "completed" and r["conclusion"] == "success"}
    for e in queue["entries"]:
        s = state["entries"][e["id"]]
        if len(picked) >= min(free, max_dispatch):
            break
        if s["status"] == "failed":
            if s["attempts"] >= e.get("max_attempts", 1) or (s.get("finished_at") and clock() < parse(s["finished_at"]) + dt.timedelta(minutes=BACKOFF_MINUTES)):
                continue
        elif s["status"] != "pending":
            continue
        if any(state["entries"].get(a, {}).get("status") != "done" for a in e.get("after", [])):
            continue
        if any(int(r) not in done_runs for r in e.get("after_runs", [])):
            continue
        s.update({"status": "claimed", "claimed_at": iso(clock()), "attempts": s["attempts"] + 1, "run_id": None, "workflow": e["workflow"]})
        picked.append({"id": e["id"], "workflow": e["workflow"], "inputs": e.get("inputs", {})})
    state["updated_at"] = iso(clock())
    return state, picked


def list_runs() -> list[dict]:
    out = []
    for wf in ALLOWED:
        p = subprocess.run(["gh", "run", "list", "--workflow", wf, "--limit", "60", "--json", "databaseId,status,conclusion,createdAt,updatedAt,event"], capture_output=True, text=True, check=True)
        out += [{"id": r["databaseId"], "workflow": wf, "status": r["status"], "conclusion": r["conclusion"], "createdAt": r["createdAt"], "updatedAt": r.get("updatedAt"), "event": r["event"]} for r in json.loads(p.stdout)]
    return out


def load(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--out", required=True)
    p.add_argument("--max-dispatch", type=int, default=3)
    d = sub.add_parser("dispatch")
    d.add_argument("plan")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    queue, state = load(QUEUE, {"entries": []}), load(STATE, {"schema": 1, "entries": {}})
    if a.cmd == "status":
        print(json.dumps({"queue": [e["id"] for e in queue["entries"]], "state": state.get("entries", {})}, ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "plan":
        state, picked = plan(queue, state, list_runs(), max_dispatch=a.max_dispatch)
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        Path(a.out).write_text(json.dumps({"dispatch": picked}, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({"claimed": [x["id"] for x in picked], "states": {k: v["status"] for k, v in state["entries"].items()}}, ensure_ascii=False))
        return 0
    todo = json.loads(Path(a.plan).read_text(encoding="utf-8"))["dispatch"]
    for e in todo:
        bad = validate_entry({**e})
        if bad:
            print("abgelehnt:", bad, file=sys.stderr)
            return 2
        cmd = ["gh", "workflow", "run", e["workflow"], "--ref", "main"]
        for k, v in e["inputs"].items():
            cmd += ["-f", f"{k}={v}"]
        subprocess.run(cmd, check=True)
        print("gestartet:", e["id"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
