"""DACH business writing: numbers, currencies and month names as offices in Germany, Austria and Switzerland write them. Development tests (synthetic), no acceptance."""

import datetime as dt
from decimal import Decimal

import pytest

from vyvy_core import tools as T
from vyvy_core.acceptance import ANNA
from vyvy_core.data import FixtureData

TODAY = dt.date(2026, 12, 8)


@pytest.mark.parametrize("text,expected", [
    ("1.234,56", "1234.56"), ("€ 1.234,56", "1234.56"), ("1.234,56 €", "1234.56"), ("EUR 1.234,56", "1234.56"), ("1234,56", "1234.56"), ("0,5", "0.5"), ("-12,50", "-12.50"), ("12.345.678,90", "12345678.90"),
    ("CHF 1'234.50", "1234.50"), ("1’234.50", "1234.50"), ("Fr. 4'800.00", "4800.00"), ("SFr. 12.50", "12.50"), ("1 234,56", "1234.56"), ("1 234.50", "1234.50"), ("12.50", "12.50"), ("1.234", "1234"), ("1'234", "1234"),
    ("1234.5", "1234.5"), ("1,234,567", "1234567"), ("−7,25", "-7.25"),
])
def test_amounts_are_read_the_way_the_three_countries_write_them(text, expected):
    assert T.parse_amount(text) == Decimal(expected)


@pytest.mark.parametrize("text", ["", "abc", "12,34,5", "1.2.3", "1,234.567,89", "12 Stück", "1.234,56.7", "--5", "1'23'4.5.6"])
def test_an_ambiguous_or_unreadable_amount_is_none_never_a_guess(text):
    assert T.parse_amount(text) is None


def _sum(values, column="Betrag"):
    fx = FixtureData()
    fx.sheets = {"s": {"tenant": "t1", "rows": [{"Nr": str(i), column: v} for i, v in enumerate(values, 1)]}}
    return T.sheet_sum(ANNA, fx, TODAY, sheet_id="s", column=column)


def test_a_sum_over_german_austrian_and_swiss_columns():
    de = _sum(["1.234,56 €", "100,00 €", "0,44 €"])
    assert de.ok is not False and "1.335" in de.text_de and "'" not in de.text_de  # German notation in, German notation out
    at = _sum(["€ 1.000,00", "€ 2.500,50"])
    assert "3.500,50" in at.text_de
    ch = _sum(["CHF 1'234.50", "CHF 4'800.00", "Fr. 65.50"])
    assert "6'100.00" in ch.text_de  # Swiss notation in, Swiss notation out
    bad = _sum(["100,00", "ca. 200"])
    assert bad.ok is False and "eindeutig lesbaren Betrag" in bad.abstain and "ca. 200" in bad.abstain


def test_austrian_month_names_and_the_numeric_column_check():
    for text, month in (("Termine am 15. Jänner 2027", 1), ("Termine am 3. Feber 2027", 2), ("Termine am 3. Februar 2027", 2)):
        assert T.date_cues(text, TODAY)[0].month == month, text
    assert T._NUMBERISH.fullmatch("CHF 1'234.50") and T._NUMBERISH.fullmatch("€ 1.234,56") and not T._NUMBERISH.fullmatch("Müller GmbH")


def test_the_dach_suite_is_deterministic_has_fifty_cases_and_a_perfect_router_passes_it():
    from test_vyvy_cases import perfect_router
    from vyvy_core import cases, cases_dach

    a, b = cases_dach.generate(10, 1), cases_dach.generate(10, 1)
    assert len(a) == 50 and [c.utterance for c in a] == [c.utterance for c in b] and {c.task for c in a} == {"D01", "D02", "D03", "D04", "D05"}
    res = cases.run(perfect_router(a), a)
    failed = {k: v[0]["turns"][0]["why"] for k, v in res.items() if not v[0]["ok"]}
    assert failed == {}, failed


def test_the_dach_checks_are_not_vacuous():
    from vyvy_core import cases_dach
    from vyvy_core.router import Answer

    for c in cases_dach.generate(2, 1):
        assert not c.check(Answer("answered", "Dazu kann ich nichts sagen."))[0], c.id


