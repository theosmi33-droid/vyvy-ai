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
    att = AttachmentData(data, listing=data.mail_attachments, fetch=data.mail_file)
    assert [a["name"] for a in att.attachment_report(ANNA, "m1")] == ["Angebot.docx"]
    ans = _ask(att, "Was steht im Anhang zur Kündigungsfrist?", {"tool": "pdf_find", "doc_id": "m1#5~900", "query": "Kündigungsfrist"}, att.catalog(ANNA, ["m1"]))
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
    with pytest.raises(HostUnavailable):  # an unavailable host is an OSError the engine reports, never an empty result and never an uncaught exception
        PartnerHttpData(lambda p, q: (_ for _ in ()).throw(HostError(500, "internal_error")), h.fetch, "t1").tasks(ANNA)


# ---- review of the host's read interfaces (08.12.2026, read from the code of the host, not from a running instance: simulation fixtures) ----------------------------------------------------------------

def _raising(status, code=""):
    def transport(path, params):
        raise HostError(status, code)
    return transport


def test_the_error_answers_of_the_host_mean_not_visible_or_unavailable_never_a_crash():
    from vyvy_core.partner_data_http import error_code

    assert error_code({"ok": False, "error": "mandate_root_missing"}) == "mandate_root_missing" and error_code({"ok": False, "error": {"code": "device_revoked", "message": "x"}}) == "device_revoked"
    assert error_code("Anhang nicht gefunden") == "" and error_code(None) == ""
    gone = PartnerHttpData(_raising(503, "mandate_root_missing"), lambda p, q: (_ for _ in ()).throw(HostError(503, "mandate_root_missing")), "t1")
    assert gone.sheet(ANNA, "x") is None and gone.document_pages(ANNA, "d") is None  # a storage that does not exist for this office: not there, existence of a foreign one is not revealed
    for status, code in ((503, "ablage_getrennt"), (401, ""), (429, "rate_limited"), (400, "page_invalid")):
        with pytest.raises(HostUnavailable):
            PartnerHttpData(_raising(status, code), lambda p, q: b"", "t1").sheet(ANNA, "x")
    with pytest.raises(HostUnavailable, match="Sitzung"):
        PartnerHttpData(_raising(401), lambda p, q: b"", "t1").tasks(ANNA)


def test_a_period_of_events_is_one_request_per_360_days_with_local_times_and_without_cancelled_ones():
    calls = []

    def transport(path, params):
        calls.append(dict(params))
        return {"ok": True, "events": [{"event_id": "a", "title": "Spät", "start_at": "2026-12-08T22:30:00Z", "all_day": False, "status": "confirmed"}, {"event_id": "b", "title": "Weg", "start_at": "2026-12-09T08:00:00Z", "status": "cancelled"},
                                       {"event_id": "c", "title": "Messe", "start_date": "2026-12-10", "end_date": "2026-12-12", "all_day": True}, {"event_id": "d", "title": 5}]}

    h = PartnerHttpData(transport, lambda p, q: b"", "t1")
    rows = h.calendar_range(ANNA, dt.date(2026, 12, 7), dt.date(2026, 12, 31))
    assert len(calls) == 1 and [(r["date"], r["start"], r["title"]) for r in rows] == [("2026-12-08", "23:30", "Spät"), ("2026-12-10", "00:00", "Messe")] and h.dropped == 2
    calls.clear()
    h.calendar_range(ANNA, dt.date(2026, 1, 1), dt.date(2027, 12, 31))
    assert len(calls) == 3 and all((dt.date.fromisoformat(c["end"]) - dt.date.fromisoformat(c["start"])).days <= 362 for c in calls)  # the host refuses windows over 400 days


def test_a_server_path_of_an_attachment_never_reaches_the_engine():
    thread = {"ok": True, "messages": [{"id": 1, "direction": "inbound", "from_redacted": "kunde@beispiel.de", "subject": "Anfrage", "body": "Text", "attachments": [
        {"id": 5, "filename_redacted": "a.docx", "is_inline": 0, "content_ref_json": {"status": "accepted", "storage_path": "/srv/privat/mandant-7/a.docx"}, "content_ref": "{\"storage_path\": \"/srv/privat\"}"}]}]}
    h = PartnerHttpData(lambda p, q: thread, lambda p, q: b"x", "t1")
    mail = h.mail(ANNA, "m1")
    assert "/srv" not in json.dumps(mail) and "storage_path" not in json.dumps(mail)
    assert [n for n, _ in h.mail_files(ANNA, "m1")] == ["a.docx"]


def test_the_catalog_comes_from_the_lists_the_host_answers_for_this_session():
    routes = {"/api/mailbox/mailbox": {"ok": True, "threads": [{"id": 11, "from_redacted": "Frau Köhler", "subject": "Lieferverzug"}, {"id": "t/../x", "subject": "böse"}], "has_more": False},
              "/api/v1/projects": {"items": [{"id": "p1", "name": "Neubau Kita"}, {"id": 3, "name": 5}], "total": 2},
              "/api/upload-v2/mandate": {"ok": True, "data": {"files": [{"id": "ZG9j", "name": "vertrag.pdf", "display_name": "Mietvertrag Gewerbestraße", "extension": "PDF"}, {"id": "dGFi", "name": "kosten.xlsx", "extension": "xlsx"}, {"name": "ohne-id.txt"}]}}}
    seen = []

    def transport(path, params):
        seen.append((path, dict(params)))
        return routes[path]

    h = PartnerHttpData(transport, lambda p, q: b"", "t1")
    cat = h.catalog(ANNA)
    assert cat == {"mails": {"11": "E-Mail von Frau Köhler: Lieferverzug"}, "docs": {"ZG9j": "Mietvertrag Gewerbestraße"}, "sheets": {"dGFi": "kosten.xlsx"}, "projects": {"p1": "Neubau Kita"}} and h.dropped == 3
    assert not any(k in {"tenant", "tenant_id", "user", "role"} for _, q in seen for k in q)  # no identity travels as a parameter
