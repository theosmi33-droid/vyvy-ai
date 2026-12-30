#!/usr/bin/env python3
"""Two inference engines, the same scenario, ONE VM, order A B B A, cold and warm, memory measured from outside (E-127).

    python tools/engine_pair.py --run llama:"python tools/engine_pair_run.py --engine llama ..." --run litert:"python tools/engine_pair_run.py --engine litert ..." --reps 2 --out pair.json

Each --run is `name:command`; the command is the child of tools/engine_pair_run.py (or any program that writes its pid of the model-holding process to the file named by `{pidfile}` and prints one JSON object).
Per round the order is A B B A, and every engine is measured cold (page cache dropped, the LiteRT compile cache removed) and then warm, so the report holds for each engine and state `reps * 2` samples.
The memory of the process that holds the model is sampled from the kernel every 0.2 s while the child runs (`/proc/<pid>/smaps_rollup`): PSS (the figure of the gate), RSS, the anonymous and the file part, with
the peak of each. Memory pressure (`/proc/pressure/memory`, share of time some task stalled) and the lowest MemAvailable come from the same moments. PSS, RSS and the rest are reported side by side and never
mixed or swapped. Every single value is kept; median, minimum and maximum are computed; a difference counts as a difference only if the ranges of both engines do not overlap. A comparison of two different
model containers is a comparison of the ENGINES with their files, never a statement about the quality of either file: the texts of every turn are in the report for that reading.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shlex
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def drop_caches() -> bool:
    if hasattr(os, "sync"):  # Windows hat das nicht
        os.sync()
    for cmd in (["sh", "-c", "echo 3 > /proc/sys/vm/drop_caches"], ["sudo", "-n", "sh", "-c", "echo 3 > /proc/sys/vm/drop_caches"]):
        try:
            if subprocess.run(cmd, capture_output=True, timeout=30).returncode == 0:
                return True
        except (OSError, subprocess.TimeoutExpired):
            continue
    return False


def wrap_limit(command: str, memory_max_mb: int) -> str:
    """The command inside a transient systemd scope with a hard memory limit and no swap (a kernel group of its own): the pressure test of E-127. 0 = no limit. The limit is a measurement condition,
    never a change of the class budget."""
    if memory_max_mb <= 0:
        return command
    return f"systemd-run --scope --quiet --collect -p MemoryMax={memory_max_mb}M -p MemorySwapMax=0 {command}"


def sample_memory(pid: int) -> dict[str, float]:
    """kB of /proc/<pid>/smaps_rollup as MB: Pss, Rss, anonymous and file part (Pss_Anon, Pss_File), or {} if the process is gone."""
    keys = {"Pss": "pss_mb", "Rss": "rss_mb", "Pss_Anon": "pss_anon_mb", "Pss_File": "pss_file_mb"}
    out: dict[str, float] = {}
    try:
        for ln in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
            k, _, v = ln.partition(":")
            if k in keys:
                out[keys[k]] = int(v.split()[0]) / 1024
    except (OSError, ValueError):
        return {}
    return out


def system_state() -> dict[str, float]:
    st: dict[str, float] = {}
    try:
        for ln in Path("/proc/meminfo").read_text().splitlines():
            if ln.startswith("MemAvailable:"):
                st["mem_available_mb"] = int(ln.split()[1]) / 1024
        for ln in Path("/proc/pressure/memory").read_text().splitlines():
            if ln.startswith("some "):
                st["psi_some_avg10"] = float(dict(p.split("=") for p in ln.split()[1:])["avg10"])
    except (OSError, ValueError, KeyError):
        pass
    return st


def stats(values: list[float]) -> dict:
    v = [x for x in values if x is not None]
    if not v:
        return {"n": 0}
    return {"n": len(v), "median": round(statistics.median(v), 3), "min": round(min(v), 3), "max": round(max(v), 3), "values": [round(x, 3) for x in v]}


def one_run(command: str, *, cold: bool, pidfile: Path, cache_dirs: list[str], interval: float = 0.2, timeout: float = 1800) -> dict:
    dropped = False
    if cold:
        for d in cache_dirs:
            shutil.rmtree(d, ignore_errors=True)  # the engine's own compile cache in a temporary directory of this run
        dropped = drop_caches()
    pidfile.unlink(missing_ok=True)
    argv = shlex.split(command.replace("{pidfile}", str(pidfile)))
    t0 = time.monotonic()
    p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    peak: dict[str, float] = {}
    sys_peak = {"psi_some_avg10": 0.0, "mem_available_min_mb": float("inf")}
    pid = 0
    while p.poll() is None and time.monotonic() - t0 < timeout:
        if not pid and pidfile.exists():
            try:
                pid = int(pidfile.read_text().strip() or 0)
            except ValueError:
                pid = 0
        if pid:
            for k, v in sample_memory(pid).items():
                peak[k] = max(peak.get(k, 0.0), v)
        s = system_state()
        sys_peak["psi_some_avg10"] = max(sys_peak["psi_some_avg10"], s.get("psi_some_avg10", 0.0))
        sys_peak["mem_available_min_mb"] = min(sys_peak["mem_available_min_mb"], s.get("mem_available_mb", float("inf")))
        time.sleep(interval)
    timed_out = p.poll() is None
    if timed_out:
        p.kill()
    out, err = p.communicate()
    result: dict = {}
    for ln in reversed(out.decode("utf-8", "replace").splitlines()):
        if ln.startswith("{"):
            try:
                result = json.loads(ln)
                break
            except ValueError:
                continue
    return {"cold": cold, "page_cache_dropped": dropped, "exit_code": p.returncode, "timed_out": timed_out, "seconds": round(time.monotonic() - t0, 2), "peak": {k: round(v, 1) for k, v in peak.items()},
            "system": {"psi_some_avg10_max": sys_peak["psi_some_avg10"], "mem_available_min_mb": None if sys_peak["mem_available_min_mb"] == float("inf") else round(sys_peak["mem_available_min_mb"], 1)},
            "result": result, "stderr_tail": err.decode("utf-8", "replace")[-400:] if p.returncode else ""}


def summarize(runs: list[dict]) -> dict:
    """For one engine and one state (cold or warm): the figures of all its runs, every single value kept."""
    ok = [r for r in runs if r["result"].get("turns") and r["exit_code"] == 0]
    turns = [[t for t in r["result"]["turns"]] for r in ok]
    n_turns = min((len(t) for t in turns), default=0)
    per_turn = [{"turn": i + 1, "ttft_s": stats([t[i]["ttft_s"] for t in turns]), "decode_tok_s": stats([t[i]["decode_tok_s"] for t in turns]), "total_s": stats([t[i]["total_s"] for t in turns]),
                 "completion_tokens": stats([t[i]["completion_tokens"] for t in turns])} for i in range(n_turns)]
    return {"runs": len(runs), "ok": len(ok), "exit_codes": [r["exit_code"] for r in runs], "start_s": stats([r["result"].get("start_s") for r in ok]), "stop_s": stats([r["result"].get("stop_s") for r in ok]),
            "peak_pss_mb": stats([r["peak"].get("pss_mb") for r in ok]), "peak_rss_mb": stats([r["peak"].get("rss_mb") for r in ok]), "peak_pss_anon_mb": stats([r["peak"].get("pss_anon_mb") for r in ok]),
            "peak_pss_file_mb": stats([r["peak"].get("pss_file_mb") for r in ok]), "psi_some_avg10_max": stats([r["system"]["psi_some_avg10_max"] for r in ok]),
            "mem_available_min_mb": stats([r["system"]["mem_available_min_mb"] for r in ok]), "per_turn": per_turn}


def distinct(a: dict, b: dict) -> str:
    """'a faster' / 'b faster' / 'overlap' for two stats of a rate, only when the ranges do not touch."""
    if not a.get("n") or not b.get("n"):
        return "no data"
    if a["min"] > b["max"]:
        return "first higher"
    if b["min"] > a["max"]:
        return "second higher"
    return "overlap"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", action="append", required=True, help='name:command (exactly two); the command may use {pidfile}')
    ap.add_argument("--reps", type=int, default=2, help="rounds of the order A B B A")
    ap.add_argument("--cache-dir", action="append", default=[], help="a compile cache directory to remove before every cold run (temporary, owned by this run)")
    ap.add_argument("--memory-max-mb", type=int, default=0, help="hard memory limit of the kernel group of every child in decimal MB (needs root and systemd); 0 = none")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if len(a.run) != 2:
        ap.error("exactly two --run")
    names = [r.split(":", 1)[0] for r in a.run]
    cmds = {k: wrap_limit(v, a.memory_max_mb) for k, v in (r.split(":", 1) for r in a.run)}
    order: list[str] = []
    for _ in range(a.reps):
        order += [names[0], names[1], names[1], names[0]]
    runs: dict[str, dict[str, list[dict]]] = {n: {"cold": [], "warm": []} for n in names}
    with tempfile.TemporaryDirectory(prefix="engine-pair-") as tmp:
        pidfile = Path(tmp) / "pid.txt"
        for n in order:
            for state in ("cold", "warm"):
                r = one_run(cmds[n], cold=state == "cold", pidfile=pidfile, cache_dirs=a.cache_dir)
                runs[n][state].append(r)
                print(f"{n} {state}: exit {r['exit_code']} {r['seconds']} s peak PSS {r['peak'].get('pss_mb')} MB", flush=True)
    summary = {n: {s: summarize(runs[n][s]) for s in ("cold", "warm")} for n in names}
    cmp = {"decode_turn1_warm": distinct(*(summary[n]["warm"]["per_turn"][0]["decode_tok_s"] if summary[n]["warm"]["per_turn"] else {} for n in names)),
           "peak_pss_warm": distinct(*(summary[n]["warm"]["peak_pss_mb"] for n in names))}
    manifest = {"git_sha": os.environ.get("GITHUB_SHA", ""), "run_id": os.environ.get("GITHUB_RUN_ID", ""), "workflow": os.environ.get("GITHUB_WORKFLOW", ""), "commands": cmds,
                "cpu_affinity": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None, "cpu_count": os.cpu_count(),
                "child_parameters_seen": {n: {s: [{k: r["result"].get(k) for k in ("threads_requested", "os_threads_after_start", "os_threads_after_turns", "max_num_tokens", "argv_values")} for r in runs[n][s]][:1] for s in ("cold", "warm")} for n in names}}
    report = {"manifest": manifest, "memory_max_mb": a.memory_max_mb, "order": order, "platform": platform.platform(), "machine": platform.machine(), "python": sys.version.split()[0], "cpu_count": os.cpu_count(), "summary": summary, "comparison": cmp,
              "note": "first/second follow the order of --run; 'overlap' means the ranges of the two engines touch: no difference is claimed. Different model containers: a statement about engines with their files, not about quality.",
              "runs": runs}
    Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"summary": {n: {s: {"pss_mb": summary[n][s]["peak_pss_mb"].get("median"), "start_s": summary[n][s]["start_s"].get("median"),
                                           "turn1_decode": (summary[n][s]["per_turn"][0]["decode_tok_s"].get("median") if summary[n][s]["per_turn"] else None)} for s in ("cold", "warm")} for n in names},
                      "comparison": cmp}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
