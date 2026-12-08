"""Fristen aus Sprachnotizen (RC2-Befund, Fehlerfamilie F5): ein Wochentag in einer benannten Woche, in n Wochen, ein ausgesprochener Tag des Monats, Korrekturwörter, Titel mit anderer Wortform.

Eigene Formulierungen und Daten. Heute ist Montag, der 07.12.2026.
"""

import datetime as dt

import pytest

from vyvy_core import tools as T
from vyvy_core.data import FixtureData

TODAY = dt.date(2026, 12, 7)


def propose(note: str, title: str, due: str | None = None, person: str | None = None):
    return T.task_from_note(None, FixtureData(), TODAY, text=note, fields={"title": title, "due": due, "person": person})


@pytest.mark.parametrize("note,title,due", [
    ("Bitte Belege für Herrn Kramer sortieren, Dienstag nächste Woche", "Belege sortieren", "2026-12-15"),
    ("Mach eine Aufgabe: nächste Woche Freitag Angebot Dachstuhl abschicken", "Angebot Dachstuhl abschicken", "2026-12-18"),
    ("Kunde Lindner zurückrufen in zwei Wochen", "Kunde Lindner zurückrufen", "2026-12-21"),
    ("Mietvertrag Halle prüfen lassen, Frist ist der Zweiundzwanzigste", "Mietvertrag Halle prüfen", "2026-12-22"),
    ("Bis Mittwoch nee warte, Freitag, also Freitag, die Beschwerde beantworten", "Beschwerde beantworten", "2026-12-11"),
    ("Rechnung 5512 muss bis zum 18.12. geprüft sein", "Rechnung 5512 prüfen", "2026-12-18"),
])
def test_the_deadline_the_words_name_is_the_deadline(note, title, due):
    r = propose(note, title)
    assert r.ok and r.proposed_action["args"]["due"] == due, (r.text_de, r.abstain)


def test_the_model_deadline_is_replaced_by_the_one_in_the_words():
    r = propose("Gutachten anfordern, Dienstag nächste Woche", "Gutachten anfordern", due="2026-12-08")
    assert r.proposed_action["args"]["due"] == "2026-12-15" and "nicht übernommen" in r.text_de


def test_two_dates_without_a_correction_are_still_asked():
    r = propose("Angebot bis Donnerstag schicken, der Kunde schrieb aber den 09.12.", "Angebot schicken")
    assert not r.ok


def test_a_weekday_in_front_of_a_written_date_is_no_second_date():
    import datetime as dt

    today = dt.date(2026, 12, 7)
    assert T.date_cues("es reicht bis Mittwoch den 16.12.", today) == [dt.date(2026, 12, 16)]
    assert T.date_cues("bis Mittwoch, den 16.12.2026 bitte", today) == [dt.date(2026, 12, 16)]
    assert T.date_cues("Mittwoch und Freitag", today) == [dt.date(2026, 12, 9), dt.date(2026, 12, 11)]


def test_a_spoken_correction_of_the_deadline_keeps_the_task_and_changes_only_the_date():
    import json

    from vyvy_core import cases
    from vyvy_core.auth import Ledger, Policy
    from vyvy_core.data import FixtureData
    from vyvy_core.llm import Scripted
    from vyvy_core.router import Assistant

    def script(messages, schema):
        said = messages[-1]["content"]
        if "required" in json.dumps(schema) and "title" in json.dumps(schema):
            return json.dumps({"title": "Angebot Dachsanierung rausschicken", "due": "Freitag", "person": "Herrn Weber"})
        return json.dumps({"tool": "task_from_note", "text": said})

    fx = FixtureData()
    a = Assistant(Scripted(script), fx, Policy({k: set(v) for k, v in cases.GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: dt.date(2026, 12, 7))
    first = a.ask(cases.ANNA, "Notiz für mich: Herrn Weber bis Freitag das Angebot Dachsanierung rausschicken", {})
    assert first.proposal and first.proposal["args"]["due"] == "2026-12-11"
    for words, due in (("nee warte, doch erst bis Mittwoch nächste Woche", "2026-12-16"), ("Moment, das war falsch, es reicht bis Mittwoch den 16.12.", "2026-12-16")):
        a.history[-1:] = [{**a.history[-1], "proposal": first.proposal}]
        second = a.ask(cases.ANNA, words, {})
        assert second.proposal["args"] == {**first.proposal["args"], "due": due}, words
