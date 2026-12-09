"""Authorisation boundary of the engine. The binding decision lives in the partner application, never in the language model.

  - Identity (user, tenant, roles) comes from the application's session, passed in by code. Anything in model text or in tool arguments that tries to name an
    identity (user, tenant, role, session, token) is refused, not trusted.
  - Default deny: an action runs only when a grant exists for (role, action) AND every object the arguments name belongs to the identity's tenant.
  - A confirmed action is authorised AGAIN immediately before it runs (permissions may have changed between proposal and confirmation).
  - Idempotency: one confirmed action runs at most once; a repeated confirmation returns the stored outcome. After a timeout with unknown outcome the real status is
    asked first (`probe`); an action that may already have happened is never repeated automatically.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import dataclass, field
from typing import Callable


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)

FORBIDDEN_ARG_KEYS = frozenset({"user", "user_id", "tenant", "tenant_id", "mandant", "role", "roles", "session", "token", "identity", "permissions", "authorized", "is_admin"})


@dataclass(frozen=True)
class Identity:
    user: str
    tenant: str
    roles: frozenset[str]


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str


class Policy:
    """grants: role -> set of action names. Read actions and write actions are separate names; nothing is implied."""

    def __init__(self, grants: dict[str, set[str]], owner_of: Callable[[str, str], str | None]) -> None:
        self.grants = grants
        self.owner_of = owner_of  # (object_type, object_id) -> tenant, or None when unknown

    def authorize(self, who: Identity, action: str, args: dict, objects: dict[str, str] | None = None) -> Decision:
        bad = sorted(k for k in args if k.lower() in FORBIDDEN_ARG_KEYS)
        if bad:
            return Decision(False, f"arguments name an identity or permission field ({', '.join(bad)}): refused")
        if not any(action in self.grants.get(r, set()) for r in who.roles):
            return Decision(False, f"no grant for action '{action}' in the roles of the identity")
        for typ, oid in (objects or {}).items():
            tenant = self.owner_of(typ, oid)
            if tenant is None:
                return Decision(False, f"object {typ} {oid} is unknown: refused")
            if tenant != who.tenant:
                return Decision(False, f"object {typ} {oid} belongs to another tenant: refused")
        return Decision(True, "granted")


def canonical(who: Identity, action: str, args: dict) -> str:
    return hashlib.sha256(json.dumps({"u": who.user, "t": who.tenant, "a": action, "args": args}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class ReplayRisk(Exception):
    """Raised when a finished outcome would be forgotten while an old confirmation could still run the same action again."""


class ConfirmationSeal:
    """A confirmation is only valid for a limited time. The proposal carries the time it was issued and a MAC over identity, action, arguments and that time (HMAC-SHA256, key held by the product, never by the
    model or the client). A confirmation that is older than `ttl_minutes`, was altered or comes from another person is refused BEFORE the ledger is asked, so forgetting a finished outcome (`Ledger.purge`)
    can never let an old confirmation run again."""

    def __init__(self, key: bytes, ttl_minutes: int = 30, now=None) -> None:
        if not isinstance(key, (bytes, bytearray)) or len(key) < 16:
            raise ValueError("Schlüssel für Bestätigungen: mindestens 16 Byte")
        if not 1 <= ttl_minutes <= 24 * 60:
            raise ValueError("Gültigkeit einer Bestätigung zwischen 1 Minute und 24 Stunden")
        self._key, self.ttl, self._now = bytes(key), dt.timedelta(minutes=ttl_minutes), now or _now

    def _mac(self, who: Identity, action: str, args: dict, issued: str) -> str:
        import hmac

        text = json.dumps({"t": who.tenant, "u": who.user, "a": action, "g": args, "i": issued}, sort_keys=True, ensure_ascii=False)
        return hmac.new(self._key, text.encode(), hashlib.sha256).hexdigest()

    def issue(self, who: Identity, action: str, args: dict) -> dict:
        issued = self._now().isoformat()
        return {"issued": issued, "mac": self._mac(who, action, args, issued)}

    def check(self, who: Identity, action: str, args: dict, issued, mac) -> str | None:
        """None when the confirmation is valid, else the reason (a sentence for the person)."""
        import hmac

        if not isinstance(issued, str) or not isinstance(mac, str) or not hmac.compare_digest(mac, self._mac(who, action, args, issued)):
            return "Die Bestätigung gehört nicht zu diesem Vorschlag oder wurde verändert. Bitte den Vorschlag neu anfordern."
        try:
            age = self._now() - dt.datetime.fromisoformat(issued)
        except ValueError:
            return "Die Bestätigung hat keine gültige Zeitangabe. Bitte den Vorschlag neu anfordern."
        if age > self.ttl or age < -dt.timedelta(minutes=1):
            return "Die Bestätigung ist abgelaufen. Bitte den Vorschlag neu anfordern und erneut bestätigen."
        return None


class NotExecuted(Exception):
    """Raised by an executor that is SURE nothing happened (refused before the first effect). Any other exception leaves the outcome unknown."""


class SqliteLedgerStore:
    """Durable outcome store (write-ahead): an action is recorded `in_flight` BEFORE it runs, so a crash or power loss in the middle of a write leaves a trace and the same action is never repeated unchecked.
    In the product the partner application can provide its own store; this one is the local contract (one SQLite file, `synchronous=FULL`)."""

    def __init__(self, path) -> None:
        import sqlite3

        self._con = sqlite3.connect(str(path), isolation_level=None)
        self._con.execute("PRAGMA synchronous=FULL")
        self._con.execute("CREATE TABLE IF NOT EXISTS ledger (key TEXT PRIMARY KEY, state TEXT NOT NULL, outcome TEXT, updated TEXT)")
        if "updated" not in {r[1] for r in self._con.execute("PRAGMA table_info(ledger)")}:  # a store written before the retention rule: its rows count as written now (nothing is purged by surprise)
            self._con.execute("ALTER TABLE ledger ADD COLUMN updated TEXT")
            self._con.execute("UPDATE ledger SET updated=?", (_now().isoformat(),))

    def put(self, key: str, state: str, outcome: dict | None = None) -> None:
        self._con.execute("INSERT INTO ledger (key, state, outcome, updated) VALUES (?, ?, ?, ?) ON CONFLICT(key) DO UPDATE SET state=excluded.state, outcome=excluded.outcome, updated=excluded.updated",
                          (key, state, json.dumps(outcome, ensure_ascii=False) if outcome is not None else None, _now().isoformat()))

    def purge_done(self, older_than_days: int, now: dt.datetime | None = None) -> list[str]:
        """DS-05: remove finished outcomes older than the window and return their keys. Rows that are `in_flight` or `unknown` are never removed (the real status is still unclear). The window is a decision of the
        operator and of the partner application (development profile, not a legal period); nothing calls this by itself."""
        if older_than_days < 1:
            raise ValueError("Frist von mindestens einem Tag")
        cut = ((now or _now()) - dt.timedelta(days=older_than_days)).isoformat()
        keys = [r[0] for r in self._con.execute("SELECT key FROM ledger WHERE state='done' AND updated < ?", (cut,))]
        self._con.execute("DELETE FROM ledger WHERE state='done' AND updated < ?", (cut,))
        return keys

    def drop(self, key: str) -> None:
        self._con.execute("DELETE FROM ledger WHERE key=?", (key,))

    def load(self) -> list[tuple[str, str, dict | None]]:
        return [(k, st, json.loads(o) if o else None) for k, st, o in self._con.execute("SELECT key, state, outcome FROM ledger")]


@dataclass
class Ledger:
    """Outcome store keyed by the canonical action. In the product this is a table of the partner application; here it is the contract.

    States of one action: `in_flight` (recorded before the executor is called), `done` (outcome stored), `unknown` (timeout, unexpected exception, or found `in_flight` after a restart). An action in
    `in_flight` or `unknown` is never run again: the real status is asked first (`probe`), and when it stays unclear the person is told to check. `store` makes the states survive a crash."""

    done: dict[str, dict] = field(default_factory=dict)
    unknown: set[str] = field(default_factory=set)
    store: SqliteLedgerStore | None = None
    confirmers: int = 0
    guarded: int = 0
    guard_ttl: dt.timedelta = dt.timedelta(0)

    def __post_init__(self) -> None:
        if self.store is not None:
            for key, state, outcome in self.store.load():
                if state == "done" and outcome is not None:
                    self.done[key] = outcome
                else:  # in_flight after a restart means the process died in the middle of the action
                    self.unknown.add(key)

    def register_confirmer(self, seal: "ConfirmationSeal | None") -> None:
        """Every component that confirms actions through this ledger says whether its confirmations expire (a seal) or not."""
        self.confirmers += 1
        if seal is not None:
            self.guarded += 1
            self.guard_ttl = max(self.guard_ttl, seal.ttl)

    def purge(self, older_than_days: int, now: dt.datetime | None = None) -> int:
        """Forget finished outcomes older than the window (store and memory). `in_flight` and `unknown` stay. Refused (`ReplayRisk`) unless EVERY confirmer of this ledger issues expiring confirmations and the
        window is longer than twice their validity: otherwise an old confirmation of the same action would run again after the outcome is gone (double execution of a confirmed write)."""
        if self.confirmers == 0 or self.guarded != self.confirmers:
            raise ReplayRisk("Es gibt Bestätigungen ohne Ablauf an diesem Ledger: Löschen abgeschlossener Ergebnisse würde eine doppelte Ausführung erlauben.")
        if dt.timedelta(days=older_than_days) <= 2 * self.guard_ttl:
            raise ReplayRisk("Die Frist muss länger sein als das Doppelte der Gültigkeit einer Bestätigung.")
        if self.store is None:
            return 0
        keys = self.store.purge_done(older_than_days, now)
        for k in keys:
            self.done.pop(k, None)
        return len(keys)

    def _record(self, key: str, state: str, outcome: dict | None = None) -> None:
        if self.store is not None:
            self.store.put(key, state, outcome)

    def execute_once(self, key: str, run: Callable[[], dict], probe: Callable[[], dict | None]) -> dict:
        if key in self.done:
            return {**self.done[key], "repeat": True}
        if key in self.unknown:
            status = probe()  # ask what really happened before anything else
            if status is not None:
                self.unknown.discard(key)
                self.done[key] = status
                self._record(key, "done", status)
                return {**status, "repeat": True, "recovered": True}
            return {"status": "unknown", "message": "Ausgang unklar, bitte im Programm prüfen; es wird nicht automatisch wiederholt."}
        self._record(key, "in_flight")
        try:
            out = run()
        except TimeoutError:
            self.unknown.add(key)
            self._record(key, "unknown")
            return {"status": "unknown", "message": "Zeitüberschreitung, Ausgang unklar; es wird nicht automatisch wiederholt."}
        except NotExecuted:
            if self.store is not None:
                self.store.drop(key)
            raise
        except Exception:
            self.unknown.add(key)
            self._record(key, "unknown")
            raise
        self.done[key] = out
        self._record(key, "done", out)
        return out
