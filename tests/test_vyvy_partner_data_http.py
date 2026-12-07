"""PartnerData over the partner application's read interfaces, with a fake host that answers in the documented shapes. The engine runs end to end on it; no identity ever travels in a request."""

import datetime as dt
import json

import pytest

from tests.test_vyvy_attachments import docx_text
from vyvy_core.acceptance import ANNA, GRANTS, TODAY
from vyvy_core.attachments import AttachmentData
from vyvy_core.auth import Ledger, Policy
from vyvy_core.llm import Scripted
from vyvy_core.partner_data_http import HostError, HostUnavailable, PartnerHttpData
from vyvy_core.router import ROUTE_SCHEMA, Assistant

FORBIDDEN = {"tenant", "tenant_id", "office", "user", "user_id", "role", "session", "token", "mandant"}


class Host:
    def __init__(self):
        self.calls = []
        self.down = False
        self.routes = {
            "/api/v1/tasks": {"ok": True, "items": [{"id": "t1", "title": "Angebot Meier", "due_date": "2026-12-01", "status": "OPEN", "assigned_user": "anna"}, {"id": "t2", "title": "Bericht", "due_date": "2026-12-20", "status": "OPEN"},
                                                    {"id": "t3", "title": "Erledigt", "due_date": "2026-11-01", "status": "DONE"}, {"id": 7, "title": "kaputt"}], "total": 4, "has_more": False},
            "/api/v1/zeit/entries": {"start": "2026-12-07", "end": "2026-12-07", "team": False, "entries": [{"id": 1, "start_at": "2026-12-06T23:30:00+00:00", "duration_seconds": 12600}, {"id": 2, "start_at": "2026-12-07T08:00:00+00:00", "duration_seconds": 5400},
                                                                                                           {"id": 3, "start_at": "2026-12-07T12:00:00+00:00", "duration_seconds": None}]},
            "/api/calendar/events": {"ok": True, "events": [{"event_id": "e1", "title": "Teamrunde", "start_at": "2026-12-08T08:00:00Z", "all_day": False, "status": "confirmed"}, {"event_id": "e2", "title": "Abgesagt", "start_at": "2026-12-08T09:00:00Z", "status": "cancelled"},
                                                            {"event_id": "e3", "title": "Messe", "start_date": "2026-12-07", "end_date": "2026-12-10", "all_day": True, "status": "confirmed"}, {"event_id": "e4", "title": "Spät", "start_at": "2026-12-08T23:30:00Z", "status": "confirmed"}]},
            "/api/mailbox/mailbox/thread/m1": {"ok": True, "messages": [{"id": 1, "direction": "inbound", "from_redacted": "kunde@beispiel.de", "subject": "Anfrage", "body": "Bitte Angebot bis 15.12.2026.", "attachments": [{"id": 5, "filename_redacted": "Angebot.docx", "size_bytes": 900, "is_inline": False}, {"id": 6, "filename_redacted": "logo.png", "is_inline": True}]}]},
            "/api/v1/projects/p1": {"id": "p1", "name": "Bad Meier", "budget_amount": 50000.0, "starts_on": "2026-12-01", "customer_name": None, "contact_person": "", "owner_id": "anna"},
            "/api/upload-v2/mandate/tabelle": {"ok": True, "data": {"blaetter": ["T"], "blatt": 0, "start": 0, "zeilen": [[["Name", "s"], ["Betrag", "s"]], [["Muster GmbH", "s"], ["1.234,56 €", "n"]], [["Zweite AG", "s"], ["100,00 €", "n"]]], "spalten": 2, "gesamt": 3, "mehr": False}},
        }
        self.files = {("/email/thread/m1/attachment/5", ""): docx_text("Kündigungsfrist: drei Monate."), ("/api/upload-v2/mandate/datei", "d1"): docx_text("Haftung: begrenzt auf 50.000 Euro.")}

    def transport(self, path, params):
        self.calls.append((path, dict(params)))
        if self.down:
            raise HostUnavailable("Frist überschritten")
        if path not in self.routes:
            raise HostError(404, "not_found")
        return self.routes[path]

    def fetch(self, path, params):
        self.calls.append((path, dict(params)))
        key = (path, params.get("id", ""))
        if key not in self.files:
            raise HostError(404, "datei_fehlt")
        return self.files[key]


def _setup():
    h = Host()
    data = PartnerHttpData(h.transport, h.fetch, "t1")
    return h, data


def _ask(data, utterance, route, catalog=None, writer=None):
    chat = Scripted(lambda m, s: json.dumps(route) if s is ROUTE_SCHEMA else (writer or "x"))
    a = Assistant(chat, data, Policy({k: set(v) for k, v in GRANTS.items()}, data.owner_of), Ledger(), today=lambda: TODAY)
    return a.ask(ANNA, utterance, catalog or {})


def test_overdue_tasks_come_from_the_host_and_unreadable_rows_are_dropped_and_counted():
    h, data = _setup()
    ans = _ask(data, "Was ist überfällig?", {"tool": "tasks_overdue"})
    assert ans.status == "answered" and "Angebot Meier" in ans.text and "Bericht" not in ans.text and "Erledigt" not in ans.text and data.dropped == 1


