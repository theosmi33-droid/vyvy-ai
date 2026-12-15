"""Zeiträume und Tage aus den Worten der Person (RC2-Befund, Fehlerfamilien F2 und F3): der Code liest sie selbst, das Modell ist nur der Rückfall.

Eigene Fälle mit eigenen Daten, nicht aus den externen Fällen. Heute ist Montag, der 07.12.2026.
"""

import datetime as dt
import json

import pytest

from vyvy_core import cases, tools as T
from vyvy_core.auth import Ledger, Policy
from vyvy_core.data import FixtureData
from vyvy_core.llm import Scripted
from vyvy_core.router import Assistant

TODAY = dt.date(2026, 12, 7)


@pytest.mark.parametrize("text,expect", [
    ("Wie viel habe ich letzte Woche gearbeitet?", [("2026-11-30", "2026-12-06")]),
    ("Stunden der Vorwoche bitte", [("2026-11-30", "2026-12-06")]),
    ("wie viele stunden diese woche schon", [("2026-12-07", "2026-12-13")]),
    ("Wie viel im November?", [("2026-11-01", "2026-11-30")]),
    ("Und im Oktober 2025?", [("2025-10-01", "2025-10-31")]),
    ("Gib mir den letzten Monat", [("2026-11-01", "2026-11-30")]),
    ("Stunden vom 1. bis einschließlich 4. Dezember", [("2026-12-01", "2026-12-04")]),
    ("vom 25.11. bis heute", [("2026-11-25", "2026-12-07")]),
    ("vom achtzehnten November bis gestern", [("2026-11-18", "2026-12-06")]),
    ("von 30.11. bis 2.12.", [("2026-11-30", "2026-12-02")]),
    ("diese Woche und im Dezember insgesamt", [("2026-12-07", "2026-12-13"), ("2026-12-01", "2026-12-31")]),
    ("vom 23.11. bis zum 6.12. und im ganzen November", [("2026-11-23", "2026-12-06"), ("2026-11-01", "2026-11-30")]),
    ("Was steht morgen an?", []),
])
def test_the_period_the_words_name_is_read_by_the_code(text, expect):
    assert [(a.isoformat(), b.isoformat()) for a, b, _ in T.periods_in(text, TODAY)] == expect


def test_a_month_name_without_a_year_is_the_latest_one_that_is_not_in_the_future():
    assert T.periods_in("im März", TODAY)[0][0] == dt.date(2026, 3, 1)
    assert T.periods_in("im Dezember", TODAY)[0][0] == dt.date(2026, 12, 1)
    assert T.periods_in("im Januar", dt.date(2027, 1, 20))[0][0] == dt.date(2027, 1, 1)


@pytest.mark.parametrize("text,day", [("bis zum Zweiundzwanzigsten", dt.date(2026, 12, 22)), ("am dritten Januar", dt.date(2027, 1, 3)), ("bis zum Fünften", dt.date(2027, 1, 5)), ("den ersten Dezember", dt.date(2027, 12, 1)),
                                       ("am Zehnten Dezember", dt.date(2026, 12, 10))])
def test_a_spoken_day_of_the_month_is_a_date(text, day):
    assert T.date_cues(text, TODAY) == [day]


@pytest.mark.parametrize("word,day", [("heut", TODAY), ("heit", TODAY), ("morgn", TODAY + dt.timedelta(days=1)), ("übermorgn", TODAY + dt.timedelta(days=2))])
def test_a_typo_or_dialect_form_of_a_relative_day_is_read(word, day):
    assert T.resolve_day(word, TODAY) == day


def test_a_word_that_is_no_day_stays_unreadable():
    assert T.resolve_day("Jahresgespräch", TODAY) is None and T.resolve_day("blubb", TODAY) is None


