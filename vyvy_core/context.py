"""Context engine: what goes into the model window, in which order, and what is NOT in it.

Layers (from fixed to volatile, which is also the cache-friendly order: a stable prefix is reused by the prompt cache):
  1. system        fixed instructions and tool descriptions (never dropped)
  2. memory        persistent, authorised conversation memory of this person and tenant (facts, each with its origin)
  3. documents     retrieved passages (RAG), each with its source reference; ranked by relevance
  4. history       short-term conversation turns, newest kept first
  5. live          results of tools called for this request (never dropped: they are the binding facts)
  6. request       the current user input (never dropped)

Rules: nothing is cut silently. When the window is full, whole passages or whole turns are left out, in a defined order (history oldest first, then the lowest ranked passages,
then memory facts by age), and the plan records exactly what was left out so that the answer can say so. If the layers that must stay do not fit, the engine raises
ContextOverflow and the caller asks the user to narrow the request: it never truncates a document in the middle. External memory (RAG, persistent memory) is labelled
'external' and is never counted or reported as native model context.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Callable

from .rag import Passage


class ContextOverflow(Exception):
    def __init__(self, needed: int, budget: int, detail: str) -> None:
        super().__init__(f"mandatory context needs {needed} tokens, window offers {budget}: {detail}")
        self.needed, self.budget, self.detail = needed, budget, detail


def approx_tokens(text: str) -> int:
    """Fallback counter (German text: about 3.4 characters per token). The server's tokenizer replaces it where available; plans record which counter was used."""
    return max(1, round(len(text) / 3.4))


@dataclass
class Item:
    layer: str
    text: str
    tokens: int
    ref: str = ""
    external: bool = False
    rank: float = 0.0


@dataclass
class ContextPlan:
    included: list[Item]
    left_out: list[Item]
    budget: int
    used: int
    counter: str
    native_tokens: int  # everything inside the window (external items are in the window too once included, but are labelled)
    external_items: int
    notice: str = ""
    prefix_hash: str = ""

    def messages_text(self) -> str:
        return "\n\n".join(i.text for i in self.included)

    def report(self) -> dict:
        return {"budget": self.budget, "used": self.used, "counter": self.counter, "included": [(i.layer, i.ref, i.tokens) for i in self.included],
                "left_out": [(i.layer, i.ref, i.tokens) for i in self.left_out], "external_items": self.external_items, "notice": self.notice}


class ContextEngine:
    def __init__(self, window_tokens: int, reserve_output_tokens: int = 512, count: Callable[[str], int] = approx_tokens, counter_name: str = "approx-3.4-chars-per-token") -> None:
        if window_tokens <= reserve_output_tokens:
            raise ValueError("window smaller than the reserved output")
        self.window, self.reserve, self.count, self.counter_name = window_tokens, reserve_output_tokens, count, counter_name
        self._last_prefix = ""
        self.cache_stats = {"plans": 0, "prefix_chars_reused": 0, "prefix_chars_total": 0}

    def plan(self, *, system: str, request: str, live: list[tuple[str, str]] | None = None, passages: list[Passage] | None = None,
             memory: list[tuple[str, str]] | None = None, history: list[tuple[str, str]] | None = None) -> ContextPlan:
        """live: [(ref, text)], memory: [(origin, fact)] oldest first, history: [(role, text)] oldest first."""
        budget = self.window - self.reserve
        mand = [Item("system", system, self.count(system)), *[Item("live", t, self.count(t), ref=r) for r, t in (live or [])], Item("request", request, self.count(request))]
        need = sum(i.tokens for i in mand)
        if need > budget:
            raise ContextOverflow(need, budget, "system, live tool results and the request do not fit together; narrow the request or choose a larger profile")
        free = budget - need
        mem_items = [Item("memory", f"[Gedächtnis, {o}] {f}", self.count(f) + 8, ref=o, external=True) for o, f in (memory or [])]
        doc_items = [Item("documents", f"[Quelle: {p.source_ref}]\n{p.text}", self.count(p.text) + 12, ref=p.source_ref, external=True, rank=p.score) for p in sorted(passages or [], key=lambda x: -x.score)]
        hist_items = [Item("history", f"{role}: {t}", self.count(t) + 4, ref=role) for role, t in (history or [])]
        keep: dict[str, list[Item]] = {"memory": [], "documents": [], "history": []}
        left: list[Item] = []

        def take(items: list[Item], layer: str, newest_first: bool = False) -> None:
            nonlocal free
            for it in (reversed(items) if newest_first else items):
                if it.tokens <= free:
                    keep[layer].append(it)
                    free -= it.tokens
                else:
                    left.append(it)

        take(doc_items, "documents")  # best ranked first; a passage that does not fit as a whole is left out, never cut
        take(mem_items, "memory", newest_first=True)
        take(hist_items, "history", newest_first=True)
        keep["history"].reverse()
        keep["memory"].reverse()
        order = [mand[0], *keep["memory"], *keep["documents"], *keep["history"], *mand[1:-1], mand[-1]]
        used = sum(i.tokens for i in order)
        notice = ""
        if left:
            kinds = sorted({i.layer for i in left})
            notice = f"{len(left)} Eintrag/Einträge ({', '.join(kinds)}) passten nicht in das Kontextfenster und wurden nicht berücksichtigt."
        prefix = "\n".join(i.text for i in order[:1 + len(keep['memory']) + len(keep['documents'])])
        plan = ContextPlan(order, left, budget, used, self.counter_name, used, sum(1 for i in order if i.external), notice, hashlib.sha256(prefix.encode()).hexdigest()[:16])
        self._account(prefix)
        return plan

    def _account(self, prefix: str) -> None:
        n = 0
        for a, b in zip(self._last_prefix, prefix):
            if a != b:
                break
            n += 1
        self.cache_stats["plans"] += 1
        self.cache_stats["prefix_chars_reused"] += n
        self.cache_stats["prefix_chars_total"] += len(prefix)
        self._last_prefix = prefix

    def prefix_reuse_ratio(self) -> float | None:
        """Share of the stable prefix that the previous plan already had: an upper bound of what a prefix cache can reuse (the real hit rate is read from the server)."""
        t = self.cache_stats["prefix_chars_total"]
        return round(self.cache_stats["prefix_chars_reused"] / t, 3) if t else None