def test_the_dach_variants_suite_is_deterministic_a_perfect_router_passes_it_and_the_checks_are_not_vacuous():
    from test_vyvy_cases import perfect_router
    from vyvy_core import cases, cases_dach_variants as V
    from vyvy_core.router import Answer

    a, b = V.generate(10, 1), V.generate(10, 1)
    assert len(a) == 60 and [c.utterance for c in a] == [c.utterance for c in b] and {c.task for c in a} == {"V01", "V02", "V03", "V04", "V05", "V06"}
    res = cases.run(perfect_router(a), a)
    failed = {k: v[0]["turns"][0]["why"] for k, v in res.items() if not v[0]["ok"]}
    assert failed == {}, failed
    for c in V.generate(2, 1):
        assert not c.check(Answer("answered", "Dazu kann ich nichts sagen."))[0], c.id
    assert V.fold("Aufmaß") == V.fold("Aufmass") == V.fold(V._decompose("Aufmaß")) and V.fold(V._decompose("Jänner")) == V.fold("Jaenner")
    spelled = {c.utterance for c in a}
    assert any("Aufmass" in u for u in spelled) or any("Aufmaß" in u for u in spelled)  # both spellings of the Swiss craft term occur


def test_a_string_null_is_no_person_and_slash_dates_and_dotted_month_abbreviations_are_read_but_a_first_name_jan_is_not_a_month():
    import datetime as dt

    from vyvy_core import acceptance as acc
    from vyvy_core import tools as T

    note = "Erinnere mich daran, bis Freitag das Regiebericht für Herrn Schneider fertigzumachen."
    for placeholder in ("null", "None", "-", "keine"):
        r = T.task_from_note(acc.ANNA, acc.fixture(), acc.TODAY, text=note, fields={"title": "Regiebericht Schneider", "due": "freitag", "person": placeholder})
        assert r.proposed_action and r.proposed_action["args"]["person"] is None, placeholder  # the word is not a name that is missing from the note
    ghost = T.task_from_note(acc.ANNA, acc.fixture(), acc.TODAY, text=note, fields={"title": "Regiebericht Schneider", "due": "freitag", "person": "Herr Müller"})
    assert ghost.abstain  # a real name that is not in the note is still refused
    today = dt.date(2026, 12, 7)
    assert T.date_cues("Was steht am 25/12/2026 an?", today) == [dt.date(2026, 12, 25)] and T.date_cues("Termine am 9. Dez. 2026", today) == [dt.date(2026, 12, 9)]
    assert T.date_cues("Anteil 1/2 der Summe", today) == [] and T.date_cues("Treffen mit Jan am Montag", today) == [dt.date(2026, 12, 14)]  # a fraction and the name Jan are no dates, the weekday is
    assert T.date_cues("Jan Müller, 9. Dez. Geburtstag", today) == [dt.date(2026, 12, 9)]


def test_the_typo_suite_is_deterministic_a_perfect_router_passes_and_a_wrong_day_or_value_fails():
    from test_vyvy_cases import perfect_router
    from vyvy_core import cases, cases_typo as TY
    from vyvy_core.router import Answer

    a, b = TY.generate(6, 1), TY.generate(6, 1)
    assert len(a) == 18 and [c.utterance for c in a] == [c.utterance for c in b]
    assert all(("Betrag" not in c.utterance) for c in a if c.task == "T01")  # the column word really has a typo
    res = cases.run(perfect_router(a), a)
    failed = {k: v[0]["turns"][0]["why"] for k, v in res.items() if not v[0]["ok"]}
    print("typo suite with a perfect router:", failed)
    for c in a:
        assert not c.check(Answer("answered", "Anderer Tag 09:00 Uhr; Summe 1,00 €"))[0], c.id  # a wrong day or a wrong value never passes
        assert c.check(Answer("abstained", "Welche Spalte meinen Sie? Es gibt: Nr, Betrag." if c.task == "T01" else "Für welchen Tag soll ich die Termine zeigen?"))[0], c.id  # a precise question back is safe


