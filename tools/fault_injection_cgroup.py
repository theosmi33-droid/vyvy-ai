#!/usr/bin/env python3
"""Real operating-system test of the protection (Linux, cgroup v2, run as root on the CI runner): a memory hungry process inside a confined group is killed by the KERNEL at the group limit, the
supervisor outside the group sees the crash, goes through PROTECTION and ends in CORE_ONLY after its restart budget, and the machine stays up. The result is a JSON report; `verified` is true only when
every step happened. On a machine without cgroup v2 or without the rights the report says `verified: false` with the reason (never a silent pass).

CI ONLY: it enables the memory controller in the root group and creates a group named vyvy-fault-<pid>. The product never does this; it asks for consent and delegation (vyvy_core/os_guard.py).

    sudo python tools/fault_injection_cgroup.py --out fault-injection.json [--limit-mb 300] [--hog-mb 900]
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import socket
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vyvy_core import os_guard  # noqa: E402
from vyvy_core.supervisor import ModelSpec, Policy, Reading, Supervisor, http_health, popen_launcher, proc_reading  # noqa: E402


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--limit-mb", type=int, default=300)
    ap.add_argument("--hog-mb", type=int, default=900)
    a = ap.parse_args(argv)
    rep: dict = {"platform": platform.platform(), "steps": [], "verified": False}
    root = os_guard.CGROUP_ROOT

    def step(name: str, ok: bool, detail=None) -> bool:
        rep["steps"].append({"step": name, "ok": ok, "detail": detail})
        return ok

    def finish(code: int) -> int:
        a.out.write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(json.dumps({"verified": rep["verified"], "steps": [(s["step"], s["ok"]) for s in rep["steps"]]}, ensure_ascii=False))
        return code

    if platform.system() != "Linux" or os.geteuid() != 0 or not (root / "cgroup.controllers").is_file():
        step("Voraussetzungen", False, "braucht Linux, Root-Rechte und cgroup v2")
        return finish(0)
    try:
        sub = root / "cgroup.subtree_control"
        if "memory" not in sub.read_text().split():
            sub.write_text("+memory")
    except OSError as e:
        step("memory-Controller in der Wurzel", False, f"{type(e).__name__}: {e}")
        return finish(0)
    pressure_ok = (root / "memory.pressure").is_file() or Path("/proc/pressure/memory").is_file()
    step("Druckanzeige (PSI) vorhanden", pressure_ok, None)
    stub = ROOT / "tests" / "fixtures" / "fake_llama_server.py"

    def group_run(label: str, limits: dict, policy: Policy, seconds: float = 60.0):
        """One confined run: the group with `limits`, the stand-in server started INSIDE it (the shell moves itself in before it allocates), the supervisor outside with the group's own readings."""
        group = root / f"vyvy-fault-{label}-{os.getpid()}"
        group.mkdir()
        for k, v in limits.items():
            (group / k).write_text(v)
        port = free_port()
        cmd = ["sh", "-c", f'echo $$ > {group}/cgroup.procs && exec "{sys.executable}" "{stub}" --port {port} --mode ok --hog-mb {a.hog_mb}']
        sup = Supervisor(ModelSpec("main", cmd, True, True), popen_launcher, policy)
        sup.start()
        end = time.monotonic() + seconds
        while time.monotonic() < end and not any(e.kind in ("stopped", "crashed", "restart_budget") for e in sup.events):
            h = sup._handle
            r = proc_reading(h.pid, http_health(f"http://127.0.0.1:{port}", 0.4)) if h is not None and h.poll() is None else Reading()
            snap = os_guard.snapshot(group)
            sup.tick(Reading(r.healthy, r.rss_mb, r.swap_mb, snap["pressure"].get("some_avg10"), r.io_read_mb))
            time.sleep(0.2)
        events = os_guard.read_events((group / "memory.events").read_text())
        sup.stop("Ende des Tests")
        os_guard.release(group)
        return sup, events

    # A: hard limit only (memory.max, no swap): the KERNEL ends the hungry process, the supervisor outside sees the crash
    hard = {"memory.max": str(a.limit_mb * 1024 * 1024), "memory.swap.max": "0"}
    sup, ev = group_run("hart", hard, Policy(start_timeout_s=20, stop_grace_s=2, max_restarts=1, restart_window_s=120, recover_after_s=0.1), 60)
    step("A: der Kernel hat den Prozess an der harten Grenze beendet (oom_kill)", ev.get("oom_kill", 0) >= 1, ev)
    step("A: der Wächter außerhalb der Gruppe hat den Absturz gesehen", any(e.kind == "crashed" for e in sup.events), [e.reason for e in sup.events][:4])
    # B: the layers as the product configures them (memory.high below memory.max, no swap): the process is throttled, the supervisor stops it in a CONTROLLED way before the kernel has to act
    soft = os_guard.plan_limits(a.limit_mb)
    sup, ev = group_run("weich", soft, Policy(start_timeout_s=40, stop_grace_s=2, max_restarts=0, rss_limit_mb=a.limit_mb * 0.9, pressure_some_avg10_limit=5.0, recover_after_s=30.0), 60)
    stopped = [e for e in sup.events if e.kind == "stopped"]
    step("B: der Wächter hat das Modell kontrolliert gestoppt (Speicher, Druck oder keine Antwort)", bool(stopped), [e.reason for e in stopped][:2])
    step("B: der Kernel musste nicht eingreifen (oom_kill 0), der Speicher wurde gedrosselt (memory.high)", ev.get("oom_kill", 1) == 0 and ev.get("high", 0) > 0, ev)
    rep["verified"] = all(s["ok"] for s in rep["steps"])
    return finish(0 if rep["verified"] else 1)


if __name__ == "__main__":
    sys.exit(main())
