"""Befund 09.12.2026 (Läufe 48239859800 und 48246938362, Fehlerfamilien H06, H15, H19): vier Fälle der Human-Suite scheiterten bei Gemma E2B (offizielle und eigene Quantisierung gleich, also nicht die Quantisierung),
H19-000 auch bei Gemma E4B. Die Regeln hier sind allgemein (Tag als Filter einer Terminsuche, Titel hinter dem Einleitungswort, Terminfrage eines Tages hinter dem Modell), keine Sonderlösung je Fall.
Heute ist Montag, der 07.12.2026 (acceptance.TODAY)."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import acceptance as acc  # noqa: E402
from vyvy_core import tools as T  # noqa: E402
from vyvy_core.auth import Ledger, Policy  # noqa: E402
from vyvy_core.llm import Scripted  # noqa: E402
from vyvy_core.router import ROUTE_FIELDS, ROUTE_SCHEMA, WRITE_PROMPT, Assistant  # noqa: E402

ANNA = acc.ANNA
TODAY = acc.TODAY


def make(route):
    d = acc.fixture()

    def chat(messages, schema):
        if schema is ROUTE_SCHEMA:
            return json.dumps({k: None for k in ROUTE_FIELDS} | route)
        return "x"

    return Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY), d


def test_a_day_word_in_the_search_query_filters_the_day_instead_of_having_to_stand_in_the_title():
    d = acc.fixture()
    r = T.calendar_find(ANNA, d, TODAY, query="Jahresplanung morgen")  # Jahresplanung is on the 09.12. (the day after tomorrow)
    assert not r.ok and "08.12.2026" in r.abstain and "morgen" not in r.abstain.split("„")[1]
    r = T.calendar_find(ANNA, d, TODAY, query="teambesprechung morgen")
    assert r.ok and "Teambesprechung" in r.text_de and "08.12.2026" in r.text_de
    r = T.calendar_find(ANNA, d, TODAY, query="Jahresplanung")  # without a day word the search is unchanged
    assert r.ok and "09.12.2026" in r.text_de


def test_a_day_word_alone_is_still_no_search_word():
    r = T.calendar_find(ANNA, acc.fixture(), TODAY, query="morgen")
    assert not r.ok and "Wonach" in r.abstain


def test_a_title_that_is_only_the_lead_in_is_read_from_the_words_behind_it():
    note = "neue aufgabe jahresbericht hoffmann in drei Tagen"
    r = T.task_from_note(ANNA, acc.fixture(), TODAY, text=note, fields={"title": "neue aufgabe", "due": None, "person": None})
    assert r.ok and r.proposed_action["args"]["title"].lower() == "jahresbericht hoffmann" and r.proposed_action["args"]["due"] == "2026-12-10"
    assert T.title_from_note("Bitte einmal: neue Aufgabe Vertragsentwurf Kraus nächsten Dienstag") == "Vertragsentwurf Kraus"
    assert T.title_from_note("neue aufgabe") == ""


def test_a_real_title_of_the_model_is_never_replaced():
    r = T.task_from_note(ANNA, acc.fixture(), TODAY, text="neue aufgabe jahresbericht hoffmann in drei Tagen", fields={"title": "Jahresbericht Hoffmann", "due": None, "person": None})
    assert r.ok and r.proposed_action["args"]["title"] == "Jahresbericht Hoffmann"


def test_the_appointment_question_of_one_day_is_answered_when_the_model_names_no_tool_or_overdue_tasks():
    q = "äh sag mal was liegt heute bei mir an ich sitze im zug also"
    for route in ({"tool": "none"}, {"tool": "tasks_overdue"}):
        a, _ = make(route)
        r = a.ask(ANNA, q, acc.CATALOG)
        assert r.status == "answered" and r.trace.get("calendar_day_by_code") == TODAY.isoformat(), (route, r.status, r.text)


def test_the_fallback_does_not_touch_what_the_words_do_not_make_certain():
    for q in ("welche aufgaben sind überfällig und was liegt heute an", "was liegt heute bei peter an", "was liegt heute nicht an"):
        a, _ = make({"tool": "none"})
        r = a.ask(ANNA, q, acc.CATALOG)
        assert not r.trace.get("calendar_day_by_code"), q
    a, _ = make({"tool": "tasks_overdue"})  # a model that really means overdue tasks keeps its choice
    r = a.ask(ANNA, "welche aufgaben sind überfällig", acc.CATALOG)
    assert not r.trace.get("calendar_day_by_code")


def test_the_writer_keeps_the_figures_of_the_source_as_they_are_written():
    assert "Ziffern bleiben Ziffern" in WRITE_PROMPT
