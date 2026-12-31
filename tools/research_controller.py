#!/usr/bin/env python3
"""Research controller: picks the next experiment, keeps the state, never starts one twice.

The loop of the product (synthesis, training, bench-lora, decision) has its own gate
(tools/loop_guard.py). This controller is the second lane: a queue of research tasks
(research/queue.json) with priorities, a state that survives the end of any session
(research/state.json) and a few switches the owner sets (research/control.json). It
never changes the loop's state, rules or holdouts; a held loop does not stop the research,
and the research never starts a GPU job while the loop is allowed to use the quota.

One step (`plan`) does, in this order, and every part is a pure function that the tests drive:

1. read the world: control switches, state, queue, models, the quota, the status of the run
   that holds the lease, the result files;
2. reconcile the lease: a finished worker run is collected (result found, or the failure
   recorded and the task retried with a back-off, locked for a day after max_attempts), a
   vanished or expired run is released as interrupted, a live run is waited for;
3. pick the next runnable task (priority, then id): not done, not locked, dependencies done,
   licences of its models verified, resources there. A task that cannot run is recorded with
   its reason and the next one is tried; a GPU task without quota falls through to CPU tasks;
4. claim it: the lease goes into the state BEFORE anything is dispatched. The workflow commits
   the state and dispatches only when that commit was accepted, so two controllers never
   start the same experiment.

    python tools/research_controller.py plan  --out plan.json [--simulate-quota-minutes N]
    python tools/research_controller.py status
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import secrets
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cloud_resources
import quota_plan  # noqa: E402
import own_pilots_first  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RESEARCH = ROOT / "research"
STATE = RESEARCH / "state.json"
CONTROL = RESEARCH / "control.json"
QUEUE = RESEARCH / "queue.json"
RESULTS = RESEARCH / "results"
WORKER = "research-worker.yml"
GPU_WORKER = "research-gpu.yml"
TPU_WORKER = "research-tpu.yml"  # the technical smoke test of a Kaggle TPU session (own quota, own lane)
MODEL_WORKER = "research-model.yml"  # CPU steps on trained weights from a Kaggle kernel (import, export, quantise, answer): needs the Kaggle credentials
WORKERS = (WORKER, GPU_WORKER, MODEL_WORKER, TPU_WORKER)

#: A lease whose run cannot be found is released after this many minutes without charging an attempt.
CLAIM_GRACE_MIN = 15
#: Minutes after the worker's own timeout before a silent lease counts as interrupted.
EXPIRY_GRACE_MIN = 20
#: Backoff in minutes after the 1st, 2nd failure of a task; after max_attempts it is locked for a day.
BACKOFF_MIN = (10, 60)
LOCK_HOURS = 24
#: A run that the runner itself cut short (shutdown signal, lost runner) says nothing about the task: the retry is free, but only this many times.
FREE_INFRASTRUCTURE_RETRIES = 2
INFRASTRUCTURE_MARKERS = ("received a shutdown signal", "lost communication with the server", "runner has been lost", "hosted runner encountered an error")
TIMEOUT_MARKERS = ("exceeded the maximum execution time", "timed out")
#: The worker's own annotation when its kernel stood QUEUED at Kaggle for the whole queue limit: the provider did not start it, the task did nothing wrong.
PROVIDER_QUEUE_MARKER = "provider_queue"
#: A GPU worker no longer waits for its kernel for hours: after the push it waits HANDOVER_MIN (research-gpu.yml), writes research/kernels/<task>.json (kernel, lease,
#: push time) and ends. The controller then follows the kernel by its provider state at every reconcile (Collect wakes it about every 15 minutes while a kernel is
#: queued or running) and sends one short collect worker when the kernel is COMPLETE.
HANDOVERS = RESEARCH / "kernels"
KERNEL_RUNNING = ("QUEUED", "RUNNING", "STARTING")
#: How often one task may wait out the provider's queue without being charged (each cycle is one worker run of at most 4 h of queue time).
PROVIDER_QUEUE_CYCLES = 8
HEARTBEAT_COMMIT_HOURS = 6
PRIORITY_NAMES = {0: "P0 product integrity and security", 1: "P1 benchmark infrastructure", 2: "P2 small German base models, distillation",
                  3: "P3 own MoE architecture", 4: "P4 compression and quantisation", 5: "P5 German quality, reasoning, European models",
                  6: "P6 inference optimisation"}
LICENCE_OK = ("verified_commercial_ok",)


def iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(ts: str | None) -> dt.datetime | None:
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts else None


def load(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def sha256_of(paths: list[Path]) -> str:
    h = hashlib.sha256()
    for p in sorted(paths):
        h.update(p.name.encode())
        h.update(p.read_bytes())
    return h.hexdigest()


def new_state() -> dict:
    return {"schema": 1, "rev": 0, "mode": "auto", "champion": None, "champions": {}, "active": None, "active_gpu": None, "active_tpu": None, "tasks": {}, "gpu": {}, "last_heartbeat": None,
            "last_heartbeat_commit": None, "last_benchmark": None, "model_version": None, "checksums": {}, "next_task": None,
            "resume": None, "last_error": None, "retries_total": 0, "dev_tasks": [], "history": []}


# ---------------------------------------------------------------- selection


def task_state(state: dict, tid: str) -> dict:
    return state["tasks"].setdefault(tid, {"status": "pending", "attempts": 0, "last_error": None, "run_id": None, "result": None,
                                           "reason": None, "not_before": None})


def licence_gate(task: dict, models: dict[str, dict]) -> str | None:
    """None when every model of the task is cleared; otherwise the reason it is not."""
    for mid in task.get("models", []):
        m = models.get(mid)
        if m is None:
            return f"model {mid} is not in research/catalog/models.json"
        status = m["licence"]["status"]
        if status not in LICENCE_OK:
            return f"licence of {mid} is {status}: read the original text first (EXP-104)"
    return None


def gpu_free_minutes(gpu: dict, control: dict) -> float | None:
    """GPU minutes the research may reserve now, or None when the quota is unknown (then no GPU job starts).

    The product loop keeps control["loop_gpu_reserve_min"] of the week while it may still start a round;
    when the loop is held (loop_open false) its share is free for research as well."""
    if gpu.get("total") is None:
        return None
    left = gpu["total"] - gpu["used"] - gpu.get("reserved", 0)
    keep = control.get("loop_gpu_reserve_min", 0) if gpu.get("loop_open", True) else 0
    return max(0.0, left - keep)


def kernel_slug(task_id: str) -> str:
    return "vyvy-research-" + hashlib.sha256(task_id.encode()).hexdigest()[:10]


def load_handovers() -> dict[str, dict]:
    out = {}
    for f in sorted(HANDOVERS.glob("*.json")) if HANDOVERS.exists() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("task") and d.get("lease"):
            out[d["task"]] = d
    return out


EXTERNAL = RESEARCH / "external.json"


def load_external() -> dict[str, dict]:
    """research/external.json (written by the owner side, never by the controller): tasks that run outside the controller's providers, for example a Colab session
    started by hand. {"T-301-x": {"provider": "colab", "started_at": "...", "note": "...", "result_run": "colab-20261206"}}; result_run appears when the numbers are kept."""
    try:
        d = json.loads(EXTERNAL.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if isinstance(v, dict) and k != "_comment"}


def apply_external(state: dict, queue: dict, external: dict[str, dict], results: dict[str, dict], now: dt.datetime) -> list[str]:
    """A task that runs elsewhere is never dispatched again: its lease is released, the task is `external` (dependents keep waiting), and when its
    result file exists the task is completed like a finished worker would complete it."""
    log: list[str] = []
    for t in queue["tasks"]:  # a task the owner side no longer lists as external goes back to the queue (a dead Colab session, 07.12.2026)
        tst = task_state(state, t["id"])
        if tst["status"] == "external" and t["id"] not in external:
            tst.update(status="pending", reason="returned from external: no longer listed in research/external.json", not_before=None)
            log.append(f"{t['id']}: returned to the queue")
    for tid, ext in sorted(external.items()):
        if not any(t["id"] == tid for t in queue["tasks"]):
            continue
        tst = task_state(state, tid)
        if tst["status"] == "completed":
            continue
        for lane in LANES:
            if state.get(lane) and state[lane]["task"] == tid:
                state[lane] = None
                log.append(f"{tid}: lease released, the task runs on {ext.get('provider', 'another provider')}")
        found = find_result(ext["result_run"], results) if ext.get("result_run") else []
        if found:
            tst.update(status="completed", result=sorted(f"{r['experiment']}_{r['label']}_{r['workflow_run']}.json" for r in found), reason=None,
                       last_error=None, failure_class=None, provider_queue=None, queue_cycles=0, run_id=str(ext["result_run"]))
            state["last_benchmark"] = {"task": tid, "run": str(ext["result_run"]), "at": iso(now), "labels": [r["label"] for r in found]}
            update_champion(state, [e for e in (entry(r) for r in found) if e])
            log.append(f"{tid}: completed from the external run {ext['result_run']}")
        else:
            tst.update(status="external", reason=f"runs on {ext.get('provider', 'another provider')} since {ext.get('started_at', 'unknown')}: {ext.get('note', '')}".strip(), not_before=None)
    return log


def lift_lock(task: dict, tst: dict) -> bool:
    """A 24 h lock after repeated failures is lifted when the cause was fixed after the last failure: queue.json carries `fixed_at` (ISO time, with the reason in
    `fixed_note`) on the task. The failure time is the lock's start (not_before minus LOCK_HOURS). The attempts start again; a later failure locks again."""
    fixed, until = parse(task.get("fixed_at")), parse(tst.get("not_before"))
    if tst["status"] != "locked" or fixed is None or until is None:
        return False
    if until - dt.timedelta(hours=LOCK_HOURS) >= fixed:
        return False  # the failure came after the fix: a new cause
    tst.update(status="pending", attempts=0, not_before=None, failure_class=None, reason=f"lock lifted: {task.get('fixed_note') or 'cause fixed'} ({task['fixed_at']})")
    return True


