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


def run(i, status="completed", conclusion="success", created="2026-12-08T12:05:00Z", wf="quant-office.yml", event="workflow_dispatch", claim="", head="h1"):
    return {"id": i, "workflow": wf, "status": status, "conclusion": conclusion, "createdAt": created, "updatedAt": created, "event": event, "displayTitle": f"Office competence [claim:{claim}]" if claim else "Office competence", "headSha": head}


def cl(state, eid):
    return state["entries"][eid]["claim_id"]


def test_the_claim_comes_first_and_an_entry_is_never_taken_twice():
    state, picked = on.plan(q(e("a"), e("b")), {}, [], clock=lambda: T0)
    assert [p["id"] for p in picked] == ["a", "b"] and state["entries"]["a"]["status"] == "claimed" and state["entries"]["a"]["attempts"] == 1
    state, picked = on.plan(q(e("a"), e("b")), state, [], clock=lambda: T0)
    assert picked == []  # claimed entries wait for their run


def test_a_run_is_assigned_to_the_claim_by_workflow_and_time_then_followers_start_when_it_is_done():
    queue = q(e("a"), e("b", after=["a"]))
    state, picked = on.plan(queue, {}, [], clock=lambda: T0)
    assert [p["id"] for p in picked] == ["a"]
    state, picked = on.plan(queue, state, [run(100, "in_progress", None, claim=cl(state, "a"))], clock=lambda: T0)
    assert state["entries"]["a"]["run_id"] == 100 and state["entries"]["a"]["status"] == "running" and picked == []
    state, picked = on.plan(queue, state, [run(100, claim=cl(state, "a"))], clock=lambda: T0)
    assert state["entries"]["a"]["status"] == "done" and [p["id"] for p in picked] == ["b"]


def test_an_entry_waits_for_a_run_that_is_not_ours_and_a_failed_run_is_retried_only_after_the_backoff_and_within_the_limit():
    queue = q(e("a", after_runs=[555], max_attempts=2))
    state, picked = on.plan(queue, {}, [run(555, "in_progress", None, created="2026-12-08T10:00:00Z")], clock=lambda: T0)
    assert picked == []
    state, picked = on.plan(queue, state, [run(555, created="2026-12-08T10:00:00Z")], clock=lambda: T0)
    assert [p["id"] for p in picked] == ["a"]
    failed = run(101, conclusion="failure", claim=cl(state, "a"))
    state, _ = on.plan(queue, state, [run(555, created="2026-12-08T10:00:00Z"), failed], clock=lambda: T0 + dt.timedelta(minutes=10))
    assert state["entries"]["a"]["status"] == "failed"
    state, picked = on.plan(queue, state, [run(555, created="2026-12-08T10:00:00Z"), failed], clock=lambda: T0 + dt.timedelta(minutes=20))
    assert picked == []  # back-off
    state, picked = on.plan(queue, state, [run(555, created="2026-12-08T10:00:00Z"), failed], clock=lambda: T0 + dt.timedelta(hours=5))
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


def test_runs_of_one_tick_belong_to_the_claim_that_names_them_whatever_the_order_of_creation():
    queue = q(e("zeta"), e("alpha"))
    state, picked = on.plan(queue, {}, [], clock=lambda: T0)
    assert [p["id"] for p in picked] == ["zeta", "alpha"] and cl(state, "zeta") != cl(state, "alpha")
    # the run of alpha was created BEFORE the run of zeta: by time (or by the alphabet) they would be swapped
    state, _ = on.plan(queue, state, [run(10, created="2026-12-08T12:00:01Z", claim=cl(state, "alpha")), run(11, created="2026-12-08T12:00:03Z", claim=cl(state, "zeta"))], clock=lambda: T0)
    assert state["entries"]["zeta"]["run_id"] == 11 and state["entries"]["alpha"]["run_id"] == 10


def test_concurrent_starts_two_claims_of_one_workflow_and_a_run_started_by_hand_are_not_mixed_up():
    queue = q(e("a"), e("b"))
    state, _ = on.plan(queue, {}, [], clock=lambda: T0)
    by_hand = run(5, "in_progress", None, created="2026-12-08T12:00:02Z")  # a person started the same workflow right after the claim
    state, _ = on.plan(queue, state, [by_hand, run(7, "in_progress", None, claim=cl(state, "b")), run(6, "in_progress", None, claim=cl(state, "a"))], clock=lambda: T0)
    assert state["entries"]["a"]["run_id"] == 6 and state["entries"]["b"]["run_id"] == 7  # the hand run belongs to nobody


