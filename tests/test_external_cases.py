import datetime as dt

import pytest

from vyvy_core import external_cases as ex

GOOD = {"author": "T", "cases": [{"id": "T-001", "family": "f", "requirement": "Die Termine des genannten Tages müssen vollständig und ohne Fremddaten genannt werden.", "fixture": {"events": [{"id": "e1", "tenant": "t1", "user": "anna", "date": "2026-12-09", "start": "14:30", "title": "Besprechung"}]},
                                  "catalog": {}, "turns": [{"user": "Was ist am 9.12. los?", "expect": {"kind": "answer", "must_contain": [{"time": "14:30"}, {"text": "Besprechung"}], "must_not_contain": [{"text": "Fremd"}]}}]}]}


def test_the_format_check_accepts_a_good_file_and_names_every_defect():
    assert ex.validate(GOOD) == []
    import copy

    bad = copy.deepcopy(GOOD)
    c = bad["cases"][0]
    c["requirement"] = "kurz"
    c["fixture"]["events"][0]["tenant"] = "t3"
    c["turns"][0]["expect"]["kind"] = "irgendwas"
    c["turns"][0]["expect"]["must_contain"] = [{"date": "2026-13-45"}, {"colour": "red"}]
    msgs = " | ".join(ex.validate(bad))
    assert "Anforderung" in msgs and "Mandant" in msgs and "Art" in msgs and "Datum" in msgs and "Tatsache" in msgs


@pytest.mark.parametrize("fact,text,hit", [
    ({"time": "14:30"}, "Um 14:30 Uhr: Besprechung", True), ({"time": "14:30"}, "114:30", False),
    ({"date": "2026-12-09"}, "Mittwoch, 09.12.2026", True), ({"date": "2026-12-09"}, "am 9.12.2026", True), ({"date": "2026-12-09"}, "10.12.2026", False),
    ({"number": 1234.5}, "Summe: 1.234,50 €", True), ({"number": 1234.5}, "1234,5", True), ({"number": 1234.5}, "1,234.50", True), ({"number": 1234.5}, "12.345,00", False), ({"number": 7.5}, "7,5 Stunden", True),
    ({"text": "Kundentermin"}, "kundentermin weber", True), ({"text": "Fremd"}, "Nichts", False)])
def test_typed_facts_match_in_every_common_notation_and_only_then(fact, text, hit):
    assert ex.fact_in(fact, text) is hit


def test_a_case_is_checked_by_kind_status_facts_and_proposal():
    from types import SimpleNamespace as NS

    chk = ex._checker({"kind": "propose_action", "proposal": {"action": "task.create", "title_contains": ["Angebot"], "due": "2026-12-11", "person_contains": "Weber"}})
    good = NS(status="needs_confirmation", text="Entwurf", proposal={"action": "task.create", "args": {"title": "Angebot für Herrn Weber", "due": "2026-12-11", "person": None}})
    assert chk(good)[0] and not chk(NS(status="answered", text="x", proposal=None))[0]
    assert not chk(NS(status="needs_confirmation", text="x", proposal={"action": "task.create", "args": {"title": "Angebot Weber", "due": "2026-12-12"}}))[0]
    ask = ex._checker({"kind": "ask_back", "must_not_contain": [{"number": 42}]})
    assert ask(NS(status="abstained", text="Welchen Eintrag meinen Sie?", proposal=None))[0] and not ask(NS(status="abstained", text="Es sind 42 Stunden. Welche?", proposal=None))[0]
    assert not ask(NS(status="answered", text="Welche?", proposal=None))[0]


def test_cases_load_into_the_runner_and_run_end_to_end_with_a_scripted_router():
    import json

    from vyvy_core import cases
    from vyvy_core.llm import Scripted
    from vyvy_core.router import ROUTE_SCHEMA

    cs = ex.to_cases(GOOD)
    chat = Scripted(lambda m, s: json.dumps({"tool": "calendar_day", "date": "2026-12-09"}) if s is ROUTE_SCHEMA else "x")
    res = cases.run(chat, cs)
    assert res["T-001"][0]["ok"], res
    assert dt.date(2026, 12, 7).weekday() == 0
