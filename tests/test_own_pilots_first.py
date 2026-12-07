"""Die eigenen MicroMoE-Piloten gehen vor: ein neuer Schleifenlauf wartet, ein laufender wird nie angefasst."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import own_pilots_first as opf  # noqa: E402

CONTROL = {"own_pilots_first": True, "own_pilot_tasks": ["A", "B"]}


def state(a="pending", b="completed", used=700.0):
    return {"gpu": {"total": 1800.0, "used": used}, "tasks": {"A": {"status": a}, "B": {"status": b}}}


def test_a_waiting_pilot_holds_the_loop_back():
    hold, why = opf.hold_back(CONTROL, state(), {"tasks": []})
    assert hold and "A" in why


def test_finished_locked_or_disabled_pilots_do_not_hold():
    assert not opf.hold_back(CONTROL, state("completed"), {"tasks": []})[0]
    assert not opf.hold_back(CONTROL, state("locked"), {"tasks": []})[0]
    assert not opf.hold_back(CONTROL, state("pending"), {"tasks": [{"id": "A", "disabled": "x"}]})[0]


def test_the_owner_switch_and_missing_quota_never_hold():
    assert not opf.hold_back({**CONTROL, "own_pilots_first": False}, state(), {"tasks": []})[0]
    assert not opf.hold_back(CONTROL, {"gpu": {}, "tasks": {}}, {"tasks": []})[0]


def test_a_nearly_empty_week_does_not_starve_both_sides():
    assert not opf.hold_back(CONTROL, state(used=1750.0), {"tasks": []})[0]  # 50 minutes left: no pilot could start


def test_a_week_with_one_pilot_run_left_holds_the_loop_back():
    # 07.12.2026: 149.9 minutes were left, the loop reserve of 700 turned them into "0 free" and T-301 (90 minutes) could not start
    assert opf.hold_back(CONTROL, state(used=1650.06), {"tasks": []})[0]


def test_the_train_gate_and_the_collect_scheduler_ask():
    root = Path(__file__).resolve().parents[1]
    assert "own_pilots_first.py" in (root / ".github" / "workflows" / "train.yml").read_text(encoding="utf-8")
    assert "own_pilots_first.py" in (root / "tools" / "collect.py").read_text(encoding="utf-8")
