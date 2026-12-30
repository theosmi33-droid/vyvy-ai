#!/usr/bin/env python3
"""Hardware test package: ONE command on a real machine, a JSON report that can be sent back, and nothing that needs technical knowledge.

    python tools/hardware_testkit.py                       facts of the machine and the walk through the product mechanics (no model needed)
    python tools/hardware_testkit.py --model FILE.litertlm  additionally: real tasks with the real model file, whole-task time and peak memory (needs `pip install litert-lm-api==0.20.1`)
    python tools/hardware_testkit.py --out report.json

What it records (nothing leaves the machine; it writes the file you name and nothing else): operating system, CPU model and cores, instruction sets, RAM, a best-effort reading of the memory modules (number of
populated slots and speed, from the system's own tools: `dmidecode` on Linux with rights, `system_profiler` on macOS, `wmic` on Windows), free disk, the result of every stage of `tools/e2e_acceptance.py`,
and with `--model` the time of every task from start to the answer and the memory peak of the process.

Labels (a stage never claims more than it did): NOT_EXERCISED, SIMULATED (stand-in data), CLOUD_VERIFIED (a hosted runner), REAL_HARDWARE_VERIFIED (this report, a physical machine, a real step), PRODUCT_QUALIFIED
(only an independent acceptance can say it; this tool never does). A machine is called "cloud" when it runs on a hosted runner (environment GITHUB_ACTIONS or CI).
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
try:
    import resource  # nur POSIX; die Messung selbst gibt es unter Windows nicht
except ImportError:
    resource = None
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))


def is_cloud() -> bool:
    return bool(os.environ.get("GITHUB_ACTIONS") or os.environ.get("CI"))


def parse_dmidecode(text: str) -> dict:
    """Populated memory slots and speeds from `dmidecode -t memory` (Linux). Empty slots say `No Module Installed`."""
    blocks = [b for b in text.split("Memory Device") if "Size:" in b]
    sizes = [re.search(r"Size:\s*(.+)", b).group(1).strip() for b in blocks]
    populated = [i for i, v in enumerate(sizes) if "No Module" not in v and v.lower() not in ("unknown", "")]
    speeds = sorted({m.group(1) for b in blocks for m in [re.search(r"(?:Configured Memory Speed|Speed):\s*(\d+)\s*(?:MT/s|MHz)", b)] if m})
    return {"slots": len(blocks), "populated": len(populated), "speeds_mts": speeds}


def parse_wmic(text: str) -> dict:
    caps = [int(x) for x in re.findall(r"^\s*Capacity=(\d+)", text, re.M)]
    speeds = sorted({x for x in re.findall(r"^\s*(?:ConfiguredClockSpeed|Speed)=(\d+)", text, re.M)})
    return {"slots": len(caps), "populated": len(caps), "speeds_mts": speeds}


def parse_system_profiler(text: str) -> dict:
    sizes = re.findall(r"^\s*Size:\s*(.+)$", text, re.M)
    speeds = sorted({m for m in re.findall(r"^\s*Speed:\s*(\d+)\s*MHz", text, re.M)})
    return {"slots": len(sizes), "populated": len([s for s in sizes if "Empty" not in s]), "speeds_mts": speeds, "note": "Apple-Silicon-Rechner haben einen festen Speicherverbund, keine Kanalwahl"}


def memory_modules() -> dict:
    """Best effort. Channel count is NOT readable without rights on most systems: two populated modules are reported as `likely_dual_channel` (derived), never as a fact."""
    system = platform.system()
    cmds = {"Linux": (["dmidecode", "-t", "memory"], parse_dmidecode), "Windows": (["wmic", "memorychip", "get", "Capacity,ConfiguredClockSpeed,Speed", "/format:list"], parse_wmic),
            "Darwin": (["system_profiler", "SPMemoryDataType"], parse_system_profiler)}
    if system not in cmds:
        return {"status": "UNBELEGT", "why": f"no reader for {system}"}
    cmd, parser = cmds[system]
    if not shutil.which(cmd[0]):
        return {"status": "UNBELEGT", "why": f"{cmd[0]} not found"}
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as e:
        return {"status": "UNBELEGT", "why": type(e).__name__}
    if out.returncode != 0 or not out.stdout.strip():
        return {"status": "UNBELEGT", "why": "needs administrator rights or the system gave nothing"}
    info = parser(out.stdout)
    info["status"] = "gelesen"
    info["likely_dual_channel"] = info["populated"] >= 2 and info["populated"] % 2 == 0 and system != "Darwin"
    return info


def machine() -> dict:
    from vyvy_core import hardware

    h = hardware.detect_host()
    disk = shutil.disk_usage(str(ROOT))
    return {"os": h.os, "cpu": h.cpu_model, "physical_cores": h.physical_cores, "logical_cores": h.logical_cores, "isa": list(h.flags), "ram_gb": round((h.ram_bytes or 0) / 1e9, 2) if h.ram_bytes else None,
            "free_disk_gb": round(disk.free / 1e9, 1), "python": platform.python_version(), "machine": platform.machine(), "cloud": is_cloud(), "memory_modules": memory_modules()}


def real_model_tasks(model: str, n: int = 6) -> dict:
    """Whole tasks with the real model through the assistant (the product entry), timed from the request to the answer, with the memory peak of this process."""
    from vyvy_core import cases_composed as K
    from vyvy_core.litert_engine import LiteRtEngine

    t0 = time.monotonic()
    server = LiteRtEngine(model, 4, "off", prefix_clone=False, max_num_tokens=0)
    load_s = round(time.monotonic() - t0, 2)
    rows = []
    try:
        for task in K.generate("dev", n, 1)[:n * 3]:
            if task.family not in ("multi", "branch_on_result", "find_then_day"):
                continue
            t1 = time.monotonic()
            sc = K.run_task(task, server)
            rows.append({"task": task.id, "family": task.family, "ok": sc.ok, "seconds": round(time.monotonic() - t1, 2), "model_calls": sc.model_calls})
    finally:
        if hasattr(server, "close"):
            server.close()
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024 if sys.platform == "darwin" else 1024)
    secs = sorted(r["seconds"] for r in rows)
    return {"model_load_seconds": load_s, "tasks": rows, "task_seconds_median": secs[len(secs) // 2] if secs else None, "task_seconds_max": secs[-1] if secs else None, "ram_peak_mb": round(peak, 1),
            "passed": sum(r["ok"] for r in rows), "of": len(rows)}


def label(stage_level: str, cloud: bool, real_step: bool) -> str:
    if stage_level == "stand_in":
        return "SIMULATED"
    return "CLOUD_VERIFIED" if cloud else ("REAL_HARDWARE_VERIFIED" if real_step else "SIMULATED")


def run(model: str | None = None) -> dict:
    import e2e_acceptance as E

    m = machine()
    e2e = E.run()
    for s in e2e["stages"]:
        s["label"] = "NOT_EXERCISED" if s["status"] == "NOT_EXERCISED" else label(s["level"], m["cloud"], s["level"] == "real")
    report = {"machine": m, "e2e": e2e, "model_run": None, "label_of_model_run": "NOT_EXERCISED"}
    if model:
        report["model_run"] = real_model_tasks(model)
        report["label_of_model_run"] = "CLOUD_VERIFIED" if m["cloud"] else "REAL_HARDWARE_VERIFIED"
    report["note"] = "Dieser Bericht belegt, was auf DIESER Maschine lief. Er ist keine Produktfreigabe (PRODUCT_QUALIFIED vergibt nur die unabhängige Abnahme) und keine Zusage für andere Maschinen."
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model")
    ap.add_argument("--out", default="vyvy-hardware-report.json")
    a = ap.parse_args()
    rep = run(a.model)
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    m = rep["machine"]
    print(f"Maschine: {m['os']}, {m['cpu']}, {m['ram_gb']} GB RAM, {m['physical_cores']} Kerne, Cloud: {m['cloud']}")
    for s in rep["e2e"]["stages"]:
        print(f"  {s['stage']:34s} {s['label']}")
    if rep["model_run"]:
        r = rep["model_run"]
        print(f"Echtes Modell: geladen in {r['model_load_seconds']} s, Aufgabe Median {r['task_seconds_median']} s, Spitze {r['ram_peak_mb']} MB, bestanden {r['passed']} von {r['of']}")
    print("Bericht:", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
