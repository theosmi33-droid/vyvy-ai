#!/usr/bin/env python3
"""The office lane of the Heartbeat chain: choose the next permitted run from research/office_queue.json and dispatch it, with no session open.

It follows the pattern of the research controller (tools/research_controller.py): the CLAIM is written into the state file and committed BEFORE anything is dispatched, a run is assigned to its entry by
workflow and time, a failed run is retried with a back-off and a limit, nothing starts twice. It does not replace the controller: that one keeps the research experiments (leases, GPU quota); this lane keeps
the evaluation runs of the product (quant-office, model-compare, and the product check with its follow-up measurements and endurance runs), which need no lease because they run on the free hosted runners.

Identity of a run (P1-008): every claim has its own CLAIM ID (entry, attempt, hash of entry, attempt, time and configuration), passed to the workflow as input `claim_id` and shown in the run name as
`[claim:<id>]`. A run belongs to the claim that names it, never to "the earliest run of that workflow after the claim": a run started by hand, two claims of one tick, a run that is late or comes
twice cannot be mixed up. The state records per claim: task (entry id), lease (claim id and time), run (id), commit (main at the claim and the commit the run used), configuration (hash of the inputs).
A claim without a run after 30 minutes is retired (its id is kept): a late run with that id is still attributed to the entry. Dispatch is idempotent: a claim id that already has a run is not started again.

Safety: only workflows of ALLOWED, only inputs of that workflow that match their pattern, values without newlines; the queue is a file in the repository, so only a commit on main (owner rules apply)
changes what is dispatched. Nothing here writes code, edits a workflow or approves anything.

    python tools/office_next.py plan --out plan.json [--max-dispatch 3]     read queue, state and the runs; write the claims into the state file and the plan
    python tools/office_next.py dispatch plan.json                            dispatch what the plan lists (after the state commit)
    python tools/office_next.py status
    python tools/office_next.py collect                                       record the numbers of finished product-check runs in the state file (no result is read from a run by hand)
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUEUE = ROOT / "research" / "office_queue.json"
STATE = ROOT / "research" / "office_queue_state.json"
VALUE = r"[A-Za-z0-9._,:/=\-\[\]\" '+@]{0,400}"
CLAIM_ID = r"[A-Za-z0-9._-]{1,80}"
CLAIM = re.compile(r"\[claim:(" + CLAIM_ID + r")\]")
ALLOWED = {
    "quant-office.yml": {"cases_suite": r"clean|human|external|lab|isolation|dach", "cases_seed": r"[123]", "repeat": r"\d{1,2}", "files": r"\[(?:\"[A-Za-z0-9._-]+\.gguf\"(?:,\s*)?)+\]", "server_flags": r"[a-z0-9 _-]{0,200}", "shard": r"\d{1,2}/\d{1,2}",
                       "ab": r"fast|ctx|enum|datafirst|mailtrim", "engine_parts": r"1|", "engine_ctx": r"1|", "engine_fast": r"1|", "route_run_id": r"\d{6,14}|", "route_file": r"[A-Za-z0-9._-]+\.gguf|", "quant_run_id": r"\d{6,14}", "needle": r"true|false", "claim_id": CLAIM_ID},
    "product-check.yml": {"profile": r"(?:edge-4gb|professional-8gb)/main/[a-z0-9.-]+", "artifact_run": r"\d{6,14}", "context": r"\d{1,5}", "extra_flag": r"-{1,2}[A-Za-z][A-Za-z0-9-]*(?: [A-Za-z0-9._-]+)?|", "aux": r"ocr:\d{1,3},pdf:\d{1,4}|",
                          "hostswitch": r"\d{3,5}|", "audio_model": r"ggml-[a-z0-9_.-]+\.bin|", "soak_minutes": r"\d{1,3}|", "suites": r"(?:[a-z_]+:\d{1,2}:\d{1,3})(?:,[a-z_]+:\d{1,2}:\d{1,3})*|", "budget_mb": r"\d{1,5}", "long_prompt_tokens": r"\d{1,5}", "claim_id": CLAIM_ID},
    "model-compare.yml": {"run_big": r"\d{6,14}", "file_big": r"[A-Za-z0-9._-]+\.gguf", "run_small": r"\d{6,14}", "file_small": r"[A-Za-z0-9._-]+\.gguf", "flags": r"[a-z0-9 _-]{0,200}", "suite": r"clean|human|lab|isolation|dach", "n": r"\d{1,2}", "claim_id": CLAIM_ID, "variants": r"[ABCD]{1,4}"},
}
BACKOFF_MINUTES = 90


def config_id(inputs: dict) -> str:
    return hashlib.sha256(json.dumps(inputs or {}, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def make_claim_id(entry_id: str, attempt: int, claimed_at: str, config: str) -> str:
    return f"{entry_id}.{attempt}.{hashlib.sha256(f'{entry_id}|{attempt}|{claimed_at}|{config}'.encode()).hexdigest()[:8]}"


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
        if k == "claim_id":
            bad.append(f"{e['id']}: claim_id vergibt nur die Spur, nie die Warteschlange")
        elif k not in spec:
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
    """Assigns runs to the claims that name them (claim id in the run name) and records the outcome. A claim made before claim ids existed (no `claim_id` in the state) is still matched by workflow and time, in
    queue order; every new claim is matched by its id only."""
    taken = {s.get("run_id") for s in state["entries"].values() if s.get("run_id")}
    by_claim = {m.group(1): r for r in runs if (m := CLAIM.search(r.get("displayTitle") or ""))}
    ranked = sorted(state["entries"], key=lambda k: ((order or []).index(k) if k in (order or []) else 10**6, k))
    for eid in ranked:
        s = state["entries"][eid]
        for old_claim in list(s.get("retired_claims", [])):  # a late run of a claim that was given up: attributed by its id, never to another claim
            r = by_claim.get(old_claim)
            if r and r["status"] == "completed":
                s.setdefault("late_runs", {})[str(r["id"])] = r["conclusion"]
                s["retired_claims"].remove(old_claim)
                if r["conclusion"] == "success" and s["status"] != "done" and r["id"] not in taken:
                    s.update({"status": "done", "run_id": r["id"], "run_commit": r.get("headSha", ""), "finished_at": r.get("updatedAt") or iso(clock()), "note": f"spätes Ergebnis des Anspruchs {old_claim}"})
                    taken.add(r["id"])
        if s["status"] == "claimed" and not s.get("run_id"):
            cid = s.get("claim_id")
            cand = [by_claim[cid]] if cid and cid in by_claim and by_claim[cid]["id"] not in taken else []
            if not cid:  # legacy claim
                cand = [r for r in runs if r["workflow"] == s["workflow"] and r["event"] == "workflow_dispatch" and r["createdAt"] >= s["claimed_at"] and r["id"] not in taken and r["id"] not in waited_for]
                cand = [min(cand, key=lambda r: r["createdAt"])] if cand else []
            if cand:
                r = cand[0]
                s["run_id"], s["run_commit"] = r["id"], r.get("headSha", "")
                taken.add(r["id"])
                if s.get("commit") and s["run_commit"] and s["run_commit"] != s["commit"]:
                    s["note"] = "main wechselte zwischen Anspruch und Start: der Lauf nutzt " + s["run_commit"][:10]
            elif parse(s["claimed_at"]) < clock() - dt.timedelta(minutes=30):
                if cid:
                    s.setdefault("retired_claims", []).append(cid)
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


def plan(queue: dict, state: dict, runs: list[dict], *, max_dispatch: int = 3, clock=now, head: str = "") -> tuple[dict, list[dict]]:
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
        s.update({"status": "claimed", "claimed_at": iso(clock()), "attempts": s["attempts"] + 1, "run_id": None, "workflow": e["workflow"], "commit": head, "config_id": config_id(e.get("inputs", {}))})
        s["claim_id"] = make_claim_id(e["id"], s["attempts"], s["claimed_at"], s["config_id"])
        picked.append({"id": e["id"], "workflow": e["workflow"], "inputs": e.get("inputs", {}), "claim_id": s["claim_id"]})
    state["updated_at"] = iso(clock())
    return state, picked


def list_runs() -> list[dict]:
    out = []
    for wf in ALLOWED:
        p = subprocess.run(["gh", "run", "list", "--workflow", wf, "--limit", "60", "--json", "databaseId,status,conclusion,createdAt,updatedAt,event,displayTitle,headSha"], capture_output=True, text=True, check=True)
        out += [{"id": r["databaseId"], "workflow": wf, "status": r["status"], "conclusion": r["conclusion"], "createdAt": r["createdAt"], "updatedAt": r.get("updatedAt"), "event": r["event"], "displayTitle": r.get("displayTitle", ""), "headSha": r.get("headSha", "")} for r in json.loads(p.stdout)]
    return out


def summarize_product_check(rep: dict) -> dict:
    """The facts of a finished product check that decide what comes next, in a few lines: verification, memory reserve, the endurance run (requests, critical, regressions, recoveries, response times, peak) and each
    suite (passed of all, critical). Everything else stays in the artifact of the run; nothing here judges or approves."""
    out: dict = {"verified": bool(rep.get("verified")), "profile": rep.get("profile"), "steps_failed": [str(x.get("step", ""))[:70] for x in rep.get("steps", []) if not x.get("ok")][:5]}
    if rep.get("ai_total_mb") is not None and rep.get("budget_mb"):
        out["ai_total_mb"], out["budget_mb"], out["reserve_mb"] = rep["ai_total_mb"], rep["budget_mb"], rep["budget_mb"] - rep["ai_total_mb"]
    if isinstance(rep.get("clean_suite"), dict):
        out["clean"] = f"{rep['clean_suite'].get('ok')}/{rep['clean_suite'].get('of')}"
    so = rep.get("soak") or {}
    if so:
        out["soak"] = {k: so[k] for k in ("minutes", "requests", "ok", "critical", "regressions", "baseline_failed", "kills", "supervisor_restarts", "turn_seconds_median", "turn_seconds_p95", "pss_peak_mb", "pss_drift_mb", "swap_mb") if k in so}
    suites = {k: f"{v.get('ok')}/{v.get('cases')} kritisch {v.get('critical')}" for k, v in (rep.get("suites") or {}).items() if isinstance(v, dict)}
    if suites:
        out["suites"] = suites
    return out


def collect(state: dict, fetch=None) -> list[str]:
    """Record the result of every finished product-check entry that has none yet: the numbers of the run's artifact in `result`, so that the next session (or none) reads them from the state file instead of the
    run. Only product-check entries; a run without artifact gets `result: {"artifact": "fehlt"}` once and is not asked again. Returns the ids that got a result."""
    fetch = fetch or fetch_report
    got = []
    for eid, s in state.get("entries", {}).items():
        if s.get("workflow") != "product-check.yml" or s.get("status") not in ("done", "failed") or not s.get("run_id") or "result" in s:
            continue
        rep = fetch(int(s["run_id"]))
        s["result"] = summarize_product_check(rep) if rep else {"artifact": "fehlt"}
        got.append(eid)
    return got


def fetch_report(run_id: int) -> dict | None:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        p = subprocess.run(["gh", "run", "download", str(run_id), "-n", "product-check", "-D", tmp], capture_output=True, text=True)
        f = Path(tmp) / "product-check.json"
        return json.loads(f.read_text(encoding="utf-8")) if p.returncode == 0 and f.is_file() else None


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
    sub.add_parser("collect")
    a = ap.parse_args(argv)
    queue, state = load(QUEUE, {"entries": []}), load(STATE, {"schema": 1, "entries": {}})
    if a.cmd == "status":
        print(json.dumps({"queue": [e["id"] for e in queue["entries"]], "state": state.get("entries", {})}, ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "collect":
        got = collect(state)
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"result_recorded": got}, ensure_ascii=False))
        return 0
    if a.cmd == "plan":
        state, picked = plan(queue, state, list_runs(), max_dispatch=a.max_dispatch, head=subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip())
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
        claim = e.get("claim_id", "")
        if claim and not re.fullmatch(CLAIM_ID, claim):
            print("abgelehnt: ungültige Anspruchskennung", file=sys.stderr)
            return 2
        if claim and any(f"[claim:{claim}]" in (r.get("displayTitle") or "") for r in list_runs()):  # idempotent: this claim already has a run (a repeated dispatch step)
            print("schon gestartet:", e["id"], claim)
            continue
        cmd = ["gh", "workflow", "run", e["workflow"], "--ref", "main"]
        for k, v in {**e["inputs"], **({"claim_id": claim} if claim else {})}.items():
            cmd += ["-f", f"{k}={v}"]
        subprocess.run(cmd, check=True)
        print("gestartet:", e["id"], claim)
    return 0


if __name__ == "__main__":
    sys.exit(main())
