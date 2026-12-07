"""Cache of verified results (image and document extractions, persistent prompt states) that can never cross a tenant, outlive a right, or serve stale content.

An entry is served only if ALL of these hold at read time, and every miss names its reason (`last_miss`):
  - same tenant (the key is namespaced by tenant; another tenant cannot even address it),
  - the identity holds one of the roles the entry was stored for (when roles are given),
  - the tenant's rights epoch is unchanged: every grant change or revocation bumps the epoch, which kills all entries stored before it (revocation of a right is never a stale hit),
  - every object the entry derives from may still be read by this identity (re-authorised by the caller-supplied check, not remembered),
  - the content hash of the source and the version of the extraction pipeline are the same as when the entry was stored.
Invalidation by object, by tenant and by pipeline version drops entries and calls `on_drop` so that files behind a handle (a saved prompt state) are deleted with them.
A value is stored only if the caller says it was verified (`verified=True`); unverified extractions are never cached.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .auth import Identity


@dataclass
class Entry:
    value: Any
    source_hash: str
    pipeline: str
    epoch: int
    roles: frozenset[str]
    objects: frozenset[str]


@dataclass
class TenantCache:
    epoch_of: Callable[[str], int]  # tenant -> current rights epoch (bumped by the partner application on any grant change)
    may_read: Callable[[Identity, str], bool]  # (identity, object id) -> still allowed? asked again on every read
    on_drop: Callable[[Any], None] = lambda value: None
    _store: dict[tuple[str, str], Entry] = field(default_factory=dict)
    last_miss: str = ""
    hits: int = 0
    misses: int = 0

    def put(self, who: Identity, key: str, value: Any, *, source_hash: str, pipeline: str, verified: bool, roles: frozenset[str] = frozenset(), objects: frozenset[str] = frozenset()) -> bool:
        if not verified:
            self.last_miss = "not stored: the extraction was not verified"
            return False
        old = self._store.get((who.tenant, key))
        if old is not None:
            self.on_drop(old.value)
        self._store[(who.tenant, key)] = Entry(value, source_hash, pipeline, self.epoch_of(who.tenant), roles, objects)
        return True

    def _miss(self, why: str) -> None:
        self.misses += 1
        self.last_miss = why

    def get(self, who: Identity, key: str, *, source_hash: str, pipeline: str) -> Any | None:
        e = self._store.get((who.tenant, key))
        if e is None:
            self._miss("no entry for this tenant")
            return None
        if e.roles and not (e.roles & who.roles):
            self._miss("role of the identity is not among the stored roles")
            return None
        if e.epoch != self.epoch_of(who.tenant):
            self._drop(who.tenant, key)
            self._miss("rights changed since the entry was stored")
            return None
        if e.source_hash != source_hash:
            self._drop(who.tenant, key)
            self._miss("source content changed")
            return None
        if e.pipeline != pipeline:
            self._drop(who.tenant, key)
            self._miss("extraction pipeline changed")
            return None
        for obj in e.objects:
            if not self.may_read(who, obj):
                self._miss(f"identity may no longer read {obj}")
                return None
        self.hits += 1
        return e.value

    def _drop(self, tenant: str, key: str) -> None:
        e = self._store.pop((tenant, key), None)
        if e is not None:
            self.on_drop(e.value)

    def invalidate_object(self, tenant: str, object_id: str) -> int:
        keys = [k for k, e in self._store.items() if k[0] == tenant and object_id in e.objects]
        for k in keys:
            self._drop(*k)
        return len(keys)

    def invalidate_tenant(self, tenant: str) -> int:
        keys = [k for k in self._store if k[0] == tenant]
        for k in keys:
            self._drop(*k)
        return len(keys)

    def invalidate_pipeline(self, pipeline: str) -> int:
        keys = [k for k, e in self._store.items() if e.pipeline == pipeline]
        for k in keys:
            self._drop(*k)
        return len(keys)

    def __len__(self) -> int:
        return len(self._store)