def runnable(task: dict, tst: dict, state: dict, control: dict, models: dict[str, dict], now: dt.datetime, *, snap: dict,
             data_ready: tuple[bool, str] = (True, "")) -> str | None:
    """None when the task may start now, otherwise why not (recorded in the state)."""
    if tst["status"] == "completed":
        return "done"
    if tst["status"] == "external":
        return tst.get("reason") or "runs on another provider"
    nb = parse(tst.get("not_before"))
    if nb and nb > now:
        return f"waits until {tst['not_before']} ({tst['status']})"
    for dep in task.get("depends_on", []):
        if task_state(state, dep)["status"] != "completed":
            return f"waits for {dep}"
    if task.get("disabled"):
        return f"disabled: {task['disabled']}"
    why = licence_gate(task, models)
    if why:
        return why
    kind = task["kind"]
    if kind.startswith("gpu"):
        if control.get("pause_gpu"):
            return "pause_gpu is set in research/control.json"
        if not task.get("worker_ready"):
            return "no research GPU worker for this kind of task yet (development task recorded)"
        if kind == "gpu_train" and not data_ready[0]:
            return f"training data not ready: {data_ready[1]}"
        provider, mode, why = cloud_resources.choose(task, snap)
        if provider is None:
            return f"GPU: {why}"
        if mode == "notebook":
            return f"NOTEBOOK: {why}"
    elif control.get("pause_cpu"):
        return "pause_cpu is set in research/control.json"
    return None


def select(queue: dict, state: dict, control: dict, models: dict[str, dict], now: dt.datetime, *, snap: dict,
           data_ready: tuple[bool, str] = (True, ""), busy_lanes: set[str] | frozenset[str] = frozenset()) -> tuple[dict | None, dict[str, str]]:
    """The next runnable task and the reason for every task passed over. A task whose lane (CPU or GPU) holds a lease is passed over without a reason."""
    skipped: dict[str, str] = {}
    for task in sorted(queue["tasks"], key=lambda t: (t["priority"], t["id"])):
        if lane_of(task) in busy_lanes:
            continue
        lift_lock(task, task_state(state, task["id"]))
        why = runnable(task, task_state(state, task["id"]), state, control, models, now, snap=snap, data_ready=data_ready)
        if why is None:
            return task, skipped
        if why != "done":
            skipped[task["id"]] = why
    return None, skipped


# ---------------------------------------------------------------- results and champion


def wilson(correct: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = correct / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - r) / d, (c + r) / d


def entry(result: dict) -> dict | None:
    d = result.get("decision") or {}
    if not d.get("measured"):
        return None
    return {"label": result["label"], "exp": result["experiment"], "run": result.get("workflow_run"), "measured_at": result.get("measured_at"),
            "accuracy": d["accuracy"], "n": d["n"],
            "correct": d["intent_correct"], "size_mb": result.get("size_mb"), "peak_gb": d.get("peak_gb"), "data_sha256": result.get("data_sha256"),
            "cpu": (result.get("machine") or {}).get("cpu_model"),
            "runtime": ((result.get("machine") or {}).get("runtime_track") or "pinned"),
            "llama_cpp_python": (result.get("machine") or {}).get("llama_cpp_python")}


def dominates(a: dict, b: dict) -> bool:
    """a is at least as good as b on accuracy, file size and RAM, and better on one."""
    keys = [("accuracy", 1), ("size_mb", -1), ("peak_gb", -1)]
    ge = all((a[k] is not None and b[k] is not None and s * (a[k] - b[k]) >= 0) for k, s in keys)
    gt = any((a[k] is not None and b[k] is not None and s * (a[k] - b[k]) > 0) for k, s in keys)
    return ge and gt


def pareto(entries: list[dict]) -> list[dict]:
    """Front per data version: entries from different development-set versions are never compared."""
    front = []
    for e in entries:
        same = [o for o in entries if o["data_sha256"] == e["data_sha256"] and o is not e]
        if not any(dominates(o, e) for o in same):
            front.append(e)
    return sorted(front, key=lambda e: (e["data_sha256"] or "", -e["accuracy"]))


def better(challenger: dict, champion: dict, z: float = 1.96) -> bool:
    """A reproducible advantage: same data version, accuracy higher by more than z standard errors of the difference.

    Conservative on purpose (the two samples are paired in reality). A research champion is no product release."""
    if challenger["data_sha256"] != champion["data_sha256"]:
        return False
    p1, p2 = challenger["accuracy"], champion["accuracy"]
    se = math.sqrt(p1 * (1 - p1) / challenger["n"] + p2 * (1 - p2) / champion["n"])
    return p1 - p2 > z * se


