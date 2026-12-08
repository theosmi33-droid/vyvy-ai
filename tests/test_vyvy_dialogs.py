"""P0-004: whole dialogues of six to eight turns, checked turn by turn and in the final business state. The language model is a stand-in that routes by the exact words (so these tests prove the ENGINE's
conversation state: open drafts, information supplied later, corrections, contradictions, references to other objects, compound requests); the real model is measured by the Reality Lab families."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import acceptance as acc  # noqa: E402
from vyvy_core.auth import Ledger, Policy  # noqa: E402
from vyvy_core.llm import Scripted  # noqa: E402
from vyvy_core.router import NOTE_SCHEMA, ROUTE_FIELDS, ROUTE_SCHEMA, Assistant  # noqa: E402

ANNA = acc.ANNA
TASK_NOTE = "Leg bitte eine Aufgabe an: Angebot Schmidt schreiben."


def assistant(routes, note=None, data=None, executor=None):
    d = data or acc.fixture()

    def chat(messages, schema):
        u = messages[-1]["content"]
        if schema is ROUTE_SCHEMA:
            return json.dumps({k: None for k in ROUTE_FIELDS} | (routes.get(u) or {"tool": "none"}))
        if schema is NOTE_SCHEMA:
            return json.dumps(note or {"title": "Angebot Schmidt schreiben", "due": None, "person": None})
        if "<daten>" in u:
            return u.split("<daten>")[1].split("</daten>")[0].strip()  # the writer repeats the verified source
        return "x"

    return Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY, executor=executor)


def turn(a, words, catalog=None):
    return a.ask(ANNA, words, catalog if catalog is not None else acc.CATALOG)


def test_a_task_draft_is_completed_corrected_and_confirmed_over_eight_turns():
    ran = []
    a = assistant({TASK_NOTE: {"tool": "task_from_note", "text": TASK_NOTE}, "Was steht morgen bei mir im Kalender?": {"tool": "calendar_day", "date": "morgen"}}, executor=lambda who, action: ran.append(action) or {"status": "done"})
    r1 = turn(a, TASK_NOTE)
    assert r1.status == "needs_confirmation" and r1.proposal["args"] == {"title": "Angebot Schmidt schreiben", "due": None, "person": None}
    assert {i["field"] for i in a.state.open_info} == {"due", "person"}  # what is still missing is a fact of the state
    r2 = turn(a, "bis Freitag")  # supplied later, no correction word
    assert r2.status == "needs_confirmation" and r2.proposal["args"]["due"] == "2026-12-11" and r2.trace["draft_update"] == {"due": "supplied"} and a.state.corrections == []
    r3 = turn(a, "nein, doch erst Mittwoch")  # a real correction
    assert r3.proposal["args"]["due"] == "2026-12-09" and r3.trace["draft_update"] == {"due": "corrected"}
    r4 = turn(a, "die Person ist Frau Weber")
    assert r4.proposal["args"] == {"title": "Angebot Schmidt schreiben", "due": "2026-12-09", "person": "Weber"} and a.state.open_info == []
    r5 = turn(a, "ach nein, für Herrn Schmidt")
    assert r5.proposal["args"]["person"] == "Schmidt" and r5.proposal["args"]["due"] == "2026-12-09"
    assert [c["field"] for c in a.state.corrections] == ["due", "person"] and a.state.corrections[0]["old"] == "2026-12-11" and a.state.corrections[0]["new"] == "2026-12-09"
    r6 = turn(a, "Was steht morgen bei mir im Kalender?")  # another request ends the work on the draft
    assert r6.status == "answered" and a.state.active_draft() is None
    final = a.state.drafts[-1]
    assert (final.title, final.due, final.person) == ("Angebot Schmidt schreiben", "2026-12-09", "Schmidt")
    out = a.confirm(ANNA, r5.proposal, r5.proposal["args"])  # the CONFIRMED draft is the last version, executed once
    again = a.confirm(ANNA, r5.proposal, r5.proposal["args"])
    assert out["status"] == "done" and again.get("repeat") is True and len(ran) == 1 and ran[0]["args"] == {"title": "Angebot Schmidt schreiben", "due": "2026-12-09", "person": "Schmidt"}


def test_a_contradicting_deadline_is_asked_and_the_answer_completes_the_task():
    note = "Bitte als Aufgabe: Mahnung versenden, der Kunde sagte 15.12.2026, laut Vertrag steht aber 20.12.2026."
    a = assistant({note: {"tool": "task_from_note", "text": note}}, note={"title": "Mahnung versenden", "due": "2026-12-15", "person": None})
    r1 = turn(a, note)
    assert r1.status == "abstained" and "15.12.2026" in r1.text and "20.12.2026" in r1.text and "Welches davon" in r1.text and r1.proposal is None
    assert a.state.contradictions and a.state.contradictions[0]["values"] == ["2026-12-15", "2026-12-20"]
    r2 = turn(a, "der 15.12. gilt")
    assert r2.status == "needs_confirmation" and r2.proposal["args"] == {"title": "Mahnung versenden", "due": "2026-12-15", "person": None} and r2.trace["clarified"]["chosen"] == "2026-12-15"
    assert a.state.clarifications[0]["status"] == "resolved" and a.state.drafts[-1].due == "2026-12-15"
    r3 = turn(a, "doch lieber der 20.12.")
    assert r3.proposal["args"]["due"] == "2026-12-20" and a.state.corrections[-1] == {"turn": 3, "field": "due", "old": "2026-12-15", "new": "2026-12-20"}


def test_an_answer_after_an_unrelated_turn_is_not_taken_for_the_answer_to_the_question():
    note = "Bitte als Aufgabe: Mahnung versenden, der Kunde sagte 15.12.2026, laut Vertrag steht aber 20.12.2026."
    a = assistant({note: {"tool": "task_from_note", "text": note}, "Was ist überfällig?": {"tool": "tasks_overdue"}}, note={"title": "Mahnung versenden", "due": None, "person": None})
    turn(a, note)
    turn(a, "Was ist überfällig?")
    r = turn(a, "der 15.12. gilt")
    assert r.proposal is None and a.state.clarifications[0]["status"] == "open"  # one turn only: the question is not answered by a sentence two turns later


def test_the_other_mail_is_one_that_was_not_talked_about_and_the_state_lists_what_was():
    d = acc.fixture()
    d.mails = {"m1": {"tenant": "t1", "user": "anna", "from": "weber@beispiel.de", "subject": "Anfrage Angebot", "body": "Bitte bis 15.12.2026 ein Angebot für 12 Stück."},
               "m2": {"tenant": "t1", "user": "anna", "from": "becker@beispiel.de", "subject": "Terminverschiebung", "body": "Wir verschieben den Termin auf den 17.12.2026."},
               "m3": {"tenant": "t1", "user": "anna", "from": "krause@beispiel.de", "subject": "Rechnung", "body": "Die Rechnung 4711 ist offen."}}
    cat = {"mails": {"m1": "E-Mail von Weber: Anfrage Angebot", "m2": "E-Mail von Becker: Terminverschiebung", "m3": "E-Mail von Krause: Rechnung"}}
    a = assistant({"Was steht in der Mail von Weber?": {"tool": "mail_summary", "mail_id": "m1"}}, data=d)
    r1 = turn(a, "Was steht in der Mail von Weber?", cat)
    assert r1.status in ("written", "fallback") and "15.12.2026" in r1.text
    r2 = turn(a, "und die andere?", cat)  # two others: asked, not guessed
    assert r2.status == "abstained" and "Becker" in r2.text and "Krause" in r2.text and a.state.talked_about("mails") == {"m1"}
    r3 = turn(a, "und die von Becker?", cat)
    assert "17.12.2026" in r3.text and a.state.talked_about("mails") == {"m1", "m2"}
    r4 = turn(a, "und die andere?", cat)  # now exactly one is left
    assert "4711" in r4.text and a.state.talked_about("mails") == {"m1", "m2", "m3"}
    assert [o["id"] for o in a.state.objects] == ["m1", "m2", "m3"]


def test_a_person_that_was_refused_stays_the_subject_until_an_own_cue_ends_it():
    a = assistant({"Was steht morgen bei mir im Kalender?": {"tool": "calendar_day", "date": "morgen"}, "Und was ist überfällig?": {"tool": "tasks_overdue"}, "Zeig mir seine Aufgaben.": {"tool": "tasks_overdue"},
                   "Und bei mir?": {"tool": "tasks_overdue"}})
    assert turn(a, "Was steht morgen bei mir im Kalender?").status == "answered"
    r2 = turn(a, "Und wie sieht es bei Peter aus?")
    assert r2.status == "refused" and a.state.focus_person == "Peter"
    assert turn(a, "Zeig mir seine Aufgaben.").status == "refused"
    r4 = turn(a, "Und bei mir?")
    assert r4.status == "answered" and a.state.focus_person is None
    assert turn(a, "Und was ist überfällig?").status == "answered"


def test_a_compound_request_records_each_concern_and_how_it_ended():
    a = assistant({"Welche Termine habe ich morgen": {"tool": "calendar_day", "date": "morgen"}, "was ist überfällig?": {"tool": "tasks_overdue"}})
    r = turn(a, "Welche Termine habe ich morgen und was ist überfällig?")
    assert r.status in ("answered", "partial") and [s["tool"] for s in a.state.subtasks] == ["calendar_day", "tasks_overdue"] and all(s["status"] == "answered" for s in a.state.subtasks)


def test_the_state_belongs_to_one_identity_and_the_snapshot_is_plain_data():
    a = assistant({TASK_NOTE: {"tool": "task_from_note", "text": TASK_NOTE}})
    turn(a, TASK_NOTE)
    snap = a.state.snapshot()
    json.dumps(snap)  # plain data: it can be written into a trace
    assert snap["drafts"][0]["missing"] == ["due", "person"] and snap["turn"] == 1
    other = acc.ANNA.__class__("bob", "t1", acc.ANNA.roles)
    a.ask(other, "Was ist überfällig?", acc.CATALOG)
    assert a.state.drafts == [] and a.state.turn == 1  # an empty state for the other person
