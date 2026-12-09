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
from vyvy_core.supervisor import CORE_ONLY, ModelSpec, Policy, Reading, Supervisor, popen_launcher  # noqa: E402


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
    pr = os_guard.Probe("Linux", True, "/", True, True, (root / "memory.pressure").is_file() or Path("/proc/pressure/memory").is_file(), True)
    name = f"vyvy-fault-{os.getpid()}"
    group = root / name
    group.mkdir()
    limits = os_guard.plan_limits(a.limit_mb)
    for k, v in limits.items():
        (group / k).write_text(v)
    step("Gruppe mit Grenzen angelegt", (group / "memory.max").read_text().strip() == limits["memory.max"], limits)
    port = free_port()
    stub = ROOT / "tests" / "fixtures" / "fake_llama_server.py"
    # the process is moved into the group BEFORE it allocates: the shell writes its own pid into cgroup.procs and then becomes the stub
    cmd = ["sh", "-c", f'echo $$ > {group}/cgroup.procs && exec "{sys.executable}" "{stub}" --port {port} --mode ok --hog-mb {a.hog_mb}']
    sup = Supervisor(ModelSpec("main", cmd, True, True), popen_launcher, Policy(start_timeout_s=20, stop_grace_s=2, max_restarts=1, restart_window_s=120, recover_after_s=0.1))
    sup.start()
    end = time.monotonic() + 90
    while time.monotonic() < end and sup.state != CORE_ONLY:
        sup.tick(Reading())
        time.sleep(0.3)
    ev = os_guard.read_events((group / "memory.events").read_text())
    step("der Kernel hat den Prozess an der Grenze beendet (oom_kill)", ev.get("oom_kill", 0) >= 1, ev)
    step("der Wächter außerhalb der Gruppe hat den Absturz gesehen", any(e.kind == "crashed" for e in sup.events), [e.reason for e in sup.events if e.kind == "crashed"][:3])
    step("nach dem Wiederholungsbudget CORE_ONLY mit Grund", sup.state == CORE_ONLY and "Starts" in sup.reason, sup.reason)
    os_guard.release(group)
    rep["verified"] = all(s["ok"] for s in rep["steps"])
    return finish(0 if rep["verified"] else 1)


if __name__ == "__main__":
    sys.exit(main())