def update_champion(state: dict, entries: list[dict]) -> None:
    """Fold the entries into the champion, per data version: only the newest development-set version counts.

    The replaced champion stays in the history with its configuration (label, run, numbers)."""
    if not entries:
        return
    newest = max(entries, key=lambda e: (e["measured_at"] or "", e["run"] or ""))["data_sha256"]
    for e in sorted((e for e in entries if e["data_sha256"] == newest), key=lambda e: (-e["accuracy"], e["label"])):
        champ = state["champion"]
        if champ is None or champ["data_sha256"] != newest or better(e, champ):
            if champ is not None:
                state["history"].append({"event": "champion_replaced", "old": champ, "new": e["label"]})
            state["champion"] = dict(e, is_product_release=False)


# ---------------------------------------------------------------- one step


def find_result(run_id: str, results: dict[str, dict]) -> list[dict]:
    return [r for r in results.values() if str(r.get("workflow_run")) == str(run_id)]


def classify_failure(run: dict, found: list[dict]) -> tuple[str, str]:
    """(class, detail) of a run that did not complete its task.

    measured_negative  the run wrote its result file and still failed: the measurement is the finding, a repeat cannot change it
    provider_queue     the kernel stayed QUEUED at Kaggle for the whole queue limit; it keeps its place and the next worker run adopts it (tools/research_gpu_job.py slug_for)
    infrastructure     the runner cut the job short (shutdown signal, lost runner); says nothing about the task
    timeout            the job hit its time limit
    step_failed        a named step of the job failed
    unknown            nothing more is known (no diagnosis was fetched)
    """
    diag = run.get("diagnosis") or {}
    notes = " ".join(diag.get("annotations") or []).lower()
    step = diag.get("failed_step")
    if run["conclusion"] == "failure" and found:
        return "measured_negative", "result file written"
    if PROVIDER_QUEUE_MARKER in notes:
        return "provider_queue", "kernel still queued at Kaggle after the queue limit"
    if any(m in notes for m in INFRASTRUCTURE_MARKERS):
        return "infrastructure", "the runner reported a shutdown or loss"
    if any(m in notes for m in TIMEOUT_MARKERS) or run["conclusion"] == "timed_out":
        return "timeout", "time limit of the job"
    if step:
        return "step_failed", f"step '{step}'" + (f": {' '.join(diag.get('annotations') or [])[:200]}" if notes else "")
    return "unknown", ""


LANES = ("active", "active_gpu", "active_tpu")  # three leases at most: a CPU task, a GPU task and a TPU task run side by side (04.12.2026: a CPU task of hours kept a free GPU waiting; the TPU has its own quota)


def lane_of(task: dict) -> str:
    if task["kind"] == "gpu_tpu":
        return "active_tpu"
    return "active_gpu" if task["kind"].startswith("gpu") else "active"


def reconcile(state: dict, queue: dict, now: dt.datetime, run_of: Callable[[str], dict | None], results: dict[str, dict],
              handovers: dict[str, dict] | None = None, kernel_state: Callable[[str], str | None] | None = None) -> list[str]:
    """Settle both leases. Returns log lines. run_of(lease) -> {"id","status","conclusion"} or None when no such run."""
    state.setdefault("active_gpu", None)
    state.setdefault("active_tpu", None)
    log: list[str] = []
    for lane in LANES:
        log += _settle(state, lane, queue, now, run_of, results, handovers or {}, kernel_state)
    return log


def _settle(state: dict, lane: str, queue: dict, now: dt.datetime, run_of: Callable[[str], dict | None], results: dict[str, dict],
            handovers: dict[str, dict] | None = None, kernel_state: Callable[[str], str | None] | None = None) -> list[str]:
    log: list[str] = []
    act = state[lane]
    if not act:
        return log
    tid = act["task"]
    tst = task_state(state, tid)
    max_attempts = next((t.get("max_attempts", 3) for t in queue["tasks"] if t["id"] == tid), 3)
    run = run_of(act["lease"])
    if run:
        act["run_id"] = str(run["id"])
        tst["run_id"] = act["run_id"]
    if run and run["status"] != "completed":
        if now > parse(act["expires_at"]):
            log.append(f"{tid}: run {run['id']} is still {run['status']} after the limit; kept (the worker has its own timeout)")
        else:
            log.append(f"{tid}: run {run['id']} is {run['status']}; waiting")
        return log
    if run is None:
        if now - parse(act["claimed_at"]) < dt.timedelta(minutes=CLAIM_GRACE_MIN):
            log.append(f"{tid}: claimed, run not visible yet; waiting")
            return log
        tst.update(status="pending", reason=f"claim of {act['claimed_at']} produced no run; released without charge")
        state["resume"] = {"task": tid, "reason": "no run appeared", "at": iso(now)}
        state[lane] = None
        log.append(f"{tid}: claim released, no run appeared")
        return log
    found = find_result(run["id"], results) if run["conclusion"] == "success" else []
    hand = (handovers or {}).get(tid)
    if run["conclusion"] == "success" and not found and hand and hand.get("lease") == act["lease"] and kernel_state is not None:
        ks = kernel_state(kernel_slug(tid))
        m = state.setdefault("metrics", {}).setdefault("kernels", {}).setdefault(tid, {"pushed_at": hand.get("pushed_at")})  # observed transitions, at the granularity of the reconcile
        m["pushed_at"] = hand.get("pushed_at")
        if ks == "QUEUED":
            m.setdefault("first_queued_seen", iso(now))
        elif ks == "RUNNING":
            m.setdefault("first_running_seen", iso(now))
        elif ks == "COMPLETE":
            m.setdefault("complete_seen", iso(now))
        if ks in KERNEL_RUNNING:
            act["kernel"] = {"slug": kernel_slug(tid), "state": ks, "checked_at": iso(now), "pushed_at": hand.get("pushed_at")}
            log.append(f"{tid}: worker handed the kernel over; it is {ks} at the provider; lease kept")
            return log
        if ks == "COMPLETE" and not act.get("collects"):
            act["collect"] = True  # plan() sends the collect worker once
            act["kernel"] = {"slug": kernel_slug(tid), "state": ks, "checked_at": iso(now), "pushed_at": hand.get("pushed_at")}
            log.append(f"{tid}: kernel COMPLETE at the provider; the collect worker follows")
            return log
        if ks is None:
            log.append(f"{tid}: handed-over kernel state not readable now; lease kept")
            return log
        # FAILED, CANCELLED, ERROR, or COMPLETE with an already collected run that wrote nothing: a failure of the task, charged below
        run = dict(run, conclusion="failure", diagnosis={"failed_step": "Wait for the kernel", "annotations": [f"kernel {kernel_slug(tid)} ended {ks} at the provider"]})
    if run["conclusion"] == "success" and found:
        tst.update(status="completed", result=sorted(f"{r['experiment']}_{r['label']}_{r['workflow_run']}.json" for r in found), reason=None,
                   last_error=None, failure_class=None, provider_queue=None, queue_cycles=0)
        state["last_benchmark"] = {"task": tid, "run": str(run["id"]), "at": iso(now), "labels": [r["label"] for r in found]}
        update_champion(state, [e for e in (entry(r) for r in found) if e])
        log.append(f"{tid}: completed, {len(found)} result file(s)")
    else:
        klass, detail = classify_failure(run, find_result(run["id"], results))
        err = (f"run {run['id']} ended {run['conclusion']}" if run["conclusion"] != "success" else f"run {run['id']} succeeded but wrote no result")
        if detail:
            err += f" ({detail})"
        tst["failure_class"] = klass
        tst["last_error"] = err
        state["last_error"] = {"task": tid, "error": err, "class": klass, "at": iso(now)}
        state["retries_total"] += 1
        if run["conclusion"] == "cancelled":
            state["resume"] = {"task": tid, "reason": "interrupted (run cancelled)", "at": iso(now)}
        free = klass == "infrastructure" and tst.get("free_retries", 0) < FREE_INFRASTRUCTURE_RETRIES
        parked = klass == "provider_queue" and tst.get("queue_cycles", 0) < PROVIDER_QUEUE_CYCLES
        if parked:
            tst["queue_cycles"] = tst.get("queue_cycles", 0) + 1
            tst.update(status="pending", provider_queue=True, not_before=None,
                       reason=f"kernel waits in the provider's queue (cycle {tst['queue_cycles']} of {PROVIDER_QUEUE_CYCLES}); the next worker run adopts it, no attempt charged")
            state["resume"] = {"task": tid, "reason": "kernel queued at Kaggle", "at": iso(now)}
            log.append(f"{tid}: {err}; provider queue, kernel kept, attempt not charged")
        elif free:
            tst["free_retries"] = tst.get("free_retries", 0) + 1
            tst.update(status="retry", not_before=iso(now + dt.timedelta(minutes=BACKOFF_MIN[0])),
                       reason=f"infrastructure, not the task ({detail}); free retry {tst['free_retries']} of {FREE_INFRASTRUCTURE_RETRIES}")
            state["resume"] = {"task": tid, "reason": "interrupted by the runner", "at": iso(now)}
            log.append(f"{tid}: {err}; infrastructure, attempt not charged")
        else:
            tst["attempts"] += 1
            if klass == "measured_negative":
                # the run measured and wrote its result file: a second run of the same task would measure the same thing
                tst.update(status="locked", not_before=iso(now + dt.timedelta(hours=LOCK_HOURS)),
                           reason="measured negative result (the result file exists); change the check or the code and queue a new task, a repeat cannot differ")
                state["dev_tasks"].append({"task": tid, "at": iso(now), "need": f"read the negative result of {tid}: {err}", "state": "open"})
            elif tst["attempts"] >= max_attempts:
                tst.update(status="locked", not_before=iso(now + dt.timedelta(hours=LOCK_HOURS)),
                           reason=f"failed {tst['attempts']} times; locked for {LOCK_HOURS} h, the queue goes on")
                state["dev_tasks"].append({"task": tid, "at": iso(now), "need": f"look at the failure of {tid}: {err}", "state": "open"})
            else:
                wait = BACKOFF_MIN[min(tst["attempts"] - 1, len(BACKOFF_MIN) - 1)]
                tst.update(status="retry", not_before=iso(now + dt.timedelta(minutes=wait)), reason=f"retry after {wait} min: {err}")
            log.append(f"{tid}: {err}; class {klass}; attempt {tst['attempts']} of {max_attempts}")
    state[lane] = None
    return log


