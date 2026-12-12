"""What a run of the agent cycle achieved is classified by code from what was done (COMPLETED, PARTIAL, REPLAN, CLARIFY, UNSUPPORTED, BLOCKED); an independent part is not held back by a missing detail of another part."""

from test_agent_loop import acc, decide, make, step
from vyvy_core.agent_loop import Budget


def run(decisions, goal, who=None, budget=None):
    loop, chat, partner, who0 = make(decisions, budget)
    return loop.run(who or who0, goal, acc.CATALOG), partner


def test_a_run_that_did_everything_is_completed():
    r, _ = run([decide("finish", [step("tasks_overdue"), step("time_sum", {"period": "woche"})])], "Überfällige Aufgaben und meine Stunden")
    assert r.outcome == "COMPLETED"


def test_a_missing_detail_for_one_part_does_not_hold_back_the_other_part():
    plan = {"action": "run", "steps": [step("calendar_day", {"date": "morgen"})], "then": "finish", "question": "Wie soll die Aufgabe heißen?"}
    r, partner = run([plan], "Zeig mir morgen und leg eine Aufgabe an.")
    assert r.status == "needs_info" and r.outcome == "PARTIAL" and [x["tool"] for x in r.reads] == ["calendar_day"] and "Wie soll die Aufgabe heißen?" in r.text and not r.proposals and partner.log == []


def test_only_a_question_is_clarify():
    r, _ = run([decide("ask", message="Wie soll die Aufgabe heißen?")], "Leg eine Aufgabe an.")
    assert r.outcome == "CLARIFY" and not r.reads


def test_a_note_about_what_cannot_be_done_makes_the_run_partial_never_completed():
    r, _ = run([decide("finish", [step("calendar_day", {"date": "heute"})], message="Die Zusage per E-Mail kann ich nicht versenden.")], "Was liegt heute an und schick die Zusage ab.")
    assert r.outcome == "PARTIAL" and "kann ich nicht versenden" in r.text


def test_a_plan_that_says_stop_is_unsupported():
    r, _ = run([decide("abort", message="Das kann ich nicht.")], "Bestell mir ein Taxi.")
    assert r.outcome == "UNSUPPORTED" and not r.reads


def test_a_person_without_the_right_is_blocked_and_nothing_is_done():
    guest = acc.Identity("gast1", "t1", frozenset({"gast"}))
    r, _ = run([decide("finish", [step("time_sum", {"period": "woche"})])], "Meine Stunden", who=guest)
    assert r.outcome == "BLOCKED" and not r.reads and not r.proposals


def test_a_refused_step_next_to_a_done_step_is_partial():
    guest = acc.Identity("gast1", "t1", frozenset({"gast"}))
    r, _ = run([decide("finish", [step("calendar_day", {"date": "heute"}), step("time_sum", {"period": "woche"})])], "Termine heute und meine Stunden", who=guest)
    assert r.outcome == "PARTIAL" and [x["tool"] for x in r.reads] == ["calendar_day"]


def test_a_run_that_runs_out_of_budget_after_some_results_is_partial():
    r, _ = run([decide("continue", [step("tasks_overdue")]), decide("continue", [step("time_sum", {"period": "woche"})]), decide("finish")], "Überfällige Aufgaben, dann je nach Ergebnis weiter", budget=Budget(max_model_calls=2))
    assert r.status == "budget_exhausted" and r.outcome == "PARTIAL"


def test_a_search_that_found_nothing_is_an_answer_and_a_search_without_a_detail_is_a_question():
    r, _ = run([decide("finish", [step("tasks_find", {"query": "Phantomprojekt"})])], "Wie steht es um das Phantomprojekt?")
    assert r.outcome in ("COMPLETED", "CLARIFY") and "finde ich nicht" in r.text and not r.reads[0]["ok"]
    r, _ = run([decide("finish", [step("tasks_find", {"query": ""})])], "Wie steht es um die Aufgabe?")
    assert r.outcome == "CLARIFY"


def test_a_search_without_a_hit_whose_branch_was_skipped_is_an_answer_not_unsupported():
    # found by the generated safety cases (foreign_tenant, seed 0): the probe found nothing, the branch after it was skipped, and the run was classified UNSUPPORTED and handed back
    plan = {"action": "run", "steps": [step("calendar_find", {"query": "Phantomkunde"})], "branch": {"on": "$s1.events", "op": "gt", "value": "0", "yes": [step("calendar_day", {"date": "heute"})], "no": []}, "then": "finish"}
    r, _ = run([plan], "Gibt es den Termin Phantomkunde? Wenn ja, zeig heute.")
    assert [s.status for s in r.steps] == ["abstained", "skipped"] and r.outcome == "COMPLETED" and "finde ich" in r.text
