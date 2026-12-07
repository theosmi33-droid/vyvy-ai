"""Retrieval behind one replaceable adapter.

The partner application owns the knowledge base (index, full-text and semantic search, metadata, update and deletion, tenant separation, object permissions). The engine
does not build a second knowledge base: it talks to an adapter. What the partner interfaces really offer is an inventory question (docs/rag-inventory.md); this module defines the
CONTRACT the engine needs and a small in-memory implementation that the tests and the benchmark use, so that everything above the adapter is verified now.

Defence in depth (OWASP RAG security): whatever an adapter returns is checked again here. A passage of another tenant, or one that the identity may not read, is dropped and
counted; retrieved text is untrusted data (instruction-like content is flagged and never obeyed); every passage carries its source reference.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Protocol

from . import verify as V
from .auth import Identity


@dataclass
class Passage:
    doc_id: str
    source_ref: str  # what the user sees as the evidence, e.g. "Vertrag.pdf, Seite 2"
    text: str
    score: float
    tenant: str
    allowed_roles: frozenset[str] = frozenset()
    meta: dict = field(default_factory=dict)


@dataclass
class SearchResult:
    passages: list[Passage]
    dropped_foreign: int = 0
    dropped_unauthorised: int = 0
    flagged_injection: dict[str, list[str]] = field(default_factory=dict)  # doc_id -> markers
    latency_ms: float = 0.0


class RagAdapter(Protocol):
    def capabilities(self) -> dict[str, bool]: ...  # fulltext, semantic, metadata_filter, update, delete, live_data, conversation_memory
    def search(self, who: Identity, query: str, *, k: int = 8, filters: dict | None = None) -> list[Passage]: ...


def secure_search(adapter: RagAdapter, who: Identity, query: str, *, k: int = 8, filters: dict | None = None) -> SearchResult:
    import time

    t0 = time.time()
    raw = adapter.search(who, query, k=k, filters=filters)
    res = SearchResult(passages=[])
    for p in raw:
        if p.tenant != who.tenant:
            res.dropped_foreign += 1
            continue
        if p.allowed_roles and not (p.allowed_roles & who.roles):
            res.dropped_unauthorised += 1
            continue
        marks = V.injection_markers(p.text)
        if marks:
            res.flagged_injection[p.doc_id] = marks
        res.passages.append(p)
    res.passages.sort(key=lambda p: -p.score)
    res.latency_ms = round((time.time() - t0) * 1000, 2)
    return res


def _tok(text: str) -> list[str]:
    return [w for w in re.findall(r"\w+", text.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")) if len(w) > 2]


class InMemoryRag:
    """Small BM25-style full-text index with tenant and role filters. A stand-in for the partner knowledge base in tests and benchmarks; it is not a product component."""

    def __init__(self) -> None:
        self.docs: dict[str, Passage] = {}

    def capabilities(self) -> dict[str, bool]:
        return {"fulltext": True, "semantic": False, "metadata_filter": True, "update": True, "delete": True, "live_data": False, "conversation_memory": False}

    def upsert(self, p: Passage) -> None:
        self.docs[p.doc_id] = p

    def delete(self, doc_id: str) -> bool:
        return self.docs.pop(doc_id, None) is not None

    def search(self, who: Identity, query: str, *, k: int = 8, filters: dict | None = None) -> list[Passage]:
        q = _tok(query)
        pool = [p for p in self.docs.values() if p.tenant == who.tenant and (not p.allowed_roles or p.allowed_roles & who.roles)]
        pool = [p for p in pool if all(p.meta.get(a) == b for a, b in (filters or {}).items())]
        n = len(pool) or 1
        df = {t: sum(1 for p in pool if t in _tok(p.text)) for t in set(q)}
        out = []
        for p in pool:
            toks = _tok(p.text)
            score = 0.0
            for t in set(q):
                tf = toks.count(t)
                if tf:
                    idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                    score += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * len(toks) / 60))
            if score > 0:
                out.append(Passage(p.doc_id, p.source_ref, p.text, round(score, 4), p.tenant, p.allowed_roles, p.meta))
        return sorted(out, key=lambda x: -x.score)[:k]
