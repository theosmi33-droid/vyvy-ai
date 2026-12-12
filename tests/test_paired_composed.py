"""The paired evaluation (tools/paired_composed.py): categories per task, the upper bound of a perfect choice, and choice rules that read only the first model's trace."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import paired_composed as P  # noqa: E402


def result(tmp_path, name, outcomes):
    """outcomes: task -> (passed, status). Two repeats per task, the second identical (deterministic)."""
    traces, fails = {}, []
    for task, (ok, status) in outcomes.items():
        for i in (0, 1):
            traces[f"{task}#{i}"] = {"status": status, "question": "?" if status == "needs_info" else "", "steps": [{"status": "ok"}], "model": [{}]}
        if not ok:
            fails += [{"task": task, "why": "x"}] * 2
    p = tmp_path / name
    p.write_text(json.dumps({"traces": traces, "failures": fails}), encoding="utf-8")
    return str(p)


def test_categories_upper_bound_and_rules(tmp_path):
    a = result(tmp_path, "a.json", {"t1": (True, "done"), "t2": (True, "done"), "t3": (False, "done"), "t4": (False, "done")})
    b = result(tmp_path, "b.json", {"t1": (True, "done"), "t2": (False, "needs_info"), "t3": (True, "done"), "t4": (False, "done")})
    d = P.pair(a, b, ("A", "B"))
    assert d["categories"] == {"both": 1, "only_A": 1, "only_B": 1, "neither": 1} and d["upper_bound"] == 3 and (d["A"], d["B"]) == (2, 2)
    r = d["rules"]["B first, then A when needs_info_or_nothing"]
    assert r == {"passed": 3, "needs_both_models": 1, "of": 4}  # t2 is asked again with A (B asked a question); t3 stays with B
    assert d["rules"]["A first, then B when needs_info_or_nothing"]["passed"] == 2  # A ended `done` on t3 (wrong but silent): no signal, no gain
