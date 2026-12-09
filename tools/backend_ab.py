#!/usr/bin/env python3
"""Backend A/B on ONE machine: the same model file through two builds of `llama-bench` (for example ggml-org/llama.cpp at the product's commit and ikawrakow/ik_llama.cpp at a pinned commit), order A B B A,
token generation and prompt processing per thread count. A backend is only a candidate when its output is also correct for the product (that is the qualification run, not this script); this script measures speed.

    python3 tools/backend_ab.py --model <gguf> --a <llama-bench A> --b <llama-bench B> --threads 1,2,4 --out backend-ab.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
from pathlib import Path


def parse_rows(text: str) -> list[dict]:
    out, dec, i = [], json.JSONDecoder(), 0
    while True:
        j = text.find("[", i)
        if j < 0:
            return out
        try:
            arr, end = dec.raw_decode(text, j)
        except ValueError:
            i = j + 1
            continue
        out += [r for r in arr if isinstance(r, dict)]
        i = end


def bench(binary: str, model: str, threads: int, reps: int = 3) -> dict:
    res = {}
    for kind, args in (("tg", ["-p", "0", "-n", "64"]), ("pp", ["-p", "256", "-n", "0"])):
        r = subprocess.run([binary, "-m", model, *args, "-t", str(threads), "-r", str(reps), "-o", "json"], capture_output=True, text=True, timeout=1800)
        rows = parse_rows(r.stdout)
        res[kind] = round(float(rows[0]["avg_ts"]), 2) if rows else None
        if not rows:
            res[kind + "_error"] = (r.stderr or r.stdout)[-300:]
    return res


def abba(a: str, b: str, model: str, threads: list[int], reps: int = 3) -> dict:
    out: dict = {"threads": {}}
    for t in threads:
        runs = {"A": [], "B": []}
        for who in ("A", "B", "B", "A"):
            runs[who].append(bench(a if who == "A" else b, model, t, reps))
        row = {}
        for kind in ("tg", "pp"):
            va = [r[kind] for r in runs["A"] if r.get(kind)]
            vb = [r[kind] for r in runs["B"] if r.get(kind)]
            if va and vb:
                row[kind] = {"A": round(statistics.mean(va), 2), "B": round(statistics.mean(vb), 2), "change_percent": round((statistics.mean(vb) / statistics.mean(va) - 1) * 100, 1)}
            else:
                row[kind] = {"error": [r.get(kind + "_error") for r in runs["A"] + runs["B"] if r.get(kind + "_error")][:1]}
        out["threads"][str(t)] = {"raw": runs, **row}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True)
    ap.add_argument("--a", required=True)
    ap.add_argument("--b", required=True)
    ap.add_argument("--threads", default="1,2,4")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    res = abba(a.a, a.b, a.model, [int(x) for x in a.threads.split(",")])
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({t: {k: v for k, v in r.items() if k != "raw"} for t, r in res["threads"].items()}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
