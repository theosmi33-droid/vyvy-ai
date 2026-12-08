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
