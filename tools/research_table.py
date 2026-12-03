#!/usr/bin/env python3
"""Markdown table of the research results of one experiment, with the honesty columns.

    python tools/research_table.py EXP-101+EXP-102 > research/reports/EXP-102.md

The runner CPU is a column on purpose: hosted runners are drawn from several CPU types, so speed
numbers of different runs are comparable only when the CPU is the same. Accuracy does not depend on
the CPU. Accuracy comes with its 95 % interval (Wilson), because the development set is small.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

RESULTS = Path(__file__).resolve().parent.parent / "research" / "results"


def wilson(correct: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = correct / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return centre - half, centre + half


def table(prefix: str, root: Path = RESULTS) -> str:
    """prefix may name several experiments, separated by +, e.g. EXP-101+EXP-102."""
    rows = []
    for f in sorted(f for p in prefix.split("+") for f in root.glob(f"{p}_*.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        d, s = r.get("decision") or {}, (r.get("speed") or {}).get("median") or {}
        lo, hi = wilson(d.get("intent_correct", 0), d.get("n", 0)) if d.get("measured") else (None, None)
        cpu = (r.get("machine") or {}).get("cpu_model") or "unknown"
        rows.append((r["label"], r.get("size_mb"), d, lo, hi, s, cpu, r.get("workflow_run")))
    rows.sort(key=lambda x: (x[0].split("-")[0], x[1] or 0))
    cpus = {row[6] for row in rows}
    out = [f"# {prefix}: results (runner measurements on the development set, not an office mini PC)", "",
           "| Model | File MB | Accuracy | 95 % interval | n | Peak RAM | Generation t/s | Prompt t/s | First token ms | Runner CPU | Run |",
           "|---|---:|---:|---|---:|---:|---:|---:|---:|---|---|"]
    for label, size, d, lo, hi, s, cpu, run in rows:
        acc = f"{d['accuracy']:.1%}" if d.get("measured") else "n/a"
        iv = f"{lo:.1%} to {hi:.1%}" if lo is not None else "n/a"
        g = lambda v, p=1: "n/a" if v is None else f"{v:.{p}f}"  # noqa: E731
        out.append(f"| {label} | {g(size)} | {acc} | {iv} | {d.get('n', 'n/a')} | {g(d.get('peak_gb'), 2)} | "
                   f"{g(s.get('generation_tokens_per_s'))} | {g(s.get('prompt_tokens_per_s'))} | {g(s.get('first_token_ms'), 0)} | {cpu} | {run} |")
    if len(cpus) > 1:
        out += ["", f"**Speed columns are not comparable across rows: {len(cpus)} different runner CPUs.** "
                    "Compare accuracy and size; compare speed only inside one run on one CPU."]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    sys.stdout.write(table(sys.argv[1] if len(sys.argv) > 1 else "EXP-102"))
