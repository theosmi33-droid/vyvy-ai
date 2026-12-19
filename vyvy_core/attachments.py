"""Mail attachments as documents and tables for the tools that already exist (pdf_find, doc_compare, sheet_sum), without a second authorisation or a second storage.

The partner application holds the attachments (bytes) of a mail. This adapter wraps its `PartnerData`: an attachment gets the id `<mail id>#<n>` (running number; only for a source that has no stable ids) or,
with `listing` and `fetch`, the id `<mail id>#<host id>~<version>~<content>`: the host's own id, its version (size) and the first 12 hex digits of the SHA-256 of the content, taken when the catalog
offered the file. A selection stays bound to that file: a changed order, a removed neighbour or a replaced file (also one of the same size) never lets the id point to another file (missing, changed
or different content = not available, no substitute, an earlier approval is void); only the selected file is fetched. And
  * is readable only if the person may read the MAIL (the mail check of the wrapped data decides: owner user and tenant), never through its own list of rights,
  * is extracted by the universal input engine (`inputs.extract`: real format from the content, size limits, macro/encryption/archive-bomb checks), text with references per unit,
  * is offered as a document (pages = extracted units, in order) or, for tables (xlsx, csv, ods), as a sheet (first row = column names, numbers in German notation),
  * has the tenant of its mail for `owner_of`, so the authorisation of an action that names it works unchanged.
A file that cannot be read safely (encrypted, dangerous, corrupt, unsupported, adapter missing) is not offered; `attachment_report` says why, so the answer can name the reason instead of "not found".
Nothing is cached here: the partner application decides what to keep.
"""

from __future__ import annotations

import hashlib
import re
from decimal import Decimal, InvalidOperation
from typing import Callable

from . import inputs
from .auth import Identity

_ID = re.compile(r"(.+)#([A-Za-z0-9._:-]{1,40})(?:~([A-Za-z0-9]{0,20})(?:~([0-9a-f]{12}))?)?")  # id~version~content; without a version id~~content
MAX_ATTACHMENTS = 10
PAGE_CHARS = 3000
TABLE_KINDS = {"xlsx", "xlsm", "csv", "ods"}


def _german(cell: str) -> str:
    s = str(cell).strip()
    if re.fullmatch(r"-?\d+(?:\.\d+)?", s):
        try:
            d = Decimal(s)
        except InvalidOperation:
            return s
        txt = f"{d:,.2f}" if d != d.to_integral_value() else f"{int(d):,}"
        return txt.replace(",", "X").replace(".", ",").replace("X", ".")
    return s


