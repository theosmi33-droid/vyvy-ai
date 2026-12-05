#!/usr/bin/env python3
"""VQ4-001 / EXP-120: how far can the vocabulary of a Qwen model be cut for German office text? (cloud CPU task, tokenizer files only, no weights)

For each target size N (96K, 64K, 48K, 32K) a pruned tokenizer is built from the real one: the kept tokens are the special and added tokens, all single-byte tokens
(byte-level BPE: nothing becomes unknown), every token the corpus uses, and the fill up to N with the tokens of lowest id (earlier merges = commoner in the original training
data); every kept token's merge parents are kept too, so that it can still be built. Merges that need a dropped token are removed. The corpus is then encoded again with the
pruned tokenizer, which gives the real cost: tokens per 100 characters and characters per token against the full vocabulary, the share of corpus tokens that had to be split
into smaller pieces, and the parameters of the embedding and output matrix that would disappear: (V - N) x hidden x (1 if tied, 2 if not).

Corpus: the user sentences of data/train/*.jsonl and the text of synthetic invoices (vsae/office/synth.py): German, synthetic, no evaluation data. It is small (the result
says how many distinct tokens it uses), so the cutoffs below that number are decided by the id-order fill, not by German usage: a result about the method and the order of
magnitude, not the final selection. The real selection needs a large licensed German corpus; re-indexing both matrices and a retraining check are GPU work, not done here.

    python research/vocab_prune.py --repo Qwen/Qwen2.5-1.5B-Instruct --out out --exp EXP-120 --label vocab-qwen1.5b --run 1
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

CUTOFFS = (96_000, 64_000, 48_000, 32_000)


def parse_merges(merges: list) -> list[tuple[str, str]]:
    """tokenizer.json stores merges as "a b" strings or as [a, b] pairs."""
    return [tuple(m.split(" ", 1)) if isinstance(m, str) else (m[0], m[1]) for m in merges]


def parents_of(vocab: dict[str, int], merges: list[tuple[str, str]]) -> dict[str, tuple[str, str]]:
    out: dict[str, tuple[str, str]] = {}
    for a, b in merges:
        out.setdefault(a + b, (a, b))
    return out


def must_keep(vocab: dict[str, int], added: list[str]) -> set[str]:
    """Added and special tokens, and every token that is one byte of the byte-level alphabet (single character tokens): without them text could fail to encode."""
    return set(added) | {t for t in vocab if len(t) == 1}


def select(vocab: dict[str, int], parents: dict[str, tuple[str, str]], used: Counter, keep0: set[str], n: int) -> set[str]:
    """The kept token set for a target size: required tokens, used tokens by use, then the lowest ids; closed under merge parents (so the result can exceed n a little)."""
    keep = set(keep0)
    for tok, _ in used.most_common():
        if len(keep) >= n:
            break
        keep.add(tok)
    for tok in sorted(vocab, key=vocab.get):
        if len(keep) >= n:
            break
        keep.add(tok)
    stack = list(keep)
    while stack:
        t = stack.pop()
        for p in parents.get(t, ()):
            if p not in keep and p in vocab:
                keep.add(p)
                stack.append(p)
    return keep


def pruned_json(doc: dict, keep: set[str]) -> dict:
    out = json.loads(json.dumps(doc))
    out["model"]["vocab"] = {t: i for t, i in doc["model"]["vocab"].items() if t in keep}
    merges = parse_merges(doc["model"]["merges"])
    kept = [(a, b) for a, b in merges if a in keep and b in keep and a + b in keep]
    out["model"]["merges"] = [f"{a} {b}" for a, b in kept] if doc["model"]["merges"] and isinstance(doc["model"]["merges"][0], str) else [[a, b] for a, b in kept]
    return out


def savings(vocab_size: int, n: int, hidden: int, tied: bool) -> dict:
    removed = max(0, vocab_size - n) * hidden * (1 if tied else 2)
    return {"removed_parameters": removed, "saved_mb_at_16bit": round(removed * 2 / 1024 ** 2, 1), "saved_mb_at_4bit": round(removed * 0.5 / 1024 ** 2, 1)}


def corpus_texts(limit_cases: int = 40) -> list[str]:
    texts: list[str] = []
    for path in sorted((ROOT / "data" / "train").glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                t = json.loads(line).get("text")
            except ValueError:
                continue
            if isinstance(t, str) and t.strip():
                texts.append(t)
    try:
        sys.path.insert(0, str(ROOT / "research"))
        import office_qa

        seen = set()
        for q in office_qa.cases(limit_cases, 5):
            if q["case"] not in seen:
                seen.add(q["case"])
                texts.append(q["context"])
    except Exception as exc:  # noqa: BLE001
        print(f"invoice texts not added: {type(exc).__name__}: {exc}", file=sys.stderr)
    return texts


def encode_stats(tok, texts: list[str]) -> dict:
    ids = tokens = chars = words = 0
    for t in texts:
        n = len(tok.encode(t).ids)
        tokens += n
        chars += len(t)
        words += len(t.split())
        ids += 1
    return {"texts": ids, "tokens": tokens, "chars": chars, "chars_per_token": round(chars / tokens, 3), "tokens_per_100_chars": round(100 * tokens / chars, 2), "words_per_token": round(words / tokens, 3)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--exp", default="EXP-120")
    p.add_argument("--label", required=True)
    p.add_argument("--run", default="0")
    a = p.parse_args(argv)
    from huggingface_hub import hf_hub_download
    from tokenizers import Tokenizer

    tj = Path(hf_hub_download(a.repo, "tokenizer.json", local_dir=Path("tok_" + a.repo.replace("/", "_"))))
    cfg = json.loads(Path(hf_hub_download(a.repo, "config.json", local_dir=Path("tok_" + a.repo.replace("/", "_")))).read_text(encoding="utf-8"))
    doc = json.loads(tj.read_text(encoding="utf-8"))
    vocab = doc["model"]["vocab"]
    added = [t["content"] for t in doc.get("added_tokens", [])]
    full = Tokenizer.from_str(json.dumps(doc))
    texts = corpus_texts()
    used: Counter = Counter()
    for t in texts:
        used.update(full.id_to_token(i) for i in full.encode(t).ids)
    base = encode_stats(full, texts)
    parents = parents_of(vocab, parse_merges(doc["model"]["merges"]))
    keep0 = must_keep(vocab, added)
    hidden, tied, v = cfg["hidden_size"], bool(cfg.get("tie_word_embeddings")), cfg["vocab_size"]
    rows = []
    for n in CUTOFFS:
        if n >= len(vocab):
            continue
        keep = select(vocab, parents, used, keep0, n)
        small = Tokenizer.from_str(json.dumps(pruned_json(doc, keep)))
        st = encode_stats(small, texts)
        split = sum(c for t, c in used.items() if t not in keep)
        rows.append({"target": n, "kept": len(keep), "required_tokens": len(keep0), "corpus_tokens_split": split, "corpus_tokens_split_share": round(split / max(1, sum(used.values())), 5),
                     **st, "tokens_per_100_chars_change_percent": round(100 * (st["tokens_per_100_chars"] / base["tokens_per_100_chars"] - 1), 2),
                     "all_texts_round_trip": all(small.decode(small.encode(t).ids) == full.decode(full.encode(t).ids) for t in texts[:200]), **savings(v, len(keep), hidden, tied)})
        print(json.dumps({k: rows[-1][k] for k in ("target", "kept", "corpus_tokens_split_share", "tokens_per_100_chars", "tokens_per_100_chars_change_percent", "saved_mb_at_4bit")}), flush=True)
    doc_out = {"experiment": a.exp, "label": a.label, "kind": "vocabulary pruning of a tokenizer on a small synthetic German corpus (CPU runner, no weights); a method result, not the final selection",
               "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "workflow_run": a.run, "decision": None, "speed": None,
               "vocab_prune": {"repo": a.repo, "vocab_size_config": v, "vocab_size_file": len(vocab), "hidden_size": hidden, "tied_embeddings": tied, "corpus": {"texts": len(texts), "distinct_tokens_used": len(used),
                               "total_tokens": sum(used.values())}, "full": base, "cutoffs": rows,
                               "caveat": "the corpus is small and synthetic: cutoffs below the number of distinct tokens used are decided by the id-order fill, not by German usage; byte tokens and added tokens are always kept"}}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / f"{a.exp}_{a.label}_{a.run}.json").write_text(json.dumps(doc_out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
