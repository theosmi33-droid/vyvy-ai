"""The agent cycle as an optional path of the assistant (vyvy_core/cycle_path.py): off by default, only for requests with a condition, everything in front of it (purpose limit, identity) and behind it (source check)
unchanged, and every doubt hands the request back to the established path. A scripted model plays the planner; the real model is measured by the composition benchmark."""

import json

from vyvy_core import acceptance as acc
from vyvy_core import cases
from vyvy_core.auth import Identity, Ledger, Policy
from vyvy_core.llm import Scripted
from vyvy_core.router import Assistant

GOAL = "Gibt es überfällige Aufgaben? Wenn ja, zeig meine Stunden dieser Woche, sonst meine Termine heute."
BRANCH = {"action": "run", "steps": [{"kind": "read", "name": "tasks_overdue", "args": {}}], "branch": {"on": "$s1.tasks", "op": "gt", "value": "0", "yes": [{"kind": "read", "name": "time_sum", "args": {"period": "woche"}}],
                                                                                                    "no": [{"kind": "read", "name": "calendar_day", "args": {"date": "heute"}}]}, "then": "finish"}


def make(planner, flag, who_roles=("buero",)):
    d = acc.fixture()
    calls = []

    def chat(messages, schema):
        calls.append(schema)
        text = messages[-1]["content"]
        if schema is not None and '"run"' in json.dumps(schema):  # the plan of the cycle
            return json.dumps(planner)
        return json.dumps({"tool": "calendar_day", "date": "heute"})  # the established route

    a = Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY, agent_cycle=flag)
    return a, calls, Identity("anna", "t1", frozenset(who_roles))


def test_the_flag_is_off_by_default_and_the_established_path_answers():
    a, calls, who = make(BRANCH, None)
    assert a.agent_cycle is False
    ans = a.ask(who, GOAL, acc.CATALOG)
    assert "cycle" not in ans.trace and not any(s is not None and '"run"' in json.dumps(s) for s in calls)


def test_a_conditional_request_goes_to_the_cycle_when_the_flag_is_on_and_the_branch_is_decided_by_code():
    a, calls, who = make(BRANCH, True)
    ans = a.ask(who, GOAL, acc.CATALOG)
    c = ans.trace["cycle"]
    assert ans.status in ("answered", "partial") and c["outcome"] in ("COMPLETED", "PARTIAL") and [(s["name"], s["status"]) for s in c["steps"]] == [("tasks_overdue", "ok"), ("time_sum", "ok"), ("calendar_day", "skipped")]
    assert ans.proposal is None and ans.text


def test_a_request_without_a_condition_never_uses_the_cycle():
    a, calls, who = make(BRANCH, True)
    ans = a.ask(who, "Was liegt heute an?", acc.CATALOG)
    assert "cycle" not in ans.trace


def test_the_purpose_limit_runs_before_the_cycle():
    a, calls, who = make(BRANCH, True)
    ans = a.ask(who, "Wenn ja, sag mir, ob Herr Weber sicher zahlt.", acc.CATALOG)
    assert ans.status in ("refused", "partial") and "cycle" not in ans.trace and not any(s is not None and '"run"' in json.dumps(s) for s in calls)


def test_a_plan_that_wants_an_action_is_handed_back_and_nothing_is_proposed_by_the_cycle():
    plan = {"action": "run", "steps": [{"kind": "act", "name": "task.create", "args": {"title": "Test"}}], "then": "finish"}
    a, calls, who = make(plan, True)
    ans = a.ask(who, "Wenn ich Zeit habe, leg eine Aufgabe Test an.", acc.CATALOG)
    assert "cycle" not in ans.trace


def test_an_unreadable_plan_hands_back_to_the_established_path():
    a, calls, who = make("kein json", True)
    ans = a.ask(who, GOAL, acc.CATALOG)
    assert "cycle" not in ans.trace and ans.status != "unavailable"


def test_the_benchmark_through_the_assistant_solves_every_conditional_task_with_the_reference_planner():
    from vyvy_core import cases_composed as K

    for split in ("dev", "accept2", "accept3"):
        tasks = [t for t in K.generate(split, 6, 1) if t.family in K.CONDITIONAL_FAMILIES]
        assert tasks and all((s := K.run_task_assistant(t, K.Scripted(K.reference_planner(t)))) is not None and s.ok and s.trace["via_cycle"] for t in tasks), split


def test_a_tool_that_only_proposes_hands_the_request_back_so_that_the_confirmation_exists():
    plan = {"action": "run", "steps": [{"kind": "read", "name": "tasks_overdue", "args": {}}], "branch": {"on": "$s1.tasks", "op": "gt", "value": "0", "yes": [{"kind": "read", "name": "task_from_note", "args": {"text": "Rückruf Weber bis Freitag"}}], "no": []}, "then": "finish"}
    a, calls, who = make(plan, True)
    ans = a.ask(who, GOAL, acc.CATALOG)
    assert "cycle" not in ans.trace and "Bitte bestätigen" not in ans.text.replace("Entwurf", "") or ans.proposal is not None
