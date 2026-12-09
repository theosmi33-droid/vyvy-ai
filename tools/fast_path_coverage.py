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


def evaluate() -> dict:
    sets = {"clean": cases.generate(3, 1), "human": cases_human.generate(3, 1), "dach": cases_dach.generate(2, 1)}
    lab, _ = external_cases.load(sorted((ROOT / "research" / "reality_lab").glob("lab_*.json")))
    sets["lab"] = lab
    out = {}
    for name, cs in sets.items():
        taken = wrong = 0
        detail = Counter()
        for c in cs:
            if T.fast_route(c.utterance, acc.TODAY) is None:
                continue
            ok, n_calls, tool = _first_turn(c, True)
            if n_calls == 0:
                taken += 1  # the fast path answered the first turn with no model call at all
                if not ok:
                    wrong += 1
                    detail[f"{tool} fehlerhaft"] += 1
        out[name] = {"cases": len(cs), "fast_candidates": sum(1 for c in cs if T.fast_route(c.utterance, acc.TODAY) is not None), "answered_without_model": taken, "share_without_model": round(taken / len(cs), 3), "wrong": wrong,
                     "wrong_detail": dict(detail)}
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
