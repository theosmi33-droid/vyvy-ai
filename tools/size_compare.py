#!/usr/bin/env python3
"""Speed and memory of GGUF files of different model sizes on ONE machine: prefill and generation tokens/s apart, generation at 16K depth with a quantised KV cache, peak resident memory.

The comparison between the 4B base and the 2B candidate is only valid inside one job (one VM): the CPU model of the runner changes between jobs and moves the numbers by a factor of two.
Request time is computed from the measured pair: seconds = prompt tokens / prefill speed + answer tokens / generation speed (the measured long-prompt time comes from needle.py).

    python tools/size_compare.py --bench build/bin/llama-bench --models a.gguf,b.gguf --depth-models b.gguf --out sizes.json
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path


def bench(bench_bin: str, model: str, args: list[str], timeout: int = 5400) -> tuple[list[dict], float | None]:
    p = subprocess.run(["/usr/bin/time", "-v", bench_bin, "-m", model, "-t", "4", "-o", "json", *args], capture_output=True, text=True, timeout=timeout)
    rows = json.loads(p.stdout[p.stdout.index("["):p.stdout.rindex("]") + 1]) if "[" in p.stdout else []
    m = re.search(r"Maximum resident set size \(kbytes\): (\d+)", p.stderr)
    return rows, round(int(m.group(1)) / 1e6, 2) if m else None


def one(bench_bin: str, model: str, with_depth: bool) -> dict:
    out = {"model": Path(model).name, "file_gb": round(Path(model).stat().st_size / 1e9, 3)}
    rows, rss = bench(bench_bin, model, ["-p", "512", "-n", "64", "-ub", "512", "-r", "2"])
    for r in rows:
        if r.get("n_prompt") and not r.get("n_gen"):
            out["prefill_tps"] = round(r["avg_ts"], 2)
        if r.get("n_gen") and not r.get("n_prompt"):
            out["generation_tps"] = round(r["avg_ts"], 2)
    out["rss_gb_short_context"] = rss
    if with_depth:
        rows, rss = bench(bench_bin, model, ["-p", "0", "-n", "32", "-d", "16384", "-ctk", "q8_0", "-ctv", "q8_0", "-ub", "128", "-r", "1"])
        out["generation_tps_at_16k_q8kv"] = round(rows[0]["avg_ts"], 2) if rows else None
        out["rss_gb_16k_q8kv_ub128"] = rss
    if out.get("prefill_tps") and out.get("generation_tps"):
        out["request_3063_in_120_out_s"] = round(3063 / out["prefill_tps"] + 120 / out["generation_tps"], 1)
        out["ttft_3063_s"] = round(3063 / out["prefill_tps"], 1)
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--bench", required=True)
    p.add_argument("--models", required=True)
    p.add_argument("--depth-models", default="")
    p.add_argument("--out", required=True, type=Path)
    a = p.parse_args(argv)
    depth = {Path(x).name for x in a.depth_models.split(",") if x}
    rows = []
    for m in a.models.split(","):
        rows.append(one(a.bench, m, Path(m).name in depth))
        print(json.dumps(rows[-1]), flush=True)
    a.out.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