class AttachmentData:
    """Wraps a PartnerData implementation; `files(who, mail_id)` returns [(file name, bytes)] of a mail the person may read."""

    def __init__(self, base, files: Callable[[Identity, str], list[tuple[str, bytes]]] | None = None, *, listing: Callable[[Identity, str], list[dict]] | None = None,
                 fetch: Callable[[Identity, str, str], bytes | None] | None = None) -> None:
        """`files` = running numbers (all bytes at once); `listing` (dicts id, name, version, no bytes) with `fetch` (one file by host id, None when not deliverable) = stable ids."""
        if (listing is None) != (fetch is None) or (files is None and listing is None):
            raise ValueError("entweder files oder listing mit fetch")
        self._base, self._files, self._listing, self._fetch = base, files, listing, fetch

    def __getattr__(self, name):
        return getattr(self._base, name)

    @staticmethod
    def split(att_id: str) -> tuple[str, str] | None:
        m = _ID.fullmatch(att_id or "")
        return (m.group(1), m.group(2)) if m else None

    @staticmethod
    def _version_of(att_id: str) -> str:
        m = _ID.fullmatch(att_id or "")
        return (m.group(3) or "") if m else ""

    @staticmethod
    def _content_of(att_id: str) -> str:
        m = _ID.fullmatch(att_id or "")
        return (m.group(4) or "") if m else ""

    @staticmethod
    def _content_mark(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()[:12]

    def _stable_entries(self, who: Identity, mail_id: str) -> list[dict]:
        out = []
        for e in (self._listing(who, mail_id) or [])[:MAX_ATTACHMENTS]:
            version = str(e.get("version") or "")
            out.append({"id": f"{mail_id}#{e['id']}" + (f"~{version}" if re.fullmatch(r"[A-Za-z0-9]{1,20}", version) else ""), "host_id": str(e["id"]), "name": str(e.get("name") or "anhang"), "version": version})
        return out

    def _extraction(self, who: Identity, att_id: str) -> inputs.Extraction | None:
        parts = self.split(att_id)
        if not parts or self._base.mail(who, parts[0]) is None:  # the mail decides: owner, tenant
            return None
        if self._listing is not None:
            wanted = self._version_of(att_id)
            entry = next((e for e in self._stable_entries(who, parts[0]) if e["host_id"] == parts[1]), None)
            if entry is None or (wanted and entry["version"] != wanted):  # missing, revoked or replaced: the source ends, no other file takes its place
                return None
            data = self._fetch(who, parts[0], entry["host_id"])
            if data is None:
                return None
            if (mark := self._content_of(att_id)) and self._content_mark(data) != mark:  # same id, same size, other content: the file the person chose is not the file now behind the id
                return None
            return inputs.extract(data, entry["name"])
        if not re.fullmatch(r"\d{1,2}", parts[1]):
            return None
        files = self._files(who, parts[0])[:MAX_ATTACHMENTS]
        if not 1 <= int(parts[1]) <= len(files):
            return None
        name, data = files[int(parts[1]) - 1]
        return inputs.extract(data, name)

    def attachment_report(self, who: Identity, mail_id: str) -> list[dict]:
        """Per attachment of a readable mail: id, name, kind, status and reason; also for files that are not offered."""
        if self._base.mail(who, mail_id) is None:
            return []
        out = []
        if self._listing is not None:
            for e in self._stable_entries(who, mail_id):
                data = self._fetch(who, mail_id, e["host_id"])
                if data is None:
                    out.append({"id": e["id"], "name": e["name"], "kind": "", "status": "unavailable", "reason": "vom Host nicht lieferbar", "offered": False})
                    continue
                ex = inputs.extract(data, e["name"])
                out.append({"id": f"{e['id']}~{self._content_mark(data)}" if re.search(r"~[A-Za-z0-9]{1,20}$", e["id"]) else f"{e['id']}~~{self._content_mark(data)}", "name": e["name"], "kind": ex.kind, "status": ex.status, "reason": ex.reason or "; ".join(ex.warnings[:2]), "offered": ex.status in ("ok", "partial")})
            return out
        for n, (name, data) in enumerate(self._files(who, mail_id)[:MAX_ATTACHMENTS], 1):
            ex = inputs.extract(data, name)
            out.append({"id": f"{mail_id}#{n}", "name": name, "kind": ex.kind, "status": ex.status, "reason": ex.reason or "; ".join(ex.warnings[:2]), "offered": ex.status in ("ok", "partial")})
        return out

    def catalog(self, who: Identity, mail_ids: list[str]) -> dict:
        """Entries for the catalog the model sees: documents and sheets that belong to the given mails."""
        docs, sheets = {}, {}
        for mid in mail_ids:
            mail = self._base.mail(who, mid)
            if mail is None:
                continue
            for a in self.attachment_report(who, mid):
                if not a["offered"]:
                    continue
                title = f"Anhang {a['name']} der Mail „{mail['subject']}“"
                (sheets if a["kind"] in TABLE_KINDS else docs)[a["id"]] = title
        return {"docs": docs, "sheets": sheets}

    # ---- the PartnerData methods the tools call ---------------------------------------------------------------------------------------------------------------------------
    def document_pages(self, who: Identity, doc_id: str):
        if self.split(doc_id) is None:
            return self._base.document_pages(who, doc_id)
        ex = self._extraction(who, doc_id)
        if ex is None or ex.status not in ("ok", "partial") or ex.kind in TABLE_KINDS:
            return None
        pages, cur = [], ""
        for u in ex.units:  # units keep their order; they are packed into pages of about PAGE_CHARS so that a hit names a place
            if cur and len(cur) + len(u.text) > PAGE_CHARS:
                pages.append(cur)
                cur = ""
            cur += (" " if cur else "") + u.text
        return pages + ([cur] if cur else []) or None

    def sheet(self, who: Identity, sheet_id: str):
        if self.split(sheet_id) is None:
            return self._base.sheet(who, sheet_id)
        ex = self._extraction(who, sheet_id)
        if ex is None or ex.status not in ("ok", "partial") or ex.kind not in TABLE_KINDS or not ex.tables:
            return None
        rows = next(iter(ex.tables.values()))
        if len(rows) < 2:
            return None
        head = [h or f"Spalte{i + 1}" for i, h in enumerate(rows[0])]
        return [{h: _german(c) for h, c in zip(head, r)} for r in rows[1:]]

    def owner_of(self, object_type: str, object_id: str):
        parts = self.split(object_id)
        if parts and object_type in ("doc", "sheet"):
            return self._base.owner_of("mail", parts[0])
        return self._base.owner_of(object_type, object_id)
