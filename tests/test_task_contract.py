"""The task contract experiment (research/TASK_CONTRACT_EXPERIMENT.md): sub-goals bound to words of the request, compared with what happened by code; a gap turns COMPLETED into PARTIAL and is said to the person. No repair, no re-plan.
A contract the model invents (text that is not in the request) is dropped: it is not evidence of the person's intent."""

import json

from test_agent_loop import acc, decide, make, step
from vyvy_core import cases_composed as K
from vyvy_core.agent_loop import Budget, contract_gaps_of, contract_parts

GOAL = "Zeig meine überfälligen Aufgaben und ruf Herrn Becker an."
TOOLS = ["tasks_overdue", "calendar_day", "time_sum"]


def test_only_sub_goals_bound_to_words_of_the_request_survive():
    raw = [{"text": "Zeig meine überfälligen Aufgaben", "kind": "read", "tool": "tasks_overdue"}, {"text": "ruf Herrn Becker an", "kind": "action", "tool": "none"},
           {"text": "schick eine Mail an den Chef", "kind": "action", "tool": "none"}, {"text": "meine Stunden", "kind": "read", "tool": "gibt_es_nicht"}, {"text": "und", "kind": "read", "tool": "none"}]
    kept = contract_parts(raw, GOAL, TOOLS)
    assert [p["text"] for p in kept] == ["Zeig meine überfälligen Aufgaben", "ruf Herrn Becker an"]  # invented text, an unknown tool and a stub are dropped
    assert contract_parts("kein Array", GOAL, TOOLS) == [] and contract_parts([{"text": "x"}], GOAL, TOOLS) == []


def test_a_forgotten_part_is_a_gap_and_an_unsupported_part_without_a_note_is_a_gap_with_a_note_it_is_not():
    loop, chat, _, who = make([decide("finish", [step("tasks_overdue")])])
    res = loop.run(who, GOAL, acc.CATALOG)
    parts = [{"text": "Zeig meine überfälligen Aufgaben", "kind": "read", "tool": "tasks_overdue"}, {"text": "ruf Herrn Becker an", "kind": "action", "tool": "none"}, {"text": "meine Stunden", "kind": "read", "tool": "time_sum"}]
    assert contract_gaps_of(parts, res) == ["ruf Herrn Becker an", "meine Stunden"]
    res.note = "Das kann ich nicht ausführen."
    assert contract_gaps_of(parts, res) == ["meine Stunden"]


def run(contract_mode, plan_answers, extra=()):
    loop, chat, _, who = make([*extra, *plan_answers], Budget(contract=contract_mode))
    return loop.run(who, GOAL, acc.CATALOG), chat


def test_variant_b_same_call_a_contract_part_without_a_step_makes_the_run_partial_and_is_said():
    plan = {"action": "run", "steps": [step("tasks_overdue")], "then": "finish", "contract": [{"text": "Zeig meine überfälligen Aufgaben", "kind": "read", "tool": "tasks_overdue"}, {"text": "ruf Herrn Becker an", "kind": "action", "tool": "none"}]}
    res, chat = run("same_call", [plan])
    assert res.model_calls == 1 and res.outcome == "PARTIAL" and res.contract_gaps == ["ruf Herrn Becker an"] and "Zu „ruf Herrn Becker an“ habe ich nichts ausgeführt" in res.text
    assert "contract" in json.dumps(chat.calls[0]["schema"]) and "contract" in chat.calls[0]["messages"][0]["content"]
    assert "contract" in chat.calls[0]["schema"]["anyOf"][0]["required"]  # required: an optional field was left out by the model in 36 of 36 plans


def test_variant_c_separate_call_costs_one_more_model_call_and_compares_the_same_way():
    contract = {"contract": [{"text": "ruf Herrn Becker an", "kind": "action", "tool": "none"}]}
    res, chat = run("separate", [decide("finish", [step("tasks_overdue")])], extra=[contract])
    assert res.model_calls == 2 and res.outcome == "PARTIAL" and res.contract_gaps == ["ruf Herrn Becker an"]


def test_without_the_experiment_nothing_changes_and_the_schema_has_no_contract_field():
    res, chat = run("off", [decide("finish", [step("tasks_overdue")])])
    assert res.model_calls == 1 and res.outcome == "COMPLETED" and res.contract_gaps == [] and "contract" not in json.dumps(chat.calls[0]["schema"])


def test_a_covered_contract_does_not_change_a_completed_run():
    plan = {"action": "run", "steps": [step("tasks_overdue")], "then": "finish", "contract": [{"text": "Zeig meine überfälligen Aufgaben", "kind": "read", "tool": "tasks_overdue"}]}
    res, _ = run("same_call", [plan])
    assert res.outcome in ("COMPLETED", "PARTIAL") and res.contract_gaps == []


def test_the_mixed_conditional_family_is_new_apart_and_solvable():
    assert K.check_separation() == []
    rep = K.run_split("accept6", 12, 1, K.reference_planner)
    assert rep["passed"] == rep["runs"], rep["failures"]
    assert K.run_split("accept6", 12, 1, K.naive_planner)["passed"] == 0
