#!/usr/bin/env python3
"""The SMART PATH classifier on the engine's own case sets (clean, human, dach, lab), WITHOUT a model: for every first turn the classifier either passes (the language model decides) or decides a route alone;
those routes are compared with the ideal route of the case (tool, or decline for a refusal). The acceptance requests were never in the training data. A route that differs from the ideal is a WRONG decision
(must stay zero before the path is switched on); where the ideal is `none` or a refusal, the engine's own checks after the route decide, and this tool counts only the tool or reason.

    python tools/router_train/eval_smart.py [--model-dir core] [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.fast_path_coverage import _ideals  # noqa: E402
from vyvy_core import cases, cases_dach, cases_human, external_cases  # noqa: E402
from vyvy_core import smart_router as SR  # noqa: E402


def ideal_label(route: dict | None) -> str | None:
    if not route or not route.get("tool"):
        return None
    if route["tool"] == "decline":
        reason = str(route.get("reason", ""))
        for full in ("fremde_daten", "nicht_unterstuetzt", "personenbewertung", "kreditwuerdigkeit"):
            if reason.startswith(full[:5]):
                return "decline_" + full
        return "decline_" + reason
    return route["tool"]


def evaluate(model: "SR.Model") -> dict:
    sets = {"clean": cases.generate(3, 1), "human": cases_human.generate(3, 1), "dach": cases_dach.generate(2, 1)}
    lab, _ = external_cases.load(sorted((ROOT / "research" / "reality_lab").glob("lab_*.json")))
    sets["lab"] = lab
    ideals = _ideals()
    out = {}
    for name, cs in sets.items():
        taken = wrong = known = 0
        detail: Counter = Counter()
        for c in cs:
            route = model.route(c.utterance, c.catalog)
            ideal = (c.route if isinstance(c.route, dict) and c.route else ideals.get(c.id)) or {}
            il = ideal_label(ideal)
            if il:
                known += 1
            if route is None:
                continue
            taken += 1
            got = "decline_" + route["reason"] if route["tool"] == "decline" else route["tool"]
            if il and got != il:
                wrong += 1
                detail[f"{got} statt {il}"] += 1
        out[name] = {"cases": len(cs), "with_known_ideal": known, "decided_alone": taken, "share": round(taken / len(cs), 3), "differs_from_ideal": wrong, "detail": dict(detail)}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model-dir", type=Path, default=SR.CORE)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    model = SR.Model.load(a.model_dir)
    if model is None:
        print("kein Modell", file=sys.stderr)
        return 2
    res = evaluate(model)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    if a.json:
        a.json.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 1 if any(v["differs_from_ideal"] for v in res.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
