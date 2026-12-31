"""Slot isolation for ONE model server shared by several tenants (owner decision 19.12.2026: no server per tenant, never erase every slot).

The runtime keeps a prompt state per slot across requests and can restore a finished conversation into another one (llama.cpp #27148). With one session per server the engine could simply erase all slots whenever the
person changed (`LlamaServer.reset_cache`); on a shared server that would end the running conversations of everybody else. Here every session owns ONE slot:

  - A request runs with `id_slot` of the session's slot only, so it cannot be served from another session's slot.
  - A slot that is handed to a new owner is erased BEFORE its first request, that slot only. If the erase fails (a runtime without `--slot-save-path` answers 501), the lease says `cache=False`: the request
    is sent with `cache_prompt: false` and nothing of an earlier conversation can be reused (hard default), and `release` reports False so the answer carries `cache_isolation: not_assured`.
  - A change of person or rights (`SlotChat.reset_cache`, called by `Assistant._bind`) erases the session's own slot and frees it; no other slot is touched.
  - All slots busy: the request waits up to `wait_s`, then `Overloaded` (an OSError: the assistant answers "unavailable", the adapter maps it to 503) — never an unprotected shared slot.
  - A slot taken from an idle owner (all slots owned, one idle) is erased before it serves the new owner; a running request of another owner is never interrupted.

The owner key names the tenant and the session (`owner_key`); two sessions of the same tenant do not share a slot either. Evidence level: Implemented; tests/test_slot_broker.py against a runtime stand-in over real
sockets, tools/mandanten_parallel.py against the real server (workflow mandanten-parallel.yml).
"""

from __future__ import annotations

import itertools
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, Iterator


ISOLATION_FLAGS = ("--slot-save-path", "--cache-ram", "--no-cache-idle-slots")  # measured 19.12.2026 (run 50498088182): without the last two the server's own cache puts a foreign prefix back into an erased slot


def flags_missing(argv: list[str]) -> list[str]:
    """The flags of the isolation that a server command lacks (and `--cache-ram` with any value but 0): a server for several tenants must not start with them missing."""
    words = " ".join(argv).split()
    bad = [f for f in ISOLATION_FLAGS if f not in words]
    if "--cache-ram" in words and words[words.index("--cache-ram") + 1 : words.index("--cache-ram") + 2] != ["0"]:
        bad.append("--cache-ram 0")
    return bad


class Overloaded(OSError):
    """No slot became free within the waiting time: the request is refused instead of sharing a slot."""


@dataclass(frozen=True)
class Lease:
    slot: int
    cache: bool  # False: the slot could not be proven empty, so the request must not reuse any prompt state
    empty: bool = False  # True: erased just now for this owner, nothing of anybody is in it


def owner_key(tenant: str, session: str) -> str:
    """One key per tenant and session. Empty parts or a separator inside a part would let two owners collide, so they are refused."""
    for part in (tenant, session):
        if not part or "|" in part:
            raise ValueError("Mandant und Sitzung müssen gesetzt sein und dürfen kein '|' enthalten")
    return f"{tenant}|{session}"