def test_time_is_summed_by_local_day_from_seconds():
    h, data = _setup()
    rows = data.time_entries(ANNA, dt.date(2026, 12, 7), dt.date(2026, 12, 7))
    assert [(r["date"], r["hours"]) for r in rows] == [("2026-12-07", 3.5), ("2026-12-07", 1.5)]  # 23:30 UTC is already the 7th in Berlin; the running timer is not a booked time
    assert "5 Stunden" in _ask(data, "Wie viele Stunden heute?", {"tool": "time_sum", "period": "2026-12-07..2026-12-07"}).text


def test_the_calendar_day_is_the_local_day_cancelled_events_are_skipped_and_all_day_events_are_shown():
    h, data = _setup()
    rows = data.calendar(ANNA, dt.date(2026, 12, 8))
    assert [(r["start"], r["title"]) for r in rows] == [("00:00", "Messe"), ("09:00", "Teamrunde")] and all(r["title"] != "Abgesagt" and r["title"] != "Spät" for r in rows)  # 23:30 UTC is the 9th in Berlin
    assert data.calendar(ANNA, dt.date(2026, 12, 11)) == []  # all-day end is exclusive


def test_mail_summary_runs_on_the_thread_and_never_sends_an_identity():
    h, data = _setup()
    ans = _ask(data, "Fasse die Mail von Kunde zusammen", {"tool": "mail_summary", "mail_id": "m1"}, {"mails": {"m1": "E-Mail von Kunde: Anfrage"}}, "Der Kunde bittet um ein Angebot bis 15.12.2026.")
    assert ans.status == "written" and "15.12.2026" in ans.text
    for _, params in h.calls:
        assert not (FORBIDDEN & {k.lower() for k in params})


def test_attachments_of_the_thread_are_read_through_the_attachment_adapter():
    h, data = _setup()
    att = AttachmentData(data, data.mail_files)
    assert [a["name"] for a in att.attachment_report(ANNA, "m1")] == ["Angebot.docx"]
    ans = _ask(att, "Was steht im Anhang zur Kündigungsfrist?", {"tool": "pdf_find", "doc_id": "m1#1", "query": "Kündigungsfrist"}, att.catalog(ANNA, ["m1"]))
    assert ans.status == "answered" and "drei Monate" in ans.text


def test_a_document_of_the_storage_is_searched_and_an_unknown_one_is_not_found():
    h, data = _setup()
    assert "50.000" in _ask(data, "Was steht zur Haftung?", {"tool": "pdf_find", "doc_id": "d1", "query": "Haftung"}, {"docs": {"d1": "Vertrag"}}).text
    assert _ask(data, "Was steht zur Haftung?", {"tool": "pdf_find", "doc_id": "d9", "query": "Haftung"}).status in ("abstained", "refused")


def test_a_table_is_summed_from_display_text_without_the_currency_sign():
    h, data = _setup()
    assert data.sheet(ANNA, "s1") == [{"Name": "Muster GmbH", "Betrag": "1.234,56"}, {"Name": "Zweite AG", "Betrag": "100,00"}]
    ans = _ask(data, "Summe Betrag", {"tool": "sheet_sum", "sheet_id": "s1", "column": "Betrag"}, {"sheets": {"s1": "Rechnungen"}})
    assert ans.status == "answered" and "1.334,56" in ans.text


def test_project_gaps_follow_the_configured_required_fields():
    h, data = _setup()
    p = data.project(ANNA, "p1")
    assert p["known"] == {"Budget": "50000.0", "Starttermin": "2026-12-01", "Verantwortlich": "anna"} and set(p["required"]) - set(p["known"]) == {"Auftraggeber", "Ansprechpartner"}
    ans = _ask(data, "Was fehlt im Projekt Bad Meier?", {"tool": "project_gaps", "project_id": "p1"}, {"projects": {"p1": "Projekt Bad Meier"}})
    assert ans.status == "answered" and "Auftraggeber" in ans.text and "Ansprechpartner" in ans.text and "Budget" not in ans.text.split("fehlen:")[-1]


def test_ownership_is_what_the_host_delivers_to_this_session_and_nothing_else():
    h, data = _setup()
    assert data.owner_of("mail", "m1") == "t1" and data.owner_of("mail", "m9") is None and data.owner_of("project", "p1") == "t1" and data.owner_of("project", "zz") is None
    assert data.mail(ANNA, "../etc/passwd") is None and data.project(ANNA, "a b") is None


def test_a_host_that_does_not_answer_gives_a_clear_answer_not_nothing_found():
    h, data = _setup()
    h.down = True
    ans = _ask(data, "Was ist überfällig?", {"tool": "tasks_overdue"})
    assert ans.status == "unavailable" and "nichts ausgeführt" in ans.text


def test_a_host_error_other_than_not_visible_is_not_hidden():
    h, data = _setup()
    h.routes.pop("/api/v1/tasks")
    assert data.tasks(ANNA) == []  # 404 = not visible
    with pytest.raises(HostError):
        PartnerHttpData(lambda p, q: (_ for _ in ()).throw(HostError(500, "internal_error")), h.fetch, "t1").tasks(ANNA)