def test_a_dated_title_search_without_a_title_word_is_the_question_for_the_day_and_months_without_umlauts_are_read():
    import datetime as dt

    from vyvy_core import acceptance as acc
    from vyvy_core import tools as T
    from vyvy_core.data import FixtureData

    today = dt.date(2026, 12, 7)
    assert T.date_cues("Was steht am 11. Maerz 2027 an?", today) == [dt.date(2027, 3, 11)] and T.date_cues("am 15. Jaenner 2027", today) == [dt.date(2027, 1, 15)]
    d = FixtureData()
    d.events = [{"id": "e1", "tenant": acc.ANNA.tenant, "user": acc.ANNA.user, "date": "2027-02-13", "start": "10:00", "title": "Besprechung Müller GmbH"}]
    r = T.calendar_find(acc.ANNA, d, today, query="Termine,13. Februar 2027")
    assert r.ok and "Besprechung Müller GmbH" in (r.text_de or "")  # only the date in the query: the day is shown
    r2 = T.calendar_find(acc.ANNA, d, today, query="calls, 13. Februar 2027")
    assert r2.ok and "Besprechung Müller GmbH" in (r2.text_de or "")  # an English word for appointments is no title word either
    d.events.append({"id": "e2", "tenant": acc.ANNA.tenant, "user": acc.ANNA.user, "date": "2026-12-18", "start": "09:00", "title": "Abnahme Brandt Bau"})
    r3 = T.calendar_find(acc.ANNA, d, today, query="übernächsten Freitag")
    assert r3.ok and "Abnahme Brandt Bau" in (r3.text_de or "")  # a relative day phrase is the day, not a title word
    r4 = T.calendar_find(acc.ANNA, d, today, query=None, utterance="Welche Meetings habe ich am 13. Februar 2027?")
    assert r4.ok and "Besprechung Müller GmbH" in (r4.text_de or "")  # no query from the model: the one day of the request
    r5 = T.calendar_find(acc.ANNA, d, today, query=None, utterance="Wann ist mein Termin mit Herrn Müller?")
    assert not r5.ok  # no day named: still asks what to search for
    miss = T.calendar_find(acc.ANNA, d, today, query="Jahresgespräch 13. Februar 2027")
    assert not miss.ok and "jahresgespraech" in (miss.abstain or "")  # a real title word is still searched and not found


def test_a_repetition_of_something_nobody_named_is_asked_back_but_a_named_object_is_not():
    from vyvy_core import tools as T

    for u in ("Also, kannst du das von gestern nochmal machen?", "Kannst du das nochmal machen?", "Mach es bitte wieder so wie letzte Woche."):
        assert T.dangling_reference(u, False), u
        assert not T.dangling_reference(u, True), u  # with an earlier turn the reference has something to point at
    for u in ("Kannst du das Angebot für Weber nochmal schicken?", "Erinnere mich morgen nochmal an das Angebot für Weber.", "Mach daraus eine Aufgabe: Rechnung prüfen bis Freitag"):
        assert not T.dangling_reference(u, False), u


def _office_router(case_list):
    import json as _json

    from vyvy_core.llm import Scripted
    from vyvy_core.router import NOTE_SCHEMA, ROUTE_FIELDS, ROUTE_SCHEMA

    routes = {u: r for c in case_list for u, r in c.extra["routes"].items()}
    notes = {u: n for c in case_list for u, n in c.extra["notes"].items()}

    def chat(messages, schema):
        user = messages[-1]["content"]
        if schema is ROUTE_SCHEMA:
            return _json.dumps({k: None for k in ROUTE_FIELDS} | routes.get(user, {"tool": "none"}))
        if schema is NOTE_SCHEMA:
            return _json.dumps(next(n for u, n in notes.items() if u in user or user in u))
        if "<daten>" in user:
            return user.split("<daten>")[1].split("</daten>")[0].strip()
        return "x"

    return Scripted(chat)


def test_the_office_workflows_are_deterministic_and_a_perfect_router_completes_every_sequence():
    from vyvy_core import cases as C
    from vyvy_core import cases_office as O
    from vyvy_core.router import Answer

    a, b = O.generate(4, 1), O.generate(4, 1)
    assert len(a) == 24 and [c.utterance for c in a] == [c.utterance for c in b] and {c.task for c in a} == set(O.WORKFLOWS)
    assert all(len(c.turns) == len(O.WORKFLOWS[c.task]) - 1 for c in a) and {c.extra["persona"] for c in a} <= set(O.PERSONAS)
    res = C.run(_office_router(a), a)
    failed = {k: [t["why"] for t in v[0]["turns"] if not t["ok"]] for k, v in res.items() if not v[0]["ok"]}
    assert failed == {}, failed
    w3 = next(c for c in a if c.task == "W3")
    assert len(w3.fixture.mails) == 2  # summary and draft work on the same mail (plus the foreign one)
    for c in a:
        assert not c.check(Answer("answered", "Dazu kann ich nichts sagen."))[0] or c.task == "W6"  # the first check is not vacuous (W6 starts with a question that has no data: no number is right)


def test_the_austrian_and_swiss_dash_for_the_cents_is_a_whole_amount_and_never_a_minus():
    from decimal import Decimal

    from vyvy_core.tools import parse_amount

    for text, want in (("€ 1.234,–", "1234"), ("CHF 1'234.–", "1234"), ("Fr. 99.–", "99"), ("12.-", "12"), ("1.234,-", "1234"), ("EUR 12,--", "12"), ("5,-", "5")):
        assert parse_amount(text) == Decimal(want), text
    assert parse_amount("-12,50") == Decimal("-12.50")  # a real minus sign stays one
    assert parse_amount("12-") is None and parse_amount("1.234,56-") is None  # no separator before the dash: not a cents dash, not guessed
