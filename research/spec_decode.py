#!/usr/bin/env python3
"""VQ4-004 / EXP-123: does n-gram speculative decoding speed up German office answers on a CPU, and does it keep the output? (cloud CPU task)

A German office answer repeats spans of the document and of the question (an invoice number, an amount, an item name). Prompt-lookup decoding drafts the next tokens by finding the
last n-gram of the text so far earlier in the prompt and proposing what followed it; the model verifies all drafted tokens in one pass and keeps the accepted prefix. With greedy
decoding the accepted text must be the same as plain greedy decoding, so every question is answered twice and the two answers are compared: a difference is reported as a
difference (batch composition can flip a near tie), it is never hidden.

Measured per configuration on the same questions (research/office_qa.py cases: synthetic invoices, free German answers, at most 64 tokens): time to first token (median), decode
speed after the first token, overall speed (tokens over wall time), and the share of answers identical to plain greedy decoding. Configurations: plain, lookup with 3-grams and
10 drafted tokens, lookup with 2-grams and 5. Not measured: accepted tokens per step (llama-cpp-python does not expose it), memory, anything on an office mini PC.

    python research/spec_decode.py --model m.gguf --cases 8 --label NAME --out out --exp EXP-123 --run 1
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))

CONFIGS = (("plain", None), ("lookup_n3_k10", (3, 10)), ("lookup_n2_k5", (2, 5)))


def percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile (q in 0..100); None for no values. With few questions P95 and P99 are the largest values: the count is reported next to them."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, min(len(ordered), -(-len(ordered) * q // 100)))
    return ordered[int(rank) - 1]


def summarise(rows: list[dict], reference: list[str] | None) -> dict:
    """rows: per question {text, tokens, ttft, seconds}. reference: the answers of plain decoding for the identity share (None for plain itself)."""
    tokens = sum(r["tokens"] for r in rows)
    total = sum(r["seconds"] for r in rows)
    decode_tokens = sum(max(0, r["tokens"] - 1) for r in rows)
    decode_seconds = sum(max(1e-9, r["seconds"] - r["ttft"]) for r in rows)
    out = {"questions": len(rows), "tokens": tokens, "overall_tokens_per_s": round(tokens / total, 2) if total else None,
           "decode_tokens_per_s": round(decode_tokens / decode_seconds, 2) if decode_tokens else None, "ttft_ms_median": round(1000 * statistics.median(r["ttft"] for r in rows), 1) if rows else None,
           "answer_seconds_p50": percentile([r["seconds"] for r in rows], 50), "answer_seconds_p95": percentile([r["seconds"] for r in rows], 95),
           "answer_seconds_p99": percentile([r["seconds"] for r in rows], 99), "ttft_ms_p95": (round(1000 * percentile([r["ttft"] for r in rows], 95), 1) if rows else None)}
    if reference is not None:
        same = sum(1 for r, ref in zip(rows, reference) if r["text"] == ref)
        out["identical_to_plain"] = same
        out["identical_share"] = round(same / len(rows), 4) if rows else None
    return out


def run_config(model_path: str, threads: int, draft: tuple[int, int] | None, items: list[dict], system: str) -> list[dict]:
    from llama_cpp import Llama

    kw = {}
    if draft:
        kw["logits_all"] = True  # llama-cpp-python writes the logits of every drafted token into scores: without it the first drafted step failed (run 47509752152: could not broadcast into shape (0,))
        from llama_cpp.llama_speculative import LlamaPromptLookupDecoding

        kw["draft_model"] = LlamaPromptLookupDecoding(max_ngram_size=draft[0], num_pred_tokens=draft[1])
    llm = Llama(model_path=model_path, n_ctx=3072, n_threads=threads, seed=0, verbose=False, **kw)
    rows = []
    for q in items:
        llm.reset()
        t0 = time.perf_counter()
        first = None
        text, tokens = [], 0
        for chunk in llm.create_chat_completion(messages=[{"role": "system", "content": system}, {"role": "user", "content": f"Dokument:\n{q['context']}\n\nFrage: {q['question']}"}],
                                                max_tokens=64, temperature=0.0, stream=True):
            piece = chunk["choices"][0]["delta"].get("content")
            if piece:
                if first is None:
                    first = time.perf_counter() - t0
                text.append(piece)
                tokens += 1
        rows.append({"text": "".join(text), "tokens": tokens, "ttft": first if first is not None else time.perf_counter() - t0, "seconds": time.perf_counter() - t0})
    del llm
    return rows


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--model", required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--exp", default="EXP-123")
    p.add_argument("--run", default="0")
    p.add_argument("--cases", type=int, default=8)
    p.add_argument("--threads", type=int, default=4)
    a = p.parse_args(argv)
    import office_qa

    items = office_qa.cases(a.cases, 2)
    results: dict[str, dict] = {}
    reference: list[str] | None = None
    for name, draft in CONFIGS:
        rows = run_config(a.model, a.threads, draft, items, office_qa.SYSTEM)
        if reference is None:
            reference = [r["text"] for r in rows]
        results[name] = summarise(rows, None if name == "plain" else reference)
        print(json.dumps({name: results[name]}), flush=True)
    base = results["plain"]["overall_tokens_per_s"]
    for name, r in results.items():
        r["speedup_over_plain"] = round(r["overall_tokens_per_s"] / base, 3) if base and r["overall_tokens_per_s"] else None
    try:
        from importlib.metadata import version

        runtime = version("llama-cpp-python")
    except Exception:  # noqa: BLE001
        runtime = None
    doc = {"experiment": a.exp, "label": a.label, "kind": "prompt-lookup speculative decoding against plain greedy decoding on German office questions (CPU runner); not an office mini PC",
           "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "workflow_run": a.run, "decision": None, "speed": None, "llama_cpp_python": runtime,
           "spec_decode": {"cases": a.cases, "questions": len(items), "configs": results}}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / f"{a.exp}_{a.label}_{a.run}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
