#!/usr/bin/env python3
"""Prompt processing (prefill) and generation speed on the CPU, separated, over thread count and micro-batch size, for several GGUF files.

Time of an office request = prefill of the prompt (tokens / prefill speed) + generation (tokens / generation speed). A single "tokens per second" hides which half is slow, so every
combination reports both, from `llama-bench` (repetitions averaged, the standard deviation kept). The task is read from the same JSON: `seconds_for(prompt_tokens, answer_tokens)`
turns a measured pair into the wall time of a request, e.g. 3063 prompt tokens + 120 answer tokens.

    python tools/prefill_bench.py --bench build/bin/llama-bench --models a.gguf,b.gguf --threads 2,4 --ubatch 128,512 --out prefill.json [--n-prompt 512 --n-gen 32 --reps 2]
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path


def run_bench(bench: str, model: str, threads: int, ubatch: int, n_prompt: int, n_gen: int, reps: int, batch: int = 2048) -> dict:
    cmd = [bench, "-m", model, "-p", str(n_prompt), "-n", str(n_gen), "-t", str(threads), "-ub", str(ubatch), "-b", str(batch), "-r", str(reps), "-o", "json"]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    rows = json.loads(p.stdout[p.stdout.find("["):]) if "[" in p.stdout else []
    out = {"model": Path(model).name, "threads": threads, "ubatch": ubatch, "batch": batch, "returncode": p.returncode}
    for r in rows:
        tag = "prefill" if r.get("n_prompt") and not r.get("n_gen") else "generation" if r.get("n_gen") and not r.get("n_prompt") else None
        if tag:
            out[f"{tag}_tps"] = round(r["avg_ts"], 2)
            out[f"{tag}_sd"] = round(r.get("stddev_ts", 0.0), 2)
    if p.returncode:
        out["stderr_tail"] = p.stderr[-300:]
    return out


def seconds_for(row: dict, prompt_tokens: int, answer_tokens: int) -> float | None:
    if not row.get("prefill_tps") or not row.get("generation_tps"):
        return None
    return round(prompt_tokens / row["prefill_tps"] + answer_tokens / row["generation_tps"], 1)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--bench", required=True)
    p.add_argument("--models", required=True)
    p.add_argument("--threads", default="2,4")
    p.add_argument("--ubatch", default="128,512")
    p.add_argument("--n-prompt", type=int, default=512)
    p.add_argument("--n-gen", type=int, default=32)
    p.add_argument("--reps", type=int, default=2)
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    rows = []
    for m in a.models.split(","):
        for t in map(int, a.threads.split(",")):
            for ub in map(int, a.ubatch.split(",")):
                r = run_bench(a.bench, m, t, ub, a.n_prompt, a.n_gen, a.reps)
                r["request_3063_in_120_out_s"] = seconds_for(r, 3063, 120)
                rows.append(r)
                print(json.dumps(r), flush=True)
    Path(a.out).write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
