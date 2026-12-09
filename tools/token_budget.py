#!/usr/bin/env python3
"""Where the model time of a qualification run goes: calls, generated tokens and seconds per ROLE (router, extract, writer), prefill against generation, and how much of it is the structured part of a route
that a program could write itself. Reads the per-turn telemetry that `vyvy_core/cases.py` stores in the case files of a run (`cases-*.json`, artifact `model-qualify`). Only generated MODEL tokens are counted:
text produced by program code is never added.

    python3 tools/token_budget.py <folder with cases-*.json> [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path


def collect(folder: Path) -> dict:
    roles: dict[str, dict] = defaultdict(lambda: {"calls": 0, "predicted_n": [], "predicted_s": 0.0, "prompt_n": 0, "prompt_s": 0.0, "cache_n": 0})
    turns = turns_no_model = 0
    totals = []
    for f in sorted(folder.glob("cases-*.json")):
        for runs in json.loads(f.read_text(encoding="utf-8")).values():
            for r in runs:
                for t in r.get("turns", []):
                    tel = t.get("telemetry")
                    if not tel:
                        continue
                    turns += 1
                    calls = tel.get("calls") or []
                    if not calls:
                        turns_no_model += 1
                    totals.append(tel.get("total_s", 0.0))
                    for c in calls:
                        x = roles[c["role"]]
                        x["calls"] += 1
                        x["predicted_n"].append(c.get("predicted_n") or 0)
                        x["predicted_s"] += (c.get("predicted_ms") or 0) / 1000
                        x["prompt_n"] += c.get("prompt_n") or 0
                        x["prompt_s"] += (c.get("prompt_ms") or 0) / 1000
                        x["cache_n"] += c.get("cache_n") or 0
    out = {"turns_with_telemetry": turns, "turns_without_model_call": turns_no_model, "turn_seconds_median": round(statistics.median(totals), 2) if totals else None,
           "turn_seconds_p95": round(sorted(totals)[max(0, int(0.95 * len(totals)) - 1)], 2) if totals else None, "roles": {}}
    gen = sum(x["predicted_s"] for x in roles.values())
    pre = sum(x["prompt_s"] for x in roles.values())
    for name, x in roles.items():
        n = x["predicted_n"]
        out["roles"][name] = {"calls": x["calls"], "generated_tokens_total": sum(n), "generated_tokens_mean": round(statistics.mean(n), 1) if n else 0, "generated_tokens_median": statistics.median(n) if n else 0,
                              "generation_seconds": round(x["predicted_s"], 1), "prefill_seconds": round(x["prompt_s"], 1), "prompt_tokens_new": x["prompt_n"], "prompt_tokens_from_cache": x["cache_n"],
                              "share_of_model_seconds": round((x["predicted_s"] + x["prompt_s"]) / (gen + pre), 3) if gen + pre else 0}
    out["generation_share_of_model_seconds"] = round(gen / (gen + pre), 3) if gen + pre else None
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    res = collect(a.folder)
    text = json.dumps(res, ensure_ascii=False, indent=1)
    if a.json:
        a.json.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
