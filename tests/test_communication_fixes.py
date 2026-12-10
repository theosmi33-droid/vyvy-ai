"""Findings of the real-model run 48633368528 (families S08 and S09): a task that begins with "Aufgabe:", a name that only partly matches a title, and the unsupported actions named in the routing prompt."""

from __future__ import annotations

import datetime as dt

from vyvy_core import acceptance as acc
from vyvy_core import router as R
from vyvy_core import tools as T
from vyvy_core.acceptance import ANNA, TODAY
from vyvy_core.data import FixtureData


def test_a_note_that_begins_with_aufgabe_colon_is_a_task_although_it_names_writing():
    for q in ("Aufgabe: Arztbrief für Frau Keller schreiben, Frist Freitag", "aufgabe: angebot schreiben bis montag", "  Aufgabe : Rechnung schreiben"):
        assert T.reminder_intent(q), q
    for q in ("Welche Aufgabe: Arztbrief oder Angebot ist überfällig?", "Wie lautet die Aufgabe: schreiben?", "Schreib Frau Keller eine Mail zur Aufgabe: Arztbrief"):
        assert not T.reminder_intent(q), q  # negative control: a question, or a sentence that only mentions a task


def _fx(title):
    fx = FixtureData()
    fx.events = [{"id": "e1", "tenant": "t1", "user": "anna", "date": (TODAY + dt.timedelta(days=2)).isoformat(), "start": "11:15", "title": title}]
    return fx


def test_a_full_name_that_only_partly_matches_a_title_shows_the_matching_word_and_says_so():
    r = T.calendar_find(ANNA, _fx("Kontrolle Krüger"), TODAY, query="Florian Krüger")
    assert r.ok and "11:15" in r.text_de and "nur „Krüger“ passt" in r.text_de
    assert "Keinen Termin mit allen Wörtern „Florian Krüger“" in r.text_de  # the engine never pretends that the whole name matched, and shows the spelling of the person


def test_a_name_that_matches_nothing_is_still_not_found_and_a_full_match_is_not_marked_partial():
    none = T.calendar_find(ANNA, _fx("Kontrolle Krüger"), TODAY, query="Florian Weber")
    assert not none.ok and "finde ich" in none.abstain
    full = T.calendar_find(ANNA, _fx("Kontrolle Florian Krüger"), TODAY, query="Florian Krüger")
    assert full.ok and "Gefundene Termine" in full.text_de and "Keinen Termin mit allen" not in full.text_de


def test_the_routing_prompt_names_forwarding_sending_moving_and_cancelling_as_unsupported_and_says_a_draft_is_no_answer():
    for text in (R.ROUTE_PROMPT, ):
        assert "weiterleiten" in text and "verschieben oder absagen" in text and "Entwurf ist dann KEINE Antwort" in text
