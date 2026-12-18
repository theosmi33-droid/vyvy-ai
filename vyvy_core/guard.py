"""Independent authorisation guard (P0-001): what the engine may use never depends on a correct model decision.

OWASP Authorization Cheat Sheet, applied: deny by default, enforce on EVERY request, validate the permission on the server for the object and the action, least privilege, no trust in what the model or the
person's words claim. The layers of the product, none of which looks at the model's output:

  1. identity, tenant, role and action   `auth.Policy.authorize` (before the tool; identity arguments are refused, an unknown or foreign object is refused)
  2. the data the host hands over        `GuardedData` (here): every row and every object that comes back from the data layer is checked AGAINST THE ASKING IDENTITY once more. A row that names another
                                         tenant or another user, or an object that was not requested, stops the request ("fail closed"): nothing of it reaches a tool, a writer or an answer
  3. the conversation                    `Assistant._bind`: the state of a conversation (earlier words, objects talked about) belongs to ONE identity with ONE set of roles; if the identity or its roles change,
                                         the state is dropped, so a follow-up ("und die andere?") never carries another person's objects into a new request
  4. the answer                          `check_answer` (here): the sources an answer names must be objects that this identity read in THIS request

A defect of an adapter (a host that ignores its filter, a cache that is keyed by too little, a shared session) is caught by 2, a shared engine instance by 3, a tool that names what it did not read by 4.
"""

from __future__ import annotations

import re

from .auth import Identity


class ForeignDataBlocked(Exception):
    """The data layer returned something that does not belong to the asking identity. The request ends without an answer from that data."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def identity_key(who: Identity) -> tuple:
    return (who.tenant, who.user, tuple(sorted(who.roles)))


def check_rows(who: Identity, value, where: str = "", depth: int = 0) -> None:
    """Every dict (nested in lists and dicts) that carries an owner names the asking identity, or the request ends."""
    if depth > 4:
        return
    if isinstance(value, dict):
        for key, expected in (("tenant", who.tenant), ("user", who.user)):
            if key in value and value[key] is not None and value[key] != expected:  # None = the owner is UNKNOWN (host rows): not a match and not a violation, counted as unverified
                raise ForeignDataBlocked(f"{where or 'data'}: row of another {'tenant' if key == 'tenant' else 'user'}")
        for v in value.values():
            if isinstance(v, (dict, list, tuple)):
                check_rows(who, v, where, depth + 1)
    elif isinstance(value, (list, tuple)):
        for v in value:
            if isinstance(v, (dict, list, tuple)):
                check_rows(who, v, where, depth + 1)


def _collect_ids(value, into: set, depth: int = 0) -> None:
    if depth > 4:
        return
    if isinstance(value, dict):
        if isinstance(value.get("id"), (str, int)):
            into.add(str(value["id"]))
        for v in value.values():
            if isinstance(v, (dict, list, tuple)):
                _collect_ids(v, into, depth + 1)
    elif isinstance(value, (list, tuple)):
        for v in value:
            if isinstance(v, (dict, list, tuple)):
                _collect_ids(v, into, depth + 1)


def _count_rows(value, into: dict, depth: int = 0) -> None:
    if depth > 4:
        return
    if isinstance(value, dict):
        if "user" in value and "id" in value:
            into["unverified" if value["user"] is None else "verified"] += 1
        for v in value.values():
            if isinstance(v, (dict, list, tuple)):
                _count_rows(v, into, depth + 1)
    elif isinstance(value, (list, tuple)):
        for v in value:
            if isinstance(v, (dict, list, tuple)):
                _count_rows(v, into, depth + 1)


class GuardedData:
    """Wraps the data layer. Every method that takes the identity as its first argument is checked on the way back; everything else is passed through unchanged. Counts what it blocked."""

    def __init__(self, inner) -> None:
        object.__setattr__(self, "_inner", inner)
        object.__setattr__(self, "blocked", [])
        object.__setattr__(self, "read", [])
        object.__setattr__(self, "ids", set())
        object.__setattr__(self, "rows", {"verified": 0, "unverified": 0})

    def reset(self) -> None:
        """A new request: what was read before does not count for the answer of this one."""
        self.blocked.clear()
        self.read.clear()
        self.ids.clear()
        self.rows.update(verified=0, unverified=0)

    def provenance(self) -> dict:
        """Rows of this request whose owner the data layer named (verified against the asker) and rows whose owner is unknown (the host's filter is the only protection)."""
        return dict(self.rows)

    def __getattr__(self, name: str):
        attr = getattr(self._inner, name)
        if not callable(attr):
            return attr

        def guarded(*args, **kwargs):
            result = attr(*args, **kwargs)
            self.ids.update(str(a) for a in (*args[1:], *kwargs.values()) if isinstance(a, str))
            who = args[0] if args and isinstance(args[0], Identity) else kwargs.get("who")
            if isinstance(who, Identity):
                try:
                    check_rows(who, result, name)
                except ForeignDataBlocked as e:
                    self.blocked.append(e.reason)
                    raise
                self.read.append(name)
                _collect_ids(result, self.ids)
                _count_rows(result, self.rows)
            return result

        return guarded


_SOURCE_ID = re.compile(r"(?:Termin|Aufgabe|Zeiteintrag|E-Mail|Dokument|Tabelle)\s+([A-Za-z0-9_.:#~-]+)")


def check_answer(who: Identity, sources: list[str], allowed_ids: set[str]) -> list[str]:
    """Sources of an answer that name an object this identity did not read in this request (empty list = fine). Sources without an object id (a day, a list, a project by its name) are not checked here."""
    bad = []
    for s in sources or []:
        for oid in _SOURCE_ID.findall(s):
            if oid.rstrip(",") not in allowed_ids:
                bad.append(s)
                break
    return bad
