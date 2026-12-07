from vyvy_core.auth import Identity
from vyvy_core.cache import TenantCache

A = Identity("anna", "t1", frozenset({"office"}))
B = Identity("bob", "t2", frozenset({"office"}))
GUEST = Identity("gast", "t1", frozenset({"guest"}))


class World:
    def __init__(self):
        self.epochs = {"t1": 1, "t2": 1}
        self.readable: set[tuple[str, str]] = {("anna", "doc1"), ("bob", "doc1"), ("gast", "doc1")}
        self.dropped = []

    def cache(self):
        return TenantCache(lambda t: self.epochs[t], lambda who, obj: (who.user, obj) in self.readable, self.dropped.append)


def stored(w):
    c = w.cache()
    assert c.put(A, "scan-1", {"brutto": "7.004,74"}, source_hash="h1", pipeline="ocr-1", verified=True, roles=frozenset({"office"}), objects=frozenset({"doc1"}))
    return c


def test_hit_for_same_tenant_content_and_pipeline():
    c = stored(World())
    assert c.get(A, "scan-1", source_hash="h1", pipeline="ocr-1") == {"brutto": "7.004,74"} and c.hits == 1


def test_tenant_switch_never_sees_the_entry():
    c = stored(World())
    assert c.get(B, "scan-1", source_hash="h1", pipeline="ocr-1") is None and "no entry for this tenant" in c.last_miss


def test_role_not_stored_for_is_a_miss_but_entry_stays():
    c = stored(World())
    assert c.get(GUEST, "scan-1", source_hash="h1", pipeline="ocr-1") is None and "role" in c.last_miss
    assert c.get(A, "scan-1", source_hash="h1", pipeline="ocr-1") is not None


def test_revocation_of_a_right_bumps_the_epoch_and_kills_the_entry_and_deletes_its_file():
    w = World()
    c = stored(w)
    w.epochs["t1"] += 1
    assert c.get(A, "scan-1", source_hash="h1", pipeline="ocr-1") is None and "rights changed" in c.last_miss
    assert w.dropped == [{"brutto": "7.004,74"}] and len(c) == 0


def test_object_access_is_asked_again_on_every_read():
    w = World()
    c = stored(w)
    w.readable.discard(("anna", "doc1"))
    assert c.get(A, "scan-1", source_hash="h1", pipeline="ocr-1") is None and "no longer read doc1" in c.last_miss
    w.readable.add(("anna", "doc1"))
    assert c.get(A, "scan-1", source_hash="h1", pipeline="ocr-1") is not None  # a regained right is honoured, nothing remembered as denied


def test_content_change_and_pipeline_change_invalidate():
    c = stored(World())
    assert c.get(A, "scan-1", source_hash="h2", pipeline="ocr-1") is None and "content changed" in c.last_miss and len(c) == 0
    c = stored(World())
    assert c.get(A, "scan-1", source_hash="h1", pipeline="ocr-2") is None and "pipeline changed" in c.last_miss


def test_explicit_invalidation_by_object_tenant_and_pipeline():
    w = World()
    c = stored(w)
    assert c.invalidate_object("t2", "doc1") == 0 and c.invalidate_object("t1", "doc1") == 1 and len(w.dropped) == 1
    c = stored(w)
    c.put(B, "x", 1, source_hash="h", pipeline="ocr-1", verified=True)
    assert c.invalidate_tenant("t1") == 1 and len(c) == 1
    assert c.invalidate_pipeline("ocr-1") == 1 and len(c) == 0


def test_unverified_values_are_never_cached_and_overwrite_drops_the_old_file():
    w = World()
    c = w.cache()
    assert not c.put(A, "k", "v", source_hash="h", pipeline="p", verified=False) and len(c) == 0
    c.put(A, "k", "v1", source_hash="h", pipeline="p", verified=True)
    c.put(A, "k", "v2", source_hash="h", pipeline="p", verified=True)
    assert w.dropped == ["v1"] and c.get(A, "k", source_hash="h", pipeline="p") == "v2"
