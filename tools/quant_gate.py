#!/usr/bin/env python3
"""Quality gate for a quantised model against its higher-precision reference. The rule is written BEFORE the results are read (research/DECISIONS.md, 07.12.2026).

Why not only perplexity: a quantised model can keep its average loss and still change individual answers. The gate looks at the distribution the model assigns to every next token,
compared with the reference model on the same text (llama-perplexity --kl-divergence):
  mean KLD          how far the quantised distribution is from the reference (0 = identical)
  same top token    share of positions where both models pick the same most likely token
  delta bits/char   change of the German bits per character against the reference
A variant is `safe` only if all three are inside the limits; `usable` if the looser limits hold (candidate for the memory-tight class, still needs the office tasks); else `rejected`.
Passing this gate is necessary, never sufficient: the ten office tasks, the tool-call validity and the numeric-copy checks still decide.

    python tools/quant_gate.py LOG_OF_llama-perplexity [--reference-bpc 0.60 --bpc 0.61]
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

LIMITS = {"safe": {"mean_kld": 0.02, "same_top": 0.95, "delta_bpc_rel": 0.02}, "usable": {"mean_kld": 0.05, "same_top": 0.92, "delta_bpc_rel": 0.05}}  # fixed 07.12.2026, unchanged
# Added 07.12.2026, before the results of run 47809499637 were read (tightening only): the average must not hide severe single errors.
TAIL_LIMITS = {"safe": {"p95_kld": 0.06, "p99_kld": 0.25}, "usable": {"p95_kld": 0.15, "p99_kld": 0.60}}


def parse_kld(log: str) -> dict:
    """Values of the KL-divergence report of llama-perplexity; a missing value stays None (never filled with a guess)."""
    def grab(pat: str) -> float | None:
        m = re.search(pat, log)
        return float(m.group(1)) if m else None

    return {"mean_kld": grab(r"Mean\s+KLD:\s+([0-9.eE+-]+)"), "same_top": (lambda v: v / 100 if v is not None else None)(grab(r"Same top p:\s+([0-9.]+)")),
            "rms_dp": grab(r"RMS Δp\s*:\s+([0-9.]+)"), "max_kld": grab(r"Maximum KLD:\s+([0-9.eE+-]+)"), "mean_ppl_ratio": grab(r"Mean PPL\(Q\)/PPL\(base\)\s*:\s+([0-9.]+)"),
            "p95_kld": grab(r"95\.0%\s+KLD:\s+([0-9.eE+-]+)"), "p99_kld": grab(r"99\.0%\s+KLD:\s+([0-9.eE+-]+)"), "p999_kld": grab(r"99\.9%\s+KLD:\s+([0-9.eE+-]+)")}


def verdict(kld: dict, bpc: float | None = None, reference_bpc: float | None = None) -> dict:
    delta = (bpc - reference_bpc) / reference_bpc if bpc is not None and reference_bpc else None
    vals = {"mean_kld": kld.get("mean_kld"), "same_top": kld.get("same_top"), "delta_bpc_rel": delta, "p95_kld": kld.get("p95_kld"), "p99_kld": kld.get("p99_kld")}
    missing = [k for k, v in vals.items() if v is None]
    if missing:
        return {"verdict": "not_assessable", "missing": missing, "values": vals}
    def ok(level: str) -> bool:
        lim, tail = LIMITS[level], TAIL_LIMITS[level]
        return (vals["mean_kld"] <= lim["mean_kld"] and vals["same_top"] >= lim["same_top"] and vals["delta_bpc_rel"] <= lim["delta_bpc_rel"]
                and vals["p95_kld"] <= tail["p95_kld"] and vals["p99_kld"] <= tail["p99_kld"])
    return {"verdict": "safe" if ok("safe") else ("usable" if ok("usable") else "rejected"), "values": vals, "limits": LIMITS, "tail_limits": TAIL_LIMITS, "max_kld": kld.get("max_kld"), "p999_kld": kld.get("p999_kld")}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("log", type=Path)
    p.add_argument("--bpc", type=float)
    p.add_argument("--reference-bpc", type=float)
    a = p.parse_args(argv)
    print(json.dumps(verdict(parse_kld(a.log.read_text(encoding="utf-8", errors="replace")), a.bpc, a.reference_bpc), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
