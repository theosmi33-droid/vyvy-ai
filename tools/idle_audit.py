#!/usr/bin/env python3
"""Idle audit: why does each resource work or not work right now?

Reads only `research/state.json` and `research/queue.json` (what the controller wrote at its last heartbeat) and names one state per resource:

RUNNING, PROVIDER_QUEUE (the kernel waits at Kaggle for a start), WAITING_FOR_ARTIFACT (the kernel is COMPLETE, the collect worker has not kept the numbers yet),
WAITING_FOR_QUOTA, WAITING_FOR_GPU (the account's batch slots are taken), WAITING_FOR_DEPENDENCY, WAITING_FOR_HEARTBEAT, WAITING_FOR_INTERACTION (a prepared Colab notebook
waits for a person), FAILED (the last attempt failed and a retry is due), STALE_LEASE, STOPPED (locked), IDLE_WITH_ELIGIBLE_WORK (a task could start and has not;
an execution fault to investigate), IDLE_NO_ELIGIBLE_WORK (everything left is locked, blocked or finished), UNKNOWN.

A value the state does not hold stays UNKNOWN; nothing here is measured on Kaggle itself. The age of the heartbeat says how old the picture is.

    python tools/idle_audit.py              # text report
    python tools/idle_audit.py --eligible   # exit 0 when a lane is idle although a task could start (the controller then calls itself again)
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEARTBEAT_STALE_MIN = 45  # the collect job wakes the controller about every 16 minutes; three missed beats is stale
QUEUE_WAIT_MIN = 20  # a Kaggle kernel QUEUED longer than this waits for the provider, not for its start-up

OPEN = ("pending", "retry", "blocked", "queued")


def parse(ts: str | None) -> dt.datetime | None:
    if not ts:
        return None
    try:
        return dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def minutes_since(ts: str | None, now: dt.datetime) -> float | None:
    t = parse(ts)
    return None if t is None else round((now - t).total_seconds() / 60, 1)


def lane_of(kind: str) -> str:
    if kind == "gpu_tpu":
        return "tpu"
    return "gpu" if kind.startswith("gpu") else "cpu"


def task_status(state: dict, task_id: str) -> str:
    return (state.get("tasks", {}).get(task_id) or {}).get("status", "pending")


def waiting_reason(task: dict, state: dict, queue_ids: set[str], now: dt.datetime) -> tuple[str, str]:
    """(state name, reason) of one open task."""
    entry = state.get("tasks", {}).get(task["id"]) or {}
    blocked = (state.get("tasks_blocked") or {}).get(task["id"])
    for dep in task.get("depends_on") or []:
        if dep in queue_ids and task_status(state, dep) != "completed":
            return "WAITING_FOR_DEPENDENCY", f"wartet auf {dep} ({task_status(state, dep)})"
    until = parse(entry.get("not_before"))
    if entry.get("status") == "retry" and entry.get("failure_class") and entry.get("failure_class") != "provider_queue":
        return "FAILED", f"letzter Versuch fehlgeschlagen ({entry.get('failure_class')}): {str(entry.get('last_error'))[:140]}; Wiederholung ab {entry.get('not_before')}"
    if until and until > now:
        return "WAITING_FOR_HEARTBEAT" if entry.get("status") == "retry" else "STOPPED", f"Sperre bis {entry['not_before']} ({entry.get('failure_class') or entry.get('status')})"
    if blocked:
        low = blocked.lower()
        if "quota" in low or "min free" in low:
            return "WAITING_FOR_QUOTA", blocked
        if "kernel of the account" in low:
            return "WAITING_FOR_GPU", blocked
        return "WAITING_FOR_DEPENDENCY" if "depend" in low else "UNKNOWN", blocked
    return "IDLE_WITH_ELIGIBLE_WORK", "zulässig und nicht gestartet"


def audit(state: dict, queue: dict, now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    tasks = [t for t in queue.get("tasks", []) if not t.get("disabled") and not t.get("selftest")]
    queue_ids = {t["id"] for t in queue.get("tasks", [])}
    heartbeat_age = minutes_since(state.get("last_heartbeat"), now)
    waiting: dict[str, dict] = {}
    open_tasks = [t for t in tasks if task_status(state, t["id"]) in OPEN or task_status(state, t["id"]) == "locked"]
    rows = []
    for t in open_tasks:
        name, why = waiting_reason(t, state, queue_ids, now)
        entry = state.get("tasks", {}).get(t["id"]) or {}
        if t["id"] in (state.get("notebooks") or []):
            why += f"; Colab-Notebook liegt bereit (research/notebooks/{t['id']}.ipynb), Start nur durch eine Person"
        rows.append({"task": t["id"], "lane": lane_of(t["kind"]), "priority": t.get("priority", 9), "state": name, "reason": why, "attempts": entry.get("attempts", 0)})
    rows.sort(key=lambda r: (r["priority"], r["task"]))
    for lane in ("gpu", "tpu", "cpu"):
        waiting[lane] = {"rows": [r for r in rows if r["lane"] == lane]}
    active = {"cpu": state.get("active"), "gpu": state.get("active_gpu"), "tpu": state.get("active_tpu")}
    cloud = state.get("cloud") or {}
    kmetrics = []
    for tid, m in ((state.get("metrics") or {}).get("kernels") or {}).items():
        pushed, running, done = parse(m.get("pushed_at")), parse(m.get("first_running_seen")), parse(m.get("complete_seen"))
        kmetrics.append({"task": tid,
                         "provider_wait_min": None if not (pushed and running) else round((running - pushed).total_seconds() / 60, 1),
                         "run_observed_min": None if not (running and done) else round((done - running).total_seconds() / 60, 1)})
    out: dict = {"cloud": cloud, "kernel_metrics": kmetrics, "unmeasured": ["vermeidbare Leerlaufminuten", "produktive und verlorene GPU-Minuten", "Zeit zwischen Aufgabenabschluss und Folgedispatch"],
                  "now": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "heartbeat_age_min": heartbeat_age,
                 "heartbeat_state": "UNKNOWN" if heartbeat_age is None else ("WAITING_FOR_HEARTBEAT" if heartbeat_age > HEARTBEAT_STALE_MIN else "OK"),
                 "resources": [], "next_task": state.get("next_task"), "quota": state.get("gpu") or {}}
    res = state.get("resources") or {}
    for lane, label, key in (("gpu", "Kaggle GPU (zwei T4 je Sitzung)", "kaggle"), ("tpu", "Kaggle TPU (eigenes Kontingent)", "kaggle"), ("cpu", "GitHub-Runner (CPU)", "github-actions")):
        lease = active[lane]
        r = res.get(key) or {}
        eligible = [x for x in waiting[lane]["rows"] if x["state"] == "IDLE_WITH_ELIGIBLE_WORK"]
        queued_here = [x for x in ((state.get("cloud") or {}).get("kaggle") or {}).get("queued", []) if "vyvy-research" in x] if lane == "gpu" else []
        if lease:
            age = minutes_since(lease.get("claimed_at"), now)
            expires = parse(lease.get("expires_at"))
            if expires is not None and now > expires and not (lease.get("kernel") or {}).get("state"):
                status, why = "STALE_LEASE", f"Lease {lease.get('lease')} ({lease.get('task')}) über die Frist {lease.get('expires_at')}"
            elif (lease.get("kernel") or {}).get("state") == "COMPLETE":
                status, why = "WAITING_FOR_ARTIFACT", f"{lease.get('task')}: Kernel fertig, der Abhol-Worker hält die Zahlen noch nicht fest (seit {lease['kernel'].get('checked_at')})"
            elif (lease.get("kernel") or {}).get("state") in ("QUEUED", "STARTING"):
                status, why = "PROVIDER_QUEUE", f"{lease.get('task')}: Kernel {lease['kernel']['slug']} übergeben, wartet bei Kaggle, Lease seit {age} min, Worker beendet"
            elif (lease.get("kernel") or {}).get("state") == "RUNNING":
                status, why = "RUNNING", f"{lease.get('task')}: Kernel {lease['kernel']['slug']} läuft bei Kaggle (übergeben), Lease seit {age} min"
            elif queued_here:
                status = "PROVIDER_QUEUE" if age is not None and age > QUEUE_WAIT_MIN else "QUEUED"
                why = f"{lease.get('task')}: Kernel {queued_here[0]} wartet bei Kaggle auf einen Start, Lease seit {age} min"
            else:
                status, why = "RUNNING", f"{lease.get('task')} (Lease {lease.get('lease')}, seit {age} min)"
        elif lane == "tpu":
            tpu = (((state.get("cloud") or {}).get("kaggle") or {}).get("quota") or {}).get("tpu")
            if not tpu:
                status, why = "UNKNOWN", "TPU-Kontingent nicht gelesen"
            elif tpu["total_min"] - tpu["used_min"] <= 0:
                status, why = "WAITING_FOR_QUOTA", "TPU-Wochenkontingent aufgebraucht"
            elif eligible:
                status, why = "IDLE_WITH_ELIGIBLE_WORK", f"{len(eligible)} zulässig, nächste {eligible[0]['task']}"
            else:
                status, why = "IDLE_NO_ELIGIBLE_WORK", f"{tpu['total_min'] - tpu['used_min']:.0f} min frei, keine zulässige TPU-Aufgabe"
        elif r.get("available") == "busy":
            status, why = "WAITING_FOR_GPU", "beide Batch-Plätze des Kontos belegt"
        elif r.get("available") == "no quota":
            status, why = "WAITING_FOR_QUOTA", "Wochenkontingent aufgebraucht"
        elif r.get("available") in (None, "unknown"):
            status, why = "UNKNOWN", "Verfügbarkeit nicht gelesen"
        elif eligible:
            status, why = "IDLE_WITH_ELIGIBLE_WORK", f"{len(eligible)} zulässig, nächste {eligible[0]['task']}"
        elif waiting[lane]["rows"]:
            counts: dict[str, int] = {}
            for x in waiting[lane]["rows"]:
                counts[x["state"]] = counts.get(x["state"], 0) + 1
            status, why = "IDLE_NO_ELIGIBLE_WORK", ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
        else:
            status, why = "IDLE_NO_ELIGIBLE_WORK", "Warteschlange leer"
        out["resources"].append({"resource": label, "state": status, "why": why, "checked": r.get("checked"), "free_min": r.get("free_min")})
    colab = res.get("colab") or {}
    out["resources"].append({"resource": "Colab (nur interaktiv)", "state": "UNKNOWN", "why": "kein Zugriff aus der Automatik; eine Person startet das Notizbuch", "checked": colab.get("checked"), "free_min": None})
    out["waiting"] = waiting
    return out


def text(a: dict) -> str:
    lines = [f"Stand {a['now']}; letzter Heartbeat vor {a['heartbeat_age_min']} min ({a['heartbeat_state']})"]
    for r in a["resources"]:
        lines.append(f"  {r['resource']}: {r['state']} - {r['why']}")
    for lane in ("gpu", "tpu", "cpu"):
        for x in a["waiting"][lane]["rows"]:
            lines.append(f"    [{lane}] {x['task']}: {x['state']} - {x['reason']}")
    for m in a.get("kernel_metrics", []):
        wait = "unbekannt" if m["provider_wait_min"] is None else f"{m['provider_wait_min']} min"
        lines.append(f"    Messung {m['task']}: Wartezeit beim Anbieter (Push bis erstes beobachtetes RUNNING) {wait}")
    lines.append("    nicht gemessen (bleibt unbekannt): " + "; ".join(a.get("unmeasured", [])))
    return "\n".join(lines)


def main() -> int:
    state = json.loads((ROOT / "research" / "state.json").read_text(encoding="utf-8"))
    queue = json.loads((ROOT / "research" / "queue.json").read_text(encoding="utf-8"))
    a = audit(state, queue)
    if "--eligible" in sys.argv[1:]:
        return 0 if any(r["state"] == "IDLE_WITH_ELIGIBLE_WORK" for r in a["resources"]) else 1
    print(text(a))
    return 0


if __name__ == "__main__":
    sys.exit(main())
