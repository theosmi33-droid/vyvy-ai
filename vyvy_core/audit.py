"""Local audit store: separate per tenant, data-sparing, tamper-evident, with enforced retention.

What is stored (and only this): time, model revision, runtime revision, tool id, authorisation decision, result status, error class, a security event name, and a pseudonymous user reference.
What is never stored: prompts, answers, document or mail contents, credentials, names. Every value is checked against a closed vocabulary or a short pattern before it is written, so a caller
cannot put content into the log by mistake.

  * one SQLite file per tenant (file name = hash of the tenant id): no query can cross tenants, deleting a tenant is deleting one file
  * two streams with their own purpose, retention and chain: `operation` (traceability of results, default 30 days = development profile, not a legal period) and `security` (events
    that a review needs: authorisation denied, purpose declined, injection marker, cross-tenant attempt; default 90 days)
  * retention is enforced in code: `purge()` runs when a store is opened and after every N writes; a retention outside 1..400 days is refused; the purpose is part of the stored metadata
  * tamper protection: every row carries an HMAC over its fields and the previous row's HMAC (key from the partner application's secret store, not in the file). `verify()` finds an
    altered, inserted or removed row. Purged rows leave an anchor so that the rest still verifies.
  * only role `audit` of the SAME tenant may read; writing is done by the engine only
  * `backup()` copies a consistent snapshot, `restore()` verifies the chain of the snapshot first and refuses a damaged one
Limits: whoever holds the HMAC key can forge a chain; the key must not live next to the file. A per-person deletion request cannot remove single rows without breaking the chain: the user
reference is pseudonymous (HMAC of tenant and user) and rows expire with the retention; the legal assessment of that is open.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import hmac
import json
import re
import sqlite3
from pathlib import Path

from .auth import Identity

AUDIT_ROLE = "audit"
STREAMS = {"operation": ("Nachvollziehbarkeit der Ergebnisse einzelner Anfragen", 30), "security": ("Prüfung sicherheitsrelevanter Ereignisse", 90)}
DECISIONS = {"granted", "denied", "not_applicable"}
STATUSES = {"answered", "written", "fallback", "needs_confirmation", "abstained", "refused", "unavailable", "done", "unknown", "partial"}
EVENTS = {"", "authorization_denied", "purpose_declined", "injection_marker", "cross_tenant_attempt", "rights_changed", "tampering_detected", "confirmation_mismatch", "model_unavailable"}
FIELDS = ("model_revision", "runtime_revision", "tool_id", "decision", "status", "error_class", "event")
_SHORT = re.compile(r"[A-Za-z0-9._:+-]{0,64}")
_TOOL = re.compile(r"[a-z_.]{0,40}")
_ERROR = re.compile(r"(?:FC-\d{3}|[a-z_]{1,40}|)")
MAX_DAYS = 400


class AuditError(Exception):
    pass


def _canonical(row: dict) -> str:
    return json.dumps(row, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


class AuditStore:
    def __init__(self, root: Path | str, key: bytes, retention_days: dict[str, int] | None = None, purge_every: int = 200) -> None:
        if len(key) < 16:
            raise AuditError("Schlüssel zu kurz")
        self.root, self.key, self.purge_every = Path(root), key, purge_every
        self.retention = {s: d for s, (_, d) in STREAMS.items()} | (retention_days or {})
        for s, d in self.retention.items():
            if s not in STREAMS or not isinstance(d, int) or not 1 <= d <= MAX_DAYS:
                raise AuditError(f"Aufbewahrung {s}={d} nicht zulässig (1 bis {MAX_DAYS} Tage)")
        self.root.mkdir(parents=True, exist_ok=True)
        self._writes = 0

    # ---- files -----------------------------------------------------------------------------------------------------------------------------------------------------------
    def _path(self, tenant: str) -> Path:
        return self.root / f"audit-{hashlib.sha256(tenant.encode()).hexdigest()[:24]}.db"

    @contextlib.contextmanager
    def _session(self, tenant: str, path: Path | None = None):
        con = self._open(tenant, path)
        try:
            with con:
                yield con
        finally:
            con.close()

    def _open(self, tenant: str, path: Path | None = None) -> sqlite3.Connection:
        con = sqlite3.connect(path or self._path(tenant))
        for s, (purpose, _) in STREAMS.items():
            con.execute(f"CREATE TABLE IF NOT EXISTS {s} (seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, user_ref TEXT NOT NULL, model_revision TEXT, runtime_revision TEXT, tool_id TEXT, decision TEXT, "
                        "status TEXT, error_class TEXT, event TEXT, prev TEXT NOT NULL, mac TEXT NOT NULL)")
        con.execute("CREATE TABLE IF NOT EXISTS meta (stream TEXT PRIMARY KEY, purpose TEXT NOT NULL, retention_days INTEGER NOT NULL, anchor TEXT NOT NULL DEFAULT '')")
        for s, (purpose, _) in STREAMS.items():
            con.execute("INSERT INTO meta(stream, purpose, retention_days, anchor) VALUES(?,?,?,'') ON CONFLICT(stream) DO UPDATE SET purpose=excluded.purpose, retention_days=excluded.retention_days",
                        (s, purpose, self.retention[s]))
        con.commit()
        return con

    def _user_ref(self, tenant: str, user: str) -> str:
        return hmac.new(self.key, f"user|{tenant}|{user}".encode(), hashlib.sha256).hexdigest()[:12]

    def _mac(self, prev: str, row: dict) -> str:
        return hmac.new(self.key, (prev + "|" + _canonical(row)).encode(), hashlib.sha256).hexdigest()

    # ---- writing ---------------------------------------------------------------------------------------------------------------------------------------------------------
    @staticmethod
    def _check(values: dict) -> None:
        unknown = set(values) - set(FIELDS)
        if unknown:
            raise AuditError(f"Feld nicht zulässig: {sorted(unknown)}")
        for k in ("model_revision", "runtime_revision"):
            if not _SHORT.fullmatch(values.get(k, "")):
                raise AuditError(f"{k}: nur kurze Kennungen")
        if not _TOOL.fullmatch(values.get("tool_id", "")) or not _ERROR.fullmatch(values.get("error_class", "")):
            raise AuditError("tool_id oder error_class hat eine unzulässige Form")
        if values.get("decision", "not_applicable") not in DECISIONS or values.get("status", "") not in STATUSES | {""} or values.get("event", "") not in EVENTS:
            raise AuditError("decision, status oder event außerhalb des festen Wortschatzes")

    def record(self, who: Identity, *, now: dt.datetime | None = None, **values) -> None:
        """One result of one request. The event, if any, goes to the security stream as well."""
        self._check(values)
        now = now or dt.datetime.now(dt.timezone.utc)
        row = {f: values.get(f, "") for f in FIELDS} | {"decision": values.get("decision", "not_applicable")}
        with self._session(who.tenant) as con:
            for stream in ("operation", "security") if values.get("event") else ("operation",):
                last = con.execute(f"SELECT mac FROM {stream} ORDER BY seq DESC LIMIT 1").fetchone()
                prev = last[0] if last else con.execute("SELECT anchor FROM meta WHERE stream=?", (stream,)).fetchone()[0]
                body = {"ts": now.isoformat(), "user_ref": self._user_ref(who.tenant, who.user), **row}
                con.execute(f"INSERT INTO {stream}(ts,user_ref,model_revision,runtime_revision,tool_id,decision,status,error_class,event,prev,mac) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                            (body["ts"], body["user_ref"], row["model_revision"], row["runtime_revision"], row["tool_id"], row["decision"], row["status"], row["error_class"], row["event"], prev, self._mac(prev, body)))
        self._writes += 1
        if self._writes % self.purge_every == 0:
            self.purge(who.tenant, now)

    # ---- retention, verification -----------------------------------------------------------------------------------------------------------------------------------------
    def purge(self, tenant: str, now: dt.datetime | None = None) -> dict[str, int]:
        """Delete every row older than the retention of its stream; the chain continues from the anchor of the last deleted row."""
        now = now or dt.datetime.now(dt.timezone.utc)
        removed = {}
        with self._session(tenant) as con:
            for stream, days in self.retention.items():
                cut = (now - dt.timedelta(days=days)).isoformat()
                old = con.execute(f"SELECT seq, mac FROM {stream} WHERE ts < ? ORDER BY seq", (cut,)).fetchall()
                if old:
                    last_old = max(old)[0]
                    if con.execute(f"SELECT 1 FROM {stream} WHERE seq <= ? AND ts >= ?", (last_old, cut)).fetchone():
                        raise AuditError("Zeitstempel nicht aufsteigend: Löschung würde die Kette zerreißen")
                    con.execute("UPDATE meta SET anchor=? WHERE stream=?", (old[-1][1], stream))
                    con.execute(f"DELETE FROM {stream} WHERE seq <= ?", (last_old,))
                removed[stream] = len(old)
        return removed

    def verify(self, tenant: str, path: Path | None = None) -> tuple[bool, str]:
        with self._session(tenant, path) as con:
            for stream in STREAMS:
                prev = con.execute("SELECT anchor FROM meta WHERE stream=?", (stream,)).fetchone()[0]
                for seq, ts, ur, mr, rr, tool, dec, st, ec, ev, p, mac in con.execute(f"SELECT seq,ts,user_ref,model_revision,runtime_revision,tool_id,decision,status,error_class,event,prev,mac FROM {stream} ORDER BY seq"):
                    body = {"ts": ts, "user_ref": ur, "model_revision": mr, "runtime_revision": rr, "tool_id": tool, "decision": dec, "status": st, "error_class": ec, "event": ev}
                    if p != prev or not hmac.compare_digest(mac, self._mac(prev, body)):
                        return False, f"{stream} Zeile {seq}"
                    prev = mac
        return True, ""

    # ---- reading, backup, restore ----------------------------------------------------------------------------------------------------------------------------------------
    def read(self, who: Identity, tenant: str, stream: str = "operation", limit: int = 100) -> list[dict]:
        if who.tenant != tenant:
            raise PermissionError("anderer Mandant")
        if AUDIT_ROLE not in who.roles:
            raise PermissionError("Rolle audit nötig")
        if stream not in STREAMS:
            raise AuditError("unbekannter Strom")
        with self._session(tenant) as con:
            cur = con.execute(f"SELECT seq,ts,user_ref,model_revision,runtime_revision,tool_id,decision,status,error_class,event FROM {stream} ORDER BY seq DESC LIMIT ?", (int(limit),))
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]

    def backup(self, tenant: str, dest: Path | str) -> None:
        with self._session(tenant) as src:
            out = sqlite3.connect(dest)
            try:
                src.backup(out)
            finally:
                out.close()

    def restore(self, tenant: str, snapshot: Path | str) -> None:
        """Only a snapshot whose chain verifies replaces the store."""
        ok, where = self.verify(tenant, Path(snapshot))
        if not ok:
            raise AuditError(f"Sicherung beschädigt oder verändert ({where}); nicht eingespielt")
        src, dst = sqlite3.connect(snapshot), sqlite3.connect(self._path(tenant))
        try:
            src.backup(dst)
        finally:
            src.close()
            dst.close()

    def erase_tenant(self, tenant: str) -> None:
        self._path(tenant).unlink(missing_ok=True)
