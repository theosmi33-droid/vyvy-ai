"""Sessions of the cloud operation: ONE assistant per authenticated tenant and session, all on one shared model server (owner decision 19.12.2026).

The assistant keeps the state of a conversation and is bound to one identity (`Assistant._bind`), so two sessions never share an object; each one talks through its own `SlotChat` (vyvy_core/slot_broker.py), so
two sessions never share a prompt state either. Tenant and session come from the host's authenticated session, never from the person's words or from request parameters (`partner_http.FORBIDDEN_PARAMS`); an
identity whose tenant is not the session's tenant is refused before anything is asked. Requests of one session run one after another (the assistant is not thread-safe); requests of different sessions run in parallel.
Closing a session (or its idle timeout) erases its slot and nothing else. Evidence level: Implemented; tests/test_cloud_sessions.py.
"""

from __future__ import annotations

import threading
import time
from typing import Callable

from .auth import Identity
from .slot_broker import Overloaded, SlotBroker, SlotChat, owner_key


class SessionRegistry:
    def __init__(self, broker: SlotBroker, build: Callable[[SlotChat], object], max_sessions: int = 200, idle_s: float = 1800.0, clock: Callable[[], float] = time.monotonic) -> None:
        self.broker, self.build, self.max_sessions, self.idle_s, self._clock = broker, build, max_sessions, idle_s, clock
        self._lock = threading.Lock()
        self._sessions: dict[str, tuple[object, threading.Lock]] = {}
        self._seen: dict[str, float] = {}

    def _get(self, tenant: str, session: str) -> tuple[str, object, threading.Lock]:
        key = owner_key(tenant, session)
        expired: list[str] = []
        with self._lock:
            now = self._clock()
            expired = [k for k, t in self._seen.items() if now - t > self.idle_s and k != key]
            for k in expired:
                self._sessions.pop(k, None)
                self._seen.pop(k, None)
            if key not in self._sessions:
                if len(self._sessions) >= self.max_sessions:
                    raise Overloaded("Zu viele gleichzeitige Sitzungen")
                self._sessions[key] = (self.build(SlotChat(self.broker, key)), threading.Lock())
            self._seen[key] = now
            assistant, lock = self._sessions[key]
        for k in expired:  # outside the registry lock: the erase talks to the server
            self.broker.release(k)
        return key, assistant, lock

    def mit_sitzung(self, tenant: str, session: str, who: Identity, fn: Callable[[object], object]):
        """`fn(assistant)` for the assistant of this session, one request of a session at a time (the HTTP service runs `dialog.antworte` here)."""
        if who.tenant != tenant:
            raise PermissionError("Die Identität gehört nicht zum Mandanten der Sitzung")
        _, assistant, lock = self._get(tenant, session)
        with lock:
            return fn(assistant)

    def ask(self, tenant: str, session: str, who: Identity, utterance: str, catalog: dict):
        return self.mit_sitzung(tenant, session, who, lambda assistant: assistant.ask(who, utterance, catalog))

    def close(self, tenant: str, session: str) -> bool:
        """The session ends: forget the assistant and erase ITS slot. True when nothing of the session can remain in the server."""
        key = owner_key(tenant, session)
        with self._lock:
            entry = self._sessions.pop(key, None)
            self._seen.pop(key, None)
        if entry is None:
            return True
        with entry[1]:  # a running request of the session ends first
            return self.broker.release(key)

    def count(self) -> int:
        with self._lock:
            return len(self._sessions)
