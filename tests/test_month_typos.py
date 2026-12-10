"""A month name with ONE typo behind a written day number is read as that month (vyvy_core/tools.py fix_month_typos); nothing else is touched. Wrong dates are worse than unread ones: every limit has a negative control."""

from __future__ import annotations

import datetime as dt

import pytest

from vyvy_core import acceptance as acc
from vyvy_core import tools as T
from vyvy_core.acceptance import ANNA, TODAY


@pytest.mark.parametrize("text,month", [("Frist am 16. Deezmber 2026", 12), ("bis 16. Dezmber", 12), ("Termin 14. Dezemebr", 12), ("am 5. Augsut", 8), ("Rechnung vom 12. Septembr", 9),
                                          ("Vertrag 2. Oktobre", 10), ("zum 20. Novmber", 11), ("am 17. Janaur", 1), ("bis 3. Fabruar", 2), ("am 9. Aprill", 4)])
def test_a_month_with_one_typo_behind_a_written_day_is_read(text, month):
    cues = T.date_cues(text, TODAY)
    assert len(cues) == 1 and cues[0].month == month, (text, cues)


@pytest.mark.parametrize("text", [
    "Position 5. Dezimal", "Kapitel 3 Obtober", "10 Dezembre", "Montag 3 Augusta", "12 Septemberr", "am 5. Aufgabenliste", "Termin 14. Dezmeebr",   # no context, a name, a different word, two typos
    "Ordner 7. Ostern", "Nr. 12. Dezimalzahl", "am 31. Märzz", "am 3. Mia", "Besprechung 8. Julli"])
def test_a_word_that_is_no_one_typo_month_or_has_no_date_context_stays_unread(text):
    assert T.fix_month_typos(text) == text, text


def test_an_exact_month_and_a_day_outside_the_calendar_are_never_rewritten():
    assert T.fix_month_typos("am 16. Dezember 2026") == "am 16. Dezember 2026"
    assert T.fix_month_typos("am 45. Deezmber") == "am 45. Deezmber"  # 45 is no day
    assert T.fix_month_typos("am 0. Deezmber") == "am 0. Deezmber"


def test_a_task_note_with_a_month_typo_gets_the_right_deadline_and_a_plain_wrong_month_still_asks_or_stays_without():
    r = T.task_from_note(ANNA, acc.fixture(), TODAY, text="aufgabe angebot lange bis 16. Deezmber 2026", fields={"title": "angebot lange", "due": None, "person": None})
    assert r.ok and r.proposed_action["args"]["due"] == dt.date(2026, 12, 16).isoformat()
    none = T.task_from_note(ANNA, acc.fixture(), TODAY, text="aufgabe angebot lange bis 16. Dexxmbxr 2026", fields={"title": "angebot lange", "due": "2026-12-16", "person": None})
    assert none.ok and none.proposed_action["args"]["due"] is None  # two typos: not read, and the date the model made up is dropped
