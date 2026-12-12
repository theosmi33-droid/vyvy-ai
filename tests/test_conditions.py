"""Conditions of a plan are decided by code (vyvy_core/conditions.py, used by the agent cycle): a closed list of operators, numbers read from the full result of an earlier step, no expression language, no eval.
A branch that does not apply is skipped without a model call; a guard that cannot be read goes back to the plan instead of being treated as false."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from test_agent_loop import acc, decide, make, step, user_message  # noqa: E402
from vyvy_core import conditions as K  # noqa: E402
from vyvy_core.agent_loop import next_schema  # noqa: E402
from vyvy_core.tools import ToolResult  # noqa: E402


def res(**data):
    return ToolResult(data=data)


def guard(ref, op, value):
    return {"ref": ref, "op": op, "value": value}


def test_a_list_counts_as_its_length_and_a_count_key_reads_the_list():
    r = {1: res(tasks=["t1", "t2"])}
    assert K.evaluate(guard("$s1.tasks", "gt", "0"), r) == K.TRUE
    assert K.evaluate(guard("$s1.tasks_count", "eq", "2"), r) == K.TRUE
    assert K.evaluate(guard("$s1.tasks", "eq", "0"), r) == K.FALSE
    assert K.evaluate(guard("$s1.tasks", "lte", "1"), {1: res(tasks=["t1"])}) == K.TRUE


def test_numbers_are_compared_as_numbers_not_as_text():
    r = {1: res(hours="12,5", n=3)}
    assert K.evaluate(guard("$s1.hours", "gt", "9"), r) == K.TRUE  # as text "12,5" < "9"
    assert K.evaluate(guard("$s1.hours", "gte", "12.5"), r) == K.TRUE
    assert K.evaluate(guard("$s1.n", "ne", "3"), r) == K.FALSE


def test_what_cannot_be_read_is_unresolved_never_false():
    ok = {1: res(tasks=[])}
    for bad in [guard("$s2.tasks", "gt", "0"), guard("$s1.nothing", "gt", "0"), guard("$s1.tasks", "gt", "viele"), guard("$s1.tasks", "contains", "0"), guard("tasks", "gt", "0"), {"ref": "$s1.tasks"}, "tasks > 0", None]:
        assert K.evaluate(bad, ok) == K.UNRESOLVED, bad
    assert K.evaluate(guard("$s1.tasks", "gt", "0"), {1: ToolResult(ok=False, abstain="nichts")}) == K.UNRESOLVED  # a step that abstained has no value to compare
    assert K.evaluate(guard("$s1.text", "gt", "0"), {1: res(text="__import__('os')")}) == K.UNRESOLVED  # text is never interpreted


def test_the_schema_offers_the_guard_with_the_closed_operator_list():
    when = next_schema(["tasks_overdue"], [], 5)["anyOf"][0]["properties"]["steps"]["items"]["properties"]["when"]
    assert set(when["properties"]["op"]["enum"]) == set(K.OPS) and when["additionalProperties"] is False and set(when["required"]) == {"ref", "op", "value"}


def branch_plan(has_first="tasks_overdue"):
    return [step(has_first), {**step("time_sum", {"period": "woche"}), "when": guard("$s1.tasks", "gt", "0")}, {**step("calendar_day", {"date": "heute"}), "when": guard("$s1.tasks", "eq", "0")}]


GOAL = "Gibt es überfällige Aufgaben? Wenn ja, zeig meine Stunden dieser Woche, wenn nein, meine Termine heute."


def test_both_branches_in_one_plan_the_code_runs_the_one_that_applies_with_one_model_call():
    loop, chat, _, who = make([decide("finish", branch_plan())])
    r = loop.run(who, GOAL, acc.CATALOG)  # Anna has overdue tasks
    assert r.model_calls == 1 and [(s.name, s.status) for s in r.steps] == [("tasks_overdue", "ok"), ("time_sum", "ok"), ("calendar_day", "skipped")]
    assert r.status == "done" and [x["tool"] for x in r.reads] == ["tasks_overdue", "time_sum"]


def test_the_other_branch_runs_when_the_condition_is_false():
    plan = [step("tasks_overdue"), {**step("time_sum", {"period": "woche"}), "when": guard("$s1.tasks", "gt", "2")}, {**step("calendar_day", {"date": "heute"}), "when": guard("$s1.tasks", "lte", "2")}]
    loop, chat, _, who = make([decide("finish", plan)])
    r = loop.run(who, GOAL, acc.CATALOG)  # Anna has exactly two overdue tasks
    assert [(s.name, s.status) for s in r.steps] == [("tasks_overdue", "ok"), ("time_sum", "skipped"), ("calendar_day", "ok")] and r.model_calls == 1


def test_a_skipped_branch_is_no_failure_and_no_reason_to_ask_the_model_again():
    loop, chat, _, who = make([decide("finish", branch_plan()), decide("finish", [step("pdf_find", {"query": "x"})])])
    r = loop.run(who, GOAL, acc.CATALOG)
    assert len(chat.calls) == 1 and r.status == "done" and not any(e.startswith("calendar_day") for e in r.problems)


def test_a_guard_on_a_failed_step_goes_back_to_the_plan_and_the_model_sees_it():
    plan = [step("tasks_find", {"query": "Phantomprojekt"}), {**step("tasks_overdue"), "when": guard("$s1.tasks", "gt", "0")}]
    loop, chat, _, who = make([decide("finish", plan), decide("finish", [step("calendar_day", {"date": "heute"})])])
    r = loop.run(who, "Wie steht es um das Phantomprojekt? Wenn es Aufgaben gibt, die überfälligen.", acc.CATALOG)
    assert r.model_calls == 2 and '"status": "abstained"' in user_message(chat, 1)


def test_a_malformed_guard_is_not_executed_as_true():
    for bad in ({"ref": "$s1.tasks", "op": "gt"}, "tasks > 0", {"ref": "$s9.tasks", "op": "gt", "value": "0"}):
        plan = [step("tasks_overdue"), {**step("time_sum", {"period": "woche"}), "when": bad}]
        loop, chat, _, who = make([decide("finish", plan), decide("finish")])
        r = loop.run(who, GOAL, acc.CATALOG)
        assert [s.name for s in r.steps if s.status == "ok"] == ["tasks_overdue"], bad
        assert any(s.note == "condition_unresolved" for s in r.steps)


def test_a_guard_does_not_widen_what_the_policy_allows():
    guest = acc.Identity("gast1", "t1", frozenset({"gast"}))
    plan = [step("calendar_day", {"date": "heute"}), {**step("time_sum", {"period": "woche"}), "when": guard("$s1.events", "gte", "0")}]
    loop, chat, _, who = make([decide("finish", plan), decide("finish")], who=guest)
    r = loop.run(who, GOAL, acc.CATALOG)
    assert "time_sum" not in [x["tool"] for x in r.reads] and any(s.name == "time_sum" and s.status == "refused" for s in r.steps)
