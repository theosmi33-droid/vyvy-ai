#!/usr/bin/env python3
"""Paired measurement of load modes with llama-bench (the pinned runtime), inside ONE VM, order A B B A, cold and warm.

    python tools/loadmode_bench.py --bench build/bin/llama-bench --model m.gguf --threads 4 --modes auto,none --reps 3 --depths 0,2048 --out loadmode.json

Per mode and repetition: (1) a cold start (page cache dropped before, `-p 1 -n 1 -r 1`: wall time is mostly the load), (2) a warm start, (3) throughput `-p 512 -n 128 -r 3 -o json` at every depth of the KV cache
(`-d`), with every single sample (`samples_ts`) kept. The peak resident memory of each run comes from the kernel (wait4, ru_maxrss). The report names runtime, model hash, CPU, threads, batch sizes,
modes, every single value, median, minimum, maximum and spread; a speed difference is only reported as such when the spread of both modes does not overlap.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path


def drop_caches() -> bool:
    os.sync()
    for cmd in (["sh", "-c", "echo 3 > /proc/sys/vm/drop_caches"], ["sudo", "-n", "sh", "-c", "echo 3 > /proc/sys/vm/drop_caches"]):
        try:
            if subprocess.run(cmd, capture_output=True, timeout=30).returncode == 0:
                return True
        except (OSError, subprocess.TimeoutExpired):
            continue
    return False


def run(cmd: list[str]) -> tuple[float, int, str]:
    """(wall seconds, peak resident MB of the child, stdout)"""
    t0 = time.monotonic()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    out = p.stdout.read().decode("utf-8", "replace") if p.stdout else ""
    _, status, ru = os.wait4(p.pid, 0)
    kb = ru.ru_maxrss // (1024 if sys.platform == "darwin" else 1)
    return time.monotonic() - t0, kb // 1024, out


def spread(xs: list[float]) -> dict:
    xs = [x for x in xs if x is not None]
    if not xs:
        return {}
    return {"values": [round(x, 3) for x in xs], "median": round(statistics.median(xs), 3), "min": round(min(xs), 3), "max": round(max(xs), 3), "stdev": round(statistics.pstdev(xs), 3) if len(xs) > 1 else 0.0}


def mode_args(mode: str) -> list[str]:
    return [] if mode == "auto" else ["-lm", mode]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bench", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--modes", default="auto,none")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--depths", default="0,2048")
    ap.add_argument("--batch", type=int, default=2048)
    ap.add_argument("--ubatch", type=int, default=512)
    ap.add_argument("--runtime-commit", default="")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    modes = a.modes.split(",")
    base = [a.bench, "-m", a.model, "-t", str(a.threads), "-b", str(a.batch), "-ub", str(a.ubatch)]
    h = hashlib.sha256()
    with open(a.model, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    rep: dict = {"runtime_commit": a.runtime_commit, "model_sha256": h.hexdigest(), "cpu": platform.processor() or platform.machine(), "threads": a.threads, "batch": a.batch, "ubatch": a.ubatch,
                 "modes": modes, "reps": a.reps, "depths": a.depths, "cold_possible": None, "order": "ABBA", "runs": []}
    # the order of the modes in one round: A B B A (a drift of the VM hits both modes alike)
    order = [modes[0], modes[1], modes[1], modes[0]] if len(modes) == 2 else modes
    for rnd in range(a.reps):
        for m in order:
            cold_ok = drop_caches()
            rep["cold_possible"] = cold_ok if rep["cold_possible"] is None else rep["cold_possible"] and cold_ok
            cold_s, cold_mb, _ = run(base + mode_args(m) + ["-p", "1", "-n", "1", "-r", "1", "-o", "json"])
            warm_s, warm_mb, _ = run(base + mode_args(m) + ["-p", "1", "-n", "1", "-r", "1", "-o", "json"])
            wall, mb, out = run(base + mode_args(m) + ["-p", "512", "-n", "128", "-r", "3", "-d", a.depths, "-o", "json"])
            try:
                res = json.loads(out)
            except json.JSONDecodeError:
                res = []
            rows = {}
            for r in res:
                kind = "pp" if r.get("n_prompt") and not r.get("n_gen") else "tg" if r.get("n_gen") and not r.get("n_prompt") else "pg"
                rows[f"{kind}@{r.get('n_depth', 0)}"] = {"avg_ts": r.get("avg_ts"), "samples_ts": r.get("samples_ts")}
            rep["runs"].append({"round": rnd, "mode": m, "cold_start_s": round(cold_s, 2), "cold_peak_rss_mb": cold_mb, "warm_start_s": round(warm_s, 2), "warm_peak_rss_mb": warm_mb, "bench_wall_s": round(wall, 1), "bench_peak_rss_mb": mb, "rows": rows})
    summ: dict = {}
    for m in modes:
        rs = [r for r in rep["runs"] if r["mode"] == m]
        s = {"cold_start_s": spread([r["cold_start_s"] for r in rs]), "warm_start_s": spread([r["warm_start_s"] for r in rs]), "peak_rss_mb": spread([float(r["bench_peak_rss_mb"]) for r in rs])}
        keys = sorted({k for r in rs for k in r["rows"]})
        for k in keys:
            s[k] = spread([x for r in rs for x in (r["rows"].get(k, {}).get("samples_ts") or [])])
        summ[m] = s
    rep["summary"] = summ
    if len(modes) == 2:
        A, B = summ[modes[0]], summ[modes[1]]
        cmp = {}
        for k in A:
            if k.startswith(("pp@", "tg@", "pg@")) and k in B and A[k] and B[k]:
                d = B[k]["median"] / A[k]["median"] - 1
                overlap = not (B[k]["min"] > A[k]["max"] or B[k]["max"] < A[k]["min"])
                cmp[k] = {"change_percent": round(100 * d, 1), "ranges_overlap": overlap}
        rep["comparison_of_" + modes[1] + "_against_" + modes[0]] = cmp
    a.out.write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"summary": summ, "comparison": {k: v for k, v in rep.items() if k.startswith("comparison")}}, ensure_ascii=False, indent=1)[:6000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
