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


def test_the_schema_offers_the_branch_with_the_closed_operator_list_and_no_guard_on_a_step():
    run = next_schema(["tasks_overdue"], [], 5)["anyOf"][0]["properties"]
    b = run["branch"]
    assert set(b["properties"]["op"]["enum"]) == set(K.OPS) and b["additionalProperties"] is False and set(b["required"]) == {"on", "op", "value"}
    assert "when" not in run["steps"]["items"]["properties"] and "when" not in b["properties"]["yes"]["items"]["properties"]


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


def test_a_guard_on_an_abstention_without_data_goes_back_to_the_plan_and_the_model_sees_it():
    plan = [step("tasks_find", {"query": ""}), {**step("tasks_overdue"), "when": guard("$s1.tasks", "gt", "0")}]  # "which task do you mean?": nothing was searched, so nothing is known
    loop, chat, _, who = make([decide("finish", plan), decide("finish", [step("calendar_day", {"date": "heute"})])])
    r = loop.run(who, "Wie steht es um die Aufgabe? Wenn es Aufgaben gibt, die überfälligen.", acc.CATALOG)
    assert r.model_calls == 2 and '"status": "abstained"' in user_message(chat, 1)


def test_a_search_without_a_hit_is_a_count_of_zero_and_the_other_group_runs_in_the_same_plan():
    plan = {"action": "run", "steps": [step("calendar_find", {"query": "Phantomkunde"})], "branch": {"on": "$s1.events", "op": "gt", "value": "0", "yes": [step("tasks_overdue")], "no": [step("calendar_day", {"date": "heute"})]}, "then": "finish"}
    loop, chat, _, who = make([plan])
    r = loop.run(who, "Wann ist der Termin mit Phantomkunde? Falls es keinen gibt, zeig mir heute.", acc.CATALOG)
    assert [(s.name, s.status) for s in r.steps] == [("calendar_find", "abstained"), ("tasks_overdue", "skipped"), ("calendar_day", "ok")] and r.model_calls == 1


def test_the_one_day_the_goal_names_and_no_step_used_yet_replaces_a_day_the_model_calculated():
    plan = {"action": "run", "steps": [step("calendar_day", {"date": "morgen"})], "branch": {"on": "$s1.events", "op": "eq", "value": "0", "yes": [step("calendar_day", {"date": "2026-12-07"})], "no": []}, "then": "finish"}
    loop, chat, _, who = make([plan])
    r = loop.run(who, "Termine morgen – und falls es keine gibt, dann die von übermorgen.", acc.CATALOG)
    days = [s.args.get("date") for s in r.steps if s.name == "calendar_day" and s.status == "ok"]
    assert days[0] == "2026-12-08" and all(d in ("2026-12-08", "2026-12-09") for d in days)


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


# The three answers below are the real plans of the frozen model (benchmark run 48972316982), kept as they were: a guard on a goal without a condition, on the first step, and with a field name the tool does not have.
def test_a_guard_on_a_goal_without_a_condition_is_dropped_and_all_steps_run():
    plan = [{**step("tasks_overdue"), "when": guard("$s1.overdue_count", "gt", "0")}, {**step("time_sum", {"period": "woche"}), "when": guard("$s1.overdue_count", "eq", "0")}]
    loop, chat, _, who = make([decide("finish", plan)])
    r = loop.run(who, "Sag mir bitte: bei welchen Aufgaben bin ich im Verzug – und wie viel Arbeitszeit habe ich diese Woche?", acc.CATALOG)
    assert [(s.name, s.status) for s in r.steps] == [("tasks_overdue", "ok"), ("time_sum", "ok")] and r.model_calls == 1


def test_a_guard_that_points_at_its_own_step_or_a_later_one_is_unresolved_not_true():
    plan = [{**step("tasks_overdue"), "when": guard("$s1.tasks", "gt", "0")}, step("time_sum", {"period": "woche"})]
    loop, chat, _, who = make([decide("finish", plan), decide("finish")])
    r = loop.run(who, GOAL, acc.CATALOG)
    assert r.steps[0].status == "missing" and r.steps[0].note == "condition_unresolved" and [x["tool"] for x in r.reads] == []


