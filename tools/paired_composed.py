#!/usr/bin/env python3
"""Paired evaluation of two models on the SAME tasks of the composition benchmark (vyvy_core/cases_composed.py).

    python tools/paired_composed.py A.json B.json [--names E2B E4B]

Per task (a task counts as passed only if every repeat passed): both, only A, only B, neither; the upper bound of a perfect choice between the two; and the result of choice rules that use ONLY what a runtime
knows before it shows an answer (the end status of the first model's run, its number of model calls, whether a step was refused). A rule never looks at the expectation of the task: it is applied to the
trace of the first model, and the second model is asked only where the rule says so. The cost of a rule is the number of tasks that need BOTH models (two loads, one after the other).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def load(path: str) -> tuple[dict, dict]:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    fails = {x["task"] for x in d["failures"]}  # older result files cut this list at 20 entries; newer traces carry `ok` themselves
    first, ok = {}, {}
    for key, t in d["traces"].items():
        task = key.split("#")[0]
        first.setdefault(task, t)
        ok[task] = ok.get(task, True) and (t["ok"] if "ok" in t else task not in fails)
    return ok, first


def signals(trace: dict) -> dict:
    """What the runtime knows about a finished run, without the benchmark's expectation."""
    steps = trace.get("steps", [])
    return {"status": trace.get("status", ""), "asked": bool(trace.get("question")), "refused": any(s["status"] in ("refused", "missing") for s in steps),
            "model_calls": len(trace.get("model", [])), "repeat": any(s["status"] == "repeat" for s in steps), "no_step": not steps}


RULES = {
    "needs_info_or_nothing": lambda s: s["status"] in ("needs_info", "nothing_to_do", "aborted"),
    "needs_info_or_refused": lambda s: s["status"] in ("needs_info", "nothing_to_do", "aborted") or s["refused"],
    "any_irregularity": lambda s: s["status"] != "done" or s["refused"] or s["repeat"] or s["model_calls"] >= 3,
}


def pair(a_path: str, b_path: str, names=("A", "B")) -> dict:
    (pa, ta), (pb, tb) = load(a_path), load(b_path)
    common = sorted(set(pa) & set(pb))
    cats = {"both": [], f"only_{names[0]}": [], f"only_{names[1]}": [], "neither": []}
    for t in common:
        key = "both" if pa[t] and pb[t] else f"only_{names[0]}" if pa[t] else f"only_{names[1]}" if pb[t] else "neither"
        cats[key].append(t)
    out = {"tasks": len(common), "categories": {k: len(v) for k, v in cats.items()}, "detail": cats, "upper_bound": len(common) - len(cats["neither"]),
           names[0]: sum(pa[t] for t in common), names[1]: sum(pb[t] for t in common), "rules": {}}
    for first, second, p1, p2, t1 in ((names[0], names[1], pa, pb, ta), (names[1], names[0], pb, pa, tb)):
        for rname, rule in RULES.items():
            asked_second = [t for t in common if rule(signals(t1[t]))]
            passed = sum(p2[t] if t in asked_second else p1[t] for t in common)
            out["rules"][f"{first} first, then {second} when {rname}"] = {"passed": passed, "needs_both_models": len(asked_second), "of": len(common)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--names", nargs=2, default=["A", "B"])
    args = ap.parse_args()
    print(json.dumps(pair(args.a, args.b, tuple(args.names)), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
