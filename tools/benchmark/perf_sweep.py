#!/usr/bin/env python3
"""Same-VM sweep of the LiteRT-LM benchmark command: threads x core placement x prompt length (x allocated context when the command has the option), with the peak memory of every run and the raw output kept.

One VM measures every configuration one after the other, so a difference is a difference of the configuration and not of the machine (a comparison between jobs measures the runner). Core placement:
  free      no pinning (what the product does today)
  spread    one thread on each of the first N physical cores (no SMT sibling shared)
  siblings  the threads fill whole cores first (both hardware threads of a core)
The benchmark command decodes a fixed number of tokens of a synthetic prompt: it measures the rate of the engine, never the quality of an answer. Quality is judged by the suites, and a faster rate that comes
with cut answers is no result. Speculative decoding stays off here: its acceptance needs real German text (tools/benchmark/litert_native_probe.py).

    python tools/benchmark/perf_sweep.py --model gemma-4-E2B-it.litertlm --out sweep.json --threads 1,2,3,4 --prefill 1024,3500,7500 --placement free,spread,siblings --reps 3
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

RATE = re.compile(r"(?P<label>[A-Za-z][A-Za-z _-]{2,40}?)\s*[:=]?\s*(?P<value>\d+(?:[.,]\d+)?)\s*(?:tokens?|tok)\s*(?:/|per)\s*(?:s|sec|second)", re.I)
SECONDS = re.compile(r"(?P<label>(?:time to first token|ttft|init\w*|load\w*)[A-Za-z _-]{0,20}?)\s*[:=]?\s*(?P<value>\d+(?:[.,]\d+)?)\s*(?P<unit>ms|s|sec|seconds)\b", re.I)


def topology(lscpu_p: str) -> dict[int, list[int]]:
    """Core id -> its hardware threads, from `lscpu -p=CPU,CORE,SOCKET` (a core is identified by socket and core number)."""
    cores: dict[tuple[int, int], list[int]] = {}
    for line in lscpu_p.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        cpu, core, sock = (int(x) for x in line.split(",")[:3])
        cores.setdefault((sock, core), []).append(cpu)
    return {i: sorted(v) for i, (_, v) in enumerate(sorted(cores.items()))}


def pin_list(cores: dict[int, list[int]], threads: int, placement: str) -> str | None:
    """CPU list for `taskset -c`, or None when the placement does not apply (free; spread with more threads than cores; siblings on a machine without SMT)."""
    if placement == "free":
        return None
    if placement == "spread":
        if threads > len(cores):
            return None
        return ",".join(str(cores[i][0]) for i in range(threads))
    if placement == "siblings":
        if not cores or max(len(v) for v in cores.values()) < 2:
            return None
        picked: list[int] = []
        for i in sorted(cores):
            picked += cores[i]
            if len(picked) >= threads:
                break
        return ",".join(str(c) for c in picked[:threads]) if len(picked) >= threads else None
    raise ValueError(placement)


def parse(output: str) -> dict:
    """Every `<label> <number> tokens/s` and every time to first token or start-up time of the output, by label as the command printed it. Unknown labels are kept: nothing is renamed to what it should mean."""
    rates, times = {}, {}
    for m in RATE.finditer(output):
        rates.setdefault(m.group("label").strip().lower(), []).append(float(m.group("value").replace(",", ".")))
    for m in SECONDS.finditer(output):
        v = float(m.group("value").replace(",", "."))
        times.setdefault(m.group("label").strip().lower(), []).append(v / 1000 if m.group("unit").lower() == "ms" else v)
    return {"rates": rates, "seconds": times}


def peak_rss_mb(output: str) -> float | None:
    """`Maximum resident set size (kbytes)` of /usr/bin/time -v, in MB; None when the line is absent."""
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", output)
    return round(int(m.group(1)) / 1024, 1) if m else None


def run_one(model: str, threads: int, prefill: int, decode: int, pin: str | None, max_tokens: int | None, flag: str | None, spec: str = "off") -> dict:
    cmd = ["litert-lm", "benchmark", model, "--backend", "cpu", "--cpu-thread-count", str(threads), "--speculative-decoding", spec, "-p", str(prefill), "-d", str(decode)]
    if max_tokens and flag:
        cmd += [flag, str(max_tokens)]
    if shutil.which("/usr/bin/time"):
        cmd = ["/usr/bin/time", "-v", *cmd]
    if pin:
        cmd = ["taskset", "-c", pin, *cmd]
    t0 = time.time()
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=1500)
    out = (done.stdout or "") + (done.stderr or "")
    return {"cmd": " ".join(cmd), "exit": done.returncode, "wall_seconds": round(time.time() - t0, 2), "peak_rss_mb": peak_rss_mb(out), **parse(out), "tail": out[-1500:]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--threads", default="1,2,3,4")
    ap.add_argument("--prefill", default="1024")
    ap.add_argument("--decode", type=int, default=256)
    ap.add_argument("--placement", default="free,spread,siblings")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--contexts", default="", help="allocated context sizes (max_num_tokens) when the command has such an option, e.g. 4096,8192; empty = the model default")
    a = ap.parse_args(argv)
    help_text = subprocess.run(["litert-lm", "benchmark", "--help"], capture_output=True, text=True).stdout
    flag = next((f for f in ("--max-num-tokens", "--max_num_tokens", "--max-tokens", "--context-size") if f in help_text), None)
    lscpu = subprocess.run(["lscpu", "-p=CPU,CORE,SOCKET"], capture_output=True, text=True).stdout if shutil.which("lscpu") else ""
    cores = topology(lscpu)
    have = len(os.sched_getaffinity(0))
    runs, skipped = [], []
    contexts = [int(x) for x in a.contexts.split(",") if x] or [0]
    for ctx in contexts:
        if ctx and not flag:
            skipped.append({"context": ctx, "why": "the benchmark command has no option for the allocated context in this version"})
            continue
        for prefill in (int(x) for x in a.prefill.split(",")):
            if ctx and prefill + a.decode > ctx:
                skipped.append({"context": ctx, "prefill": prefill, "why": "prompt plus output does not fit the allocated context"})
                continue
            for placement in a.placement.split(","):
                for threads in (int(x) for x in a.threads.split(",")):
                    if threads > have:
                        skipped.append({"threads": threads, "why": f"only {have} CPUs available to this job"})
                        continue
                    pin = pin_list(cores, threads, placement)
                    if placement != "free" and pin is None:
                        skipped.append({"threads": threads, "placement": placement, "why": "placement does not apply on this machine"})
                        continue
                    for rep in range(a.reps):
                        r = run_one(a.model, threads, prefill, a.decode, pin, ctx or None, flag)
                        runs.append({"threads": threads, "placement": placement, "pin": pin, "prefill": prefill, "decode": a.decode, "context": ctx or None, "rep": rep + 1, **r})
                        print(json.dumps({k: r[k] for k in ("exit", "wall_seconds", "rates")} | {"threads": threads, "placement": placement, "prefill": prefill, "context": ctx or None}), flush=True)
    a.out.write_text(json.dumps({"cpus_available": have, "cores": cores, "context_flag": flag, "runs": runs, "skipped": skipped}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if runs else 1


if __name__ == "__main__":
    sys.exit(main())