def test_a_late_result_of_a_given_up_claim_is_attributed_to_its_entry_and_not_to_the_next_attempt():
    queue = q(e("a", max_attempts=2))
    state, _ = on.plan(queue, {}, [], clock=lambda: T0)
    first = cl(state, "a")
    state, picked = on.plan(queue, state, [], clock=lambda: T0 + dt.timedelta(minutes=40))  # no run found for 30 minutes: the lease is retired
    assert state["entries"]["a"]["retired_claims"] == [first] and state["entries"]["a"]["status"] == "claimed"  # retired and claimed again in the same tick
    assert [p["id"] for p in picked] == ["a"] and cl(state, "a") != first and state["entries"]["a"]["attempts"] == 2
    late = run(77, claim=first, created="2026-12-08T12:50:00Z")  # the first dispatch arrives late and finishes
    state, picked = on.plan(queue, state, [late], clock=lambda: T0 + dt.timedelta(hours=1))
    assert state["entries"]["a"]["status"] == "done" and state["entries"]["a"]["run_id"] == 77 and "spätes Ergebnis" in state["entries"]["a"]["note"] and state["entries"]["a"]["late_runs"] == {"77": "success"}
    assert picked == []


def test_a_restart_between_ticks_changes_nothing_the_state_file_is_the_whole_memory():
    import json

    queue = q(e("a"), e("b", after=["a"]))
    state, _ = on.plan(queue, {}, [], clock=lambda: T0)
    state = json.loads(json.dumps(state))  # written to the file, read by a new process
    state, first = on.plan(queue, state, [run(1, claim=cl(state, "a"))], clock=lambda: T0)
    state = json.loads(json.dumps(state))
    state, again = on.plan(queue, state, [run(1, claim=cl(state, "a"))], clock=lambda: T0)
    assert state["entries"]["a"]["status"] == "done" and [p["id"] for p in first] == ["b"] and again == [] and state["entries"]["a"]["attempts"] == 1 and state["entries"]["b"]["attempts"] == 1


def test_the_claim_carries_task_lease_commit_and_configuration_and_a_changed_main_is_noted():
    queue = q(e("a", inputs={"cases_suite": "human", "cases_seed": "1"}), e("b", inputs={"cases_suite": "clean", "cases_seed": "1"}))
    state, picked = on.plan(queue, {}, [], clock=lambda: T0, head="c0ffee")
    a = state["entries"]["a"]
    assert a["commit"] == "c0ffee" and a["config_id"] == on.config_id({"cases_suite": "human", "cases_seed": "1"}) and a["config_id"] != state["entries"]["b"]["config_id"]
    assert picked[0]["claim_id"] == a["claim_id"] and a["claim_id"].startswith("a.1.") and a["claimed_at"]
    state, _ = on.plan(queue, state, [run(3, "in_progress", None, claim=a["claim_id"], head="d1ce5")], clock=lambda: T0)
    assert state["entries"]["a"]["run_commit"] == "d1ce5" and "main wechselte" in state["entries"]["a"]["note"]


def test_a_repeated_dispatch_step_does_not_start_a_claim_twice(monkeypatch, tmp_path):
    import json

    started = []
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(json.dumps({"dispatch": [{"id": "a", "workflow": "quant-office.yml", "inputs": {"cases_suite": "human"}, "claim_id": "a.1.deadbeef"}]}), encoding="utf-8")
    monkeypatch.setattr(on.subprocess, "run", lambda cmd, **k: started.append(cmd))
    monkeypatch.setattr(on, "list_runs", lambda: [])
    assert on.main(["dispatch", str(plan_file)]) == 0 and len(started) == 1 and "claim_id=a.1.deadbeef" in started[0]
    monkeypatch.setattr(on, "list_runs", lambda: [run(9, "in_progress", None, claim="a.1.deadbeef")])
    assert on.main(["dispatch", str(plan_file)]) == 0 and len(started) == 1  # the second step finds the run of that claim: nothing is started


def test_the_queue_cannot_name_a_claim_and_a_bad_claim_id_is_not_dispatched(tmp_path):
    import json

    assert on.validate_entry({"id": "x", "workflow": "quant-office.yml", "inputs": {"claim_id": "evil"}})
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(json.dumps({"dispatch": [{"id": "a", "workflow": "quant-office.yml", "inputs": {}, "claim_id": "x; rm"}]}), encoding="utf-8")
    assert on.main(["dispatch", str(plan_file)]) == 2


