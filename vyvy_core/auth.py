"""Authorisation boundary of the engine. The binding decision lives in the partner application, never in the language model.

  - Identity (user, tenant, roles) comes from the application's session, passed in by code. Anything in model text or in tool arguments that tries to name an
    identity (user, tenant, role, session, token) is refused, not trusted.
  - Default deny: an action runs only when a grant exists for (role, action) AND every object the arguments name belongs to the identity's tenant.
  - A confirmed action is authorised AGAIN immediately before it runs (permissions may have changed between proposal and confirmation).
  - Idempotency: one confirmed action runs at most once; a repeated confirmation returns the stored outcome. After a timeout with unknown outcome the real status is
    asked first (`probe`); an action that may already have happened is never repeated automatically.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Callable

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


@dataclass
class Ledger:
    """Outcome store keyed by the canonical action. In the product this is a table of the partner application; here it is the contract."""

    done: dict[str, dict] = field(default_factory=dict)
    unknown: set[str] = field(default_factory=set)

    def execute_once(self, key: str, run: Callable[[], dict], probe: Callable[[], dict | None]) -> dict:
        if key in self.done:
            return {**self.done[key], "repeat": True}
        if key in self.unknown:
            status = probe()  # ask what really happened before anything else
            if status is not None:
                self.unknown.discard(key)
                self.done[key] = status
                return {**status, "repeat": True, "recovered": True}
            return {"status": "unknown", "message": "Ausgang unklar, bitte im Programm prüfen; es wird nicht automatisch wiederholt."}
        try:
            out = run()
        except TimeoutError:
            self.unknown.add(key)
            return {"status": "unknown", "message": "Zeitüberschreitung, Ausgang unklar; es wird nicht automatisch wiederholt."}
        self.done[key] = out
        return out