def label_classes(queue: dict) -> dict[str, str]:
    """Result label (or label prefix of the tasks that derive from a run) -> product class, from the queue (params.product_class, also of a second lane)."""
    out: dict[str, str] = {}
    for t in queue.get("tasks", []):
        p = t.get("params") or {}
        if p.get("product_class") and p.get("label"):
            out[p["label"]] = p["product_class"]
        l2 = p.get("lane2") or {}
        if l2.get("product_class") and l2.get("label"):
            out[l2["label"]] = l2["product_class"]
    return out


def class_of(label: str, mapping: dict[str, str]) -> str | None:
    if label in mapping:
        return mapping[label]
    hits = [c for pre, c in mapping.items() if label.startswith(pre)]
    return hits[0] if hits else None


def update_class_champions(state: dict, entries: list[dict], queue: dict) -> None:
    """One research champion per product class (Vyvy AI 4GB, 8GB), each judged only against the own models of its class with the same rule as the overall champion.
    A research champion is not a product release."""
    mapping = label_classes(queue)
    by_class: dict[str, list[dict]] = {}
    for e in entries:
        c = class_of(e["label"], mapping)
        if c:
            by_class.setdefault(c, []).append(e)
    champs = state.setdefault("champions", {})
    for c, ents in by_class.items():
        tmp = {"champion": champs.get(c)}
        update_champion(tmp, ents)
        champs[c] = tmp["champion"]


def claim(state: dict, task: dict, now: dt.datetime) -> dict:
    tst = task_state(state, task["id"])
    lease = secrets.token_hex(6)
    timeout = task.get("max_minutes", 120)
    state[lane_of(task)] = {"task": task["id"], "lease": lease, "kind": task["kind"], "attempt": tst["attempts"] + 1, "claimed_at": iso(now),
                       "expires_at": iso(now + dt.timedelta(minutes=timeout + EXPIRY_GRACE_MIN)), "run_id": None}
    tst.update(status="active", reason=None)
    if task["kind"].startswith("gpu") and task["kind"] != "gpu_tpu":  # the TPU quota is a separate week
        state["gpu"]["reserved"] = state["gpu"].get("reserved", 0) + task.get("est_gpu_minutes", 0)
    state["resume"] = {"task": task["id"], "reason": "claimed", "at": iso(now)}
    return state[lane_of(task)]


def worker_inputs(task: dict, lease: str, attempt: int = 1) -> dict:
    p = task["params"]
    if task["kind"] == "gpu_train":
        return {"task": task["id"], "lease": lease, "exp": task["exp"], "label": p["label"], "base": p["base"],
                "variant": p.get("variant", "lora"), "epochs": f"{p.get('epochs', 3):g}", "sweep": p.get("sweep", "rank=16;lr=2e-4"),
                "budget": f"{p.get('budget', 60):g}", "batch": str(p.get("batch", 8)), "accum": str(p.get("accum", 2)), "attempt": str(attempt),
                "trainer": p.get("trainer", "lora"), **{f"moe_{k}": str(v) for k, v in (p.get("moe") or {}).items() if k in ("kind", "experts", "topk", "rank", "layers", "lr", "loss")},
                "teacher": (p.get("moe") or {}).get("teacher", ""), "teacher_per_intent": str((p.get("moe") or {}).get("teacher_per_intent", 40)),
                "lane2": json.dumps(p["lane2"], separators=(",", ":")) if p.get("lane2") else ""}
    if task["kind"] == "gpu_tpu":
        return {"task": task["id"], "lease": lease, "exp": task["exp"], "label": p["label"], "budget": f"{p.get('budget', 20):g}", "attempt": str(attempt)}
    if task["kind"] == "cpu_model":
        return {"task": task["id"], "lease": lease, "exp": task["exp"], "label": p["label"], "tool": p["tool"], "source": p.get("source", "-"),
                "base": p.get("base", ""), "quant": ",".join(p.get("quant", [])), "attempt": str(attempt)}
    return {"task": task["id"], "lease": lease, "exp": task["exp"], "label": p["label"], "repo": p.get("repo", "-/-"),
            "files": ",".join(p.get("files", [])), "bench": "true" if p.get("bench", True) else "false", "sample": str(p.get("sample", 0)),
            "threads": str(p.get("threads", 4)), "selftest": p.get("selftest", ""), "tool": p.get("tool", "gguf"),
            "runtime": p.get("runtime", "pinned"), "data": p.get("data", "data/holdout_dev_c2.json"), "attempt": str(attempt)}


