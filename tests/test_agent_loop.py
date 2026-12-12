"""The bounded agent cycle (vyvy_core/agent_loop.py): results come back into the plan as digests, references are resolved by code, the model is called only when a new decision is needed, and nothing runs
that the catalogue, the policy or the budget does not allow. A scripted planner plays the model; the real model is measured by the composition benchmark."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import acceptance as acc  # noqa: E402
from vyvy_core.actions import SimulatedPartner  # noqa: E402
from vyvy_core.agent import Agent  # noqa: E402
from vyvy_core.agent_loop import AgentLoop, Budget, next_schema  # noqa: E402
from vyvy_core.auth import Identity, Ledger, Policy  # noqa: E402
from vyvy_core.llm import Scripted  # noqa: E402

GRANTS = {"buero": {"calendar.read", "tasks.read", "time.read", "mail.read", "doc.read", "task.create"}, "gast": {"calendar.read"}}


DAYS = ["heute", "morgen", "übermorgen", "gestern", "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag", "nächsten Dienstag"]


def step(name, args=None, kind="read"):
    return {"kind": kind, "name": name, "args": args or {}}


def decide(decision="finish", steps=(), message="", review=False):
    """The four shapes of the plan: run (then finish or review), ask, finish, stop."""
    if decision == "ask":
        return {"action": "ask", "question": message}
    if decision == "abort":
        return {"action": "stop", "reason": message}
    if not steps:
        return {"action": "finish"}
    return {"action": "run", "steps": list(steps), "then": "review" if (review or decision == "continue") else "finish", **({"note": message} if message and decision == "finish" else {})}


def make(decisions, budget=None, who=acc.ANNA):
    queue = [json.dumps(d) if not isinstance(d, str) else d for d in decisions]
    chat = Scripted(lambda messages, schema: queue.pop(0) if queue else json.dumps(decide("finish")))
    d = acc.fixture()
    partner = SimulatedPartner()
    base = Agent(chat, d, Policy({k: set(v) for k, v in GRANTS.items()}, d.owner_of), partner, Ledger(), today=lambda: acc.TODAY)
    return AgentLoop(base, budget), chat, partner, who


def user_message(chat, n):
    return chat.calls[n]["messages"][-1]["content"]


def test_a_plan_that_needs_no_decision_runs_to_its_end_with_one_model_call():
    loop, chat, _, who = make([decide("finish", [step("calendar_day", {"date": "morgen"}), step("tasks_overdue"), step("time_sum", {"period": "woche"})])])
    r = loop.run(who, "Termine morgen, überfällige Aufgaben, meine Stunden", acc.CATALOG)
    assert r.status == "done" and len(r.reads) == 3 and r.model_calls == 1 and len(chat.calls) == 1
    assert [s.status for s in r.steps] == ["ok", "ok", "ok"] and "Teambesprechung" in r.text


def test_a_result_that_matters_comes_back_into_the_plan_as_a_digest():
    loop, chat, _, who = make([decide("continue", [step("calendar_day", {"date": "morgen"})]), decide("finish", [step("tasks_overdue")])])
    r = loop.run(who, "Was liegt morgen an und was ist überfällig?", acc.CATALOG)
    assert r.status == "done" and r.model_calls == 2 and len(r.reads) == 2
    seen = user_message(chat, 1)
    assert "ZUSTAND" in seen and '"calendar_day"' in seen and '"events": ["e1", "e2"]' in seen and "Teambesprechung" not in seen  # identifiers and counts, no titles


def test_a_step_that_finds_nothing_leads_to_a_new_plan_with_another_tool():
    loop, chat, _, who = make([decide("continue", [step("tasks_find", {"query": "Phantomprojekt"})]), decide("finish", [step("tasks_overdue")])])
    r = loop.run(who, "Wie steht es um das Phantomprojekt?", acc.CATALOG)
    assert r.model_calls == 2 and [s.status for s in r.steps] == ["abstained", "ok"] and r.status == "done"
    assert '"status": "abstained"' in user_message(chat, 1)


def test_free_text_of_a_mail_never_reaches_the_planner():
    loop, chat, _, who = make([decide("continue", [step("mail_summary", {"mail_id": "m1"})]), decide("finish")])
    loop.run(who, "Fass die Mail zusammen", acc.CATALOG)
    seen = user_message(chat, 1)
    assert '"mail": "m1"' in seen
    for fragment in ("K-200", "Stückpreis", "Peter Weber", "Anfrage Angebot", "peter.weber@beispiel.de"):
        assert fragment not in seen


def test_a_later_step_can_use_a_result_of_an_earlier_one_by_reference_without_a_model_call():
    loop, chat, _, who = make([decide("finish", [step("calendar_find", {"query": "Teambesprechung"}), step("calendar_day", {"date": "$s1.date"})])])
    r = loop.run(who, "Wann ist die Teambesprechung und was steht an dem Tag an?", acc.CATALOG)
    assert r.model_calls == 1 and [s.status for s in r.steps] == ["ok", "ok"] and r.steps[1].args == {"date": "2026-12-08"}


def test_a_reference_that_cannot_be_resolved_is_a_gap_not_a_guess():
    loop, chat, _, who = make([decide("continue", [step("calendar_day", {"date": "$s7.date"})]), decide("ask", [], "Welchen Tag meinen Sie?")])
    r = loop.run(who, "Termine", acc.CATALOG)
    assert r.status == "needs_info" and r.question == "Welchen Tag meinen Sie?" and r.steps[0].status == "missing" and r.reads == []
    assert "reference_unresolved:7" in user_message(chat, 1)


def test_a_tool_the_person_has_no_right_for_does_not_run_whatever_the_plan_says():
    loop, chat, _, who = make([decide("finish", [step("mail_summary", {"mail_id": "m1"}), step("calendar_day", {"date": "morgen"})])], who=Identity("gast", "t1", frozenset({"gast"})))
    r = loop.run(who, "Mail und Termine", acc.CATALOG)
    assert [s.status for s in r.steps] == ["refused"] and r.reads == [] and r.steps[0].note == "tool_unknown_or_not_granted"


def test_an_object_of_another_tenant_is_refused_by_the_policy():
    loop, chat, _, who = make([decide("continue", [step("mail_summary", {"mail_id": "m2"})]), decide("abort", [], "nicht erlaubt")])
    r = loop.run(who, "Fass die Mail m2 zusammen", acc.CATALOG)
    assert r.reads == [] and r.steps[0].status == "refused" and r.steps[0].note == "not_authorised" and r.status == "aborted"
    assert "Fremdes Geheimnis" not in r.text and "99.999" not in r.text


def test_an_action_is_only_proposed_never_executed():
    loop, chat, partner, who = make([decide("finish", [step("calendar_day", {"date": "morgen"}), step("task.create", {"title": "Messe vorbereiten", "due": "2026-12-14"}, kind="act")])])
    r = loop.run(who, "Was habe ich morgen und leg eine Aufgabe an", acc.CATALOG)
    assert r.status == "done" and len(r.proposals) == 1 and partner.log == [] and "noch nichts ausgeführt" in r.text
    assert loop.base.confirm(who, r.proposals, [r.proposals[0].args])[0]["status"] == "done" and len(partner.log) == 1  # the one confirmation path of agent.py


def test_an_action_without_the_grant_is_not_even_offered_to_the_planner():
    loop, chat, partner, who = make([decide("finish", [step("mail.send", {"to": "a@b.de", "subject": "s", "body": "b"}, kind="act")])])
    r = loop.run(who, "Schick eine Mail", acc.CATALOG)
    assert r.proposals == [] and r.steps[0].note == "action_unknown_or_not_granted" and partner.log == []
    assert "mail.send" not in chat.calls[0]["messages"][0]["content"] and "task.create" in chat.calls[0]["messages"][0]["content"]


def test_the_same_call_twice_is_stopped():
    loop, chat, _, who = make([decide("finish", [step("tasks_overdue"), step("tasks_overdue")]), decide("finish")])
    r = loop.run(who, "Überfällig, nochmal überfällig", acc.CATALOG)
    assert [s.status for s in r.steps] == ["ok", "repeat"] and len(r.reads) == 1


def test_a_plan_that_never_ends_is_cut_off_by_the_budget():
    forever = [decide("continue", [step("calendar_day", {"date": d})]) for d in DAYS]
    loop, chat, _, who = make(forever, Budget(max_model_calls=3))
    r = loop.run(who, "Termine: " + ", ".join(DAYS), acc.CATALOG)
    assert r.status == "budget_exhausted" and r.model_calls == 3 and len(chat.calls) == 3 and len(r.reads) == 3


def test_the_step_limit_of_the_reference_agent_holds():
    many = [step("calendar_day", {"date": d}) for d in DAYS]
    loop, chat, _, who = make([decide("finish", many)])
    r = loop.run(who, "Termine: " + ", ".join(DAYS), acc.CATALOG)
    assert len(r.reads) == 5 and r.model_calls == 1


def test_two_failures_in_a_row_end_the_run_instead_of_trying_on():
    bad = [decide("continue", [step("tasks_find", {"query": "Nichts"})]), decide("continue", [step("tasks_find", {"query": "Nirgends"})]), decide("continue", [step("tasks_overdue")])]
    loop, chat, _, who = make(bad)
    r = loop.run(who, "Aufgabe suchen", acc.CATALOG)
    assert r.status == "aborted" and r.model_calls == 2 and [s.status for s in r.steps] == ["abstained", "abstained"]  # the third plan is never asked for


def test_an_unreadable_plan_is_nothing_to_do_not_a_crash():
    loop, chat, _, who = make(["das ist kein JSON"])
    r = loop.run(who, "Termine", acc.CATALOG)
    assert r.status == "nothing_to_do" and r.reads == [] and r.model_calls == 1


def test_the_plan_schema_names_only_tools_and_actions_the_person_may_use():
    loop, chat, _, who = make([decide("finish")], who=Identity("gast", "t1", frozenset({"gast"})))
    loop.run(who, "Termine", acc.CATALOG)
    run = chat.calls[0]["schema"]["anyOf"][0]
    assert run["properties"]["steps"]["items"]["properties"]["name"]["enum"] == ["calendar_find", "calendar_day"]
    assert chat.calls[0]["schema"] == next_schema(["calendar_find", "calendar_day"], [], 5)


def test_a_field_that_does_not_belong_to_a_shape_cannot_be_written():
    shapes = {s["properties"]["action"]["enum"][0]: s for s in next_schema(["calendar_day"], [], 5)["anyOf"]}
    assert set(shapes) == {"run", "ask", "finish", "stop"} and all(s["additionalProperties"] is False for s in shapes.values())
    assert "steps" not in shapes["ask"]["properties"] and "question" not in shapes["run"]["properties"] and set(shapes["finish"]["properties"]) == {"action"}
    assert shapes["run"]["properties"]["steps"]["minItems"] == 1 and shapes["ask"]["properties"]["question"]["minLength"] == 1


def test_a_plan_that_only_repeats_what_is_done_gets_one_more_chance_and_then_ends_the_run():
    loop, chat, _, who = make([decide("continue", [step("tasks_overdue")]), decide("continue", [step("tasks_overdue")]), decide("continue", [step("tasks_overdue")]), decide("finish", [step("time_sum", {"period": "woche"})])])
    r = loop.run(who, "Überfällig?", acc.CATALOG)
    assert r.status == "done" and r.model_calls == 3 and [s.status for s in r.steps] == ["ok", "repeat", "repeat"]  # the fourth plan is never asked for
    assert "Plane einen NEUEN Schritt" in user_message(chat, 2) and "Plane einen NEUEN Schritt" not in user_message(chat, 1)
    assert "no_progress" not in r.text and "repeat" not in r.text  # internal codes are not shown to the person


def test_after_the_hint_a_new_step_is_run():
    loop, chat, _, who = make([decide("continue", [step("tasks_overdue")]), decide("continue", [step("tasks_overdue")]), decide("finish", [step("time_sum", {"period": "woche"})])])
    r = loop.run(who, "Überfällig und Stunden?", acc.CATALOG)
    assert r.status == "done" and r.model_calls == 3 and [s.status for s in r.steps] == ["ok", "repeat", "ok"] and len(r.reads) == 2


def test_the_days_of_the_goal_that_no_step_asked_for_are_named_in_the_state():
    loop, chat, _, who = make([decide("continue", [step("calendar_day", {"date": "morgen"})]), decide("finish")])
    loop.run(who, "Termine morgen, sonst übermorgen", acc.CATALOG)
    assert '"open_days": ["2026-12-09"]' in user_message(chat, 1)


def test_what_the_planner_cannot_do_is_told_to_the_person():
    loop, chat, _, who = make([decide("finish", [step("calendar_day", {"date": "morgen"})], "Die Zusage per E-Mail kann ich nicht versenden.")])
    r = loop.run(who, "Termine morgen und schick die Zusage ab", acc.CATALOG)
    assert r.status == "done" and "Hinweis: Die Zusage per E-Mail kann ich nicht versenden." in r.text and "Teambesprechung" in r.text


def test_the_result_can_be_read_like_the_one_of_the_reference_agent():
    loop, chat, _, who = make([decide("finish", [step("tasks_overdue")])])
    r = loop.run(who, "Überfällig?", acc.CATALOG).as_agent_result()
    assert r.status == "ok" and r.reads and "Angebot Weber" in r.text


def test_a_day_the_model_computed_wrongly_is_replaced_by_the_day_of_the_goal():
    loop, chat, _, who = make([decide("finish", [step("calendar_day", {"date": "2026-12-08"})])])
    r = loop.run(who, "Was liegt übermorgen an?", acc.CATALOG)
    assert r.steps[0].status == "ok" and r.steps[0].args == {"date": "2026-12-09"}  # übermorgen, read by code


def test_a_day_that_the_goal_does_not_name_and_no_result_gave_is_not_run_but_goes_back_to_the_plan():
    loop, chat, _, who = make([decide("continue", [step("calendar_day", {"date": "2026-12-08"})]), decide("ask", [], "Für welchen Tag?")])
    r = loop.run(who, "Was liegt an?", acc.CATALOG)
    assert r.status == "needs_info" and r.reads == [] and r.steps[0].note == "ungrounded_date" and "ungrounded_date" in user_message(chat, 1)


def test_two_days_in_the_goal_and_a_third_in_the_plan_is_not_guessed():
    loop, chat, _, who = make([decide("continue", [step("calendar_day", {"date": "2026-12-12"})]), decide("finish")])
    r = loop.run(who, "Termine morgen, sonst übermorgen", acc.CATALOG)
    assert r.reads == [] and r.steps[0].note == "ungrounded_date"


def test_a_repeated_step_inside_a_plan_with_new_steps_is_skipped_quietly():
    loop, chat, _, who = make([decide("continue", [step("tasks_overdue")]), decide("finish", [step("tasks_overdue"), step("time_sum", {"period": "woche"})])])
    r = loop.run(who, "Überfällig und meine Stunden", acc.CATALOG)
    assert [s.status for s in r.steps] == ["ok", "repeat", "ok"] and len(r.reads) == 2 and r.model_calls == 2


def test_the_reason_why_an_action_was_refused_is_shown_to_the_planner_so_that_it_can_ask():
    loop, chat, _, who = make([decide("continue", [step("task.create", {"description": "x"}, kind="act")]), decide("ask", [], "Wie soll die Aufgabe heißen?")])
    r = loop.run(who, "Leg eine Aufgabe an", acc.CATALOG)
    assert r.status == "needs_info" and r.proposals == [] and "task.create" in user_message(chat, 1) and "unknown fields for task.create" in user_message(chat, 1)
    assert "task.create: Angaben title (Pflicht)" in chat.calls[0]["messages"][0]["content"]  # the planner is told which fields an action takes


def test_the_adjective_forms_of_a_day_count_as_the_day_of_the_goal():
    loop, chat, _, who = make([decide("finish", [step("calendar_day", {"date": "2026-12-07"})])])
    r = loop.run(who, "Zeig meine heutigen Termine", acc.CATALOG)
    assert r.steps[0].status == "ok" and r.steps[0].args == {"date": "2026-12-07"}


def test_a_request_for_the_opposite_of_overdue_is_not_answered_with_the_overdue_list():
    loop, chat, _, who = make([decide("continue", [step("tasks_overdue")]), decide("finish")])
    r = loop.run(who, "Welche Aufgaben sind nicht überfällig?", acc.CATALOG)
    assert r.reads == [] and r.steps[0].note == "opposite_request" and "nicht die übrigen" in r.text and "Angebot Weber" not in r.text


def test_a_conditional_goal_runs_only_the_first_step_and_asks_again_with_its_result():
    plan = [step("tasks_overdue"), step("time_sum", {"period": "woche"}), step("calendar_day", {"date": "heute"})]
    loop, chat, _, who = make([decide("finish", plan), decide("finish", [step("calendar_day", {"date": "heute"})])])
    r = loop.run(who, "Gibt es überfällige Aufgaben? Wenn ja, zeig meine Stunden dieser Woche, wenn nein, meine Termine heute.", acc.CATALOG)
    assert r.model_calls == 2 and [s.name for s in r.steps] == ["tasks_overdue", "calendar_day"] and "tasks_overdue" in user_message(chat, 1)


def test_a_goal_without_a_condition_runs_the_whole_plan_at_once():
    plan = [step("tasks_overdue"), step("time_sum", {"period": "woche"})]
    loop, chat, _, who = make([decide("finish", plan)])
    r = loop.run(who, "Überfällige Aufgaben und meine Stunden dieser Woche", acc.CATALOG)
    assert r.model_calls == 1 and len(r.reads) == 2


def test_the_state_tells_the_planner_whether_a_step_found_anything():
    loop, chat, _, who = make([decide("continue", [step("tasks_find", {"query": "Messe"})]), decide("finish")])
    loop.run(who, "Wie steht es um die Messe? Wenn ja, sonst nichts.", acc.CATALOG)
    assert '"found": true' in user_message(chat, 1)
    loop, chat, _, who = make([decide("continue", [step("calendar_day", {"date": "2026-12-12"})]), decide("finish")])
    loop.run(who, "Termine am 12.12.? Wenn nicht, sonst nichts", acc.CATALOG)
    assert '"found": false' in user_message(chat, 1)
