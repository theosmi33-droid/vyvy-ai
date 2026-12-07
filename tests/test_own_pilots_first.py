"""Die eigenen MicroMoE-Piloten gehen vor: ein neuer Schleifenlauf wartet, ein laufender wird nie angefasst. Wer wartet und ob sein Bedarf in die freien Minuten passt, entscheidet; keine feste Schwelle."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import own_pilots_first as opf  # noqa: E402

CONTROL = {"own_pilots_first": True, "own_pilot_tasks": ["A", "B"]}
QUEUE = {"tasks": [{"id": "A", "est_gpu_minutes": 90}, {"id": "B", "est_gpu_minutes": 120}]}


def state(a="pending", b="completed", used=700.0, reserved=0.0):
    return {"gpu": {"total": 1800.0, "used": used, "reserved": reserved}, "tasks": {"A": {"status": a}, "B": {"status": b}}}


def test_a_waiting_pilot_holds_the_loop_back():
    hold, why = opf.hold_back(CONTROL, state(), QUEUE)
    assert hold and "A" in why


def test_finished_locked_or_disabled_pilots_do_not_hold():
    assert not opf.hold_back(CONTROL, state("completed"), QUEUE)[0]
    assert not opf.hold_back(CONTROL, state("locked"), QUEUE)[0]
    assert not opf.hold_back(CONTROL, state("pending"), {"tasks": [{"id": "A", "disabled": "x", "est_gpu_minutes": 90}]})[0]


def test_the_owner_switch_and_missing_quota_never_hold():
    assert not opf.hold_back({**CONTROL, "own_pilots_first": False}, state(), QUEUE)[0]
    assert not opf.hold_back(CONTROL, {"gpu": {}, "tasks": {}}, QUEUE)[0]


def test_the_need_of_the_waiting_pilot_against_the_free_minutes_decides_at_the_boundary():
    # pilot A needs 90 minutes: free 89, 90 and 91 minutes
    assert not opf.hold_back(CONTROL, state(used=1800 - 89), QUEUE)[0]
    assert opf.hold_back(CONTROL, state(used=1800 - 90), QUEUE)[0]
    assert opf.hold_back(CONTROL, state(used=1800 - 91), QUEUE)[0]
    # 07.12.2026: 149.9 minutes were left and a pilot of 90 minutes waited: the loop must be held back (the fixed threshold of 150 let the reserve starve it)
    assert opf.hold_back(CONTROL, state(used=1650.06), QUEUE)[0]


def test_minutes_reserved_for_a_run_that_holds_a_lease_are_not_free():
    assert not opf.hold_back(CONTROL, state(used=1650.0, reserved=61.0), QUEUE)[0]  # 150 - 61 = 89 < 90
    assert opf.hold_back(CONTROL, state(used=1650.0, reserved=60.0), QUEUE)[0]


def test_a_pilot_that_does_not_fit_does_not_hold_but_a_smaller_one_that_fits_does():
    st = state("pending", "pending", used=1800 - 100)  # A (90) fits, B (120) does not
    hold, why = opf.hold_back(CONTROL, st, QUEUE)
    assert hold and "A" in why and "B" not in why


def test_the_train_gate_and_the_collect_scheduler_ask():
    root = Path(__file__).resolve().parents[1]
    assert "own_pilots_first.py" in (root / ".github" / "workflows" / "train.yml").read_text(encoding="utf-8")
    assert "own_pilots_first.py" in (root / "tools" / "collect.py").read_text(encoding="utf-8")
