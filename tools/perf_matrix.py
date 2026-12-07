#!/usr/bin/env python3
"""Run several server variants one after the other on the SAME machine (ABBA order) and write one perf file per run.

Why: GitHub assigns a different CPU to every job (measured: EPYC 7763, 9V74 and 9V45 in one workflow run, with different memory speed); a comparison between jobs measures the machine, not the
variant. Here every variant runs on one VM, in the order A B B A, so that a drift of the machine shows up as a difference between the two runs of the same variant.

    python tools/perf_matrix.py --server build/bin/llama-server --variants variants.json --n 3 --out perf-matrix
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def cpu_model() -> str:
    for line in open("/proc/cpuinfo", encoding="utf-8"):
        if line.startswith("model name"):
            return line.split(":", 1)[1].strip()
    return "unknown"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", required=True)
    ap.add_argument("--variants", required=True, help="JSON file: list of {name, file, threads, flags, schema}")
    ap.add_argument("--n", default="3")
    ap.add_argument("--models", default="ggufs")
    ap.add_argument("--out", default="perf-matrix")
    a = ap.parse_args(argv)
    variants = json.loads(Path(a.variants).read_text(encoding="utf-8"))
    order = [(v, 1) for v in variants] + [(v, 2) for v in reversed(variants)]
    out = Path(a.out)
    out.mkdir(exist_ok=True)
    print("CPU:", cpu_model())
    rc = 0
    for v, rep in order:
        name = f"{v['name']}-{rep}"
        cmd = [sys.executable, "tools/serve_and_run.py", "--server", a.server, "--port", "8086", "--log", str(out / f"server-{name}.log"), "--", "-m", f"{a.models}/{v['file']}", "-c", "4096", "-t", str(v.get("threads", 4)),
               "--jinja", "--no-warmup", *v.get("flags", "").split(), "--", sys.executable, "tools/perf_tasks.py", "--url", "http://127.0.0.1:8086", "--n", a.n, "--schema", v.get("schema", "default"), "--out", str(out / f"perf-{name}.json")]
        print("==", name, v.get("flags", ""), "threads", v.get("threads", 4), "schema", v.get("schema", "default"), flush=True)
        rc |= subprocess.run(cmd).returncode
    (out / "cpu.json").write_text(json.dumps({"cpu": cpu_model()}), encoding="utf-8")
    return rc


if __name__ == "__main__":
    sys.exit(main())
