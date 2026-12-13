"""Local audit store: separate per tenant, data-sparing, tamper-evident with authenticated anchors, enforced retention, key rotation.

What is stored (and only this): time, model revision, runtime revision, tool id, authorisation decision, result status, error class, a security event name, a pseudonymous user reference and the id
of the key that sealed the row. Never prompts, answers, document or mail contents, credentials, names. Every value is checked against a closed vocabulary or a short pattern before it is written.

Layers of protection, and what each one does NOT do:
  1. Atomic writes. Every request is one SQLite transaction taken with BEGIN IMMEDIATE (a second process or thread waits, up to 15 s, instead of reading the same chain head); the operation row and
     the security row are written together or not at all. A crash leaves the last committed state.
  2. Hash chain with HMAC per row. The seal covers the tenant, the key id, all fields and the previous seal: an altered, inserted, removed or moved row (also one moved to another tenant's file) breaks it.
     It does NOT detect that the END of the log was cut off, or that an older valid copy was put back: whoever can write the file can do both without the key.
  3. Authenticated anchors. After every committed write the current heads of both streams are appended to a separate anchor log (own directory, own HMAC key derived for that purpose, each line
     sealed and linked to the previous line) and handed to an optional sink. `verify()` requires that every anchored head still exists (or was purged by an authenticated purge): cutting the tail or
     restoring an older copy of the database is found. Limits: (a) whoever holds the master key can forge both; (b) whoever can roll back the database AND the anchor log together, or cut the tail of the
     anchor log, is found only if the sink stores the anchors in another trust domain (partner application, other host): the default file sink is NOT such a domain; (c) the anchors prove integrity
     and completeness up to the last anchor, not that the engine wrote everything it should have.
  4. Retention is enforced in code (`purge`, called on open of a tenant store, at most hourly while writing, and by `purge_all`); a purge is authenticated (sealed metadata) and anchored.
  5. Keys: `keys` maps key ids to secrets, `current` names the one that seals new rows. Rotation = add a key, make it current; old rows keep verifying with their key id until they are purged, then the
     old key can be dropped. A missing key is reported as such, never as "ok".
  6. Reading needs the role `audit` of the SAME tenant and, if given, the partner application's current decision (`authorize`), checked on every read: withdrawn rights apply at once.
  7. `backup()` copies a consistent snapshot; `restore()` verifies its chain and refuses a snapshot older than the latest anchor unless the loss is accepted explicitly; an accepted rollback is
     written to the anchor log as a visible `restore` event.
Retention defaults (30 days operation, 90 days security) are DEVELOPMENT profiles, not legal periods. A per-person erasure cannot remove single rows without breaking the chain: the user reference is a
pseudonym (HMAC of tenant and user with the key of the row) and rows expire with the retention; the legal assessment is open.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import hmac
import json
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Callable

from .auth import Identity

AUDIT_ROLE = "audit"
STREAMS = {"operation": ("Nachvollziehbarkeit der Ergebnisse einzelner Anfragen", 30), "security": ("Prüfung sicherheitsrelevanter Ereignisse", 90)}
DECISIONS = {"granted", "denied", "not_applicable"}
STATUSES = {"answered", "written", "fallback", "needs_confirmation", "abstained", "refused", "unavailable", "done", "unknown", "partial"}
EVENTS = {"", "authorization_denied", "purpose_declined", "injection_marker", "cross_tenant_attempt", "rights_changed", "tampering_detected", "confirmation_mismatch", "confirmation_expired", "model_unavailable"}
FIELDS = ("model_revision", "runtime_revision", "tool_id", "decision", "status", "error_class", "event")
COLUMNS = ("seq", "ts", "user_ref", "key_id", "model_revision", "runtime_revision", "tool_id", "decision", "status", "error_class", "event")
_SHORT = re.compile(r"[A-Za-z0-9._:+-]{0,64}")
_TOOL = re.compile(r"[a-z_.]{0,40}")
_ERROR = re.compile(r"(?:FC-\d{3}|[a-z_]{1,40}|)")
_KEYID = re.compile(r"[A-Za-z0-9._-]{1,16}")
MAX_DAYS = 400
BUSY_SECONDS = 15



try:
    import fcntl

    def _lock_exclusive(f) -> None:
        fcntl.flock(f, fcntl.LOCK_EX)  # Linux and macOS: the whole file, until it is closed
except ImportError:  # Windows has no fcntl (found by the lifecycle check on windows-latest: the assistant could not even be imported there)
    import msvcrt

    def _lock_exclusive(f, seconds: float = 30.0) -> None:
        end = time.monotonic() + seconds
        while True:
            try:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)  # one byte at the start: every writer asks for the same byte; it is released when the file is closed
                return
            except OSError:
                if time.monotonic() > end:
                    raise
                time.sleep(0.05)


class AuditError(Exception):
    pass


def _canonical(row: dict) -> str:
    return json.dumps(row, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


class AuditStore:
    def __init__(self, root: Path | str, key: bytes | dict[str, bytes], retention_days: dict[str, int] | None = None, purge_every: int = 200, *, current: str | None = None,
                 anchor_dir: Path | str | None = None, anchor_sink: Callable[[dict], None] | None = None, authorize: Callable[[Identity, str], bool] | None = None, auto_purge: bool = True) -> None:
        self.keys = {"k1": key} if isinstance(key, bytes) else dict(key)
        if not self.keys or any(not _KEYID.fullmatch(k) or len(v) < 16 for k, v in self.keys.items()):
            raise AuditError("Schlüssel fehlen, zu kurz oder ungültige Kennung")
        self.current = current or next(reversed(self.keys))
        if self.current not in self.keys:
            raise AuditError("aktueller Schlüssel nicht vorhanden")
        self.root, self.purge_every, self.sink, self.authorize, self.auto_purge = Path(root), purge_every, anchor_sink, authorize, auto_purge
        self.anchor_dir = Path(anchor_dir) if anchor_dir else self.root.parent / (self.root.name + "-anchors")
        self.retention = {s: d for s, (_, d) in STREAMS.items()} | (retention_days or {})
        for s, d in self.retention.items():
            if s not in STREAMS or not isinstance(d, int) or isinstance(d, bool) or not 1 <= d <= MAX_DAYS:
                raise AuditError(f"Aufbewahrung {s}={d} nicht zulässig (1 bis {MAX_DAYS} Tage)")
        self.root.mkdir(parents=True, exist_ok=True)
        self.anchor_dir.mkdir(parents=True, exist_ok=True)
        self._writes = 0
        self._last_purge: dict[str, dt.datetime] = {}
        self._lock = threading.Lock()

    # ---- keys -----------------------------------------------------------------------------------------------------------------------------------------------------------
    def rotate(self, key_id: str, key: bytes) -> None:
        """New rows are sealed with this key from now on. Keep the old keys in `keys` until the rows sealed with them have been purged."""
        if not _KEYID.fullmatch(key_id) or len(key) < 16 or key_id in self.keys:
            raise AuditError("Schlüsselkennung ungültig, vorhanden oder Schlüssel zu kurz")
        self.keys[key_id] = key
        self.current = key_id

    def _sub(self, key_id: str, purpose: str) -> bytes:
        if key_id not in self.keys:
            raise AuditError(f"Schlüssel {key_id} fehlt")
        return hmac.new(self.keys[key_id], f"vyvy-audit-{purpose}-v2".encode(), hashlib.sha256).digest()

    def _mac(self, key_id: str, purpose: str, text: str) -> str:
        return hmac.new(self._sub(key_id, purpose), text.encode(), hashlib.sha256).hexdigest()

    # ---- files -----------------------------------------------------------------------------------------------------------------------------------------------------------
    def _name(self, tenant: str) -> str:
        return hashlib.sha256(tenant.encode()).hexdigest()[:24]

    def _path(self, tenant: str) -> Path:
        return self.root / f"audit-{self._name(tenant)}.db"

    def _anchor_path(self, tenant: str) -> Path:
        return self.anchor_dir / f"anchor-{self._name(tenant)}.log"

    def _open(self, tenant: str, path: Path | None = None) -> sqlite3.Connection:
        con = sqlite3.connect(path or self._path(tenant), timeout=BUSY_SECONDS, isolation_level=None)
        for s in STREAMS:
            con.execute(f"CREATE TABLE IF NOT EXISTS {s} (seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, user_ref TEXT NOT NULL, key_id TEXT NOT NULL, model_revision TEXT, runtime_revision TEXT, "
                        "tool_id TEXT, decision TEXT, status TEXT, error_class TEXT, event TEXT, prev TEXT NOT NULL, mac TEXT NOT NULL)")
        con.execute("CREATE TABLE IF NOT EXISTS meta (stream TEXT PRIMARY KEY, purpose TEXT NOT NULL, retention_days INTEGER NOT NULL, anchor TEXT NOT NULL DEFAULT '', purged_through INTEGER NOT NULL DEFAULT 0, "
                    "meta_key TEXT NOT NULL DEFAULT '', meta_mac TEXT NOT NULL DEFAULT '')")
        con.execute("CREATE TABLE IF NOT EXISTS info (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        return con

    @contextlib.contextmanager
    def _session(self, tenant: str, path: Path | None = None, write: bool = False):
        con = self._open(tenant, path)
        try:
            con.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            if write:
                self._init_meta(con, tenant)
            yield con
            con.execute("COMMIT")
        except BaseException:
            with contextlib.suppress(sqlite3.Error):
                con.execute("ROLLBACK")
            raise
        finally:
            con.close()

    def _meta_text(self, tenant: str, stream: str, anchor: str, purged: int) -> str:
        return f"{tenant}|{stream}|{anchor}|{purged}"

    def _init_meta(self, con: sqlite3.Connection, tenant: str) -> None:
        con.execute("INSERT OR IGNORE INTO info(key, value) VALUES('tenant', ?)", (tenant,))
        for s, (purpose, _) in STREAMS.items():
            if con.execute("SELECT 1 FROM meta WHERE stream=?", (s,)).fetchone() is None:
                con.execute("INSERT INTO meta(stream,purpose,retention_days,anchor,purged_through,meta_key,meta_mac) VALUES(?,?,?,?,?,?,?)",
                            (s, purpose, self.retention[s], "", 0, self.current, self._mac(self.current, "meta", self._meta_text(tenant, s, "", 0))))
            else:
                con.execute("UPDATE meta SET purpose=?, retention_days=? WHERE stream=?", (purpose, self.retention[s], s))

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

    def _row_text(self, tenant: str, key_id: str, body: dict, prev: str) -> str:
        return prev + "|" + _canonical({"tenant": tenant, "key_id": key_id, **body})

    def record(self, who: Identity, *, now: dt.datetime | None = None, **values) -> None:
        """One result of one request, atomically. The event, if any, goes to the security stream in the same transaction."""
        self._check(values)
        now = now or dt.datetime.now(dt.timezone.utc)
        row = {f: values.get(f, "") for f in FIELDS} | {"decision": values.get("decision", "not_applicable")}
        kid = self.current
        with self._session(who.tenant, write=True) as con:
            for stream in ("operation", "security") if values.get("event") else ("operation",):
                last = con.execute(f"SELECT mac FROM {stream} ORDER BY seq DESC LIMIT 1").fetchone()
                prev = last[0] if last else con.execute("SELECT anchor FROM meta WHERE stream=?", (stream,)).fetchone()[0]
                body = {"ts": now.isoformat(), "user_ref": self._mac(kid, "user", f"{who.tenant}|{who.user}")[:12], **row}
                mac = self._mac(kid, "row", self._row_text(who.tenant, kid, body, prev))
                con.execute(f"INSERT INTO {stream}(ts,user_ref,key_id,model_revision,runtime_revision,tool_id,decision,status,error_class,event,prev,mac) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                            (body["ts"], body["user_ref"], kid, row["model_revision"], row["runtime_revision"], row["tool_id"], row["decision"], row["status"], row["error_class"], row["event"], prev, mac))
        self._anchor(who.tenant, "head", now)  # after the commit: a crash in between leaves the anchor BEHIND the database, never ahead
        with self._lock:
            self._writes += 1
            due = self._writes % self.purge_every == 0 or (now - self._last_purge.get(who.tenant, dt.datetime.min.replace(tzinfo=dt.timezone.utc))) > dt.timedelta(hours=1)
        if due and self.auto_purge:
            self.purge(who.tenant, now)

    # ---- anchors ---------------------------------------------------------------------------------------------------------------------------------------------------------
    def _heads(self, tenant: str, path: Path | None = None) -> dict:
        con = self._open(tenant, path)
        try:
            out = {}
            for s in STREAMS:
                r = con.execute(f"SELECT seq, mac FROM {s} ORDER BY seq DESC LIMIT 1").fetchone()
                m = con.execute("SELECT anchor, purged_through FROM meta WHERE stream=?", (s,)).fetchone() or ("", 0)
                out[s] = {"seq": r[0] if r else m[1], "mac": r[1] if r else m[0], "purged_through": m[1]}
            return out
        finally:
            con.close()

    def _read_anchors(self, tenant: str) -> list[dict]:
        p = self._anchor_path(tenant)
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []

    def _anchor(self, tenant: str, kind: str, now: dt.datetime, extra: dict | None = None, path: Path | None = None) -> dict:
        kid = self.current
        with open(self._anchor_path(tenant), "a+", encoding="utf-8") as f:
            _lock_exclusive(f)  # serialises writers of different processes; the head is read under the lock, so anchors never go backwards
            f.seek(0)
            lines = [x for x in f.read().splitlines() if x.strip()]
            prev = json.loads(lines[-1])["mac"] if lines else ""
            line = {"type": kind, "ts": now.isoformat(), "key_id": kid, "heads": self._heads(tenant, path), "prev": prev, **(extra or {})}
            line["mac"] = self._mac(kid, "anchor", f"{tenant}|{_canonical(line)}")
            f.write(json.dumps(line, sort_keys=True) + "\n")
            f.flush()
        if self.sink:
            self.sink(line)
        return line

    # ---- retention -------------------------------------------------------------------------------------------------------------------------------------------------------
    def purge(self, tenant: str, now: dt.datetime | None = None) -> dict[str, int]:
        """Delete every row older than the retention of its stream. The cut is sealed in the metadata and written to the anchor log; the chain continues from the seal of the last deleted row."""
        now = now or dt.datetime.now(dt.timezone.utc)
        removed = {}
        with self._session(tenant, write=True) as con:
            for stream, days in self.retention.items():
                cut = (now - dt.timedelta(days=days)).isoformat()
                old = con.execute(f"SELECT seq, mac FROM {stream} WHERE ts < ? ORDER BY seq", (cut,)).fetchall()
                if old:
                    last_old = max(old)[0]
                    if con.execute(f"SELECT 1 FROM {stream} WHERE seq <= ? AND ts >= ?", (last_old, cut)).fetchone():
                        raise AuditError("Zeitstempel nicht aufsteigend: Löschung würde die Kette zerreißen")
                    anchor = max(old)[1]
                    con.execute(f"DELETE FROM {stream} WHERE seq <= ?", (last_old,))
                    con.execute("UPDATE meta SET anchor=?, purged_through=?, meta_key=?, meta_mac=? WHERE stream=?",
                                (anchor, last_old, self.current, self._mac(self.current, "meta", self._meta_text(tenant, stream, anchor, last_old)), stream))
                removed[stream] = len(old)
        self._last_purge[tenant] = now
        if any(removed.values()):
            self._anchor(tenant, "purge", now, {"removed": removed})
        return removed

    def purge_all(self, now: dt.datetime | None = None) -> dict[str, dict[str, int]]:
        """For the start of the application or a scheduler: purge every tenant file found, whether or not it is written to (the tenant id is kept in the file's info table)."""
        out = {}
        for p in sorted(self.root.glob("audit-*.db")):
            con = self._open("", p)
            try:
                row = con.execute("SELECT value FROM info WHERE key='tenant'").fetchone()
            finally:
                con.close()
            if row:
                out[row[0]] = self.purge(row[0], now)
        return out

    # ---- verification ------------------------------------------------------------------------------------------------------------------------------------------------------
    def _verify_db(self, tenant: str, path: Path | None = None) -> tuple[bool, str]:
        with self._session(tenant, path) as con:
            for stream in STREAMS:
                m = con.execute("SELECT anchor, purged_through, meta_key, meta_mac FROM meta WHERE stream=?", (stream,)).fetchone()
                if m is None:  # nothing was ever written for this tenant
                    continue
                anchor, purged, mkey, mmac = m
                try:
                    good = hmac.compare_digest(mmac, self._mac(mkey, "meta", self._meta_text(tenant, stream, anchor, purged)))
                except AuditError as e:
                    return False, f"{stream} Metadaten: {e}"
                if not good:
                    return False, f"{stream} Metadaten verändert"
                prev = anchor
                for seq, ts, ur, kid, mr, rr, tool, dec, st, ec, ev, p, mac in con.execute(f"SELECT seq,ts,user_ref,key_id,model_revision,runtime_revision,tool_id,decision,status,error_class,event,prev,mac FROM {stream} ORDER BY seq"):
                    body = {"ts": ts, "user_ref": ur, "model_revision": mr, "runtime_revision": rr, "tool_id": tool, "decision": dec, "status": st, "error_class": ec, "event": ev}
                    try:
                        want = self._mac(kid, "row", self._row_text(tenant, kid, body, prev))
                    except AuditError as e:
                        return False, f"{stream} Zeile {seq}: {e}"
                    if p != prev or not hmac.compare_digest(mac, want):
                        return False, f"{stream} Zeile {seq}"
                    prev = mac
        return True, ""

    def verify(self, tenant: str, path: Path | None = None) -> tuple[bool, str]:
        """Chain, authenticated metadata and anchors. With `path` only the database file is checked (used for snapshots)."""
        ok, where = self._verify_db(tenant, path)
        if not ok or path is not None:
            return ok, where
        anchors, prev = self._read_anchors(tenant), ""
        for i, a in enumerate(anchors):
            body = {k: v for k, v in a.items() if k != "mac"}
            try:
                good = hmac.compare_digest(a["mac"], self._mac(a["key_id"], "anchor", f"{tenant}|{_canonical(body)}"))
            except (AuditError, KeyError) as e:
                return False, f"Anker {i + 1}: {e}"
            if not good or a["prev"] != prev:
                return False, f"Anker {i + 1} verändert oder Kette unterbrochen"
            prev = a["mac"]
        if not anchors:
            return True, ""
        heads = anchors[-1]["heads"]
        con = self._open(tenant)
        try:
            for s, h in heads.items():
                r = con.execute(f"SELECT mac FROM {s} WHERE seq=?", (h["seq"],)).fetchone()
                purged = (con.execute("SELECT purged_through FROM meta WHERE stream=?", (s,)).fetchone() or (0,))[0]
                if r is not None:
                    if r[0] != h["mac"]:
                        return False, f"{s}: verankerte Zeile {h['seq']} stimmt nicht"
                elif h["seq"] > purged:
                    return False, f"{s}: Protokollende abgeschnitten oder älterer Stand eingespielt (verankert bis Zeile {h['seq']})"
        finally:
            con.close()
        return True, ""

    # ---- reading, backup, restore ----------------------------------------------------------------------------------------------------------------------------------------
    def read(self, who: Identity, tenant: str, stream: str = "operation", limit: int = 100) -> list[dict]:
        if who.tenant != tenant:
            raise PermissionError("anderer Mandant")
        if AUDIT_ROLE not in who.roles or (self.authorize is not None and not self.authorize(who, tenant)):
            raise PermissionError("Rolle audit nötig oder Recht entzogen")
        if stream not in STREAMS:
            raise AuditError("unbekannter Strom")
        with self._session(tenant) as con:
            cur = con.execute(f"SELECT {','.join(COLUMNS)} FROM {stream} ORDER BY seq DESC LIMIT ?", (int(limit),))
            return [dict(zip(COLUMNS, r)) for r in cur.fetchall()]

    def backup(self, tenant: str, dest: Path | str) -> None:
        with self._session(tenant) as src:
            out = sqlite3.connect(dest)
            try:
                src.backup(out)
            finally:
                out.close()

    def restore(self, tenant: str, snapshot: Path | str, *, accept_loss: bool = False, now: dt.datetime | None = None) -> dict:
        """A snapshot replaces the store only if its chain verifies. A snapshot older than the latest anchor is a rollback: it needs `accept_loss=True` and is written to the anchor log."""
        ok, where = self.verify(tenant, Path(snapshot))
        if not ok:
            raise AuditError(f"Sicherung beschädigt oder verändert ({where}); nicht eingespielt")
        snap, anchors = self._heads(tenant, Path(snapshot)), self._read_anchors(tenant)
        lost = {s: max(0, anchors[-1]["heads"][s]["seq"] - snap[s]["seq"]) for s in STREAMS} if anchors else {s: 0 for s in STREAMS}
        if any(lost.values()) and not accept_loss:
            raise AuditError(f"Die Sicherung ist älter als der letzte Anker (fehlende Zeilen je Strom: {lost}); nur mit accept_loss=True einspielen")
        src, dst = sqlite3.connect(snapshot), sqlite3.connect(self._path(tenant))
        try:
            src.backup(dst)
        finally:
            src.close()
            dst.close()
        self._anchor(tenant, "restore", now or dt.datetime.now(dt.timezone.utc), {"lost": lost})
        return {"lost": lost}

    def erase_tenant(self, tenant: str) -> None:
        self._path(tenant).unlink(missing_ok=True)
        self._anchor_path(tenant).unlink(missing_ok=True)