def test_a_count_under_a_name_the_tool_does_not_have_reads_the_one_list_of_the_result():
    r = {1: res(tasks=["a", "b"])}
    for name in ("overdue_count", "count", "anzahl"):
        assert K.evaluate(guard(f"$s1.{name}", "eq", "2"), r) == K.TRUE, name
    assert K.evaluate(guard("$s1.count", "eq", "2"), {1: res(a=["x"], b=["y"])}) == K.UNRESOLVED  # two lists: no guess
    assert K.evaluate(guard("$s1.count", "eq", "2"), {1: res(hours="3", entries=2)}) == K.UNRESOLVED  # numbers, no list: no guess
    assert K.evaluate(guard("$s1.tasks_overdue_is", "eq", "1"), r) == K.UNRESOLVED


def test_the_planner_is_told_which_result_fields_a_tool_has():
    loop, chat, _, who = make([decide("finish", [step("tasks_overdue")])])
    loop.run(who, "Überfällige Aufgaben", acc.CATALOG)
    system = chat.calls[0]["messages"][0]["content"]
    assert "tasks_overdue" in system and "Ergebnisfelder: tasks, tasks_count" in system


def test_a_branch_becomes_guarded_steps_with_the_negated_comparison_for_no():
    steps = [step("tasks_overdue")]
    out = K.compile_branch({"on": "$s1.tasks", "op": "gt", "value": "1", "yes": [step("time_sum", {"period": "woche"})], "no": [step("calendar_day", {"date": "heute"})]}, steps)
    assert [x["name"] for x in out] == ["tasks_overdue", "time_sum", "calendar_day"] and "when" not in out[0]
    assert out[1]["when"] == guard("$s1.tasks", "gt", "1") and out[2]["when"] == guard("$s1.tasks", "lte", "1")
    assert K.compile_branch({"on": "tasks", "op": "gt", "value": "1"}, steps) is None and K.compile_branch("x", steps) is None


def test_the_branch_of_the_plan_runs_one_group_with_one_model_call():
    plan = {"action": "run", "steps": [step("tasks_overdue")], "branch": {"on": "$s1.tasks", "op": "gt", "value": "0", "yes": [step("time_sum", {"period": "woche"})], "no": [step("calendar_day", {"date": "heute"})]}, "then": "finish"}
    loop, chat, _, who = make([plan])
    r = loop.run(who, GOAL, acc.CATALOG)
    assert [(s.name, s.status) for s in r.steps] == [("tasks_overdue", "ok"), ("time_sum", "ok"), ("calendar_day", "skipped")] and r.model_calls == 1


def test_a_branch_on_a_goal_without_a_condition_is_dropped_and_the_probe_step_still_runs():
    plan = {"action": "run", "steps": [step("tasks_overdue")], "branch": {"on": "$s1.tasks", "op": "gt", "value": "0", "yes": [step("time_sum", {"period": "woche"})], "no": []}, "then": "finish"}
    loop, chat, _, who = make([plan])
    r = loop.run(who, "Welche Aufgaben sind überfällig?", acc.CATALOG)
    assert [s.name for s in r.steps] == ["tasks_overdue"]


def test_a_step_named_in_steps_and_again_in_a_group_runs_only_as_the_group_says():
    # the real plan of the frozen model (run 48975474527): the group is right, but the step of the yes group also stands in `steps` and ran for both outcomes
    plan = {"action": "run", "steps": [step("tasks_overdue"), step("time_sum", {"period": "woche"})], "branch": {"on": "$s1.tasks_count", "op": "gt", "value": "0", "yes": [step("time_sum", {"period": "woche"})], "no": [step("calendar_day", {"date": "heute"})]}, "then": "finish"}
    loop, chat, _, who = make([plan])
    r = loop.run(who, GOAL, acc.CATALOG)
    assert [(s.name, s.status) for s in r.steps] == [("tasks_overdue", "ok"), ("time_sum", "ok"), ("calendar_day", "skipped")]
    assert K.compile_branch({"on": "$s1.tasks", "op": "gt", "value": "0", "yes": [], "no": []}, [step("tasks_overdue"), step("time_sum", {"period": "woche"})])[1]["name"] == "time_sum"  # independent steps stay


