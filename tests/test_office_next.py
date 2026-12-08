"""Office-Spur des Heartbeats (tools/office_next.py): Auswahl, Anspruch vor dem Start, Zuordnung des Laufs, Wiederholung, Sicherheit der Eingaben."""

import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import office_next as on  # noqa: E402

T0 = dt.datetime(2026, 12, 8, 12, 0, tzinfo=dt.timezone.utc)


def q(*entries, **kw):
    return {"max_parallel": kw.get("max_parallel", 4), "entries": list(entries)}


def e(i, after=(), after_runs=(), wf="quant-office.yml", inputs=None, max_attempts=1):
    return {"id": i, "workflow": wf, "inputs": inputs if inputs is not None else {"cases_suite": "human", "cases_seed": "1"}, "after": list(after), "after_runs": list(after_runs), "max_attempts": max_attempts}


def run(i, status="completed", conclusion="success", created="2026-12-08T12:05:00Z", wf="quant-office.yml", event="workflow_dispatch"):
    return {"id": i, "workflow": wf, "status": status, "conclusion": conclusion, "createdAt": created, "updatedAt": created, "event": event}


def test_the_claim_comes_first_and_an_entry_is_never_taken_twice():
    state, picked = on.plan(q(e("a"), e("b")), {}, [], clock=lambda: T0)
    assert [p["id"] for p in picked] == ["a", "b"] and state["entries"]["a"]["status"] == "claimed" and state["entries"]["a"]["attempts"] == 1
    state, picked = on.plan(q(e("a"), e("b")), state, [], clock=lambda: T0)
    assert picked == []  # claimed entries wait for their run


def test_a_run_is_assigned_to_the_claim_by_workflow_and_time_then_followers_start_when_it_is_done():
    queue = q(e("a"), e("b", after=["a"]))
    state, picked = on.plan(queue, {}, [], clock=lambda: T0)
    assert [p["id"] for p in picked] == ["a"]
    state, picked = on.plan(queue, state, [run(100, "in_progress", None)], clock=lambda: T0)
    assert state["entries"]["a"]["run_id"] == 100 and state["entries"]["a"]["status"] == "running" and picked == []
    state, picked = on.plan(queue, state, [run(100)], clock=lambda: T0)
    assert state["entries"]["a"]["status"] == "done" and [p["id"] for p in picked] == ["b"]


def test_an_entry_waits_for_a_run_that_is_not_ours_and_a_failed_run_is_retried_only_after_the_backoff_and_within_the_limit():
    queue = q(e("a", after_runs=[555], max_attempts=2))
    state, picked = on.plan(queue, {}, [run(555, "in_progress", None, created="2026-12-08T10:00:00Z")], clock=lambda: T0)
    assert picked == []
    state, picked = on.plan(queue, state, [run(555, created="2026-12-08T10:00:00Z")], clock=lambda: T0)
    assert [p["id"] for p in picked] == ["a"]
    state, _ = on.plan(queue, state, [run(555, created="2026-12-08T10:00:00Z"), run(101, conclusion="failure")], clock=lambda: T0 + dt.timedelta(minutes=10))
    assert state["entries"]["a"]["status"] == "failed"
    state, picked = on.plan(queue, state, [run(555, created="2026-12-08T10:00:00Z"), run(101, conclusion="failure")], clock=lambda: T0 + dt.timedelta(minutes=20))
    assert picked == []  # back-off
    state, picked = on.plan(queue, state, [run(555, created="2026-12-08T10:00:00Z"), run(101, conclusion="failure")], clock=lambda: T0 + dt.timedelta(hours=5))
    assert [p["id"] for p in picked] == ["a"] and state["entries"]["a"]["attempts"] == 2
    state["entries"]["a"].update(status="failed", finished_at="2026-12-08T20:00:00Z")
    _, picked = on.plan(queue, state, [run(555, created="2026-12-08T10:00:00Z")], clock=lambda: T0 + dt.timedelta(hours=20))
    assert picked == []  # the limit of attempts is reached: no endless repetition


def test_at_most_max_parallel_runs_of_the_lane_are_active():
    queue = q(e("a"), e("b"), e("c"), max_parallel=2)
    state, picked = on.plan(queue, {}, [], clock=lambda: T0)
    assert [p["id"] for p in picked] == ["a", "b"]


@pytest.mark.parametrize("entry", [
    {"id": "x1", "workflow": "release.yml", "inputs": {}},
    {"id": "x2", "workflow": "quant-office.yml", "inputs": {"cases_suite": "human; rm -rf /"}},
    {"id": "x3", "workflow": "quant-office.yml", "inputs": {"unknown": "1"}},
    {"id": "x4", "workflow": "quant-office.yml", "inputs": {"files": "[\"../../etc/passwd\"]"}},
    {"id": "x5", "workflow": "model-compare.yml", "inputs": {"flags": "$(curl evil)"}},
])
def test_only_allowed_workflows_and_inputs_that_match_their_pattern_are_dispatched(entry):
    assert on.validate_entry(entry)
    with pytest.raises(ValueError):
        on.plan({"entries": [entry]}, {}, [], clock=lambda: T0)


def test_the_committed_queue_is_valid():
    import json

    assert on.validate(json.loads(on.QUEUE.read_text(encoding="utf-8"))) == []


def test_runs_of_one_tick_are_assigned_in_queue_order_not_in_alphabetical_order():
    queue = q(e("zeta"), e("alpha"))  # queue order: zeta first, although alpha sorts first
    state, picked = on.plan(queue, {}, [], clock=lambda: T0)
    assert [p["id"] for p in picked] == ["zeta", "alpha"]
    state, _ = on.plan(queue, state, [run(11, created="2026-12-08T12:00:03Z"), run(10, created="2026-12-08T12:00:01Z")], clock=lambda: T0)
    assert state["entries"]["zeta"]["run_id"] == 10 and state["entries"]["alpha"]["run_id"] == 11
