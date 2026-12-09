#!/usr/bin/env python3
"""Markdown tables over `summary.json` files of tools/benchmark/run_benchmark.py. Rows of different CPU models are never merged or averaged (the CPU model and the runner type are part of the group): a GitHub
runner gets another CPU from run to run, so a comparison BETWEEN machines measures the machine, not the variant. Within one machine group a variant is compared with the variant `base` of the same threads and
the same model file. Identical experiments (same content key) count once.

    python tools/benchmark/compare_results.py summary-*.json [--target 50] [--out PERFORMANCE_TABLE.md]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import schema  # noqa: E402


def load(paths: list[Path]) -> list[dict]:
    """Valid records of all files, one per content key (the latest measurement of an experiment wins)."""
    by_key: dict[str, dict] = {}
    for p in paths:
        for rec in json.loads(p.read_text(encoding="utf-8")):
            schema.validate(rec)
            by_key[schema.content_key(rec)] = rec
    return list(by_key.values())


def groups(recs: list[dict]) -> dict[tuple, list[dict]]:
    g: dict[tuple, list[dict]] = defaultdict(list)
    for r in recs:
        g[(r["provider"], r["runner_type"], r["cpu_model"], r["architecture"], r["model_name"], r["model_sha256"][:12])].append(r)
    return g


def table(recs: list[dict], target: float) -> str:
    lines = []
    for key, rows in sorted(groups(recs).items()):
        prov, runner, cpu, arch, model, sha = key
        lines += [f"### {prov} / {runner}: {cpu} ({arch}), {model} [{sha}]", "", "| Variante | Threads | Erzeugung tok/s | Streuung | gegen base | Prompt tok/s | Ziel erreicht |", "|---|---:|---:|---:|---:|---:|---|"]
        base = {r["threads"]: r["decode_tokens_per_s"] for r in rows if r["variant"] == "base" and r["decode_tokens_per_s"]}
        for r in sorted(rows, key=lambda x: (x["variant"] != "base", x["variant"], x["threads"])):
            d = r["decode_tokens_per_s"]
            rel = f"{(d / base[r['threads']] - 1) * 100:+.1f} %" if d and r["variant"] != "base" and base.get(r["threads"]) else "–"
            hit = "ja" if d and d >= target else "nein"
            lines.append(f"| {r['variant']} | {r['threads']} | {d if d is not None else '–'} | {r['stddev_decode'] if r['stddev_decode'] is not None else '–'} | {rel} | {r['prefill_tokens_per_s'] if r['prefill_tokens_per_s'] is not None else '–'} | {hit} |")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--target", type=float, default=50.0)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    text = table(load(a.files), a.target)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
