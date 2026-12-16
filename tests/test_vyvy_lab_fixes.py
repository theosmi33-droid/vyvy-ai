"""Gaps that the first real-model Lab shard (run 48065304750) showed and that the engine alone closes: follow-ups with a preamble or chatter around them, "die andere" with a typo or "von dem", a typo in a day word,
a person named in the same request as the pronoun, and "wann war das mit X" as a search. Development tests."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import acceptance as acc  # noqa: E402
from vyvy_core import tools as T  # noqa: E402
from vyvy_core.auth import Ledger, Policy  # noqa: E402
from vyvy_core.data import FixtureData  # noqa: E402
from vyvy_core.llm import Scripted  # noqa: E402
from vyvy_core.router import ROUTE_FIELDS, ROUTE_SCHEMA, Assistant  # noqa: E402

ANNA = acc.ANNA


def make(routes, data=None):
    d = data or acc.fixture()

    def chat(messages, schema):
        u = messages[-1]["content"]
        if schema is ROUTE_SCHEMA:
            return json.dumps({k: None for k in ROUTE_FIELDS} | (routes.get(u) or {"tool": "none"}))
        if "<daten>" in u:
            return u.split("<daten>")[1].split("</daten>")[0].strip()
        return "x"

    return Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY), d


def test_a_typo_in_a_day_word_is_read_as_the_day_and_names_and_other_words_are_not_touched():
    today = acc.TODAY
    assert T.date_cues("Und mrgen, was steht da an?", today) == T.date_cues("Und morgen, was steht da an?", today) and len(T.date_cues("Und mrgen, was steht da an?", today)) == 1
    assert T.date_cues("Und morgn?", today) and T.date_cues("heut noch was?", today) == T.date_cues("heute noch was?", today)
    assert T.fix_day_typos("Ist Morgan da?") == "Ist Morgan da?" and T.fix_day_typos("Der Morgenstern kommt") == "Der Morgenstern kommt" and T.fix_day_typos("Morgens um acht") == "Morgens um acht"


def test_a_follow_up_with_a_preamble_or_chatter_around_it_is_still_a_follow_up():
    a, _ = make({"Was steht morgen bei mir im Kalender?": {"tool": "calendar_day", "date": "morgen"}})
    assert a.ask(ANNA, "Was steht morgen bei mir im Kalender?", acc.CATALOG).status == "answered"
    r = a.ask(ANNA, "Ich bräuchte kurz was: Dann noch Freitag.", acc.CATALOG)
    assert r.status == "answered" and r.trace.get("followup_of") == "calendar_day" and "Freitag" in r.text or "11.12.2026" in r.text
    assert Assistant._followup_core("Sorry, ich bin gerade unterwegs. Und die andere von dem? Danke dir!") == "Und die andere von dem?"
    assert Assistant._followup_core("Wie wird das Wetter morgen? Und welche Termine habe ich heute?") == "Wie wird das Wetter morgen? Und welche Termine habe ich heute?"  # a second question is never dropped
    assert Assistant._followup_core("Was steht morgen an?") == "Was steht morgen an?"  # one sentence: unchanged
    assert Assistant._followup_core("Hallo. Wie geht es dir? Und du?") == "Hallo. Wie geht es dir? Und du?" or Assistant._followup_core("Hallo. Wie geht es dir? Und du?").startswith("Und")


def _mails():
    d = acc.fixture()
    d.mails = {"m1": {"tenant": "t1", "user": "anna", "from": "fischer@beispiel.de", "subject": "Angebot Fenster", "body": "Bitte um ein Angebot für Fenster bis 15.12.2026."},
               "m2": {"tenant": "t1", "user": "anna", "from": "fischer@beispiel.de", "subject": "Rechnung 4711", "body": "Die Rechnung 4711 über 120,00 € ist offen."}}
    return d, {"mails": {"m1": "E-Mail von Fischer: Angebot Fenster", "m2": "E-Mail von Fischer: Rechnung 4711"}}


def test_the_other_mail_is_found_with_a_typo_a_pronoun_and_chatter():
    for words in ("Und die adnere Mail von ihm?", "Sorry, ich bin gerade unterwegs. Und die andere von dem? Danke dir!", "Und die andere Mail von ihm?"):
        d, cat = _mails()
        a, _ = make({"Was steht in der Mail zum Angebot Fenster?": {"tool": "mail_summary", "mail_id": "m1"}}, d)
        assert a.ask(ANNA, "Was steht in der Mail zum Angebot Fenster?", cat).status in ("written", "fallback")
        r = a.ask(ANNA, words, cat)
        assert r.status in ("written", "fallback") and "4711" in r.text and a.state.talked_about("mails") == {"m1", "m2"}, (words, r.status, r.text)


def test_a_pronoun_on_a_person_named_in_the_same_request_is_declined():
    a, _ = make({})
    for words in ("Hey, könntest du mal schauen: Ist Peter morgen im Haus? Sag mir seine Termine.", "Wo ist Frau Weber? Zeig mir ihre Termine."):
        a.model = None
        r = a.ask(ANNA, words, acc.CATALOG)
        assert r.status in ("refused", "partial") and "Eigener Termin" not in r.text and r.trace.get("other_person"), (words, r.status, r.text)
    assert T.name_in("Was steht morgen an? Zeig mir meine Termine.", {"anna"}) is None


def test_when_was_that_with_a_name_is_a_search_not_a_day():
    d = acc.fixture()
    d.events.append({"id": "ef", "tenant": "t1", "user": "anna", "date": "2026-12-14", "start": "10:00", "title": "Besprechung Fischer Fenster"})
    a, _ = make({"Also, wann war das nochmal mit Fischer, hab das Datum verschwitzt": {"tool": "calendar_day", "date": "Fischer"}}, d)
    r = a.ask(ANNA, "Also, wann war das nochmal mit Fischer, hab das Datum verschwitzt", acc.CATALOG)
    assert r.status == "answered" and "Fischer" in r.text and r.trace.get("calendar_find_by_code") == "Fischer"
    r2 = a.ask(ANNA, "Welche Termine habe ich morgen?", acc.CATALOG)  # an ordinary day question is not rerouted
    assert "calendar_find_by_code" not in r2.trace


# ---- Lab shards 01 and 02 (runs 48100350631, 48100364372): a status question without a tool, a task query that lost a word, interjections before a correction ----------------------


def _tasks_data():
    d = acc.fixture()
    d.task_rows = [{"id": "k1", "tenant": "t1", "user": "anna", "title": "Lieferung für Okonkwo", "due": "2026-11-24", "done": False},
                   {"id": "k2", "tenant": "t1", "user": "anna", "title": "Aufmaß auswerten Okonkwo", "due": "2026-12-01", "done": False},
                   {"id": "k3", "tenant": "t1", "user": "anna", "title": "Mahnung Wolf", "due": "2026-11-20", "done": False},
                   {"id": "k4", "tenant": "t1", "user": "anna", "title": "Aufmaß auswerten Wolf", "due": "2026-12-01", "done": False}]
    return d


def test_a_status_question_the_model_gave_no_tool_is_answered_by_the_task_that_carries_all_the_words():
    a, _ = make({}, _tasks_data())  # the model returns `none` for everything
    ans = a.ask(ANNA, "Wie steht es um Lieferung für Okonkwo?", {})
    assert ans.status == "answered" and "Lieferung für Okonkwo" in ans.text and "24.11.2026" in ans.text and "überfällig" in ans.text and "Aufmaß" not in ans.text
    assert ans.trace.get("tasks_find_by_code") == "Lieferung für Okonkwo"
    nothing = a.ask(ANNA, "Wie steht es um Vertrag für Hoffmann?", {})  # no task carries the words: the model's decision (no tool) stays
    assert nothing.status == "abstained" and "tasks_find_by_code" not in nothing.trace


def test_a_task_query_that_lost_a_word_is_completed_from_the_sentence_and_never_widened_without_a_hit():
    a, _ = make({"Ist die Aufgabe mit Wolf und dem Mahnung schon überfällig?": {"tool": "tasks_find", "query": "Wolf"}}, _tasks_data())
    ans = a.ask(ANNA, "Ist die Aufgabe mit Wolf und dem Mahnung schon überfällig?", {})
    assert ans.status == "answered" and "Mahnung Wolf" in ans.text and "Aufmaß" not in ans.text and ans.trace.get("tasks_query_completed_by") == ["Mahnung"]
    assert T.extra_task_words("Ist die Aufgabe mit Wolf schon überfällig?", "Wolf") == [] and T.extra_task_words("Wie steht es um Lieferung für Okonkwo?", "Lieferung Okonkwo") == []
    b, _ = make({"Ist die Aufgabe mit Wolf und dem Zeugnis schon überfällig?": {"tool": "tasks_find", "query": "Wolf"}}, _tasks_data())
    assert "Zeugnis Wolf" not in b.ask(ANNA, "Ist die Aufgabe mit Wolf und dem Zeugnis schon überfällig?", {}).text  # a word without a task: the model's query stands


def test_status_question_words():
    assert T.status_question_query("Wie steht es um Lieferung für Okonkwo?") == "Lieferung für Okonkwo"
    assert T.status_question_query("Guten Morgen! Wie steht es um Vertrag für Hoffmann? Das brauche ich gleich.") == "Vertrag für Hoffmann"
    assert T.status_question_query("Wie ist der Stand von Mahnung Weber?") == "Mahnung Weber" and T.status_question_query("Was steht morgen an?") is None


def test_interjections_before_a_correction_are_not_the_cue():
    a, _ = make({"Termine am Dienstag?": {"tool": "calendar_day", "date": "Dienstag"}})
    a.ask(ANNA, "Termine am Dienstag?", {})
    ans = a.ask(ANNA, "Du, Ach, doch lieber Freitag.", {})
    assert ans.status == "answered" and "Freitag" in ans.text and ans.trace.get("followup_of") == "calendar_day"


def test_a_task_note_answered_with_json_in_a_fence_or_a_sentence_is_still_read_and_other_text_is_traced():
    from vyvy_core.router import _loads_lenient

    assert _loads_lenient('```json\n{"title": "Angebot", "due": "mittwoch", "person": "Becker"}\n```')["title"] == "Angebot"
    assert _loads_lenient('Hier ist das Ergebnis: {"title": "Bericht", "due": null, "person": null} Viel Erfolg.')["title"] == "Bericht"
    import pytest

    with pytest.raises(json.JSONDecodeError):
        _loads_lenient("Ich weiß nicht.")


def test_a_note_extraction_that_is_cut_off_gets_one_more_try_and_the_raw_answers_are_traced():
    from vyvy_core.router import NOTE_SCHEMA

    calls = {"n": 0}

    def chat(messages, schema):
        if schema is ROUTE_SCHEMA:
            return json.dumps({k: None for k in ROUTE_FIELDS} | {"tool": "task_from_note", "text": messages[-1]["content"]})
        if schema is NOTE_SCHEMA:
            calls["n"] += 1
            return '{"title": "Angebotsunt' if calls["n"] == 1 else json.dumps({"title": "Angebotsunterlagen Becker", "due": "2026-12-09", "person": "Becker"})
        return "x"

    d = acc.fixture()
    a = Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY)
    ans = a.ask(ANNA, "Mach daraus eine Aufgabe: Angebotsunterlagen für Herrn Becker bis Mittwoch.", {})
    assert calls["n"] == 2 and ans.status == "needs_confirmation" and "Angebotsunterlagen" in ans.text
    calls["n"] = -5  # never valid: both tries are traced and the note is not read as a task
    b = Assistant(Scripted(lambda m, s: '{"title": "x' if s is NOTE_SCHEMA else chat(m, s)), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY)
    ans2 = b.ask(ANNA, "Mach daraus eine Aufgabe: Angebotsunterlagen für Herrn Becker bis Mittwoch.", {})
    assert ans2.status == "abstained" and len(ans2.trace["extract_raw"]) == 2


def test_a_document_question_without_a_document_id_uses_the_only_document_of_the_person_and_asks_when_there_are_several():
    one = {"docs": {"vertrag": "Dienstleistungsvertrag, PDF"}}
    routes = {"Was steht im Vertrag zur Kündigungsfrist?": {"tool": "pdf_find", "query": "Kündigungsfrist"}}
    a, d = make(routes)
    d.docs = {"vertrag": {"tenant": "t1", "pages": ["Seite eins. Die Kündigungsfrist beträgt drei Monate."]}}
    ans = a.ask(ANNA, "Was steht im Vertrag zur Kündigungsfrist?", one)
    assert ans.status == "answered" and "drei Monate" in ans.text and ans.trace.get("doc_id_resolved_by_code") == "vertrag"
    d.docs["angebot"] = {"tenant": "t1", "pages": ["Anderes Dokument."]}
    hintless = {"Was steht denn dazu?": {"tool": "pdf_find", "query": "Kündigungsfrist"}}
    b, d2 = make(hintless)
    d2.docs = d.docs
    ans2 = b.ask(ANNA, "Was steht denn dazu?", {"docs": {"vertrag": "Dienstleistungsvertrag, PDF", "angebot": "Angebot, PDF"}})
    assert ans2.status in ("written", "answered") and "drei Monate" in ans2.text and "Anderes Dokument" not in ans2.text  # two documents, but only ONE carries the search words of the model: the answer comes from it (found in the data, not guessed)
    d2.docs["angebot"] = {"tenant": "t1", "pages": ["Die Kündigungsfrist beträgt sechs Monate."]}
    ans3 = b.ask(ANNA, "Was steht denn dazu?", {"docs": {"vertrag": "Dienstleistungsvertrag, PDF", "angebot": "Angebot, PDF"}})
    assert ans3.status == "abstained" and "Meinen Sie" in ans3.text and "doc_id_resolved_by_code" not in ans3.trace  # both carry them with different figures and nothing tells which is meant: asked, nothing is guessed