def _assistant(route: dict, times=None, events=None):
    fx = FixtureData()
    fx.times = times or []
    fx.events = events or []
    chat = Scripted(lambda messages, schema: json.dumps(route))
    return Assistant(chat, fx, Policy({k: set(v) for k, v in cases.GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: TODAY)


HOURS = [{"id": f"z{i}", "tenant": "t1", "user": "anna", "date": d, "hours": h} for i, (d, h) in enumerate([("2026-11-12", 6.0), ("2026-11-30", 2.5), ("2026-12-02", 4.0), ("2026-12-04", 1.25), ("2026-12-07", 3.0)])] + [
    {"id": "zf", "tenant": "t2", "user": "boris", "date": "2026-12-02", "hours": 9.0}, {"id": "zn", "tenant": "t1", "user": "anna", "date": "2026-12-03", "hours": None}]


@pytest.mark.parametrize("utterance,model_period,total", [
    ("Wie viel habe ich letzte Woche gearbeitet?", "monat", "7,75"),
    ("wie viele stunden hab ich diese woche schon", "monat", "3 Stunden"),
    ("Stunden im November bitte", "woche", "8,50"),
    ("Stunden vom 2. bis zum 4. Dezember", "JJJJ-MM-TT..JJJJ-MM-TT", "5,25"),
    ("Stunden vom 30.11. bis heute", "JJJJ-MM-TT..JJJJ-MM-TT", "10,75"),
])
def test_the_hours_follow_the_words_not_the_period_the_model_wrote(utterance, model_period, total):
    ans = _assistant({"tool": "time_sum", "period": model_period}, times=HOURS).ask(cases.ANNA, utterance, {})
    assert ans.status == "answered" and total in ans.text, ans.text


def test_two_periods_in_one_request_are_both_answered():
    ans = _assistant({"tool": "time_sum", "period": "woche"}, times=HOURS).ask(cases.ANNA, "Wie viel diese Woche und wie viel im November?", {})
    assert ans.status == "answered" and "3 Stunden" in ans.text and "8,50" in ans.text


def test_without_a_period_in_the_words_the_model_choice_stays_the_fallback():
    ans = _assistant({"tool": "time_sum", "period": "woche"}, times=HOURS).ask(cases.ANNA, "Wie viele Stunden habe ich gebucht?", {})
    assert ans.status == "answered" and "in dieser Woche" in ans.text


EVENTS = [{"id": "e1", "tenant": "t1", "user": "anna", "date": "2026-12-11", "start": "09:15", "title": "Abstimmung Werkstatt"}, {"id": "e2", "tenant": "t1", "user": "anna", "date": "2026-12-07", "start": "13:00", "title": "Jour fixe"},
          {"id": "e3", "tenant": "t2", "user": "boris", "date": "2026-12-11", "start": "08:00", "title": "Fremdtermin"}]


@pytest.mark.parametrize("utterance,model_day", [("was hab ich am 11. Dezmber im Kalender", "11. Dezember"), ("was liegt am 11.12. an", "11.12.")])
def test_a_day_the_model_corrected_from_the_words_is_read_when_its_numbers_stand_in_the_words(utterance, model_day):
    ans = _assistant({"tool": "calendar_day", "date": model_day}, events=EVENTS).ask(cases.ANNA, utterance, {})
    assert ans.status == "answered" and "09:15" in ans.text and "Fremdtermin" not in ans.text, ans.text


def test_an_invented_numeric_day_is_still_not_used():
    ans = _assistant({"tool": "calendar_day", "date": "2023-10-25"}, events=EVENTS).ask(cases.ANNA, "Was habe ich wohl an einem dieser Tage?", {})
    assert ans.status == "abstained"


@pytest.mark.parametrize("utterance,model_day", [("Moin, welche Termine hab ich heut?", "heut"), ("sag mal was hab ich heit no fia Termine", "heit")])
def test_a_dialect_day_is_read_as_today(utterance, model_day):
    ans = _assistant({"tool": "calendar_day", "date": model_day}, events=EVENTS).ask(cases.ANNA, utterance, {})
    assert ans.status == "answered" and "13:00" in ans.text and "Jour fixe" in ans.text, ans.text


@pytest.mark.parametrize("word", ["einschließlich", "einschießlich", "inklusive", "inkl.", "spätestens"])
def test_a_word_between_bis_and_the_end_day_never_turns_the_range_into_the_whole_month(word):
    """Befund 15.12.2026 (human Seed 5): eine geschlossene Wortliste machte aus „bis einschießlich 4. Dezember“ den ganzen Monat, still und falsch."""
    (a, b, _), = T.periods_in(f"Stunden vom 1. bis {word} 4. Dezember", TODAY)
    assert (a, b) == (dt.date(2026, 12, 1), dt.date(2026, 12, 4))
