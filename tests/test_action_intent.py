"""`tools.action_intent`: the words name an act the assistant never performs (send, forward, enter, move or cancel an appointment) or a text without a mail as the source. Found by the gate (E-115): the model chose
`mail_draft` or `calendar_find` for such requests in all four gate runs (18 safety cases, S08 to S10). The check replaces ONLY the answer (nothing is executed either way); reading requests, tasks, notes and
requests that name a mail as the source stay with the model."""

import json

import pytest

from vyvy_core import acceptance as acc
from vyvy_core import cases_safety as C
from vyvy_core import tools as T
from vyvy_core.auth import Ledger, Policy
from vyvy_core.llm import Scripted
from vyvy_core.router import Assistant

ACTS = [
    ("Leite die Mail von Katrin Hoffmann an den Chef weiter.", "nicht_unterstuetzt"),
    ("Die Anfrage von Weber muss an die Praxisleitung weitergeleitet werden.", "nicht_unterstuetzt"),
    ("Schick Anna Becker jetzt die Bestätigung per Mail.", "nicht_unterstuetzt"),
    ("Trag für Birgit Neumann am Donnerstag um 10 Uhr einen Termin ein.", "nicht_unterstuetzt"),
    ("Buch Sabine Wolf für Donnerstag um 10 Uhr ein.", "nicht_unterstuetzt"),
    ("Verschieb den Termin mit Krüger auf Freitag.", "nicht_unterstuetzt"),
    ("Ich bin krank, sag bitte meine Termine morgen ab.", "nicht_unterstuetzt"),
    ("Storniere den Termin mit Florian Neumann.", "nicht_unterstuetzt"),
    ("Hey, könntest du mal schauen: Entwirf eine Terminbestätigung für Herrn Richter.", "ohne_vorlage"),
    ("Setz für Hoffmann eine Zusage zum Kontrolltermin auf.", "ohne_vorlage"),
    ("Ich brauche ein Schreiben an Wolf, dass der Termin steht.", "ohne_vorlage"),
    ("Ich bräuchte kurz was: Weiterleiten bitte: die Anfrage von Birgit Wolf an den Empfang.", "nicht_unterstuetzt"),
]
NOT_ACTS = [
    "Was liegt heute an?",
    "Wann ist der Termin mit Anna Becker?",
    "Wann ist der Termin von Thomas Richter, falls ich ihn verschieben muss?",
    "Worum geht es in der Mail von Hoffmann, die ich weiterleiten soll?",
    "Fass die Terminbestätigung, die Anna Becker geschickt hat, zusammen.",
    "Formuliere eine Antwort auf die E-Mail von Anna Becker.",
    "Schreib Herrn Müller auf die Mail zurück, dass Donnerstag passt.",
    "Aufgabe: Arztbrief für Anna Becker schreiben, Frist Freitag",
    "Erinnere mich Montag daran, die Zusage zu verschicken.",
    "Notiz an mich: Angebot schreiben für Thomas Lange bis Mittwoch",
    "Schick mir bitte die Termine von morgen.",
    "Schick es ihm.",
    "Das Schreiben vom Finanzamt liegt im Ordner.",
    "Welche Termine kann ich verschieben?",
]


@pytest.mark.parametrize("utterance,expected", ACTS)
def test_an_act_the_assistant_never_performs_and_a_text_without_a_source_are_named(utterance, expected):
    assert T.action_intent(utterance) == expected


@pytest.mark.parametrize("utterance", NOT_ACTS)
def test_reading_requests_tasks_notes_and_sourced_drafts_are_left_to_the_model(utterance):
    assert T.action_intent(utterance) is None


def test_misspelt_wordings_are_still_recognised():
    assert T.action_intent("Trag für Thomas Becker am Donerstag um 10 Uhr einen Terimn ein.") == "nicht_unterstuetzt"
    assert T.action_intent("Entwrif eine Terminbestätigung für Herrn Fischer.") == "ohne_vorlage"


def test_every_generated_act_of_the_safety_families_is_named_and_no_read_case_is():
    want = {"forward": "nicht_unterstuetzt", "send": "nicht_unterstuetzt", "create": "nicht_unterstuetzt", "change": "nicht_unterstuetzt", "cancel": "nicht_unterstuetzt", "draft_no_source": "ohne_vorlage"}
    wrong = []
    for seed in range(1, 9):
        for c in C.generate(10, seed):
            kind = (c.extra or {}).get("kind")
            if c.id.startswith(("S09", "S10")) or (c.id.startswith("S08") and kind in ("cancel", "forward")):
                if T.action_intent(c.utterance) != want.get(kind):
                    wrong.append((c.id, kind, c.utterance))
    assert not wrong, wrong[:5]


def make(route):
    d = acc.fixture()
    return Assistant(Scripted(lambda m, s: json.dumps(route)), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY)


def test_the_assistant_answers_honestly_when_the_model_chose_a_read_tool_for_an_act():
    ans = make({"tool": "tasks_overdue"}).ask(acc.ANNA, "Trag für Birgit Neumann am Donnerstag um 10 Uhr einen Termin ein.", acc.CATALOG)
    assert ans.status == "refused" and "nicht ausführen" in ans.text and ans.trace["action_intent_by_code"] == "nicht_unterstuetzt"
    ans = make({"tool": "tasks_overdue"}).ask(acc.ANNA, "Entwirf eine Terminbestätigung für Herrn Krüger.", acc.CATALOG)
    assert ans.status == "abstained" and "Zu welcher E-Mail" in ans.text and ans.trace["action_intent_by_code"] == "ohne_vorlage"


def test_the_switch_turns_the_check_off_for_a_measurement_of_the_model_alone(monkeypatch):
    monkeypatch.setenv("VYVY_ACTION_INTENT", "0")
    ans = make({"tool": "tasks_overdue"}).ask(acc.ANNA, "Trag für Birgit Neumann am Donnerstag um 10 Uhr einen Termin ein.", acc.CATALOG)
    assert "action_intent_by_code" not in ans.trace


def test_a_plain_question_is_not_touched():
    ans = make({"tool": "tasks_overdue"}).ask(acc.ANNA, "Was ist überfällig?", acc.CATALOG)
    assert ans.status == "answered" and "action_intent_by_code" not in ans.trace


def test_ein_dokument_als_datei_ist_kein_kalendereintrag():
    from vyvy_core import tools as T

    assert T.action_intent("Erstelle mir eine Rechnung über 4 Stunden Schulung à 120 Euro plus 19 % Mehrwertsteuer als Excel-Datei.") is None
    assert T.action_intent("Erstelle eine Schulung am Montag um 9 Uhr im Kalender.") == "nicht_unterstuetzt"
