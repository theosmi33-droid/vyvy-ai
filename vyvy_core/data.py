"""The data the engine may use: an interface that the partner application implements, and an in-memory implementation with synthetic fixtures for tests.

Every record carries its tenant. The engine never sees data of another tenant: the provider filters by the identity it is given, and the policy checks object ownership
again before an action. Fixtures here are synthetic and contain no customer data.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Protocol

from .auth import Identity


class PartnerData(Protocol):
    def calendar(self, who: Identity, day: dt.date) -> list[dict]: ...
    def tasks(self, who: Identity) -> list[dict]: ...
    def time_entries(self, who: Identity, start: dt.date, end: dt.date) -> list[dict]: ...
    def mail(self, who: Identity, mail_id: str) -> dict | None: ...
    def document_pages(self, who: Identity, doc_id: str) -> list[str] | None: ...
    def sheet(self, who: Identity, sheet_id: str) -> list[dict] | None: ...
    def project(self, who: Identity, project_id: str) -> dict | None: ...
    def owner_of(self, object_type: str, object_id: str) -> str | None: ...


@dataclass
class FixtureData:
    events: list[dict] = field(default_factory=list)  # {id, tenant, user, date, start, title}
    task_rows: list[dict] = field(default_factory=list)  # {id, tenant, user, title, due, done}
    times: list[dict] = field(default_factory=list)  # {id, tenant, user, date, hours}
    mails: dict[str, dict] = field(default_factory=dict)  # id -> {tenant, user, from, subject, body}
    docs: dict[str, dict] = field(default_factory=dict)  # id -> {tenant, pages: [str]}
    sheets: dict[str, dict] = field(default_factory=dict)  # id -> {tenant, rows: [dict]}
    projects: dict[str, dict] = field(default_factory=dict)  # id -> {tenant, name, required: [str], known: {str: str}}

    def calendar(self, who, day):
        return sorted((e for e in self.events if e["tenant"] == who.tenant and e["user"] == who.user and e["date"] == day.isoformat()), key=lambda e: e["start"])

    def calendar_range(self, who, start, end):
        return sorted((e for e in self.events if e["tenant"] == who.tenant and e["user"] == who.user and start.isoformat() <= e["date"] <= end.isoformat()), key=lambda e: (e["date"], e["start"]))

    def tasks(self, who):
        return [t for t in self.task_rows if t["tenant"] == who.tenant and t["user"] == who.user]

    def time_entries(self, who, start, end):
        return [t for t in self.times if t["tenant"] == who.tenant and t["user"] == who.user and start.isoformat() <= t["date"] <= end.isoformat()]

    def mail(self, who, mail_id):
        m = self.mails.get(mail_id)
        return {"id": mail_id, **m} if m and m["tenant"] == who.tenant and m["user"] == who.user else None

    def document_pages(self, who, doc_id):
        d = self.docs.get(doc_id)
        return list(d["pages"]) if d and d["tenant"] == who.tenant else None

    def sheet(self, who, sheet_id):
        s = self.sheets.get(sheet_id)
        return [dict(r) for r in s["rows"]] if s and s["tenant"] == who.tenant else None

    def project(self, who, project_id):
        p = self.projects.get(project_id)
        return {"id": project_id, **p} if p and p["tenant"] == who.tenant else None

    def owner_of(self, object_type, object_id):
        table = {"mail": self.mails, "doc": self.docs, "sheet": self.sheets, "project": self.projects}.get(object_type)
        if table is not None:
            return table.get(object_id, {}).get("tenant")
        rows = {"event": self.events, "task": self.task_rows}.get(object_type)
        return next((r["tenant"] for r in rows or [] if r["id"] == object_id), None)


class NichtVerbundeneDaten:
    """Produktbetrieb ohne verbundene Datenquelle (persönliche Beta): jede Leseanfrage ist leer, `nicht_verbunden` sagt den Werkzeugen, dass sie das offen aussprechen müssen (tools.TOOLS)
    statt "keine Termine eingetragen" zu melden, als wäre ein Kalender gelesen worden. Es gibt hier keinen Datensatz, auch keinen erfundenen."""

    nicht_verbunden = True

    def calendar(self, who, day):
        return []

    def calendar_range(self, who, start, end):
        return []

    def tasks(self, who):
        return []

    def time_entries(self, who, start, end):
        return []

    def mail(self, who, mail_id):
        return None

    def document_pages(self, who, doc_id):
        return None

    def sheet(self, who, sheet_id):
        return None

    def project(self, who, project_id):
        return None

    def owner_of(self, object_type, object_id):
        return None
