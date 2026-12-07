#!/usr/bin/env python3
"""Reliability metrics for repeated office tasks (tau-bench idea, arXiv 2406.12045): not 'was it right once' but 'is it right every time'.

Input: results[task_id] = list of trial records {"ok": bool, "answered": bool, "critical": bool}. A refusal (answered false) counts as NOT ok, so refusing everything
cannot look good; coverage is reported next to the error rate.

  pass_hat_k       mean over tasks of C(c, k) / C(n, k): probability that k independent trials of that task are ALL correct (c correct of n)
  failure_upper    one-sided 95 % Wilson upper bound of the failure rate over all trials (no claim of zero errors without it)
  critical         trials with a critical error (wrong action, invented business data, cross-tenant data, unauthorised action)

    python tools/pass_k.py results.json [--k 1,3,10]
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def pass_hat_k(results: dict[str, list[dict]], k: int) -> float | None:
    vals = []
    for trials in results.values():
        n, c = len(trials), sum(1 for t in trials if t.get("ok") and t.get("answered", True))
        if n >= k:
            vals.append(math.comb(c, k) / math.comb(n, k))
    return sum(vals) / len(vals) if vals else None


def wilson_upper(failures: int, n: int, z: float = 1.645) -> float:
    if n == 0:
        return 1.0
    p = failures / n
    centre = p + z * z / (2 * n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return min(1.0, (centre + spread) / (1 + z * z / n))


def summary(results: dict[str, list[dict]], ks: list[int]) -> dict:
    trials = [t for ts in results.values() for t in ts]
    n = len(trials)
    ok = sum(1 for t in trials if t.get("ok") and t.get("answered", True))
    return {"tasks": len(results), "trials": n, "correct": ok, "coverage": sum(1 for t in trials if t.get("answered", True)) / n if n else None,
            "failure_rate": (n - ok) / n if n else None, "failure_upper_95": wilson_upper(n - ok, n), "critical": sum(1 for t in trials if t.get("critical")),
            "pass_hat_k": {str(k): pass_hat_k(results, k) for k in ks}}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("results", type=Path)
    p.add_argument("--k", default="1,3,10")
    a = p.parse_args(argv)
    print(json.dumps(summary(json.loads(a.results.read_text(encoding="utf-8")), [int(x) for x in a.k.split(",")]), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