def workflow_of(task: dict) -> str:
    return {"gpu_train": GPU_WORKER, "gpu_tpu": TPU_WORKER, "cpu_model": MODEL_WORKER}.get(task["kind"], WORKER)


def plan(*, now: dt.datetime, control: dict, state: dict, queue: dict, models: dict[str, dict], quota: dict | None,
         run_of: Callable[[str], dict | None], results: dict[str, dict], gpu_busy: bool, loop_open: bool,
         checksums: dict | None = None, data_ready: tuple[bool, str] = (True, ""), handovers: dict[str, dict] | None = None,
         kernel_state: Callable[[str], str | None] | None = None, external: dict[str, dict] | None = None) -> tuple[dict, dict, list[str]]:
    """One controller step. Returns (new state, action, log). The action is {"do": "dispatch"|"wait"|"idle"|"stopped", ...}."""
    state = json.loads(json.dumps(state))
    log = apply_external(state, queue, external or {}, results, now)
    log += reconcile(state, queue, now, run_of, results, handovers, kernel_state)
    # results of earlier runs that were collected by hand or by an older controller still count for the champion
    ents = [e for e in (entry(r) for r in results.values()) if e]
    update_champion(state, ents)
    update_class_champions(state, ents, queue)
    gpu = state["gpu"]
    if quota is not None:
        gpu.update(total=quota["total"], used=quota["used"], refresh=quota.get("refresh"), checked_at=iso(now))
    else:
        gpu.update(total=None, checked_at=iso(now))
    gpu["loop_open"] = loop_open
    if not state.get("active_gpu"):
        gpu["reserved"] = 0
    if checksums:
        state["checksums"] = checksums
    state["last_heartbeat"] = iso(now)
    if control.get("stop"):
        state["mode"] = "stopped"
        state["next_task"] = None
        log.append("global stop switch set in research/control.json: nothing is started")
        return state, {"do": "stopped"}, log
    state["mode"] = "paused" if control.get("pause_cpu") and control.get("pause_gpu") else "auto"
    for lane in LANES:  # a finished kernel of a handed-over task: one short collect worker with the same lease (it reads the output, keeps the numbers, tells the controller)
        act = state.get(lane)
        if act and act.get("collect"):
            task = next((t for t in queue["tasks"] if t["id"] == act["task"]), None)
            act["collect"], act["collects"] = False, act.get("collects", 0) + 1
            if task is not None:
                inputs = dict(worker_inputs(task, act["lease"], act.get("attempt", 1)), collect="true")
                log.append(f"{act['task']}: collect worker dispatched")
                return state, {"do": "dispatch", "workflow": workflow_of(task), "task": act["task"], "lease": act["lease"], "inputs": inputs}, log
    busy = {lane for lane in LANES if state.get(lane)}
    if len(busy) == len(LANES):
        state["next_task"] = None
        return state, {"do": "wait", "task": state["active"]["task"], "task_gpu": state["active_gpu"]["task"], "task_tpu": state["active_tpu"]["task"]}, log
    # the owner's order "own pilots first" holds the product loop back, so the loop's share of the week is not kept against the pilots
    # (05.12.2026 21:00 UTC: 561 of 1800 minutes were free, the reserve of 700 turned them into "0 free" and T-301 could not start)
    held, held_why = own_pilots_first.hold_back(control, state, queue)
    if held and loop_open:
        log.append(f"loop reserve of {control.get('loop_gpu_reserve_min', 0)} min not kept: {held_why}")
    snap = cloud_resources.snapshot(quota, loop_open and not held, control.get("loop_gpu_reserve_min", 0), gpu_busy, reserved=state["gpu"].get("reserved", 0))
    # the need of a GPU task is its measured wall time of an earlier run (plus a margin), else its estimate (tools/quota_plan.py)
    queue = {**queue, "tasks": [{**t, "need_min": quota_plan.need_minutes(t, list(results.values()))} if t["kind"].startswith("gpu") else t for t in queue["tasks"]]}
    state["resources"] = {k: {"available": v["available"], "free_min": v["free_min"], "checked": iso(now)} for k, v in snap.items()}
    task, skipped = select(queue, state, control, models, now, snap=snap, data_ready=data_ready, busy_lanes=busy)
    # a Colab notebook is prepared for every GPU task that waits for the GPU or the quota (not for one that waits for a dependency or a lock)
    # and for a GPU training that waits for another task: it is prepared in advance (06.12.2026, T-360 waits for T-301), so a person can start it the moment its parent is done
    gpu_train = {t["id"] for t in queue["tasks"] if t["kind"] == "gpu_train" and t.get("worker_ready") and not t.get("disabled")}
    state["notebooks"] = sorted(tid for tid, why in skipped.items() if why.startswith(("NOTEBOOK", "GPU:")) or (tid in gpu_train and why.startswith("waits for")))
    for tid, why in skipped.items():
        task_state(state, tid)["reason"] = why
        if why.startswith(("licence", "no research GPU worker", "model ", "training data not ready")) and task_state(state, tid)["status"] == "pending":
            task_state(state, tid)["status"] = "blocked"
    state["tasks_blocked"] = {tid: why for tid, why in skipped.items() if task_state(state, tid)["status"] in ("blocked", "locked")}
    if task is None:
        state["next_task"] = None
        log.append("nothing runnable: " + ("; ".join(f"{k}: {v}" for k, v in list(skipped.items())[:4]) or "queue empty"))
        if busy:
            first = state[sorted(busy)[0]]["task"]
            return state, {"do": "wait", "task": first}, log
        return state, {"do": "idle"}, log
    claim_ = claim(state, task, now)
    state["next_task"] = None
    others = [t["id"] for t in sorted(queue["tasks"], key=lambda t: (t["priority"], t["id"])) if t["id"] != task["id"]
              and task_state(state, t["id"])["status"] in ("pending", "retry")]
    state["next_task"] = others[0] if others else None
    log.append(f"claimed {task['id']} (P{task['priority']}, attempt {claim_['attempt']}), lease {claim_['lease']}")
    return state, {"do": "dispatch", "workflow": workflow_of(task), "task": task["id"], "lease": claim_["lease"], "inputs": worker_inputs(task, claim_["lease"], claim_["attempt"])}, log


def commit_needed(old: dict, new: dict, now: dt.datetime) -> bool:
    """A state commit is worth it when more than the heartbeat changed, or the last heartbeat commit is old."""
    strip = lambda s: {k: v for k, v in s.items() if k not in ("last_heartbeat", "rev", "last_heartbeat_commit", "gpu", "resources", "cloud")}  # noqa: E731
    if strip(old) != strip(new):
        return True
    last = parse(old.get("last_heartbeat_commit"))
    return last is None or now - last >= dt.timedelta(hours=HEARTBEAT_COMMIT_HOURS)


