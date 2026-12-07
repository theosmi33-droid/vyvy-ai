"""The weekly GPU quota as a decision per task: need, free minutes, a loop reserve that counts only while it can be used, and the boundaries between them."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import cloud_resources as cr  # noqa: E402
import quota_plan as qp  # noqa: E402


def ok(free, need, reserve=700.0, loop_open=True, pilots=False, total=1800.0, reserved=0.0):
    return qp.decide(total=total, used=total - free - reserved, reserved=reserved, need=need, loop_reserve=reserve, loop_open=loop_open, pilots_waiting=pilots)


def test_free_just_below_equal_to_and_above_the_need():
    assert not ok(89.9, 90)["ok"] and ok(90, 90)["ok"] and ok(90.1, 90)["ok"]
    assert ok(90, 90)["remaining_after"] == 0


@pytest.mark.parametrize("free, keeps", [(699.9, 0), (700, 700), (700.1, 700), (150, 0), (0, 0)])
def test_the_loop_reserve_counts_only_while_a_round_of_it_fits(free, keeps):
    assert qp.effective_loop_reserve(free, 700, True, False) == keeps


def test_a_reserve_nobody_can_use_does_not_keep_a_small_run_out():
    d = ok(150, 90)  # 07.12.2026: 149.9 minutes, reserve 700, T-301 needs 90
    assert d["ok"] and d["keep"] == 0 and d["usable"] == 150


def test_a_reserve_that_can_be_used_is_kept_against_a_run_that_would_eat_into_it():
    assert ok(800, 90)["ok"] and ok(800, 90)["keep"] == 700  # 100 usable, 90 needed
    assert not ok(790, 91)["ok"]  # 90 usable, 91 needed
    assert ok(790, 90)["ok"]
    assert ok(800, 150, pilots=True)["ok"] is True  # an own pilot waits: the reserve is not kept (owner order)
    assert ok(800, 150, loop_open=False)["keep"] == 0


def test_minutes_reserved_for_a_leased_run_are_not_free():
    assert ok(150, 90, reserved=61)["free"] == 150 and not qp.decide(total=1800, used=1650, reserved=61, need=90, loop_reserve=0, loop_open=False, pilots_waiting=False)["ok"]
    assert qp.decide(total=1800, used=1650, reserved=60, need=90, loop_reserve=0, loop_open=False, pilots_waiting=False)["ok"]


def test_a_measured_run_replaces_the_estimate_and_adds_its_margin():
    task = {"id": "T-9", "est_gpu_minutes": 90}
    rs = [{"task": "T-9", "measured_at": "2026-12-06T10:00:00Z", "gpu_run": {"telemetry": {"wall_seconds": 6000}}},
          {"task": "T-9", "measured_at": "2026-12-07T10:00:00Z", "gpu_run": {"telemetry": {"wall_seconds": 4656}}},  # the newest one counts
          {"task": "T-8", "measured_at": "2026-12-08T10:00:00Z", "gpu_run": {"telemetry": {"wall_seconds": 60}}}]
    assert qp.measured_minutes("T-9", rs) == pytest.approx(77.6)
    assert qp.need_minutes(task, rs) == pytest.approx(89.2, abs=0.1)
    assert qp.need_minutes(task, []) == 90.0 and qp.measured_minutes("T-9", [{"task": "T-9", "gpu_run": {}}]) is None


def test_the_snapshot_keeps_the_loop_reserve_only_when_it_can_be_used():
    assert cr.snapshot({"total": 1800, "used": 1650}, True, 700)["kaggle"]["free_min"] == 150
    assert cr.snapshot({"total": 1800, "used": 1100}, True, 700)["kaggle"]["free_min"] == 0  # 700 free = the reserve: nothing usable
    assert cr.snapshot({"total": 1800, "used": 1099}, True, 700)["kaggle"]["free_min"] == 1
    assert cr.snapshot({"total": 1800, "used": 1650}, True, 700, reserved=60)["kaggle"]["free_min"] == 90
    assert cr.snapshot({"total": 1800, "used": 1100}, False, 700)["kaggle"]["free_min"] == 700


def test_the_worker_gate_judges_a_research_task_by_its_own_need():
    import quota_guard as qg

    src = (ROOT / ".github" / "workflows" / "research-gpu.yml").read_text(encoding="utf-8")
    assert 'quota_guard.py --repo "$GITHUB_REPOSITORY" --task "$TASK"' in src
    assert "--task" in (ROOT / "tools" / "quota_guard.py").read_text(encoding="utf-8") and hasattr(qg, "main")
