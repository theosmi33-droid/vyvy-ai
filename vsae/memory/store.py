"""Local knowledge store on SQLite FTS5: tenant separation in the query itself, role access per chunk, versions, deduplication, real deletion.

- Tenant and role are conditions of the SQL statement, not a filter applied afterwards; a query cannot return another tenant's row.
- A document is split into one chunk per block of the document schema (vsae.documents.schema); every hit carries the block id and the source reference.
- A new version of a document (same `doc_id`) supersedes the old one: the old chunks stay out of search unless history is asked for.
- Identical content in one tenant (same SHA-256) is stored once.
- `delete` removes the chunks and the index entries and compacts the file; only a tombstone without content remains.
- Search text is turned into quoted terms, so FTS5 syntax typed into a query is searched for, never executed.
- Nothing here exports to training. Customer documents are not training data (the training lane has no path to this module).
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents(
  tenant TEXT NOT NULL, doc_id TEXT NOT NULL, version INTEGER NOT NULL, sha256 TEXT NOT NULL, title TEXT, locale TEXT,
  roles TEXT NOT NULL, added REAL NOT NULL, superseded REAL, deleted REAL,
  PRIMARY KEY (tenant, doc_id, version));
CREATE TABLE IF NOT EXISTS chunks(
  id INTEGER PRIMARY KEY, tenant TEXT NOT NULL, doc_id TEXT NOT NULL, version INTEGER NOT NULL, block_id TEXT NOT NULL, kind TEXT NOT NULL,
  text TEXT NOT NULL, source TEXT NOT NULL, roles TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(tenant, doc_id, version);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text, content='chunks', content_rowid='id', tokenize='unicode61 remove_diacritics 2');
"""

_TERM = re.compile(r"[^\W_]+", re.UNICODE)


def fts_query(text: str) -> str | None:
    """'Rechnung 2026-04 "OR' to '"Rechnung" "2026" "04" "OR"': every word is a literal term. None when nothing is left to search."""
    terms = _TERM.findall(text)
    return " ".join(f'"{t}"' for t in terms[:20]) or None


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    # ---- writing
    def add_document(self, tenant: str, doc: dict, roles: list[str], now: float | None = None) -> dict:
        """Add a document of the schema (it must be valid). Returns {"version", "duplicate", "chunks"}."""
        now = time.time() if now is None else now
        sha = doc.get("sha256")
        if not sha:
            raise ValueError("the document needs a sha256 (content hash) for deduplication and versions")
        dup = self.db.execute("SELECT version FROM documents WHERE tenant=? AND sha256=? AND deleted IS NULL AND superseded IS NULL", (tenant, sha)).fetchone()
        if dup:
            return {"version": dup["version"], "duplicate": True, "chunks": 0}
        last = self.db.execute("SELECT MAX(version) AS v FROM documents WHERE tenant=? AND doc_id=?", (tenant, doc["id"])).fetchone()["v"] or 0
        version = last + 1
        with self.db:
            self.db.execute("UPDATE documents SET superseded=? WHERE tenant=? AND doc_id=? AND superseded IS NULL AND deleted IS NULL", (now, tenant, doc["id"]))
            self.db.execute("INSERT INTO documents(tenant, doc_id, version, sha256, title, locale, roles, added) VALUES(?,?,?,?,?,?,?,?)",
                            (tenant, doc["id"], version, sha, doc.get("title"), doc.get("locale"), json.dumps(sorted(roles)), now))
            n = 0
            for b in doc["blocks"]:
                text = b.get("text") or (" ".join(" ".join(map(str, r)) for r in b.get("rows", [])) if b.get("kind") == "table" else "")
                if not text.strip():
                    continue
                cur = self.db.execute("INSERT INTO chunks(tenant, doc_id, version, block_id, kind, text, source, roles) VALUES(?,?,?,?,?,?,?,?)",
                                      (tenant, doc["id"], version, b["id"], b["kind"], text, json.dumps(b["source"]), json.dumps(sorted(roles))))
                self.db.execute("INSERT INTO chunks_fts(rowid, text) VALUES(?, ?)", (cur.lastrowid, text))
                n += 1
        return {"version": version, "duplicate": False, "chunks": n}

    def delete(self, tenant: str, doc_id: str) -> int:
        """Remove every version of a document: chunks, index entries, then compact the file. Returns the number of chunks removed."""
        rows = self.db.execute("SELECT id, text FROM chunks WHERE tenant=? AND doc_id=?", (tenant, doc_id)).fetchall()
        with self.db:
            for r in rows:
                self.db.execute("INSERT INTO chunks_fts(chunks_fts, rowid, text) VALUES('delete', ?, ?)", (r["id"], r["text"]))
            self.db.execute("DELETE FROM chunks WHERE tenant=? AND doc_id=?", (tenant, doc_id))
            self.db.execute("UPDATE documents SET deleted=?, title=NULL, roles='[]' WHERE tenant=? AND doc_id=?", (time.time(), tenant, doc_id))
        self.db.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('optimize')")
        self.db.commit()
        self.db.execute("VACUUM")
        return len(rows)

    # ---- reading
    def search(self, tenant: str, role: str, query: str, limit: int = 10, history: bool = False) -> list[dict]:
        q = fts_query(query)
        if q is None:
            return []
        extra = "" if history else " AND d.superseded IS NULL"
        rows = self.db.execute(
            f"""SELECT c.doc_id, c.version, c.block_id, c.kind, c.source, snippet(chunks_fts, 0, '[', ']', ' … ', 12) AS snippet, bm25(chunks_fts) AS score
                FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid
                JOIN documents d ON d.tenant=c.tenant AND d.doc_id=c.doc_id AND d.version=c.version
                WHERE chunks_fts MATCH ? AND c.tenant = ? AND d.deleted IS NULL{extra}
                  AND EXISTS (SELECT 1 FROM json_each(c.roles) WHERE value = ?)
                ORDER BY score LIMIT ?""", (q, tenant, role, limit)).fetchall()
        return [{"doc_id": r["doc_id"], "version": r["version"], "block_id": r["block_id"], "kind": r["kind"], "source": json.loads(r["source"]),
                 "snippet": r["snippet"], "score": round(r["score"], 4)} for r in rows]
