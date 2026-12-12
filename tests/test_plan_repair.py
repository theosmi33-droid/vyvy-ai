"""The limited repair attempt (EXPERIMENT, off by default): a plan that is unreadable or has a structural defect the code recognises (the same call in both groups of a branch) is handed back to the model ONCE with
the defect named; never for a defect the code cannot see, never twice, never more model calls than the budget allows."""

from test_agent_loop import acc, make, step
from vyvy_core.agent_loop import Budget

GOAL = "Gibt es überfällige Aufgaben? Wenn ja, zeig meine Stunden dieser Woche, sonst meine Termine heute."


def branch(yes, no):
    return {"action": "run", "steps": [step("tasks_overdue")], "branch": {"on": "$s1.tasks", "op": "gt", "value": "0", "yes": yes, "no": no}, "then": "finish"}


DEFECT = branch([step("time_sum", {"period": "woche"}), step("calendar_day", {"date": "heute"})], [step("calendar_day", {"date": "heute"})])  # the no step also stands in yes
FIXED = branch([step("time_sum", {"period": "woche"})], [step("calendar_day", {"date": "heute"})])


def run(decisions, repairs):
    loop, chat, _, who = make(decisions, Budget(max_repairs=repairs))
    return loop.run(who, GOAL, acc.CATALOG), chat


def test_a_defect_the_code_recognises_is_repaired_once_and_the_second_answer_runs():
    r, chat = run([DEFECT, FIXED], 1)
    assert r.model_calls == 2 and [s.name for s in r.steps if s.status == "ok"] == ["tasks_overdue", "time_sum"] and r.repairs == [{"defect": "same_step_in_both_groups", "after": "none"}]
    assert "beiden Gruppen" in chat.calls[1]["messages"][-1]["content"]  # the defect is named, the answer is not given


def test_without_the_experiment_nothing_is_repaired_and_the_plan_runs_as_written():
    r, chat = run([DEFECT, FIXED], 0)
    assert r.model_calls == 1 and r.repairs == [] and any(s.name == "calendar_day" and s.status == "ok" for s in r.steps)


def test_a_second_defective_answer_is_not_repaired_again():
    r, chat = run([DEFECT, DEFECT, FIXED], 1)
    assert r.model_calls == 2 and len(r.repairs) == 1 and r.repairs[0]["after"] == "same_step_in_both_groups"


def test_an_unreadable_plan_is_repaired_once():
    r, chat = run(["kein json", FIXED], 1)
    assert r.model_calls == 2 and r.repairs == [{"defect": "plan_unreadable", "after": "none"}] and r.status == "done"


def test_the_repair_never_exceeds_the_model_call_budget():
    loop, chat, _, who = make(["kein json", "wieder nichts"], Budget(max_repairs=1, max_model_calls=1))
    r = loop.run(who, GOAL, acc.CATALOG)
    assert r.model_calls == 1 and r.repairs == []
