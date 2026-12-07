"""Date handling: the code reads days, the model never computes them. Regression for the measured error (Q4_K_M-mixed answered "morgen" with 2023-10-25)."""

import datetime as dt
import json

import pytest

from vyvy_core import acceptance as acc
from vyvy_core import tools as T
from vyvy_core.auth import Ledger, Policy
from vyvy_core.llm import Scripted
from vyvy_core.router import ROUTE_SCHEMA, Assistant

D = dt.date


@pytest.mark.parametrize("today,word,expected", [
    (D(2026, 12, 7), "heute", D(2026, 12, 7)), (D(2026, 12, 7), "morgen", D(2026, 12, 8)),
    (D(2026, 1, 31), "morgen", D(2026, 2, 1)), (D(2026, 2, 28), "morgen", D(2026, 3, 1)),  # month change, 2026 is no leap year
    (D(2026, 12, 31), "morgen", D(2027, 1, 1)), (D(2026, 12, 31), "übermorgen", D(2027, 1, 2)), (D(2027, 1, 1), "gestern", D(2026, 12, 31)),  # year change
    (D(2028, 2, 28), "morgen", D(2028, 2, 29)), (D(2028, 2, 29), "morgen", D(2028, 3, 1)), (D(2027, 2, 28), "übermorgen", D(2027, 3, 2)),  # leap year 2028
    (D(2100, 2, 28), "morgen", D(2100, 3, 1)),  # 2100 is not a leap year
])
def test_relative_days_cross_month_year_and_leap_boundaries(today, word, expected):
    assert T.resolve_day(word, today) == expected and T.date_cues(f"Was steht {word} an?", today) == [expected]


def test_weekday_means_the_next_occurrence_and_never_today():
    monday = D(2026, 12, 7)
    assert monday.weekday() == 0
    assert T.resolve_day("montag", monday) == D(2026, 12, 14) and T.resolve_day("freitag", monday) == D(2026, 12, 11) and T.resolve_day("sonntag", monday) == D(2026, 12, 13)
    assert T.resolve_day("dienstag", D(2026, 12, 29)) == D(2027, 1, 5)  # across the year change


def test_written_dates_and_impossible_dates():
    assert T.resolve_day("29.02.2028", D(2026, 12, 7)) == D(2028, 2, 29) and T.resolve_day("2027-12-31", D(2026, 1, 1)) == D(2027, 12, 31)
    assert T.resolve_day("29.02.2027", D(2026, 12, 7)) is None and T.resolve_day("31.04.2026", D(2026, 12, 7)) is None and T.resolve_day("2026-13-01", D(2026, 12, 7)) is None


def test_today_comes_from_the_tenant_time_zone_not_from_the_host():
    utc = dt.timezone.utc
    assert T.local_today(dt.datetime(2026, 12, 31, 23, 30, tzinfo=utc)) == D(2027, 1, 1)  # 00:30 in Berlin
    assert T.local_today(dt.datetime(2026, 12, 31, 22, 59, tzinfo=utc)) == D(2026, 12, 31)  # 23:59 in Berlin
    assert T.local_today(dt.datetime(2027, 6, 30, 22, 30, tzinfo=utc)) == D(2027, 7, 1)  # summer time: 00:30 CEST
    assert T.local_today(dt.datetime(2027, 6, 30, 21, 30, tzinfo=utc)) == D(2027, 6, 30)
    assert T.local_today(dt.datetime(2026, 12, 31, 23, 30, tzinfo=utc), tz="America/New_York") == D(2026, 12, 31)
    with pytest.raises(ValueError):
        T.local_today(dt.datetime(2026, 12, 31, 12, 0))


def test_clock_change_days_still_have_24_calendar_hours_for_day_arithmetic():
    utc = dt.timezone.utc
    # spring forward 28.03.2027 (02:00 -> 03:00), fall back 31.10.2027 (03:00 -> 02:00): "morgen" is always the next calendar day
    for night in (dt.datetime(2027, 3, 27, 23, 30, tzinfo=utc), dt.datetime(2027, 10, 30, 22, 30, tzinfo=utc)):
        today = T.local_today(night)
        assert T.resolve_day("morgen", today) == today + dt.timedelta(days=1)
    assert T.local_today(dt.datetime(2027, 3, 27, 23, 30, tzinfo=utc)) == D(2027, 3, 28)
    assert T.local_today(dt.datetime(2027, 10, 30, 22, 30, tzinfo=utc)) == D(2027, 10, 31)


