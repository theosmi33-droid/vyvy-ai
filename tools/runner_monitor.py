#!/usr/bin/env python3
"""Light resource monitor for long steps on hosted runners: memory, swap, disk, load, CPU use, the biggest processes, run time and the progress marker of the step, every few seconds into a CSV file.

    python tools/runner_monitor.py snapshot --out DIR                       one reading, printed and written (the first look at the runner)
    python tools/runner_monitor.py run --out DIR [--interval 15]            samples until the file DIR/stop appears (started in the background by the action)
    python tools/runner_monitor.py summary --out DIR                        minimum free memory and disk, maximum load, last progress marker, the last readings

Why: a hosted runner can lose its connection to the server (run 49501710148, 15.12.2026: the platform reported the loss; the cause is NOT known and no resource is proven to be it). Then the log of the step
can be gone as well. The CSV helps in the cases where the runner lives on, and a summary at the end of the step shows what the runner had left. If the runner dies abruptly, the readings die with it: this is a
limit of the method, not a failure of the monitor. Only harmless diagnostics are written (numbers and process names), never file contents, environment variables or paths of model files. Linux reads /proc;
other systems give disk and time only. The progress marker is the file DIR/progress.txt, written by the step itself (tools/rebuild_frozen.py writes one line per stage).
"""

from __future__ import annotations

import argparse
import csv
import os
import shutil
import sys
import time
from pathlib import Path

FIELDS = ["time_utc", "elapsed_s", "mem_available_mb", "swap_used_mb", "disk_free_gb_root", "disk_free_gb_mnt", "load1", "cpu_busy_pct", "top_processes", "progress"]


def read_meminfo(text: str) -> dict[str, float]:
    kv = {}
    for ln in text.splitlines():
        k, _, v = ln.partition(":")
        if v.strip().endswith("kB"):
            kv[k] = int(v.split()[0]) / 1024
    return {"mem_available_mb": round(kv.get("MemAvailable", 0.0), 1), "swap_used_mb": round(kv.get("SwapTotal", 0.0) - kv.get("SwapFree", 0.0), 1)}


def cpu_times(text: str) -> tuple[int, int]:
    f = [int(x) for x in text.splitlines()[0].split()[1:]]
    idle = f[3] + (f[4] if len(f) > 4 else 0)
    return sum(f), idle


def top_processes(proc: Path = Path("/proc"), n: int = 3) -> str:
    rows = []
    for d in proc.iterdir():
        if d.name.isdigit():
            try:
                name = (d / "comm").read_text().strip()
                rss = next((int(l.split()[1]) for l in (d / "status").read_text().splitlines() if l.startswith("VmRSS:")), 0)
                rows.append((rss, name))
            except (OSError, ValueError, StopIteration):
                continue
    return ";".join(f"{name}:{rss // 1024}MB" for rss, name in sorted(rows, reverse=True)[:n])


def disk_free(path: str) -> float | None:
    try:
        return round(shutil.disk_usage(path).free / 1e9, 1)
    except OSError:
        return None


def sample(start: float, prev_cpu: tuple[int, int] | None, out: Path) -> tuple[dict, tuple[int, int] | None]:
    row: dict = {"time_utc": time.strftime("%H:%M:%S", time.gmtime()), "elapsed_s": int(time.time() - start), "disk_free_gb_root": disk_free("/") if os.name != "nt" else disk_free("C:\\"), "disk_free_gb_mnt": disk_free("/mnt") if Path("/mnt").exists() else None}
    cpu = prev_cpu
    if Path("/proc/meminfo").exists():
        row.update(read_meminfo(Path("/proc/meminfo").read_text()))
        row["load1"] = os.getloadavg()[0]
        cpu = cpu_times(Path("/proc/stat").read_text())
        row["cpu_busy_pct"] = round(100 * (1 - (cpu[1] - prev_cpu[1]) / max(cpu[0] - prev_cpu[0], 1)), 1) if prev_cpu else None
        row["top_processes"] = top_processes()
    pf = out / "progress.txt"
    row["progress"] = pf.read_text().strip().splitlines()[-1] if pf.is_file() and pf.read_text().strip() else ""
    return row, cpu


def run(out: Path, interval: float) -> int:
    out.mkdir(parents=True, exist_ok=True)
    start, cpu = time.time(), None
    with (out / "resources.csv").open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS, extrasaction="ignore")
        if f.tell() == 0:
            w.writeheader()
        while not (out / "stop").exists():
            row, cpu = sample(start, cpu, out)
            w.writerow(row)
            f.flush()
            time.sleep(interval)
    return 0


def summarize(out: Path) -> dict:
    rows = list(csv.DictReader((out / "resources.csv").open(encoding="utf-8"))) if (out / "resources.csv").is_file() else []

    def col(k, fn):
        v = [float(r[k]) for r in rows if r.get(k) not in (None, "")]
        return fn(v) if v else None

    return {"readings": len(rows), "min_mem_available_mb": col("mem_available_mb", min), "max_swap_used_mb": col("swap_used_mb", max), "min_disk_free_gb_root": col("disk_free_gb_root", min), "min_disk_free_gb_mnt": col("disk_free_gb_mnt", min),
            "max_load1": col("load1", max), "max_cpu_busy_pct": col("cpu_busy_pct", max), "last_progress": rows[-1]["progress"] if rows else "", "last_reading": rows[-1] if rows else None}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["snapshot", "run", "summary"])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--interval", type=float, default=15.0)
    a = ap.parse_args(argv)
    if a.cmd == "run":
        return run(a.out, a.interval)
    if a.cmd == "summary":
        import json

        print(json.dumps(summarize(a.out), ensure_ascii=False))
        return 0
    a.out.mkdir(parents=True, exist_ok=True)
    row, _ = sample(time.time(), None, a.out)
    print({k: v for k, v in row.items() if v not in (None, "")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
