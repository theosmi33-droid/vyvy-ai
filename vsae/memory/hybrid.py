"""Hybrid search over the local store: word match (FTS5, any word, BM25) fused with a character n-gram similarity, no model and no network.

Why: `Store.search` requires every query word to appear in a chunk, so a question ("Wie lange ist die Frist, wenn ich kündigen will?") finds nothing in a text that says
"Kündigungsfrist: drei Monate". German builds long compounds and inflects; character 3 to 5-grams (lower case, umlauts folded) overlap between "kündigen" and
"Kündigungsfrist" and between a typo and the right word. The two rankings are fused by reciprocal rank fusion (k = 60), so neither scale has to be calibrated.

What it is not: it does not understand meaning. A paraphrase with no shared word stem ("Vertrag beenden" against "Kündigung") is not found; that needs an embedding model
(a compact German one, not chosen yet, is the next step and would be a third ranking in the same fusion). Tenant, role, version and deletion rules are the store's: the
candidate rows come from the same SQL conditions, never from a filter applied afterwards.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter

from .store import Store

_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_FOLD = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss", "é": "e", "è": "e"})
STOP = {"der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "einer", "und", "oder", "ist", "sind", "wie", "was", "wer", "wo", "wann", "wenn", "ich",
        "wir", "sie", "es", "zu", "zum", "zur", "von", "mit", "für", "fuer", "auf", "im", "in", "an", "bei", "nach", "ob", "hat", "haben", "kann", "muss", "soll", "wird", "auch"}
MAX_CANDIDATES = 5000


def fold(text: str) -> str:
    return text.lower().translate(_FOLD)


def grams(text: str) -> Counter:
    out: Counter = Counter()
    for word in _WORD.findall(fold(text)):
        if word in STOP or len(word) < 3:
            continue
        padded = f"^{word}$"
        for n in (3, 4, 5):
            for i in range(len(padded) - n + 1):
                out[padded[i:i + n]] += 1
    return out


def cosine(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    dot = sum(v * b.get(k, 0) for k, v in a.items())
    return dot / (math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values())))


def _or_query(text: str) -> str | None:
    terms = [t for t in _WORD.findall(text) if fold(t) not in STOP and len(t) > 1]
    return " OR ".join(f'"{t}"' for t in terms[:20]) or None


def search(store: Store, tenant: str, role: str, query: str, limit: int = 5, max_chars: int | None = None, history: bool = False) -> list[dict]:
    extra = "" if history else " AND d.superseded IS NULL"
    base = f"""FROM chunks c JOIN documents d ON d.tenant=c.tenant AND d.doc_id=c.doc_id AND d.version=c.version
               WHERE c.tenant = ? AND d.deleted IS NULL{extra} AND EXISTS (SELECT 1 FROM json_each(c.roles) WHERE value = ?)"""
    rows = store.db.execute(f"SELECT c.id, c.doc_id, c.version, c.block_id, c.kind, c.source, c.text {base} LIMIT {MAX_CANDIDATES}", (tenant, role)).fetchall()
    if not rows:
        return []
    q_grams = grams(query)
    gram_rank = sorted(((cosine(q_grams, grams(r["text"])), r["id"]) for r in rows), reverse=True)
    gram_pos = {cid: i for i, (score, cid) in enumerate(gram_rank) if score > 0}
    word_pos: dict[int, int] = {}
    q = _or_query(query)
    if q:
        hits = store.db.execute(f"""SELECT c.id FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid
                                    JOIN documents d ON d.tenant=c.tenant AND d.doc_id=c.doc_id AND d.version=c.version
                                    WHERE chunks_fts MATCH ? AND c.tenant = ? AND d.deleted IS NULL{extra}
                                      AND EXISTS (SELECT 1 FROM json_each(c.roles) WHERE value = ?) ORDER BY bm25(chunks_fts) LIMIT 100""", (q, tenant, role)).fetchall()
        word_pos = {h["id"]: i for i, h in enumerate(hits)}
    fused: dict[int, float] = {}
    for pos in (gram_pos, word_pos):
        for cid, i in pos.items():
            fused[cid] = fused.get(cid, 0.0) + 1.0 / (60 + i + 1)
    by_id = {r["id"]: r for r in rows}
    out, used = [], 0
    for cid, score in sorted(fused.items(), key=lambda kv: -kv[1]):
        r = by_id[cid]
        text = r["text"]
        if max_chars is not None and used + len(text) > max_chars and out:
            continue
        used += len(text)
        out.append({"doc_id": r["doc_id"], "version": r["version"], "block_id": r["block_id"], "kind": r["kind"], "source": json.loads(r["source"]), "text": text,
                    "score": round(score, 5), "ranks": {"words": word_pos.get(cid), "ngrams": gram_pos.get(cid)}})
        if len(out) >= limit:
            break
    return out