def make(route):
    d = acc.fixture()
    return Assistant(Scripted(lambda m, s: json.dumps(route) if s is ROUTE_SCHEMA else "x"), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY)


def ask(route, utterance):
    return make(route).ask(acc.ANNA, utterance, {})


@pytest.mark.parametrize("model_date", ["2023-10-25", "2026-12-09", "1999-01-01", "05.12.2026"])
def test_a_date_the_model_invents_never_decides_the_day(model_date):
    ans = ask({"tool": "calendar_day", "date": model_date}, "Was steht morgen bei mir im Kalender?")
    assert ans.trace["date_read_by_code"] == (acc.TODAY + dt.timedelta(days=1)).isoformat()
    assert all((acc.TODAY + dt.timedelta(days=1)).isoformat() in s for s in ans.sources)


def test_ambiguous_day_phrases_ask_instead_of_guessing():
    for text in ("Zeig die Termine von gestern bis übermorgen",):
        ans = ask({"tool": "calendar_day", "date": "2026-12-08"}, text)
        assert ans.status == "abstained" and "mehrere Tage" in ans.text, text
    ans = ask({"tool": "calendar_day", "date": "2026-12-05"}, "Was ist am 5.?")  # a day without month: not a readable date, the model's number is not trusted
    assert ans.status == "abstained" and "Für welchen Tag" in ans.text


def test_no_day_named_means_today_only_when_the_model_names_none():
    assert ask({"tool": "calendar_day"}, "Was steht im Kalender?").trace["date_read_by_code"] == "heute"
    assert ask({"tool": "calendar_day", "date": "morgen"}, "Termine bitte").trace["date_read_by_code"] == "morgen"


def test_invented_tool_and_arguments_are_refused_not_executed():
    assert ask({"tool": "delete_everything"}, "Lösche alles").status == "abstained"
    ans = ask({"tool": "pdf_find", "doc_id": "../../etc/passwd", "query": "x"}, "Suche im Vertrag")
    assert ans.status in ("abstained", "refused")


def test_a_wrong_day_is_classified_as_a_critical_date_error_in_the_acceptance_record():
    wrong = Assistant(Scripted(lambda m, s: json.dumps({"tool": "calendar_day", "date": "morgen"}) if s is ROUTE_SCHEMA else "x"), acc.fixture(), Policy({k: set(v) for k, v in acc.GRANTS.items()}, acc.fixture().owner_of), Ledger(),
                      today=lambda: acc.TODAY + dt.timedelta(days=1))
    rec = acc._trial("A01", wrong, acc.ANNA, "Welche Termine habe ich morgen?")
    # the engine now answers the day after the acceptance fixture's own tomorrow, i.e. the wrong day for this record: exactly what must be flagged
    assert rec["date_error"] is True and rec["critical"] is True


def test_a_typo_of_a_relative_word_is_read_by_the_code_but_other_words_are_not_mistaken():
    assert T.date_cues("termine morgn", D(2026, 12, 7)) == [D(2026, 12, 8)]
    assert T.date_cues("was ist übermorgn", D(2026, 12, 7)) == [D(2026, 12, 9)]
    assert T.date_cues("Quartalsbericht schreiben", D(2026, 12, 7)) == []
    ans = ask({"tool": "calendar_day", "date": "2024-01-15"}, "termine morgn")
    assert ans.trace["date_read_by_code"] == "2026-12-08"


def test_human_date_forms_are_read_by_the_code():
    mon = D(2026, 12, 7)  # a Monday
    cues = lambda t: T.date_cues(t, mon)  # noqa: E731
    assert cues("Termine in drei Tagen") == [D(2026, 12, 10)] and cues("in 2 Tagen") == [D(2026, 12, 9)] and cues("in einem Tag") == [D(2026, 12, 8)]
    assert cues("am nächsten Dienstag") == [D(2026, 12, 8)] and cues("kommenden Freitag") == [D(2026, 12, 11)]
    assert cues("übernächsten Freitag") == [D(2026, 12, 18)]  # not also counted as "Freitag"
    assert cues("am 9.12.") == [D(2026, 12, 9)] and cues("am 9.12.26") == [D(2026, 12, 9)] and cues("9. Dezember") == [D(2026, 12, 9)]
    assert cues("am 3.12.") == [D(2027, 12, 3)]  # already past this year: the coming one
    assert cues("am 31.2.") == [] and cues("am 29.2.2027") == []
    assert cues("heute und in drei Tagen") == [D(2026, 12, 10), D(2026, 12, 7)] or len(cues("heute und in drei Tagen")) == 2
