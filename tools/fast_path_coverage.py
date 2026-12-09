#!/usr/bin/env python3
"""Coverage and correctness of the deterministic fast path (`tools.fast_route`) on the engine's own case sets, WITHOUT a model: for every first turn the fast route either abstains (the model decides) or names a
tool and arguments; those are compared with the ideal route of the case. The numbers are the share of requests that would need no routing call, and how many of those would be WRONG (must be zero before the fast path
is switched on by default).

    python3 tools/fast_path_coverage.py [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vyvy_core import acceptance as acc  # noqa: E402
from vyvy_core import cases, cases_dach, cases_human, external_cases  # noqa: E402
from vyvy_core import tools as T  # noqa: E402
from vyvy_core.auth import Ledger, Policy  # noqa: E402
from vyvy_core.llm import Scripted  # noqa: E402
from vyvy_core.router import Assistant  # noqa: E402


def _first_turn(c, fast_on: bool) -> tuple[bool, int, str]:
    """The first turn of a case through the real engine with a model that must not be used: (check passed, number of model calls, route tool). A model that answers `none` to everything makes every
    model call visible: a request the fast path takes over costs zero calls and still has to pass the case's own check."""
    import os

    calls = {"n": 0}

    def chat(messages, schema):
        calls["n"] += 1
        return json.dumps({"tool": "none"}) if schema is not None else "x"

    os.environ["VYVY_FAST"] = "1" if fast_on else "0"
    fx = c.fixture
    a = Assistant(Scripted(chat), fx, Policy({k: set(v) for k, v in acc.GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: acc.TODAY, reset_on_start=False)
    ans = a.ask(acc.ANNA, c.utterance, c.catalog)
    ok, _ = c.check(ans)
    return bool(ok), calls["n"], str((ans.trace.get("route") or {}).get("tool"))


def _ideals() -> dict[str, dict]:
    """The ideal first-turn route of every Reality Lab case (from the case files: `turns[0].ideal`)."""
    out = {}
    for f in sorted((ROOT / "research" / "reality_lab").glob("lab_*.json")):
        for c in json.loads(f.read_text(encoding="utf-8"))["cases"]:
            ideal = c["turns"][0].get("ideal") or []
            if len(ideal) == 1:
                out[c["id"]] = ideal[0]
    return out


def evaluate() -> dict:
    """Per case set: how many first requests the fast paths route WITHOUT a routing call, and how many of those routes differ from the ideal route of the case (tool, mail id, day). A fast route is wrong when the
    ideal route names another tool or another object; where the ideal is a refusal or no tool, the engine's own checks after the route decide and the case's check runs through the real engine (calendar, overdue,
    hours: the case must still pass with NO model call at all)."""
    sets = {"clean": cases.generate(3, 1), "human": cases_human.generate(3, 1), "dach": cases_dach.generate(2, 1)}
    lab, _ = external_cases.load(sorted((ROOT / "research" / "reality_lab").glob("lab_*.json")))
    sets["lab"] = lab
    ideals = _ideals()
    out = {}
    for name, cs in sets.items():
        routed = wrong = no_model = no_model_wrong = 0
        detail = Counter()
        for c in cs:
            fast = T.fast_route(c.utterance, acc.TODAY) or T.fast_mail_route(c.utterance, c.catalog)
            if fast is None:
                continue
            routed += 1
            ideal = (c.route if isinstance(c.route, dict) and c.route else ideals.get(c.id)) or {}
            if ideal.get("tool") and ideal["tool"] not in ("none", "decline"):
                bad = ideal["tool"] != fast["tool"] or (ideal.get("mail_id") and fast.get("mail_id") and ideal["mail_id"] != fast["mail_id"])
                if fast["tool"] == "calendar_day" and ideal["tool"] == "calendar_day":
                    bad = T.resolve_day(str(ideal.get("date")), acc.TODAY) != T.resolve_day(str(fast.get("date")), acc.TODAY)
                if bad:
                    wrong += 1
                    detail[f"{fast['tool']} statt {ideal['tool']}"] += 1
            if fast["tool"] in ("calendar_day", "tasks_overdue", "time_sum"):
                ok, n_calls, tool = _first_turn(c, True)
                if n_calls == 0:
                    no_model += 1
                    if not ok:
                        no_model_wrong += 1
                        detail[f"{tool} ohne Modell fehlerhaft"] += 1
        out[name] = {"cases": len(cs), "routed_without_route_call": routed, "share_routed_without_route_call": round(routed / len(cs), 3), "route_differs_from_ideal": wrong,
                     "answered_with_no_model_call": no_model, "no_model_answers_failing_the_case_check": no_model_wrong, "detail": dict(detail)}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    res = evaluate()
    print(json.dumps(res, ensure_ascii=False, indent=1))
    if a.json:
        a.json.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
