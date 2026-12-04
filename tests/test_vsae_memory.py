"""vsae.memory: tenants and roles are part of the query, versions supersede, duplicates are stored once, delete really removes."""

import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vsae.documents import schema as sc  # noqa: E402
from vsae.memory.store import Store, fts_query  # noqa: E402

try:
    sqlite3.connect(":memory:").execute("CREATE VIRTUAL TABLE t USING fts5(x)")
except sqlite3.OperationalError:  # pragma: no cover
    pytest.skip("this SQLite has no FTS5", allow_module_level=True)


def doc(doc_id: str, sha: str, *texts: str):
    blocks = [sc.block(f"b{i}", "paragraph", sc.source(doc_id, page=i + 1), text=t) for i, t in enumerate(texts)]
    return sc.document(doc_id, media_type="text/plain", locale="de-DE", blocks=blocks, sha256=sha, title="T " + doc_id)


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "m.db")
    yield s
    s.close()


def test_a_hit_carries_block_and_source(store):
    store.add_document("acme", doc("d1", "s1", "Die Rechnung RE-2026-0042 über 119,00 Euro ist fällig.", "Zahlung per Überweisung."), ["clerk"])
    hits = store.search("acme", "clerk", "Rechnung fällig")
    assert hits and hits[0]["doc_id"] == "d1" and hits[0]["block_id"] == "b0" and hits[0]["source"] == {"document": "d1", "page": 1}
    assert store.search("acme", "clerk", "uberweisung")[0]["block_id"] == "b1"  # without the umlaut still found


def test_tenants_never_see_each_other(store):
    store.add_document("acme", doc("d1", "s1", "Geheimprojekt Orion"), ["clerk"])
    store.add_document("other", doc("d2", "s2", "Geheimprojekt Orion"), ["clerk"])
    assert [h["doc_id"] for h in store.search("acme", "clerk", "Orion")] == ["d1"]
    assert [h["doc_id"] for h in store.search("other", "clerk", "Orion")] == ["d2"]
    assert store.search("third", "clerk", "Orion") == []


def test_roles_decide_per_document(store):
    store.add_document("acme", doc("hr", "s1", "Gehaltsliste 2026"), ["boss"])
    assert store.search("acme", "clerk", "Gehaltsliste") == []
    assert store.search("acme", "boss", "Gehaltsliste")


def test_a_new_version_supersedes_the_old_one_but_history_can_be_asked_for(store):
    store.add_document("acme", doc("d1", "s1", "Preis 10 Euro"), ["clerk"])
    r = store.add_document("acme", doc("d1", "s2", "Preis 12 Euro"), ["clerk"])
    assert r["version"] == 2
    assert [h["version"] for h in store.search("acme", "clerk", "Preis")] == [2]
    assert sorted(h["version"] for h in store.search("acme", "clerk", "Preis", history=True)) == [1, 2]


def test_identical_content_is_stored_once(store):
    a = store.add_document("acme", doc("d1", "same", "Text"), ["clerk"])
    b = store.add_document("acme", doc("d9", "same", "Text"), ["clerk"])
    assert b["duplicate"] and b["chunks"] == 0 and a["version"] == b["version"]
    assert store.add_document("other", doc("d1", "same", "Text"), ["clerk"])["duplicate"] is False


def test_search_text_is_never_fts_syntax(store):
    store.add_document("acme", doc("d1", "s1", "alpha beta"), ["clerk"])
    for q in ('alpha OR beta', '"', "alpha*", "NEAR(alpha beta)", "-alpha", "alpha AND NOT beta", "", "   ", "'; DROP TABLE chunks;--"):
        store.search("acme", "clerk", q)  # must not raise
    assert fts_query('a "b" OR *') == '"a" "b" "OR"'
    assert store.db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 1


def test_delete_removes_text_index_and_file_content(tmp_path):
    path = tmp_path / "m.db"
    s = Store(path)
    secret = "Zugangscode Weißdornfeld"
    s.add_document("acme", doc("d1", "s1", secret, "anderes"), ["clerk"])
    s.add_document("acme", doc("keep", "s2", "bleibt erhalten"), ["clerk"])
    assert s.delete("acme", "d1") == 2
    assert s.search("acme", "clerk", "Zugangscode", history=True) == []
    assert s.search("acme", "clerk", "bleibt")
    s.close()
    assert b"Zugangscode" not in path.read_bytes() and "Weißdornfeld".encode() not in path.read_bytes()
    t = Store(path)
    row = t.db.execute("SELECT title, deleted FROM documents WHERE doc_id='d1'").fetchone()
    assert row["title"] is None and row["deleted"] is not None
    t.close()