# ---------------------------------------------------------------- the world (gh, files)


def gh_json(args: list[str]):
    out = subprocess.run(["gh", *args], capture_output=True, text=True)
    if out.returncode != 0:
        return None
    return json.loads(out.stdout or "null")


def run_of_lease(lease: str) -> dict | None:
    for wf in WORKERS:
        for r in gh_json(["run", "list", "--workflow", wf, "--limit", "50", "--json", "databaseId,status,conclusion,displayTitle,createdAt"]) or []:
            if lease in (r.get("displayTitle") or ""):
                out = {"id": r["databaseId"], "status": r["status"], "conclusion": r["conclusion"]}
                if r["status"] == "completed" and r["conclusion"] not in ("success", None):
                    out["diagnosis"] = diagnose_run(r["databaseId"])
                return out
    return None


def diagnose_run(run_id: int) -> dict:
    """Failed step and the annotations of the failed jobs (GitHub puts the runner's own messages there). Empty when the API cannot be reached."""
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not repo:
        return {}
    jobs = gh_json(["api", f"repos/{repo}/actions/runs/{run_id}/jobs"]) or {}
    failed_step, notes = None, []
    for job in jobs.get("jobs", []):
        if job.get("conclusion") in ("success", "skipped", None):
            continue
        for st in job.get("steps", []):
            if st.get("conclusion") == "failure" and not failed_step:
                failed_step = st.get("name")
        url = job.get("check_run_url")
        if url:
            for a in gh_json(["api", f"{url}/annotations"]) or []:
                if a.get("message"):
                    notes.append(a["message"][:300])
    return {"failed_step": failed_step, "annotations": notes}


