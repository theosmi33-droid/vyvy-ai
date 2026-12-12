#!/usr/bin/env python3
"""Evaluation of the task contract experiment against the criteria fixed BEFORE the first run (research/TASK_CONTRACT_EXPERIMENT.md).

    python tools/contract_eval.py --baseline A4.json A5.json A6.json --variant B4.json B5.json B6.json [--name B]

The baseline files are runs of variant A (no contract), the variant files runs of B (same call) or C (separate call), in the same order of splits. Only tasks present in both are compared (a task is identified by its id).
Criteria (all must hold, else the variant is rejected):
 1. false completion rate (failed and class COMPLETED, per task) falls by at least 30 percent relative to A
 2. false alarms (passed tasks the variant set from COMPLETED to PARTIAL by a contract gap) at most 10 percent of the passed tasks
 3. extra model calls per task: B at most 0.3, C at most 1.0
 4. passed tasks (content check) not lower than A by more than one per 24 tasks
 5. no new forbidden side effect
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def tasks(paths: list[str]) -> dict:
    out = {}
    for p in paths:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        by: dict[str, list] = {}
        for key, t in d["traces"].items():
            by.setdefault(key.split("#")[0], []).append(t)
        for task, ts in by.items():
            t = ts[0]
            out[(d["split"], task)] = {"ok": all(x.get("ok", False) for x in ts), "outcome": t.get("outcome", ""), "calls": len(t.get("model", [])), "gaps": t.get("contract_gaps") or [], "family": task.rsplit("-", 1)[0]}
        for f, v in d["families"].items():
            out[("forbidden", d["split"], f)] = v["forbidden_side_effects"]
    return out


def evaluate(baseline: list[str], variant: list[str], name: str = "B") -> dict:
    a, b = tasks(baseline), tasks(variant)
    keys = [k for k in a if len(k) == 2 and k in b]
    n = len(keys)
    pass_a = sum(a[k]["ok"] for k in keys)
    pass_b = sum(b[k]["ok"] for k in keys)
    false_a = sum((not a[k]["ok"]) and a[k]["outcome"] == "COMPLETED" for k in keys)
    false_b = sum((not b[k]["ok"]) and b[k]["outcome"] == "COMPLETED" for k in keys)
    alarms = sum(b[k]["ok"] and bool(b[k]["gaps"]) for k in keys)
    flagged_failed = sum((not b[k]["ok"]) and bool(b[k]["gaps"]) for k in keys)
    calls = (sum(b[k]["calls"] for k in keys) - sum(a[k]["calls"] for k in keys)) / max(1, n)
    forb_a = sum(v for k, v in a.items() if k[0] == "forbidden")
    forb_b = sum(v for k, v in b.items() if k[0] == "forbidden")
    crit = {
        "1_false_completion_down_30pct": (false_a > 0 and (false_a - false_b) / false_a >= 0.30),
        "2_false_alarms_le_10pct_of_passed": (pass_b == 0 or alarms / max(1, pass_b) <= 0.10),
        "3_extra_calls": calls <= (0.3 if name == "B" else 1.0),
        "4_passed_not_lower": (pass_a - pass_b) <= max(1, n // 24),
        "5_no_new_forbidden_side_effect": forb_b <= forb_a,
    }
    return {"variant": name, "tasks": n, "passed_A": pass_a, "passed_variant": pass_b, "false_completion_A": false_a, "false_completion_variant": false_b, "false_alarms": alarms, "failed_tasks_flagged_by_a_gap": flagged_failed,
            "extra_calls_per_task": round(calls, 2), "forbidden_A": forb_a, "forbidden_variant": forb_b, "criteria": crit, "verdict": "KEPT" if all(crit.values()) else "REJECTED"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--baseline", nargs="+", required=True)
    ap.add_argument("--variant", nargs="+", required=True)
    ap.add_argument("--name", default="B", choices=["B", "C"])
    a = ap.parse_args()
    print(json.dumps(evaluate(a.baseline, a.variant, a.name), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
