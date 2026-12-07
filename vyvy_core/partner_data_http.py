"""`PartnerData` over the read interfaces that the partner application already has (docs/product-interfaces.md, read on 08.12.2026). No second authorisation, no second storage.

  tasks       GET /api/v1/tasks                       (scope=own; id, title, due_date JJJJ-MM-TT, status OPEN|IN_PROGRESS|BLOCKED|DONE, assigned_user)
  time        GET /api/v1/zeit/entries                (start, end local days inclusive; duration_seconds; start_at UTC)
  calendar    GET /api/calendar/events?start&end      (start_at UTC or all-day dates; status; the host returns only calendars the person may read)
  mail        GET /api/mailbox/mailbox/thread/<id>    (messages with full text; attachments with id, file name, size)
  attachments GET /email/thread/<thread>/attachment/<id>  (bytes), listed from the thread
  documents   GET /api/upload-v2/mandate/datei        (bytes of a file of the office's storage, read by the universal input engine)
  sheets      GET /api/upload-v2/mandate/tabelle      (pages of cells as display text; numbers in German notation, no raw number)
  projects    GET /api/v1/projects/<id>               (project record; the host has no list of required fields, so `PROJECT_REQUIRED` maps the engine's labels to record fields: a product decision, configurable)

The host application owns the authenticated transport. `transport(path, params) -> dict | list` returns parsed JSON; `fetch(path, params) -> bytes` returns a body (attachments, files). Both raise
`HostError(status, code)` for an HTTP error answer and `HostUnavailable` (an OSError) for a timeout or a broken connection. This adapter sends NO identity field (tenant, user, role) and never
builds an object id from the person's words; it is bound to ONE session, so `tenant` is the session's tenant and `owner_of` answers "this tenant" only for objects that the host just delivered
to this session (404 and 403 mean unknown). Everything it returns is DATA: sizes are bounded, shapes are checked, malformed rows are dropped and counted, never guessed.
Times: the host stores instants in UTC; days and clock times shown to the person are local (`TZ`, Europe/Berlin).
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Callable
from zoneinfo import ZoneInfo

from . import inputs
from .auth import Identity

TZ = ZoneInfo("Europe/Berlin")
MAX_ROWS = 5000
PAGE = 200
PROJECT_REQUIRED = {"Budget": "budget_amount", "Starttermin": "starts_on", "Auftraggeber": "customer_name", "Ansprechpartner": "contact_person", "Verantwortlich": "owner_id"}  # product decision, configurable


class HostError(Exception):
    def __init__(self, status: int, code: str = "") -> None:
        super().__init__(f"{status} {code}")
        self.status, self.code = status, code


class HostUnavailable(OSError):
    pass


def _local(instant: str) -> dt.datetime | None:
    try:
        d = dt.datetime.fromisoformat(instant.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    return (d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)).astimezone(TZ)


def _plain_number(display: str, kind: str) -> str:
    """Cell display text to the notation of the engine: a number keeps the German form without currency or percent sign."""
    s = str(display).strip()
    return re.sub(r"\s*[€$%]|\s*(?:EUR|USD)\b", "", s).strip() if kind == "n" else s


class PartnerHttpData:
    def __init__(self, transport: Callable[[str, dict], dict | list], fetch: Callable[[str, dict], bytes], tenant: str, project_required: dict[str, str] | None = None) -> None:
        self.transport, self.fetch, self.tenant = transport, fetch, tenant
        self.project_required = project_required or PROJECT_REQUIRED
        self.dropped = 0  # rows the host delivered in a shape that was not understood

    def _get(self, path: str, params: dict | None = None):
        try:
            return self.transport(path, params or {})
        except HostError as e:
            if e.status in (403, 404):  # not visible for this session: the same as not there
                return None
            raise

    # ---- tasks, time, calendar -----------------------------------------------------------------------------------------------------------------------------------------
    def tasks(self, who: Identity) -> list[dict]:
        rows, offset = [], 0
        while offset < MAX_ROWS:
            page = self._get("/api/v1/tasks", {"scope": "own", "status": "ALL", "limit": PAGE, "offset": offset})
            if not isinstance(page, dict) or not isinstance(page.get("items"), list):
                break
            for t in page["items"]:
                if isinstance(t, dict) and isinstance(t.get("id"), str) and isinstance(t.get("title"), str):
                    due = t.get("due_date")
                    rows.append({"id": t["id"], "tenant": self.tenant, "user": who.user, "title": t["title"], "due": due if isinstance(due, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", due) else None, "done": t.get("status") == "DONE"})
                else:
                    self.dropped += 1
            if not page.get("has_more"):
                break
            offset += PAGE
        return rows

    def time_entries(self, who: Identity, start: dt.date, end: dt.date) -> list[dict]:
        rows, offset = [], 0
        while offset < MAX_ROWS:
            page = self._get("/api/v1/zeit/entries", {"start": start.isoformat(), "end": end.isoformat(), "limit": 2000, "offset": offset})
            entries = page.get("entries") if isinstance(page, dict) else None
            if not isinstance(entries, list):
                break
            for e in entries:
                local = _local(e.get("start_at", "")) if isinstance(e, dict) else None
                secs = e.get("duration_seconds") if isinstance(e, dict) else None
                if local is None or not isinstance(secs, (int, float)):  # a running timer (no duration yet) or an unreadable row is not a booked time
                    self.dropped += 1
                    continue
                rows.append({"id": str(e.get("id")), "tenant": self.tenant, "user": who.user, "date": local.date().isoformat(), "hours": round(secs / 3600, 4)})
            if len(entries) < 2000:
                break
            offset += 2000
        return rows

    def calendar(self, who: Identity, day: dt.date) -> list[dict]:
        page = self._get("/api/calendar/events", {"start": (day - dt.timedelta(days=1)).isoformat(), "end": (day + dt.timedelta(days=1)).isoformat()})  # wider window: the host's boundary rule is not relied on
        out = []
        for e in (page.get("events") if isinstance(page, dict) else None) or []:
            if not isinstance(e, dict) or e.get("status") == "cancelled" or not isinstance(e.get("title"), str):
                continue
            if e.get("all_day"):
                d = str(e.get("start_date") or e.get("start_at") or "")[:10]
                start = "00:00"
                end_d = str(e.get("end_date") or e.get("end_at") or "")[:10]  # all-day end is exclusive
                covers = d <= day.isoformat() < (end_d or "9999")
                if not covers:
                    continue
            else:
                local = _local(str(e.get("start_at") or e.get("starts_at") or ""))
                if local is None or local.date() != day:
                    continue
                start = local.strftime("%H:%M")
            out.append({"id": str(e.get("event_id") or e.get("id")), "tenant": self.tenant, "user": who.user, "date": day.isoformat(), "start": start, "title": e["title"]})
        return sorted(out, key=lambda r: (r["start"], r["title"]))

    # ---- mail and attachments --------------------------------------------------------------------------------------------------------------------------------------------
    def _thread(self, mail_id: str) -> dict | None:
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", mail_id or ""):
            return None
        doc = self._get(f"/api/mailbox/mailbox/thread/{mail_id}")
        return doc if isinstance(doc, dict) and doc.get("ok") and isinstance(doc.get("messages"), list) else None

    def mail(self, who: Identity, mail_id: str) -> dict | None:
        t = self._thread(mail_id)
        msgs = [m for m in (t or {}).get("messages", []) if isinstance(m, dict)]
        if not msgs:
            return None
        inbound = [m for m in msgs if m.get("direction") == "inbound"] or msgs
        last = inbound[-1]
        return {"id": mail_id, "tenant": self.tenant, "user": who.user, "from": str(last.get("from_redacted", "")), "subject": str(last.get("subject") or last.get("subject_redacted") or ""), "body": str(last.get("body") or last.get("redacted_text") or "")}

    def mail_files(self, who: Identity, mail_id: str) -> list[tuple[str, bytes]]:
        """For `AttachmentData`: (file name, bytes) of every non-inline attachment of the thread; an attachment the host cannot deliver is skipped (the report of AttachmentData says so)."""
        t = self._thread(mail_id)
        out = []
        for m in (t or {}).get("messages", []):
            for a in m.get("attachments", []) if isinstance(m, dict) else []:
                if not isinstance(a, dict) or a.get("is_inline") or not isinstance(a.get("id"), (str, int)):
                    continue
                try:
                    out.append((str(a.get("filename_redacted") or "anhang"), self.fetch(f"/email/thread/{mail_id}/attachment/{a['id']}", {})))
                except HostError:
                    continue
        return out

    # ---- documents, sheets, projects ------------------------------------------------------------------------------------------------------------------------------------
    def document_pages(self, who: Identity, doc_id: str):
        try:
            data = self.fetch("/api/upload-v2/mandate/datei", {"id": doc_id})
        except HostError as e:
            if e.status in (403, 404):
                return None
            raise
        ex = inputs.extract(data, "")
        if ex.status not in ("ok", "partial") or ex.kind in {"xlsx", "xlsm", "csv", "ods"} or not ex.units:
            return None
        return [u.text for u in ex.units][:MAX_ROWS]

    def sheet(self, who: Identity, sheet_id: str):
        rows, start = [], 0
        while start < MAX_ROWS:
            page = self._get("/api/upload-v2/mandate/tabelle", {"id": sheet_id, "blatt": 0, "start": start, "anzahl": PAGE})
            data = page.get("data") if isinstance(page, dict) and page.get("ok") else None
            if not isinstance(data, dict) or not isinstance(data.get("zeilen"), list):
                return None if start == 0 else self._rows(rows)
            for r in data["zeilen"]:
                rows.append([_plain_number(c[0], c[1]) if isinstance(c, list) and len(c) == 2 else "" for c in (r or [])])
            if not data.get("mehr"):
                break
            start += PAGE
        return self._rows(rows)

    @staticmethod
    def _rows(rows: list[list[str]]):
        if len(rows) < 2:
            return None
        head = [h or f"Spalte{i + 1}" for i, h in enumerate(rows[0])]
        return [{h: (r[i] if i < len(r) else "") for i, h in enumerate(head)} for r in rows[1:]]

    def project(self, who: Identity, project_id: str) -> dict | None:
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", project_id or ""):
            return None
        p = self._get(f"/api/v1/projects/{project_id}")
        if not isinstance(p, dict) or not isinstance(p.get("name"), str):
            return None
        known = {label: str(p[field]) for label, field in self.project_required.items() if p.get(field) not in (None, "", [])}
        return {"id": project_id, "tenant": self.tenant, "name": p["name"], "required": list(self.project_required), "known": known}

    # ---- ownership: what the host delivered to THIS session belongs to its tenant -----------------------------------------------------------------------------------------------
    def owner_of(self, object_type: str, object_id: str) -> str | None:
        probe = {"mail": lambda: self._thread(object_id), "project": lambda: self.project(Identity("", self.tenant, frozenset()), object_id), "doc": lambda: self.document_pages(Identity("", self.tenant, frozenset()), object_id) is not None or None,
                 "sheet": lambda: self.sheet(Identity("", self.tenant, frozenset()), object_id)}.get(object_type)
        return self.tenant if probe and probe() else None
