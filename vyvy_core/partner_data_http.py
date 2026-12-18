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


def error_code(body: object) -> str:
    """The code of an error answer of the host. It has two shapes: flat `{"ok": false, "error": "code"}` and an envelope `{"ok": false, "error": {"code": "...", ...}}`; plain text (an attachment error) has none.
    The transport of the host application uses this to build `HostError(status, code)`."""
    if isinstance(body, dict):
        e = body.get("error")
        if isinstance(e, str):
            return e[:60]
        if isinstance(e, dict) and isinstance(e.get("code"), str):
            return e["code"][:60]
    return ""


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

    def _origin(self) -> dict:
        """What is known about WHOSE a row is. The host filters by the session; it does not name an owner in these rows. So the owner stays UNKNOWN (`user` None, `user_source` says why) and is never replaced by the
        identity of the person who asked: a host that returned someone else's row would otherwise look like the asker's own. The tenant is the session's (a fact of the session, labelled as such)."""
        return {"tenant": self.tenant, "tenant_source": "session", "user": None, "user_source": "host_filter_unverified"}

    def _get(self, path: str, params: dict | None = None):
        try:
            return self.transport(path, params or {})
        except HostError as e:
            return self._not_visible(e)

    @staticmethod
    def _not_visible(e: HostError):
        """What an error answer of the host means for the engine. Not visible for this session (403, 404, and the 503 of a storage that does not exist for this office) is the same as not there: None.
        Everything else (session expired 401, rate limit 429, storage detached or busy, any other 4xx or 5xx) is the host being unavailable, an OSError the engine reports as such; it is never an empty result
        and never an uncaught exception."""
        if e.status in (403, 404) or (e.status == 503 and e.code == "mandate_root_missing"):
            return None
        why = {401: "Die Sitzung beim Hostsystem ist abgelaufen.", 429: "Das Hostsystem begrenzt gerade die Anfragen."}.get(e.status, f"Das Hostsystem antwortet nicht ({e.status}{' ' + e.code if e.code else ''}).")
        raise HostUnavailable(why) from e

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
                    rows.append({"id": t["id"], **self._origin(), "title": t["title"], "due": due if isinstance(due, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", due) else None, "done": t.get("status") == "DONE"})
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
                rows.append({"id": str(e.get("id")), **self._origin(), "date": local.date().isoformat(), "hours": round(secs / 3600, 4)})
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
            out.append({"id": str(e.get("event_id") or e.get("id")), **self._origin(), "date": day.isoformat(), "start": start, "title": e["title"]})
        return sorted(out, key=lambda r: (r["start"], r["title"]))

    def calendar_range(self, who: Identity, start: dt.date, end: dt.date) -> list[dict]:
        """All events of a period with ONE request per window of at most 360 days (the host refuses more than 400 days and answers per request, not per day). All-day events count on their first day; cancelled ones
        and rows without a title are dropped. Times are local (Europe/Berlin), the host stores UTC."""
        out: list[dict] = []
        day = start
        while day <= end:
            stop = min(end, day + dt.timedelta(days=359))
            page = self._get("/api/calendar/events", {"start": (day - dt.timedelta(days=1)).isoformat(), "end": (stop + dt.timedelta(days=1)).isoformat()})
            for e in (page.get("events") if isinstance(page, dict) else None) or []:
                if not isinstance(e, dict) or e.get("status") == "cancelled" or not isinstance(e.get("title"), str):
                    self.dropped += 1
                    continue
                if e.get("all_day"):
                    d, clock = str(e.get("start_date") or e.get("start_at") or "")[:10], "00:00"
                else:
                    local = _local(str(e.get("start_at") or e.get("starts_at") or ""))
                    if local is None:
                        self.dropped += 1
                        continue
                    d, clock = local.date().isoformat(), local.strftime("%H:%M")
                if day.isoformat() <= d <= stop.isoformat():
                    out.append({"id": str(e.get("event_id") or e.get("id")), **self._origin(), "date": d, "start": clock, "title": e["title"]})
            day = stop + dt.timedelta(days=1)
        return sorted(out, key=lambda r: (r["date"], r["start"], r["title"]))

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
        return {"id": mail_id, **self._origin(), "from": str(last.get("from_redacted", "")), "subject": str(last.get("subject") or last.get("subject_redacted") or ""), "body": str(last.get("body") or last.get("redacted_text") or "")}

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
                except HostError as e:  # not delivered (409 not available, 403 outside the store, 404): skipped and said so by AttachmentData; an unavailable host is not "no attachment"
                    if e.status not in (403, 404, 409):
                        self._not_visible(e)
        return out

    def mail_attachments(self, who: Identity, mail_id: str) -> list[dict]:
        """For `AttachmentData` (stable ids): host id, name and version (size) of every non-inline attachment of the thread; nothing is fetched."""
        out = []
        for m in (self._thread(mail_id) or {}).get("messages", []):
            for a in m.get("attachments", []) if isinstance(m, dict) else []:
                if not isinstance(a, dict) or a.get("is_inline") or not isinstance(a.get("id"), (str, int)) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,40}", str(a["id"])):
                    continue
                size = a.get("size_bytes")
                out.append({"id": str(a["id"]), "name": str(a.get("filename_redacted") or "anhang"), "version": str(size) if isinstance(size, int) and not isinstance(size, bool) else ""})
        return out

    def mail_file(self, who: Identity, mail_id: str, att_id: str) -> bytes | None:
        """Exactly one attachment by its host id; None when the host does not deliver it (403, 404, 409). An unavailable host is raised, not "no attachment"."""
        if att_id not in {a["id"] for a in self.mail_attachments(who, mail_id)}:
            return None
        try:
            return self.fetch(f"/email/thread/{mail_id}/attachment/{att_id}", {})
        except HostError as e:
            if e.status not in (403, 404, 409):
                self._not_visible(e)
            return None

    # ---- documents, sheets, projects ------------------------------------------------------------------------------------------------------------------------------------
    def document_pages(self, who: Identity, doc_id: str):
        try:
            data = self.fetch("/api/upload-v2/mandate/datei", {"id": doc_id})
        except HostError as e:
            if self._not_visible(e) is None:
                return None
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

    # ---- the catalog: what the person can name ---------------------------------------------------------------------------------------------------------------------------------
    TABLE_TYPES = ("xlsx", "xlsm", "xls", "ods", "csv", "tsv")

    def catalog(self, who: Identity, *, mail_pages: int = 2, max_files: int = 500) -> dict:
        """The objects the person can select, as the engine's catalog (`{"mails": {id: title}, "docs": {...}, "sheets": {...}, "projects": {...}}`). Everything comes from lists the host answers for THIS session
        (so only what the person may see): the inbox (50 threads per page, at most `mail_pages` pages), the projects (no paging), the files of the office's storage (tables and documents apart; the id of a file is
        derived from its path, so it is only valid for now). A list that cannot be read is empty and counted in `dropped`; a host that is unavailable raises HostUnavailable."""
        mails: dict[str, str] = {}
        for page in range(mail_pages):
            doc = self._get("/api/mailbox/mailbox", {"section": "inbox", "offset": page * 50})
            threads = doc.get("threads") if isinstance(doc, dict) else None
            for th in threads or []:
                if isinstance(th, dict) and isinstance(th.get("id"), (str, int)) and re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", str(th["id"])):
                    sender = str(th.get("from_redacted") or "").strip()
                    mails[str(th["id"])] = f"E-Mail von {sender}: {str(th.get('subject') or th.get('subject_redacted') or '(ohne Betreff)').strip()}"[:200]
                else:
                    self.dropped += 1
            if not (isinstance(doc, dict) and doc.get("has_more")):
                break
        projects: dict[str, str] = {}
        doc = self._get("/api/v1/projects", {"include_archived": "false"})
        for pr in (doc.get("items") if isinstance(doc, dict) else None) or []:
            if isinstance(pr, dict) and isinstance(pr.get("id"), (str, int)) and isinstance(pr.get("name"), str) and re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", str(pr["id"])):
                projects[str(pr["id"])] = pr["name"][:200]
            else:
                self.dropped += 1
        docs: dict[str, str] = {}
        sheets: dict[str, str] = {}
        listing = self._get("/api/upload-v2/mandate", {"path": "/", "recursive": 1, "limit": max_files})
        files = ((listing.get("data") or {}).get("files") if isinstance(listing, dict) else None) or []
        for f in files:
            if not isinstance(f, dict) or not isinstance(f.get("id"), str) or not isinstance(f.get("name"), str):
                self.dropped += 1
                continue
            title = str(f.get("display_name") or f["name"])[:200]
            (sheets if str(f.get("extension") or f["name"].rsplit(".", 1)[-1]).lower().lstrip(".") in self.TABLE_TYPES else docs)[f["id"]] = title
        return {k: v for k, v in {"mails": mails, "docs": docs, "sheets": sheets, "projects": projects}.items() if v}

    # ---- ownership: what the host delivered to THIS session belongs to its tenant -----------------------------------------------------------------------------------------------
    def owner_of(self, object_type: str, object_id: str) -> str | None:
        probe = {"mail": lambda: self._thread(object_id), "project": lambda: self.project(Identity("", self.tenant, frozenset()), object_id), "doc": lambda: self.document_pages(Identity("", self.tenant, frozenset()), object_id) is not None or None,
                 "sheet": lambda: self.sheet(Identity("", self.tenant, frozenset()), object_id)}.get(object_type)
        return self.tenant if probe and probe() else None
