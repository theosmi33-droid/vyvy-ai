#!/usr/bin/env python3
"""Runs ONE command under the limits of a smaller machine and reports what happened: memory limit (cgroup v2, swap OFF), the cores it may use (CPU affinity), exit code, whether the kernel ended it for lack of
memory (memory.events oom_kill), the memory peak (memory.peak) and the seconds. Used on the cloud runners to ask "does this fit on 2, 4, 8 GB and on 2 cores?" without such a machine. Needs root (sudo) for the
cgroup; the command itself runs as the calling user.

What this simulates: the memory ceiling and the number of cores. What it does NOT simulate: the memory bandwidth, the cache size, the instruction set and the clock of an old machine. A fit here is a necessary, not a sufficient
proof for the real device.

    sudo -E python tools/benchmark/limit_run.py --mem-mb 2048 --cpus 0,1 --uid 1001 --out result.json -- <command ...>
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

CGROUP_ROOT = Path("/sys/fs/cgroup")


def parse_events(text: str) -> dict[str, int]:
    """memory.events lines `key value` to a dict."""
    out: dict[str, int] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].isdigit():
            out[parts[0]] = int(parts[1])
    return out


def verdict(exit_code: int, events: dict[str, int]) -> str:
    """fits: the command ended normally; oom: the kernel ended it for lack of memory (also when it reports its own memory error); failed: another failure."""
    if events.get("oom_kill", 0) > 0 or exit_code in (137, -9):
        return "oom"
    return "fits" if exit_code == 0 else "failed"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mem-mb", type=int, required=True)
    ap.add_argument("--cpus", default="0,1")
    ap.add_argument("--uid", type=int, required=True)
    ap.add_argument("--gid", type=int)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
    if not cmd or os.geteuid() != 0:
        print("Befehl fehlt oder kein root", file=sys.stderr)
        return 2
    cg = CGROUP_ROOT / f"vyvy-limit-{os.getpid()}"
    cg.mkdir()
    (cg / "memory.max").write_text(str(a.mem_mb * 1024 * 1024))
    try:
        (cg / "memory.swap.max").write_text("0")
    except OSError:
        pass  # no swap accounting on this kernel: the runner has no swap partition in use
    cpus = {int(c) for c in a.cpus.split(",") if c}

    def enter():  # in the child: join the group, limit the cores, drop root, then run
        (cg / "cgroup.procs").write_text(str(os.getpid()))
        os.sched_setaffinity(0, cpus)
        os.setgid(a.gid if a.gid is not None else a.uid)
        os.setuid(a.uid)

    try:  # the files the command maps (model!) must be charged to THIS group: pages that an earlier step left in the page cache are charged elsewhere and would hide the real memory need (found by the first run: 590 MB peak for a 2.4 GB model)
        os.sync()
        Path("/proc/sys/vm/drop_caches").write_text("3")
        cache_dropped = True
    except OSError:
        cache_dropped = False
    t0 = time.time()
    p = subprocess.run(cmd, preexec_fn=enter, capture_output=True, text=True)  # noqa: S603 - the command comes from the workflow file of this repository
    seconds = round(time.time() - t0, 1)
    events = parse_events((cg / "memory.events").read_text()) if (cg / "memory.events").exists() else {}
    peak = int((cg / "memory.peak").read_text()) if (cg / "memory.peak").exists() else None
    res = {"cache_dropped_before": cache_dropped, "mem_limit_mb": a.mem_mb, "cpus": sorted(cpus), "exit_code": p.returncode, "verdict": verdict(p.returncode, events), "oom_kill": events.get("oom_kill", 0),
           "peak_mb": round(peak / 1024 / 1024, 1) if peak else None, "seconds": seconds, "stdout_tail": p.stdout[-600:], "stderr_tail": p.stderr[-300:]}
    try:
        cg.rmdir()
    except OSError:
        pass
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k not in ("stdout_tail", "stderr_tail")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