class SlotBroker:
    def __init__(self, server, slots: list[int] | None = None, wait_s: float = 30.0, clock: Callable[[], float] = time.monotonic) -> None:
        ids = list(slots) if slots is not None else server.slot_ids()
        if not ids:
            raise ValueError("Der Server nennt keine Slots (läuft er mit --slot-save-path?)")
        self.server, self.wait_s, self._clock = server, wait_s, clock
        server.shared = True  # from here on the global erase of the server is refused
        self._ids = ids
        self._cv = threading.Condition()
        self._owner: dict[int, str | None] = {i: None for i in ids}
        self._busy: set[int] = set()
        self._held: set[str] = set()  # owners whose question is still being worked on: their slot is idle between two model calls, but not to be taken
        self._used: dict[int, int] = {i: 0 for i in ids}  # order of the last use (a counter, not the clock: under Windows several requests fall into one clock tick, and the slot just used would look as old as the others)
        self._order = itertools.count(1)
        self._dirty: set[int] = set(ids)  # content unknown until the first successful erase
        self.vorspann = None  # vyvy_core/vorspann.py: the program's own instructions, computed once and loaded into a slot before its first request; None: every session reads them itself
        self.erased: list[int] = []  # every erase that was sent, in order (observable by tests and the health check)

    def _erase(self, slot: int) -> bool:
        ok = bool(self.server.erase_slot(slot))
        if self.vorspann is not None:
            self.vorspann.geleert(slot)
        with self._cv:
            self.erased.append(slot)
            (self._dirty.discard if ok else self._dirty.add)(slot)
        return ok

    def _take(self, owner: str) -> Lease:
        deadline = self._clock() + self.wait_s
        with self._cv:
            while True:
                own = [i for i in self._ids if self._owner[i] == owner]
                pick = None
                if own:
                    if own[0] not in self._busy:
                        pick = own[0]
                        self._busy.add(pick)
                        resume = True
                else:
                    free = [i for i in self._ids if i not in self._busy and self._owner[i] is None]
                    idle = [i for i in self._ids if i not in self._busy and self._owner[i] is not None and self._owner[i] not in self._held]
                    pick = free[0] if free else (min(idle, key=lambda i: self._used[i]) if idle else None)
                    if pick is not None:
                        self._busy.add(pick)
                        self._owner[pick] = owner  # reserved: nobody else can take it while it is erased
                        resume = False
                if pick is not None:
                    break
                remaining = deadline - self._clock()
                if remaining <= 0:
                    raise Overloaded(f"Kein freier Slot innerhalb von {self.wait_s:g} s")
                self._cv.wait(remaining)
        try:
            if resume and pick not in self._dirty:
                return Lease(pick, True)
            ok = self._erase(pick)  # a new owner, or an earlier erase had failed: erase THIS slot only
            return Lease(pick, ok, ok)
        except BaseException:
            with self._cv:
                self._busy.discard(pick)
                self._cv.notify_all()
            raise

    @contextmanager
    def lease(self, owner: str) -> Iterator[Lease]:
        got = self._take(owner)
        try:
            yield got
        finally:
            with self._cv:
                self._busy.discard(got.slot)
                self._used[got.slot] = next(self._order)
                self._cv.notify_all()

    @contextmanager
    def hold(self, owner: str) -> Iterator[None]:
        """While one question of this owner is worked on (several model calls, tools in between) no other session takes its slot. The caller lets at most as many questions in as there are slots."""
        with self._cv:
            self._held.add(owner)
        try:
            yield
        finally:
            with self._cv:
                self._held.discard(owner)
                self._cv.notify_all()

    def release(self, owner: str) -> bool:
        """The person or the rights of this session changed (or the session ended): erase the session's own slot and free it. True when nothing of the session can remain; no other slot is touched."""
        deadline = self._clock() + self.wait_s
        with self._cv:
            own = [i for i in self._ids if self._owner[i] == owner]
            while any(i in self._busy for i in own):  # the session's own request is still running: wait for it, never cut it off here
                remaining = deadline - self._clock()
                if remaining <= 0:
                    return False
                self._cv.wait(remaining)
                own = [i for i in self._ids if self._owner[i] == owner]
            for i in own:
                self._busy.add(i)
        ok = True
        for i in own:
            ok = self._erase(i) and ok
        with self._cv:
            for i in own:
                self._owner[i] = None
                self._busy.discard(i)
            self._cv.notify_all()
        return ok

    def slot_of(self, owner: str) -> int | None:
        """The slot this owner holds now (for tests and the health check; never sent anywhere)."""
        with self._cv:
            return next((i for i in self._ids if self._owner[i] == owner), None)

    def status(self) -> dict:
        """Counts only, never an owner key (health check)."""
        with self._cv:
            return {"slots": len(self._ids), "busy": len(self._busy), "owned": sum(1 for o in self._owner.values() if o), "not_proven_empty": len(self._dirty)}


class SlotChat:
    """The `Chat` of ONE session on the shared server: complete() runs in the session's slot, reset_cache() erases only that slot."""

    def __init__(self, broker: SlotBroker, owner: str) -> None:
        self.broker, self.owner = broker, owner

    @property
    def reset_error(self) -> str:
        return self.broker.server.reset_error

    @property
    def liest_mit(self) -> bool:
        return bool(getattr(self.broker.server, "liest_mit", False))

    def reset_cache(self) -> bool:
        return self.broker.release(self.owner)

    def complete(self, messages, **kw):
        with self.broker.lease(self.owner) as lease:
            cache = lease.cache
            if cache and self.broker.vorspann is not None:
                cache = self.broker.vorspann.bereite(lease.slot, lease.empty, self.broker._erase, messages, kw.get("tools"), **{k: kw[k] for k in ("timeout", "abbruch") if k in kw})
            return self.broker.server.complete(messages, slot=lease.slot, cache=cache, **kw)

    def bereite_vor(self, mit_dateien: int, tools: list, tag, abbruch: threading.Event) -> None:
        """Compute one preamble without a question (the service, when nobody waits); with a `tag` that of a coming day, kept on disk only. This owner never sends a person's words, so a computation that was interrupted
        continues where it stopped."""
        v = self.broker.vorspann
        with self.broker.lease(self.owner) as lease:
            if lease.cache and tag is None:
                v.bereite(lease.slot, True, self.broker._erase, [{"role": "system", "content": v.neutral()[mit_dateien][0]}], tools, abbruch=abbruch)
            elif lease.cache:
                v.lege_zurueck(lease.slot, tag, mit_dateien, tools, abbruch=abbruch)