def test_a_claim_without_a_run_after_thirty_minutes_is_an_orphan_and_is_retried():
    queue = q(e("a", max_attempts=3))
    state, _ = on.plan(queue, {}, [], clock=lambda: T0)
    state, picked = on.plan(queue, state, [], clock=lambda: T0 + dt.timedelta(minutes=10))
    assert picked == [] and state["entries"]["a"]["status"] == "claimed"  # not yet
    state, picked = on.plan(queue, state, [], clock=lambda: T0 + dt.timedelta(minutes=31))
    assert [p["id"] for p in picked] == ["a"] and state["entries"]["a"]["attempts"] == 2


def test_the_product_check_is_dispatched_by_the_same_lane_with_claims_and_only_its_measurement_inputs():
    """Produktspur ohne offene Session (Auftrag 15.12.2026): der Produktcheck läuft über dieselbe Warteschlange (Anspruch vor dem Start, Abhängigkeit, Wiederholung, Obergrenze), nicht über eine neue Steuerung."""
    ok = {"id": "accept-edge", "workflow": "product-check.yml", "inputs": {"soak_minutes": "120", "suites": "human:5:3,human:6:3", "extra_flag": "-ub 128"}}
    assert on.validate_entry(ok) == []
    for bad in ({"engine_env": "VYVY_X=1"}, {"runtime_repo": "a/b"}, {"claim_id": "x"}, {"extra_flag": "--cache-ram 64; id"}, {"soak_minutes": "1200"}, {"profile": "other/main/x"}):
        assert on.validate_entry({**ok, "inputs": bad}), bad
    wf = (on.ROOT / ".github" / "workflows" / "product-check.yml").read_text(encoding="utf-8")
    assert "claim_id:" in wf and "[claim:" in wf.split("jobs:")[0]  # the lane attributes a run to its claim by the run name
    nxt = (on.ROOT / ".github" / "workflows" / "office-next.yml").read_text(encoding="utf-8")
    assert "Product start path with a real model" in nxt.split("types:")[0]


def test_the_numbers_of_a_finished_product_check_are_recorded_once_in_the_state_file():
    """Ergebnisse automatisch erfassen (16.12.2026): ein beendeter Produktcheck bekommt seine Kennzahlen im Zustand der Büro-Spur, ein Lauf ohne Artefakt einmal den Vermerk „fehlt“; andere Arbeitsabläufe und laufende Einträge bleiben unberührt."""
    rep = {"verified": True, "profile": "edge-4gb/main/x", "steps": [{"step": "a", "ok": True}, {"step": "b" * 100, "ok": False}], "ai_total_mb": 2800, "budget_mb": 4000, "clean_suite": {"ok": 30, "of": 30},
           "soak": {"minutes": 120, "requests": 1800, "critical": 0, "regressions": 0, "pss_peak_mb": 2900, "extra": 1}, "suites": {"human-14": {"cases": 57, "ok": 55, "critical": 0, "failed": []}}}
    state = {"entries": {"a": {"workflow": "product-check.yml", "status": "done", "run_id": 11},
                         "b": {"workflow": "product-check.yml", "status": "failed", "run_id": 12},
                         "c": {"workflow": "product-check.yml", "status": "running", "run_id": 13},
                         "d": {"workflow": "quant-office.yml", "status": "done", "run_id": 14},
                         "e": {"workflow": "product-check.yml", "status": "done", "run_id": 15, "result": {"verified": True}}}}
    calls = []

    def fetch(run_id):
        calls.append(run_id)
        return rep if run_id == 11 else None

    assert on.collect(state, fetch) == ["a", "b"] and calls == [11, 12]
    r = state["entries"]["a"]["result"]
    assert r["verified"] is True and r["reserve_mb"] == 1200 and r["clean"] == "30/30" and r["soak"]["requests"] == 1800 and "extra" not in r["soak"]
    assert r["suites"] == {"human-14": "55/57 kritisch 0"} and len(r["steps_failed"][0]) == 70
    assert state["entries"]["b"]["result"] == {"artifact": "fehlt"} and "result" not in state["entries"]["c"] and "result" not in state["entries"]["d"]
    assert on.collect(state, fetch) == [] and calls == [11, 12]
