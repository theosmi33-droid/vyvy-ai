#!/usr/bin/env python3
"""Turn the JSON of a native `llama-bench` run (llama.cpp or bitnet.cpp) into a result file, and say what the engine is.

    llama-bench -m model.gguf -p 128 -n 64 -t 4 -r 3 -o json > bench.json
    python tools/research_native.py --bench bench.json --label NAME --engine llama.cpp --engine-commit SHA --exp EXP-101 --run ID --meta meta.json --machine machine.txt --out out/x.json

The numbers are the cloud runner's, for comparing engines on the same machine in one job (native build against the Python wrapper); they are not an office PC's.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def summarize(rows: list[dict]) -> dict:
    """prompt (pp) and generation (tg) tokens per second from llama-bench rows: a row has n_prompt > 0 for a prompt test and n_gen > 0 for a generation test."""
    out: dict = {}
    for r in rows:
        key = "prompt_tokens_per_s" if r.get("n_prompt", 0) > 0 and r.get("n_gen", 0) == 0 else "generation_tokens_per_s" if r.get("n_gen", 0) > 0 and r.get("n_prompt", 0) == 0 else None
        if key is None:
            continue
        out[key] = round(float(r["avg_ts"]), 3)
        out[key.replace("tokens_per_s", "stddev")] = round(float(r.get("stddev_ts", 0.0)), 3)
        out[key.replace("tokens_per_s", "tokens")] = int(r["n_prompt"] if key.startswith("prompt") else r["n_gen"])
    if not out:
        raise ValueError("no prompt or generation test in the llama-bench output")
    first = rows[0]
    out.update(threads=first.get("n_threads"), build_commit=first.get("build_commit"), cpu=first.get("cpu_info"), model_size_bytes=first.get("model_size"),
               parameters=first.get("model_n_params"), backends=first.get("backends"))
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--bench", type=Path, required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--engine", required=True)
    p.add_argument("--engine-commit", required=True)
    p.add_argument("--exp", default="EXP-101")
    p.add_argument("--run", default="0")
    p.add_argument("--meta", type=Path)
    p.add_argument("--machine", type=Path)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    rows = json.loads(a.bench.read_text(encoding="utf-8"))
    result = {"experiment": a.exp, "label": a.label, "kind": "native engine speed on a hosted runner (llama-bench); no accuracy measured, not an office PC",
              "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "workflow_run": a.run, "engine": {"name": a.engine, "commit": a.engine_commit},
              "decision": None, "speed": {"threads": rows[0].get("n_threads"), "median": summarize(rows)}, "model": json.loads(a.meta.read_text(encoding="utf-8")) if a.meta else None,
              "machine_text": a.machine.read_text(encoding="utf-8") if a.machine and a.machine.exists() else None}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
