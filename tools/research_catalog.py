#!/usr/bin/env python3
"""Check the research catalogs: one id each, known states, no result claimed without a result.

    python tools/research_catalog.py            # exit 0 when the catalogs are consistent
    python tools/research_catalog.py --summary  # count techniques and experiments per state

The rules are the honesty rules of the research lab: a state other than not_tested needs a
result_ref; blocked and incompatible need a note; a model with an unverified licence cannot be
the reference of a started experiment; every reference points at something that exists.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "research" / "catalog"
STATES = ("tested_improved", "tested_no_gain", "incompatible", "blocked", "not_tested")
WHERE = ("cpu-actions", "kaggle-gpu", "kaggle-tpu")
LICENCE = ("unverified", "verified_commercial_ok", "verified_restricted", "verified_not_allowed")
EXPERIMENT_LICENCE = ("not_applicable", "unverified", "verified")


def load(name: str, root: Path = CATALOG) -> dict:
    return json.loads((root / name).read_text(encoding="utf-8"))


def problems(root: Path = CATALOG) -> list[str]:
    out: list[str] = []
    techniques, experiments, models = (load(n, root) for n in ("techniques.json", "experiments.json", "models.json"))

    def unique(kind: str, ids: list[str]) -> None:
        out.extend(f"{kind} id twice: {i}" for i, n in Counter(ids).items() if n > 1)

    tech_ids = [t["id"] for t in techniques["techniques"]]
    exp_ids = [x["id"] for x in experiments["experiments"]]
    model_ids = [m["id"] for m in models["models"]]
    unique("technique", tech_ids)
    unique("experiment", exp_ids)
    unique("model", model_ids)
    for t in techniques["techniques"]:
        if t["state"] not in STATES:
            out.append(f"{t['id']}: unknown state {t['state']!r}")
        if t["family"] not in techniques["families"]:
            out.append(f"{t['id']}: unknown family {t['family']!r}")
        if t["where"] not in WHERE:
            out.append(f"{t['id']}: unknown where {t['where']!r}")
        if t["state"] != "not_tested" and t["state"] not in ("blocked", "incompatible") and not t.get("result_ref"):
            out.append(f"{t['id']}: state {t['state']} without result_ref")
        if t["state"] in ("blocked", "incompatible") and not t.get("note"):
            out.append(f"{t['id']}: state {t['state']} without a reason in note")
    for x in experiments["experiments"]:
        if x["state"] not in STATES:
            out.append(f"{x['id']}: unknown state {x['state']!r}")
        if x["where"] not in WHERE:
            out.append(f"{x['id']}: unknown where {x['where']!r}")
        if x["licence_status"] not in EXPERIMENT_LICENCE:
            out.append(f"{x['id']}: unknown licence_status {x['licence_status']!r}")
        if x["state"] in ("tested_improved", "tested_no_gain") and not x.get("result_ref"):
            out.append(f"{x['id']}: state {x['state']} without result_ref")
        if x["state"] != "not_tested" and not x.get("code_commit"):
            out.append(f"{x['id']}: started without code_commit")
        if not x.get("abort_criteria") or not x.get("max_minutes"):
            out.append(f"{x['id']}: needs abort_criteria and max_minutes")
        if x["reference_model"] not in model_ids:
            out.append(f"{x['id']}: reference_model {x['reference_model']!r} is not in models.json")
        out.extend(f"{x['id']}: unknown technique {t!r}" for t in x["techniques"] if t not in tech_ids)
        for d in x["depends_on"]:
            if d not in exp_ids:
                out.append(f"{x['id']}: depends_on unknown experiment {d!r}")
            elif d == x["id"]:
                out.append(f"{x['id']}: depends on itself")
    for m in models["models"]:
        if m["licence"]["status"] not in LICENCE:
            out.append(f"{m['id']}: unknown licence status {m['licence']['status']!r}")
        if m["licence"]["status"] != "unverified" and not (m["licence"].get("source") and m["licence"].get("checked_on")):
            out.append(f"{m['id']}: a checked licence needs source and checked_on")
    by_id = {m["id"]: m for m in models["models"]}
    for x in experiments["experiments"]:
        ref = by_id.get(x["reference_model"])
        if ref and x["state"] != "not_tested" and ref["licence"]["status"] == "unverified" and x["licence_status"] == "unverified":
            out.append(f"{x['id']}: started with a reference model whose licence is unverified")
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--summary", action="store_true")
    args = p.parse_args(argv)
    found = problems()
    for line in found:
        print(line, file=sys.stderr)
    if args.summary:
        for name, key in (("techniques.json", "techniques"), ("experiments.json", "experiments")):
            print(name, dict(Counter(i["state"] for i in load(name)[key])))
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