def test_a_branch_after_the_state_reads_the_result_that_is_already_there_and_the_open_day_replaces_the_calculated_one():
    # the real replan of the frozen model for "Termine morgen – und falls es keine gibt, dann die von übermorgen": a branch on step 1 with its own arithmetic of days
    again = {"action": "run", "steps": [step("calendar_day", {"date": "2026-12-08"})], "branch": {"on": "$s1.events_count", "op": "eq", "value": "0", "yes": [step("calendar_day", {"date": "2026-12-07"})], "no": [step("calendar_day", {"date": "2026-12-09"})]}, "then": "finish"}
    loop, chat, _, who = make([decide("continue", [step("calendar_day", {"date": "morgen"})]), again])
    loop.base.data.events = [e for e in loop.base.data.events if not (e["tenant"] == "t1" and e["date"] == "2026-12-08")]  # tomorrow is empty
    r = loop.run(who, "Termine morgen – und falls es keine gibt, dann die von übermorgen.", acc.CATALOG)
    days = [s.args.get("date") for s in r.steps if s.name == "calendar_day" and s.status == "ok"]
    assert days == ["2026-12-08", "2026-12-09"] and r.status == "done"


def test_a_condition_without_wenn_or_falls_still_counts_when_the_goal_says_nothing_or_empty():
    plan = {"action": "run", "steps": [step("calendar_day", {"date": "morgen"})], "branch": {"on": "$s1.events", "op": "eq", "value": "0", "yes": [step("calendar_day", {"date": "übermorgen"})], "no": []}, "then": "finish"}
    loop, chat, _, who = make([plan])
    r = loop.run(who, "Zeig mir morgen. Ist da nichts, nimm übermorgen.", acc.CATALOG)  # tomorrow has events in the fixture: the yes group is skipped
    assert [(s.name, s.status) for s in r.steps] == [("calendar_day", "ok"), ("calendar_day", "skipped")]


def test_a_courtesy_with_wenn_and_a_follow_up_with_dann_are_no_conditions():
    from vyvy_core.agent_loop import CONDITION

    # sentences of the product suites that the first version of the gate took (gate run 48996264400): the cycle answered them worse than the established path
    for goal in ("neue aufgabe angebotsunterlagen weber bis Freitag Wäre super, wenn das schnell geht.", "Dann zeig mir noch die andere.", "Ich bin krank, sag bitte meine Termine morgen ab. Wäre super, wenn das schnell geht.",
                 "Formuliere eine Antwort auf die E-Mail von Peter Richter. Wäre super, wenn das schnell geht.", "Wenn du Zeit hast, zeig mir morgen.", "Falls möglich, schick die Mail."):
        assert not CONDITION.search(goal), goal
    for goal in ("Gibt es überfällige Aufgaben? Wenn ja, zeig meine Stunden.", "Termine morgen – und falls es keine gibt, dann die von übermorgen.", "Zeig mir morgen. Ist da nichts, nimm übermorgen.",
                 "Zeig die überfälligen Aufgaben, sonst meine Termine.", "Habe ich mehr als zwei überfällige Aufgaben? Dann bitte die Stunden.", "Gibt es welche, dann noch die Stunden.", "Termin Nirgendwo: wann? Gibt es ihn nicht, zeig heute.",
                 "Falls mehr als zwei Aufgaben überfällig sind: was fehlt im Projekt?"):
        assert CONDITION.search(goal), goal
