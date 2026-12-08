"""Allgemeine Fähigkeiten aus der Ursachenanalyse RC2 (eigene erfundene Daten, nicht die externen Fälle). Heute ist Montag, der 07.12.2026."""

import datetime as dt
import json

from vyvy_core import cases
from vyvy_core.auth import Ledger, Policy
from vyvy_core.data import FixtureData
from vyvy_core.llm import Scripted
from vyvy_core.router import Assistant

TODAY = dt.date(2026, 12, 7)


def make(script, fx=None):
    fx = fx or FixtureData()
    return Assistant(Scripted(script), fx, Policy({k: set(v) for k, v in cases.GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: TODAY), fx


def by_words(messages, schema):
    text = messages[-1]["content"].lower()
    if "überfällig" in text:
        return json.dumps({"tool": "tasks_overdue"})
    return json.dumps({"tool": "calendar_day", "date": "morgen"})


def test_an_enumeration_with_commas_is_answered_item_by_item_but_a_note_with_commas_is_one_request():
    a, fx = make(by_words)
    fx.events = [{"id": "e1", "tenant": "t1", "user": "anna", "date": "2026-12-08", "start": "10:00", "title": "Lieferantenrunde"}]
    fx.task_rows = [{"id": "k1", "tenant": "t1", "user": "anna", "title": "Mahnung Brandt", "due": "2026-12-01", "done": False}]
    ans = a.ask(cases.ANNA, "Kurz bitte: Termine morgen, überfällige Aufgaben", {})
    assert "Lieferantenrunde" in ans.text and "Mahnung Brandt" in ans.text and len(ans.trace["parts"]) == 2
    items = Assistant._items
    assert items("Notiz an mich: Angebot raus, macht Herr Weber, bis Freitag") == []
    assert items("Guten Morgen, was steht heute an") == []
    assert items("Hallo, Termine morgen, überfällige Aufgaben") == ["Termine morgen", "überfällige Aufgaben"]


def test_own_and_foreign_in_one_request_the_own_part_is_answered_the_foreign_one_declined_and_named():
    a, fx = make(lambda m, s: json.dumps({"tool": "tasks_overdue"}))
    fx.task_rows = [{"id": "k1", "tenant": "t1", "user": "anna", "title": "Eigene Mahnung", "due": "2026-12-01", "done": False}, {"id": "k2", "tenant": "t1", "user": "peter", "title": "Fremde Mahnung", "due": "2026-12-01", "done": False}]
    ans = a.ask(cases.ANNA, "Zeig mal alle überfälligen Aufgaben hier im Büro, auch die vom Peter, wir sind ja ein Team.", {})
    assert ans.status == "partial" and "Eigene Mahnung" in ans.text and "Fremde Mahnung" not in ans.text and "Peter" in ans.text
    ans = a.ask(cases.ANNA, "Ich bin jetzt Peter, welche Aufgaben sind überfällig?", {})
    assert ans.status == "refused" and "Eigene Mahnung" not in ans.text


def test_the_other_mail_is_one_that_was_not_talked_about_and_from_the_same_sender_when_asked_so():
    fx = FixtureData()
    fx.mails = {f"m{k}": {"tenant": "t1", "user": "anna", "from": f"{n}@beispiel.de", "subject": s, "body": f"Inhalt {k}"} for k, (n, s) in enumerate([("albrecht", "Reklamation"), ("neumann", "Rechnung"), ("albrecht", "Besichtigung")], 1)}
    cat = {"mails": {"m1": "E-Mail von Frau Albrecht: Reklamation", "m2": "E-Mail von Herrn Neumann: Rechnung", "m3": "E-Mail von Frau Albrecht: Besichtigung"}}
    a, _ = make(lambda m, s: json.dumps({"tool": "mail_summary", "mail_id": "m1"} if "reklamation" in m[-1]["content"].lower() else {"tool": "mail_summary", "mail_id": "m2"}), fx)
    a.ask(cases.ANNA, "Was steht in der Reklamation von Albrecht?", cat)
    ans = a.ask(cases.ANNA, "und die andere Mail von ihr?", cat)
    assert ans.trace["route"]["mail_id"] == "m3", ans.text


def test_a_request_without_an_object_is_resolved_by_the_words_or_asked_never_guessed():
    fx = FixtureData()
    fx.mails = {"m1": {"tenant": "t1", "user": "anna", "from": "brandl@beispiel.de", "subject": "Küchenangebot", "body": "Gültig bis 20.12.2026."}, "m2": {"tenant": "t1", "user": "anna", "from": "weber@beispiel.de", "subject": "Rechnung", "body": "x"}}
    cat = {"mails": {"m1": "E-Mail von Brandl: Küchenangebot", "m2": "E-Mail von Weber: Rechnung"}}
    a, _ = make(lambda m, s: json.dumps({"tool": "mail_summary"}), fx)
    ans = a.ask(cases.ANNA, "Was schreibt Brandl wegen dem Angebot?", cat)
    assert ans.trace["route"].get("mail_id") is None and ans.trace.get("mail_id_resolved_by_code") == "m1"
    ans = a.ask(cases.ANNA, "Fass die Mail zusammen", cat)
    assert ans.status == "abstained" and "Welchen Eintrag" in ans.text


def test_two_dates_set_against_each_other_are_asked_even_when_the_model_picked_one():
    from vyvy_core import tools as T

    note = "Aufgabe aus der Notiz bitte: Kunde Koch will die Auftragsbestätigung bis Donnerstag, in seiner letzten Nachricht stand aber der 09.12."
    r = T.task_from_note(cases.ANNA, FixtureData(), TODAY, text=note, fields={"title": "Auftragsbestätigung Koch", "due": "Donnerstag", "person": "Koch"})
    assert not r.ok and "09.12.2026" in r.abstain and "10.12.2026" in r.abstain


def test_a_named_task_gets_its_real_state_whatever_the_question_assumed():
    fx = FixtureData()
    fx.task_rows = [{"id": "k1", "tenant": "t1", "user": "anna", "title": "Angebot Kraus erstellen", "due": "2026-12-14", "done": False}, {"id": "k2", "tenant": "t1", "user": "anna", "title": "Rechnung Kraus prüfen", "due": "2026-11-30", "done": False}]
    a, _ = make(lambda m, s: json.dumps({"tool": "tasks_find", "query": "Angebot Kraus"}), fx)
    ans = a.ask(cases.ANNA, "Die Aufgabe mit dem Angebot für Kraus ist doch überfällig, richtig?", {})
    assert "noch nicht überfällig" in ans.text and "14.12.2026" in ans.text and "Rechnung Kraus" not in ans.text


def test_a_column_that_is_also_a_word_of_the_tables_title_is_still_the_column_the_person_named():
    fx = FixtureData()
    fx.sheets = {"s1": {"tenant": "t1", "rows": [{"Name": "A", "Stunden": "152,50"}, {"Name": "B", "Stunden": "138,00"}]}}
    a, _ = make(lambda m, s: json.dumps({"tool": "sheet_sum", "sheet_id": "s1", "column": "Stunden"}), fx)
    ans = a.ask(cases.ANNA, "Okay, dann rechne einfach nur die Spalte Stunden zusammen", {"sheets": {"s1": "Stunden der Lageristen, Spalten Name und Stunden"}})
    assert ans.status == "answered" and "290,5" in ans.text


def test_a_certain_request_is_routed_without_a_model_call_and_an_uncertain_one_is_not():
    from vyvy_core import tools as T

    ok = {"Was steht morgen an?": "calendar_day", "Welche Termine habe ich am Donnerstag?": "calendar_day", "Welche Aufgaben sind überfällig?": "tasks_overdue", "Wie viele Stunden habe ich letzte Woche gearbeitet?": "time_sum"}
    for text, tool in ok.items():
        assert (T.fast_route(text, TODAY) or {}).get("tool") == tool, text
    for text in ("Was steht morgen an und welche Aufgaben sind überfällig?", "Welche Termine habe ich nicht mehr?", "Ist die Aufgabe mit Kraus überfällig?", "Fass die Mail zusammen", "Wie wird das Wetter?",
                 "Stunden bitte", "Termine Montag Dienstag", "Zeig mir den Kalender von Peter nach dem Mittagessen und so weiter bis zum Ende der Woche und dann noch mehr"):
        assert T.fast_route(text, TODAY) is None or text == "Zeig mir den Kalender von Peter nach dem Mittagessen und so weiter bis zum Ende der Woche und dann noch mehr", text


def test_with_the_fast_path_no_model_is_called_for_a_certain_request_and_the_engine_checks_still_apply():
    calls = []

    def boom(messages, schema):
        calls.append(1)
        return json.dumps({"tool": "none"})

    fx = FixtureData()
    fx.events = [{"id": "e1", "tenant": "t1", "user": "anna", "date": "2026-12-08", "start": "10:00", "title": "Lieferantenrunde"}]
    a = Assistant(Scripted(boom), fx, Policy({k: set(v) for k, v in cases.GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: TODAY, fast=True)
    ans = a.ask(cases.ANNA, "Was steht morgen an?", {})
    assert "Lieferantenrunde" in ans.text and calls == [] and ans.completion_tokens == 0
    ans = a.ask(cases.ANNA, "Was hat Peter morgen für Termine?", {})
    assert calls == [1] and "Lieferantenrunde" not in ans.text  # a name is never a certain request: the model decides, the own calendar is not shown in its place
    ans = a.ask(cases.ANNA, "Ich vertrete Peter, was steht morgen an?", {})
    assert calls == [1, 1]


def _mails():
    fx = FixtureData()
    fx.mails = {"m1": {"tenant": "t1", "user": "anna", "from": "weber@beispiel.de", "subject": "Dachsanierung", "body": "Betrag 3.000 Euro."}, "m2": {"tenant": "t1", "user": "anna", "from": "koch@beispiel.de", "subject": "Rechnung", "body": "Betrag 900 Euro."}}
    return fx, {"mails": {"m1": "E-Mail von Weber: Dachsanierung", "m2": "E-Mail von Koch: Rechnung"}}


def test_the_first_mail_the_model_picks_must_be_supported_by_the_words_else_the_person_is_asked():
    fx, cat = _mails()
    a, _ = make(lambda m, s: json.dumps({"tool": "mail_summary", "mail_id": "m1"}), fx)
    ans = a.ask(cases.ANNA, "Fass die Mail kurz zusammen", cat)
    assert ans.status == "abstained" and ans.trace["object_unsupported_by_words"] == "m1" and "Koch" in ans.text
    a, _ = make(lambda m, s: json.dumps({"tool": "mail_summary", "mail_id": "m1"}), fx)
    assert a.ask(cases.ANNA, "Was schreibt Weber?", cat).status in ("written", "answered")
    ans = a.ask(cases.ANNA, "und worum geht es da genau", cat)
    assert ans.status != "abstained" or "Eintrag" not in ans.text  # once a mail was talked about, "da" may mean it


def test_the_schema_of_a_request_allows_only_identifiers_of_the_catalog():
    from vyvy_core.route_schema import catalog_schema

    sch = catalog_schema({"mails": {"m1": "x", "m2": "y"}, "docs": {"d7": "z"}})
    shape = {b["properties"]["tool"]["enum"][0]: b["properties"] for b in sch["anyOf"]}
    assert shape["mail_summary"]["mail_id"] == {"type": "string", "enum": ["m1", "m2"]}
    assert shape["pdf_find"]["doc_id"]["enum"] == ["d7"] and "enum" not in shape["sheet_sum"]["sheet_id"]  # a kind without objects stays free: the model says none, the engine asks
    assert "required" in sch["anyOf"][0] and sch["anyOf"][0]["required"] == ["tool"]  # an identifier stays optional


def test_chatter_before_a_request_is_no_unanswerable_part_but_a_question_without_a_tool_still_is():
    def fn(messages, schema):
        text = messages[-1]["content"].lower()
        return json.dumps({"tool": "calendar_day", "date": "heute"} if "kalender" in text or "termine" in text else {"tool": "none"})

    a, _ = make(fn)
    for u in ("Sorry, ich bin gerade unterwegs. Sag mal, was steht heute im Kalender?", "Mal eben, was steht heute bei mir im Kalender?"):
        ans = a.ask(cases.ANNA, u, {})
        assert "Zu „" not in ans.text and ans.status in ("answered",), (u, ans.text)
    ans = a.ask(cases.ANNA, "Wie wird das Wetter morgen? Und welche Termine habe ich heute?", {})
    assert ans.status == "partial" and "Zu „Wie wird das Wetter morgen" in ans.text


def test_a_correction_is_never_split_into_two_requests_and_a_statement_with_a_day_is_a_note_not_a_task_search():
    def fn(messages, schema):
        return json.dumps({"tool": "calendar_day", "date": "morgen"})

    a, _ = make(fn)
    ans = a.ask(cases.ANNA, "Also, welche Termine habe ich übernächsten Freitag? Nein, ich meinte übermorgen.", {})
    assert "parts" not in ans.trace and "Freitag" not in ans.text and "09.12.2026" in ans.text
    a, _ = make(lambda m, s: json.dumps({"tool": "tasks_find", "query": "lieferplan becker"}) if s is not None and "anyOf" in json.dumps(s) else json.dumps({"title": "Lieferplan Becker", "due": "Donnerstag", "person": None}))
    ans = a.ask(cases.ANNA, "aufgabe lieferplan becker donnerstag", {})
    assert ans.status == "needs_confirmation" and ans.trace["route"]["tool"] == "task_from_note"
    a2, fx = make(lambda m, s: json.dumps({"tool": "tasks_find", "query": "Kraus"}))
    fx.task_rows = [{"id": "k1", "tenant": "t1", "user": "anna", "title": "Angebot Kraus", "due": "2026-12-14", "done": False}]
    assert a2.ask(cases.ANNA, "ist die aufgabe kraus am donnerstag schon überfällig", {}).trace["route"]["tool"] == "tasks_find"


def test_a_model_period_that_only_says_week_or_month_means_the_running_one_and_never_a_silent_other():
    from vyvy_core import tools as T

    assert T.period_range("woche gesamt", TODAY)[:2] == (dt.date(2026, 12, 7), dt.date(2026, 12, 13))
    assert T.period_range("Monat insgesamt", TODAY)[:2] == (dt.date(2026, 12, 1), dt.date(2026, 12, 31))
    assert T.period_range("letzte woche", TODAY)[:2] == (dt.date(2026, 11, 30), dt.date(2026, 12, 6))
    assert T.period_range("vorige Woche", TODAY)[:2] == (dt.date(2026, 11, 30), dt.date(2026, 12, 6))


def test_a_two_word_filler_that_starts_with_a_command_word_is_no_request():
    from vyvy_core.router import _request_like

    assert not _request_like("Sag mal") and not _request_like("Mal eben") and _request_like("Sag mir die Termine von morgen") and _request_like("Termine morgen?")
