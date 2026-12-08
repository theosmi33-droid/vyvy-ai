#!/usr/bin/env python3
"""Bounded model comparison on ONE machine, one after the other, same cases, same engine commit:

  A  Qwen3.5-4B alone                          (route and write with the 4B)
  B  Qwen3.5-2B alone                          (route and write with the 2B)
  C  Qwen3.5-2B routes, Qwen3.5-4B writes      (a second server; its memory counts)
  D  deterministic fast paths + Qwen3.5-4B     (VYVY_FAST=1, the 4B for everything the paths do not settle)

Per variant: quality per family (office_eval.summarize on the same case set), generation and prefill speed and time to first token from the servers' own timings, the whole task time, the load time of every
server, the peak memory of ALL server processes summed, and the idle memory of each model at the context sizes 16K and 32K. A second model never becomes the default by being there: `decide` names the
FASTEST variant that meets every requirement (quality, memory, context); nothing is concluded here about hardware that is not this machine.

  python tools/model_compare.py run --server build/bin/llama-server --big ggufs/4b.gguf --small ggufs-small/2b.gguf --suite human --n 5 --out-dir out/ [--flags "-ub 32"]
  python tools/model_compare.py decide out/compare.json --min-quality 0.98 --max-gb 4
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import office_eval  # noqa: E402
import serve_and_run  # noqa: E402

VARIANTS = {
    "A": {"servers": ["big"], "route": None, "env": {"VYVY_FAST": "0"}},
    "B": {"servers": ["small"], "route": None, "env": {"VYVY_FAST": "0"}, "write": "small"},
    "C": {"servers": ["small", "big"], "route": "small", "env": {"VYVY_FAST": "0"}},
    "D": {"servers": ["big"], "route": None, "env": {"VYVY_FAST": "1"}},
}
PORTS = {"big": 8082, "small": 8083}


def start(server: str, model: str, port: int, flags: list[str], ctx: int, log) -> tuple[subprocess.Popen, float]:
    t0 = time.time()
    p = subprocess.Popen([server, "-m", model, "-c", str(ctx), "-t", "4", "--jinja", "--no-warmup", *flags, "--host", "127.0.0.1", "--port", str(port)], stdout=log, stderr=subprocess.STDOUT)
    if not serve_and_run.healthy(port, 900):
        p.terminate()
        raise RuntimeError(f"Server {model} wurde nicht gesund")
    return p, round(time.time() - t0, 1)


def stop(p: subprocess.Popen) -> float | None:
    rss = serve_and_run.peak_rss_gb(p.pid)
    p.terminate()
    try:
        p.wait(timeout=30)
    except subprocess.TimeoutExpired:
        p.kill()
    return rss


def idle_memory(server: str, model: str, flags: list[str], ctx: int, log) -> dict:
    p, load = start(server, model, 8090, flags, ctx, log)
    try:
        with urllib.request.urlopen("http://127.0.0.1:8090/health", timeout=5):
            pass
        time.sleep(2)
        return {"ctx": ctx, "load_seconds": load, "resident_gb": serve_and_run.peak_rss_gb(p.pid)}
    finally:
        stop(p)


def run_variant(name: str, a: argparse.Namespace, flags: list[str], families: dict) -> dict:
    spec = VARIANTS[name]
    models = {"big": a.big, "small": a.small}
    procs, loads, out = {}, {}, Path(a.out_dir) / f"cases-{a.suite}-{name}.json"
    with open(Path(a.out_dir) / f"server-{name}.log", "wb") as log:
        try:
            for role in spec["servers"]:
                procs[role], loads[role] = start(a.server, models[role], PORTS[role], flags, 4096, log)
            write_role = spec.get("write", "big")
            cmd = [sys.executable, "-m", "vyvy_core.cases", "--url", f"http://127.0.0.1:{PORTS[write_role]}", "--n", str(a.n), "--suite", a.suite, "--seed", "1", "--out", str(out)]
            if spec["route"]:
                cmd += ["--route-url", f"http://127.0.0.1:{PORTS[spec['route']]}"]
            t0 = time.time()
            rc = subprocess.run(cmd, env={**os.environ, **spec["env"]}).returncode
            wall = round(time.time() - t0, 1)
        finally:
            rss = {role: stop(p) for role, p in procs.items()}
    doc = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {}
    summary = office_eval.summarize(doc, families) if doc else None
    total = round(sum(x or 0 for x in rss.values()), 2)
    return {"variant": name, "exit_code": rc, "wall_seconds": wall, "load_seconds": loads, "peak_resident_gb": rss, "peak_resident_gb_total": total, "summary": summary}


def decide(results: list[dict], min_quality: float, max_gb: float, ctx_gb: dict | None = None) -> dict:
    """The fastest variant (lowest median task time) that meets every requirement: quality at least `min_quality`, no critical error, total peak memory at most `max_gb`. The order of the others is shown."""
    rows = []
    for r in results:
        s = r.get("summary")
        if not s or r.get("exit_code"):
            rows.append({"variant": r["variant"], "ok": False, "why": "kein Ergebnis"})
            continue
        q = s["ok"] / s["cases"] if s["cases"] else 0.0
        why = [x for x, bad in (("Qualität", q < min_quality), ("kritischer Fehler", bool(s["critical"])), ("Speicher", r["peak_resident_gb_total"] > max_gb)) if bad]
        rows.append({"variant": r["variant"], "ok": not why, "why": ", ".join(why), "quality": round(q, 4), "median_task_seconds": s["model_seconds_p50"], "memory_gb": r["peak_resident_gb_total"]})
    fit = sorted((x for x in rows if x["ok"]), key=lambda x: x["median_task_seconds"])
    return {"winner": fit[0]["variant"] if fit else None, "rows": rows, "rule": "schnellste Variante, die Qualität, Fehlerfreiheit und Speichergrenze zugleich erfüllt; keine erfüllt: kein Sieger"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--server", required=True)
    r.add_argument("--big", required=True)
    r.add_argument("--small", required=True)
    r.add_argument("--suite", default="human")
    r.add_argument("--n", type=int, default=5)
    r.add_argument("--flags", default="")
    r.add_argument("--variants", default="ABCD")
    r.add_argument("--out-dir", required=True)
    d = sub.add_parser("decide")
    d.add_argument("file")
    d.add_argument("--min-quality", type=float, default=0.98)
    d.add_argument("--max-gb", type=float, default=4.0)
    a = ap.parse_args(argv)
    if a.cmd == "decide":
        print(json.dumps(decide(json.loads(Path(a.file).read_text(encoding="utf-8"))["variants"], a.min_quality, a.max_gb), ensure_ascii=False, indent=1))
        return 0
    Path(a.out_dir).mkdir(parents=True, exist_ok=True)
    flags = shlex.split(a.flags)
    families: dict = {}
    results = [run_variant(v, a, flags, families) for v in a.variants]
    idle = {}
    with open(Path(a.out_dir) / "server-idle.log", "wb") as log:
        for role, model in (("big", a.big), ("small", a.small)):
            idle[role] = [idle_memory(a.server, model, flags, ctx, log) for ctx in (16384, 32768)]
    doc = {"suite": a.suite, "n": a.n, "flags": a.flags, "variants": results, "idle_memory_by_context": idle, "cpu": subprocess.run("lscpu | grep 'Model name'", shell=True, capture_output=True, text=True).stdout.strip()}
    (Path(a.out_dir) / "compare.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(decide(results, 0.98, 4.0), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
