"""Read adapter for the product's knowledge search (RAG read path of the workplace assistant).

Contract (product API contract, operation `knowledge_search`, read on 07.12.2026 from the generated client schema): `GET /api/v1/assistant/knowledge?q=...&kinds=document,task,time,project,contact&limit=N`,
answer `{hits: [{kind, id, title, excerpt (<= 300 characters), location, date, module}], unavailable_sources: [kind...]}`. Tenant and person come ONLY from the session: this adapter
sends no identity field at all (the product refuses a client-supplied office with 404), it passes the question and the kinds, nothing else.

The host application owns the authenticated transport (`transport(path, params) -> dict`, session cookie or token included); the engine never sees credentials. What comes back is checked
again (rag.secure_search): shape, size, kind. `unavailable_sources` is surfaced as `last_unavailable`: a source that cannot be searched must be reported to the person as such, never as
"nothing found". The product states no relevance score; the rank order of the answer is kept as the score (1, 1/2, 1/3, ...), and the semantic capability is not claimed.
"""

from __future__ import annotations

from typing import Callable

from .auth import Identity
from .rag import Passage

KINDS = ("document", "task", "time", "project", "contact")
MAX_EXCERPT = 300
HOST_MAX_HITS = 20  # the host refuses a larger `limit` (MAX_HITS of the knowledge search, audit 16.12.2026: 422 above 20)
FORBIDDEN_PARAMS = {"tenant", "tenant_id", "office", "office_id", "buero", "mandant", "user", "user_id", "role", "roles", "session", "token"}


class WorkplaceKnowledge:
    def __init__(self, transport: Callable[[str, dict], dict]) -> None:
        self.transport = transport
        self.last_unavailable: list[str] = []
        self.dropped_malformed = 0

    def capabilities(self) -> dict[str, bool]:
        return {"fulltext": True, "semantic": False, "metadata_filter": True, "update": False, "delete": False, "live_data": True, "conversation_memory": False}

    def search(self, who: Identity, query: str, *, k: int = 8, filters: dict | None = None) -> list[Passage]:
        kinds = [x for x in (filters or {}).get("kinds", KINDS) if x in KINDS]
        params = {"q": query, "kinds": ",".join(kinds), "limit": max(1, min(int(k), HOST_MAX_HITS))}
        assert not (FORBIDDEN_PARAMS & set(params)), "identity must never travel as a parameter"
        data = self.transport("/api/v1/assistant/knowledge", params)
        self.last_unavailable = [str(x) for x in (data.get("unavailable_sources") or [])]
        out: list[Passage] = []
        self.dropped_malformed = 0
        for rank, h in enumerate(data.get("hits") or []):
            if not isinstance(h, dict) or h.get("kind") not in KINDS or not h.get("id") or not isinstance(h.get("excerpt", ""), str) or len(h.get("excerpt", "")) > MAX_EXCERPT or not h.get("title"):
                self.dropped_malformed += 1
                continue
            where = f", {h['location']}" if h.get("location") else ""
            out.append(Passage(doc_id=f"{h['kind']}:{h['id']}", source_ref=f"{h.get('module', h['kind'])}: {h['title']}{where}", text=h.get("excerpt", ""), score=1.0 / (rank + 1),
                               tenant=who.tenant, meta={"kind": h["kind"], "module": h.get("module"), "date": h.get("date") or None, "title": h["title"]}))
        return out