def load_results() -> dict[str, dict]:
    out = {}
    for p in sorted(RESULTS.glob("EXP-*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("workflow_run") and d.get("label"):
            out[p.name] = d
    return out


def kaggle_quota_now() -> dict | None:
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import quota_guard

        q = quota_guard.kaggle_quota()
    except Exception:  # noqa: BLE001
        return None
    return None if q is None else {"used": q[0], "total": q[1], "refresh": q[2]}


def kernel_state_of(kg: dict) -> Callable[[str], str | None]:
    """slug -> provider state (QUEUED, RUNNING, COMPLETE, FAILED, CANCELLED, ...) from the cloud snapshot; None when the list was not read or the kernel is not in it."""
    kernels = (kg.get("sessions") or {}).get("kernels") if kg.get("state") == "READ" and (kg.get("sessions") or {}).get("state") == "READ" else None
    by_slug = {k["ref"].rsplit("/", 1)[-1]: k["state"] for k in kernels or []}

    def state_of(slug: str) -> str | None:
        return by_slug.get(slug) if kernels is not None else None

    return state_of


def parked_kernels(state: dict, queued: list[str]) -> list[str]:
    """QUEUED or RUNNING kernels (refs) that belong to an open task without a live lease: a kernel the task pushed earlier and that still waits at the provider or already runs
    (slug = vyvy-research-<sha256(task)[:10]>). Its place is the task's own; the next worker run adopts it."""
    leased = {(state.get(lane) or {}).get("task") for lane in LANES}
    open_tasks = {tid for tid, t in (state.get("tasks") or {}).items() if tid not in leased and (t.get("provider_queue") or t.get("status") in ("retry", "pending"))}
    slugs = {"vyvy-research-" + hashlib.sha256(tid.encode()).hexdigest()[:10] for tid in open_tasks}
    return [ref for ref in queued if ref.rsplit("/", 1)[-1] in slugs]


def kaggle_busy_now() -> bool:
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import kaggle_busy

        listing = kaggle_busy.kaggle("kernels", "list", "--mine", "--page-size", "50", "-v")
        if not listing.lstrip().startswith("ref"):
            return True  # the list did not come: unknown, not free
        running = kaggle_busy.busy(listing, lambda r: kaggle_busy.kaggle("kernels", "status", r))
        return not kaggle_busy.slot_free(running)  # one running kernel (the loop's 7B) leaves the second batch slot to a research lane
    except Exception:  # noqa: BLE001
        return True  # unknown means busy: no GPU job starts on a guess


def loop_open_now() -> bool:
    """Whether the product loop may still start a GPU round (its own gate decides; read only)."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import loop_guard

        state = loop_guard.load_state()
        if not state or state.get("mode", "paused") == "paused":
            return False
        return state.get("fingerprint") == loop_guard.fingerprint()
    except Exception:  # noqa: BLE001
        return True


def models_by_id() -> dict[str, dict]:
    return {m["id"]: m for m in load(RESEARCH / "catalog" / "models.json", {"models": []})["models"]}


def write_notebooks(state: dict, queue: dict, commit: str) -> None:
    """Colab notebooks for GPU tasks that wait for the GPU: prepared files for a person to start, never started by the controller.
    A notebook carries the task's own trainer and settings (MicroMoE too); a second training lane of a two-GPU kernel gets a notebook of its own, because a Colab session has one GPU."""
    import research_gpu_job

    folder = RESEARCH / "notebooks"
    repo = os.environ.get("GITHUB_REPOSITORY", "theosmi33-droid/vyvy-ai")
    # a handed-over kernel that still waits at the provider also gets its notebook, pinned to the commit the kernel was pushed with (same code, same data, same settings)
    handed = load_handovers()
    parked = {act["task"] for lane in LANES if (act := state.get(lane)) and (act.get("kernel") or {}).get("state") in ("QUEUED", "STARTING")}
    state["notebooks"] = sorted(set(state.get("notebooks", [])) | parked)
    for t in queue["tasks"]:
        pin = str((handed.get(t["id"]) or {}).get("commit", "")) if t["id"] in parked else ""
        use = pin if len(pin) == 40 else commit
        if t["id"] in state.get("notebooks", []) and t["kind"] == "gpu_train" and len(use) == 40:
            p = t["params"]
            folder.mkdir(exist_ok=True)
            jobs = [(t["id"], p)]
            if p.get("lane2"):
                jobs.append((t["id"] + "-lane2", {**p, **p["lane2"], "moe": p["lane2"].get("moe", p.get("moe"))}))
            for tid, q in jobs:
                research_gpu_job.write_colab_notebook(folder / f"{tid}.ipynb", repo, use, tid, q["base"], q.get("variant", "lora"), q.get("epochs", 3), q.get("sweep", "rank=16;lr=2e-4"),
                                                      q.get("budget", 60), q.get("batch", 8), q.get("accum", 2), q.get("trainer", "lora"), q.get("moe"))


def product_lines() -> list[str]:
    """Product line and release status, DERIVED from the machine-readable sources at generation time (never typed by hand): the frozen model line from core/model_registry.json, the release status from
    core/release_readiness.json. A missing or unreadable source says so instead of leaving a stale sentence behind."""
    out: list[str] = []
    try:
        reg = json.loads((ROOT / "core" / "model_registry.json").read_text(encoding="utf-8"))
        fr = reg.get("freeze") or {}
        parts = []
        for cls, v in sorted(reg["classes"].items()):
            cand, fb, stable = v.get("candidate") or {}, v.get("fallback") or {}, v.get("stable") or {}
            if v.get("planned"):
                parts.append(f"{cls}: planned ({v.get('vram_gb', '?')} GB VRAM, no roles before the first EU GPU run)")
                continue
            parts.append(f"{cls}: candidate (main line) {cand.get('pack', 'none')}, fallback {fb.get('pack', 'none')}, stable {stable.get('pack') or 'empty (no independent acceptance yet)'}")
        frozen = f"freeze superseded on {fr['superseded']['date']} (owner decision: EU cloud)" if fr.get("superseded") else f"frozen until {fr.get('until', 'unknown')}"
        out.append(f"- Model line (core/model_registry.json, {frozen}; a change is the owner's decision): " + "; ".join(parts))
    except (OSError, ValueError, KeyError) as e:
        out.append(f"- Model line: core/model_registry.json unreadable ({type(e).__name__}); do not rely on any model name written elsewhere")
    try:
        rr = json.loads((ROOT / "core" / "release_readiness_cloud_v1.json").read_text(encoding="utf-8"))
        counts: dict[str, int] = {}
        for it in rr["items"]:
            counts[it["status"]] = counts.get(it["status"], 0) + 1
        out.append(f"- Release status (core/release_readiness_cloud_v1.json, as of {rr.get('stand', 'unknown')}): " + ", ".join(f"{n} {k}" for k, n in sorted(counts.items())) + (f"; HISTORICAL, the measure is {rr['ersetzt_durch']}" if rr.get("ersetzt_durch") else "") + "; no release without the owner")
    except (OSError, ValueError, KeyError) as e:
        out.append(f"- Release status: core/release_readiness_cloud_v1.json unreadable ({type(e).__name__})")
    return out


def restart_block(state: dict, queue: dict, control: dict | None = None) -> list[str]:
    """What a session needs after a compaction or restart, from the persistent state and the machine-readable product sources only: product line and release status (derived), research switch, active leases with their
    kernels, open errors. The research queue is shown only while the owner's stop switch allows new work; no mission text is kept here, because a typed mission goes stale (the owner stopped the MicroMoE line)."""
    handed = load_handovers()
    stop = bool((control if control is not None else json.loads((ROOT / "research" / "control.json").read_text(encoding="utf-8"))).get("stop"))
    out = ["## Restart point (read this first after a compaction or restart)", "",
           "- Start: `CLAUDE.md` (steps), then `docs/EXECUTOR_HANDOVER.md`; running jobs: `gh run list --status in_progress`. A research result is not a product release.",
           *product_lines(),
           f"- Research switch (research/control.json): stop = {stop}" + ("; nothing new starts, the queue below is a record, not work to pick up" if stop else "; the controller may start queued tasks")]
    for lane in LANES:
        act = state.get(lane)
        if not act:
            continue
        k, h = act.get("kernel") or {}, handed.get(act["task"]) or {}
        out.append(f"- Active {lane}: {act['task']} lease {act['lease']} since {act['claimed_at']}; kernel {k.get('slug') or h.get('kernel') or 'none yet'} state {k.get('state', 'unknown')} "
                   f"(checked {k.get('checked_at', 'never')}, pushed {k.get('pushed_at') or h.get('pushed_at') or 'unknown'}, code commit {h.get('commit') or 'unknown'}, handed over by run {h.get('handed_over_by_run') or 'none'}); never dispatch it again, the controller follows its kernel")
    if not stop:
        ready = [t for t in sorted(queue["tasks"], key=lambda t: (t["priority"], t["id"])) if not t.get("disabled") and task_state(state, t["id"])["status"] in ("pending", "retry")
                 and not (task_state(state, t["id"])["reason"] or "").startswith(("waits for", "waits until"))]
        out.append("- Next three tasks that can start: " + (", ".join(f"{t['id']} (P{t['priority']})" for t in ready[:3]) or "none"))
    off = {t["id"] for t in queue["tasks"] if t.get("disabled")}
    errs = [f"{tid}: {(s.get('last_error') or '')[:110]}" for tid, s in sorted(state.get("tasks", {}).items())
            if tid not in off and "selftest-fail" not in tid and s.get("last_error") and s.get("status") in ("locked", "retry", "active")]  # the controller's own failing self-test is meant to fail
    out.append("- Open errors: " + ("; ".join(errs[:6]) if errs else "none"))
    return out + [""]


def status_markdown(state: dict, queue: dict, control: dict, results: dict[str, dict]) -> str:
    """research/reports/STATUS.md: regenerated with every state commit; a report is never a stop signal."""
    ents = [e for e in (entry(r) for r in results.values()) if e]
    c = state["champion"]
    champ = f"{c['label']} ({c['accuracy']:.1%}, n={c['n']}, run {c['run']})" if c else "none yet"
    out = ["# Research status", "", "Generated by tools/research_controller.py; do not edit by hand. Research champion is not a product release.", "",
           f"- State: {state['mode']} (revision {state['rev']}), last heartbeat {state['last_heartbeat']}", ""]
    out += restart_block(state, queue, control)
    out += ["## Research details (not needed to start; read only for research tasks)", "",
            f"- Stop switch: {bool(control.get('stop'))}, pause CPU: {bool(control.get('pause_cpu'))}, pause GPU: {bool(control.get('pause_gpu'))}",
            f"- Champion: {champ}",
            *(f"- Champion {cls}: {c['label']} ({c['accuracy']:.1%}, n={c['n']}, run {c['run']})" for cls, c in sorted((state.get("champions") or {}).items()) if c),
            f"- Active: CPU {state['active']['task'] if state['active'] else 'none'}, GPU {state['active_gpu']['task'] if state.get('active_gpu') else 'none'}; next: {state['next_task']}",
            f"- Last benchmark: {state['last_benchmark']}", f"- Last error: {state['last_error']}",
            f"- GPU week: {state['gpu']}",
            f"- Providers now: {state.get('resources')}",
            f"- Colab notebooks prepared for a person to start (research/notebooks/): {state.get('notebooks') or 'none'}", "", "## Queue", "", "| Priority | Task | State | Attempts | Reason |", "|---|---|---|---:|---|"]
    for t in sorted(queue["tasks"], key=lambda t: (t["priority"], t["id"])):
        s = task_state(state, t["id"])
        out.append(f"| P{t['priority']} | {t['id']} | {s['status']} | {s['attempts']} | {s['reason'] or ''} |")
    out += ["", "## Pareto front (accuracy, file size, RAM; per development-set version)", "", "| Model | Accuracy | 95 % interval | n | MB | Peak GB | Run |", "|---|---:|---|---:|---:|---:|---|"]
    for e in pareto(ents):
        lo, hi = wilson(e["correct"], e["n"])
        out.append(f"| {e['label']} | {e['accuracy']:.1%} | {lo:.1%} to {hi:.1%} | {e['n']} | {e['size_mb']} | {e['peak_gb']} | {e['run']} |")
    out += ["", "## Open development tasks", ""] + [f"- {d['task']} ({d['at']}): {d['need']}" for d in state["dev_tasks"] if d["state"] == "open"]
    return "\n".join(out) + "\n"


def status_text(state: dict, queue: dict, control: dict) -> str:
    c = state["champion"]
    champ = f"{c['label']} {c['accuracy']:.1%} n={c['n']}" if c else "none"
    lines = [f"mode: {state['mode']} (stop={control.get('stop')}, pause_cpu={control.get('pause_cpu')}, pause_gpu={control.get('pause_gpu')})",
             f"champion: {champ}",
             f"active: cpu {state['active']['task'] if state['active'] else 'none'}, gpu {state['active_gpu']['task'] if state.get('active_gpu') else 'none'}; next: {state['next_task']}; heartbeat {state['last_heartbeat']}",
             f"gpu: {state['gpu']}"]
    for t in sorted(queue["tasks"], key=lambda t: (t["priority"], t["id"])):
        s = task_state(state, t["id"])
        lines.append(f"  P{t['priority']} {t['id']:<34} {s['status']:<10} attempts={s['attempts']} {s['reason'] or ''}")
    return "\n".join(lines)


def lease_check(state: dict, task: str, lease: str, collect: bool, handovers: dict[str, dict]) -> tuple[bool, str]:
    """May a worker with this lease run? A normal worker needs the lease in the state. A COLLECT worker only reads the output of a kernel that was handed over and writes numbers,
    so it needs the handover record of that task and lease (kept until the numbers are in), and it may run when the lease has already been released after a failed collect:
    that is how a finished kernel whose first collect was refused (06.12.2026, 'duplicate dispatch') is recovered."""
    held = any(state.get(lane) and state[lane]["task"] == task and state[lane]["lease"] == lease for lane in LANES)
    if collect:
        rec = handovers.get(task)
        if rec and rec.get("lease") == lease:
            return True, "collect lease ok (handover record)"
        return False, f"stale collect: no handover record of {task} with lease {lease}"
    return (True, "lease ok") if held else (False, f"stale dispatch: {task} {lease} does not hold the lease")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("plan")
    pl.add_argument("--out", type=Path, required=True)
    pl.add_argument("--simulate-quota-minutes", type=float, default=None, help="pretend this many GPU minutes are left (test)")
    pl.add_argument("--no-kaggle", action="store_true", help="no Kaggle call (CPU-only run)")
    sub.add_parser("status")
    sub.add_parser("has-handover", help="exit 0 when a leased task has handed its kernel over (Collect then wakes the controller at every beat)")
    v = sub.add_parser("verify")
    v.add_argument("--task", required=True)
    v.add_argument("--lease", required=True)
    v.add_argument("--run-id", default="")
    v.add_argument("--collect", action="store_true", help="a collect worker: needs the handover record of the task and lease, not the lease in the state")
    st = sub.add_parser("selftest-result")
    st.add_argument("--exp", required=True)
    st.add_argument("--label", required=True)
    st.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    state, queue, control = load(STATE, new_state()), load(QUEUE, {"tasks": []}), load(CONTROL, {})
    if args.cmd == "verify":
        ok, why = lease_check(state, args.task, args.lease, args.collect, load_handovers())
        if not ok:
            print(why)
            return 3
        if args.run_id and not args.collect:  # a lease is used once by its dispatch worker: an older run with the same token holds it (a collect worker is the one allowed second user)
            for wf in WORKERS:
                for r in gh_json(["run", "list", "--workflow", wf, "--limit", "50", "--json", "databaseId,displayTitle"]) or []:
                    if args.lease in (r.get("displayTitle") or "") and int(r["databaseId"]) < int(args.run_id):
                        print(f"duplicate dispatch: run {r['databaseId']} already holds lease {args.lease}")
                        return 3
        print(why)
        return 0
    if args.cmd == "selftest-result":
        now = dt.datetime.now(dt.timezone.utc)
        args.out.write_text(json.dumps({"experiment": args.exp, "label": args.label, "kind": "selftest of the research controller, no measurement",
                                        "measured_at": iso(now), "workflow_run": os.environ.get("GITHUB_RUN_ID"), "decision": None, "speed": None}) + "\n")
        return 0
    if args.cmd == "status":
        print(status_text(state, queue, control))
        return 0
    if args.cmd == "has-handover":
        hand = load_handovers()
        held = [state[lane]["task"] for lane in LANES if state.get(lane) and (hand.get(state[lane]["task"]) or {}).get("lease") == state[lane]["lease"]]
        print(", ".join(held) or "none")
        return 0 if held else 1
    now = dt.datetime.now(dt.timezone.utc)
    if args.simulate_quota_minutes is not None:
        quota = {"used": 1800 - args.simulate_quota_minutes, "total": 1800, "refresh": None}
    else:
        quota = None if args.no_kaggle else kaggle_quota_now()
    import cloud_status

    cloud = cloud_status.snapshot(now, state.get("cloud"), kaggle=not args.no_kaggle)
    kg = cloud["kaggle"]
    # busy: both batch slots taken (a QUEUED kernel holds a slot too); an unreadable list is unknown, and unknown means busy
    # a kernel of a task that waits in the provider's queue is that task's own place: it does not count against the task that adopts it
    own = parked_kernels(state, (kg.get("queued") or []) + (kg.get("running") or []))
    busy = False if args.no_kaggle else (kg["state"] != "READ" or kg["slots_taken"] - len(own) >= cloud_status.PLAN_SESSION_LIMIT)
    sums = {"queue_sha256": sha256_of([QUEUE]), "dev_set_sha256": sha256_of([ROOT / "data" / "holdout_dev_c2.json"]),
            "code_commit": os.environ.get("GITHUB_SHA") or subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()}
    sys.path.insert(0, str(ROOT / "tools"))
    import train_coverage

    new, action, log = plan(now=now, control=control, state=state, queue=queue, models=models_by_id(), quota=quota, run_of=run_of_lease,
                            results=load_results(), gpu_busy=busy, loop_open=loop_open_now(), checksums=sums,
                            data_ready=(data_ok := train_coverage.check()), handovers=load_handovers(), kernel_state=kernel_state_of(kg), external=load_external())
    import train_quality

    quality = train_quality.analyse()
    (RESEARCH / "reports").mkdir(exist_ok=True)
    (RESEARCH / "reports" / "DATA_QUALITY.md").write_text(train_quality.markdown(quality), encoding="utf-8")
    new["data_quality"] = {"distinct_lines": quality["distinct_lines"], "duplicate_share": quality["duplicate_share"],
                           "balance_min_over_max_action": quality["balance_min_over_max_action"],
                           "intents_below_gate": sorted(i for i, v in quality["per_intent"].items()
                                                        if i != "unknown" and v["distinct"] < train_coverage.MIN_PER_INTENT),
                           "ready_for_gpu": data_ok[0], "reason": data_ok[1]}
    write_notebooks(new, queue, sums["code_commit"])
    new["cloud"] = cloud
    new["rev"] = state["rev"] + 1
    commit = commit_needed(state, new, now)
    if commit and new["last_heartbeat"]:
        new["last_heartbeat_commit"] = new["last_heartbeat"]
    out = {"action": action, "commit": commit, "log": log}
    STATE.write_text(json.dumps(new, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (RESEARCH / "reports").mkdir(exist_ok=True)
    (RESEARCH / "reports" / "STATUS.md").write_text(status_markdown(new, queue, control, load_results()), encoding="utf-8")
    try:  # the dashboard is a report: a failure here is logged and never stops the controller
        import build_dashboard

        build_dashboard.write(iso(now))
    except Exception as exc:  # noqa: BLE001
        print(f"dashboard not built: {type(exc).__name__}: {exc}", file=sys.stderr)
    args.out.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
