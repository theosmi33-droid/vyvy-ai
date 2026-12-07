#!/usr/bin/env python3
"""Speculative decoding measured honestly against the same model without it, on the same prompts, greedy.

Counting rules (binding): tokens per second counts only tokens that END UP in the answer (accepted drafts and the verified token); drafted tokens that were rejected are never counted.
Parity: with greedy decoding the answer with drafting must equal the answer without it; the share of identical answers is reported and every difference is listed (small numeric differences
of batched computation can exist, so a difference is a finding to read, not automatically an error). Also reported: draft acceptance rate, prompt processing, wall time of the whole answer.
The speed comparison is only valid for the same machine, the same target weights and the same prompts, measured one server at a time.

    python tools/spec_bench.py --base http://127.0.0.1:8080 --spec http://127.0.0.1:8081 --out spec.json [--n 128]
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
import urllib.request
from pathlib import Path

PROMPTS = [
    "Schreibe eine höfliche E-Mail, mit der ein Büro einen Termin am Montag um 10 Uhr bestätigt.",
    "Erkläre in drei Sätzen, was eine Kündigungsfrist in einem Mietvertrag ist.",
    "Fasse in fünf Sätzen zusammen: Ein Kunde möchte 12 Stück des Modells K-200 bestellen, bittet bis zum 15.12.2026 um ein Angebot und nennt einen Höchstpreis von 49,90 Euro.",
    "Nenne vier Angaben, die eine Rechnung nach deutschem Recht enthalten muss, und erkläre jede kurz.",
]


def summarize(rows: list[dict]) -> dict:
    """rows: per prompt {text, predicted_n, predicted_ms, prompt_n, prompt_ms, draft_n, draft_accepted, wall_s}."""
    emitted = sum(r["predicted_n"] for r in rows)
    gen_s = sum(r["predicted_ms"] for r in rows) / 1000
    drafted = sum(r.get("draft_n") or 0 for r in rows)
    accepted = sum(r.get("draft_accepted") or 0 for r in rows)
    return {"prompts": len(rows), "emitted_tokens": emitted, "emitted_tokens_per_s": round(emitted / gen_s, 2) if gen_s else None,
            "per_prompt_tokens_per_s": [round(r["predicted_n"] / (r["predicted_ms"] / 1000), 2) for r in rows if r["predicted_ms"]], "drafted": drafted, "draft_accepted": accepted,
            "acceptance_rate": round(accepted / drafted, 3) if drafted else None, "prompt_tokens_per_s": round(sum(r["prompt_n"] for r in rows) / (sum(r["prompt_ms"] for r in rows) / 1000), 2) if sum(r["prompt_ms"] for r in rows) else None,
            "wall_s_median": round(statistics.median(r["wall_s"] for r in rows), 2)}


def compare(base: list[dict], spec: list[dict]) -> dict:
    same = [a["text"] == b["text"] for a, b in zip(base, spec)]
    diffs = [{"prompt_index": i, "base": a["text"][:200], "spec": b["text"][:200]} for i, (a, b, s) in enumerate(zip(base, spec, same)) if not s]
    sb, ss = summarize(base), summarize(spec)
    return {"base": sb, "spec": ss, "identical_answers": f"{sum(same)}/{len(same)}", "differences": diffs,
            "speedup_emitted_tps": round(ss["emitted_tokens_per_s"] / sb["emitted_tokens_per_s"], 3) if sb["emitted_tokens_per_s"] and ss["emitted_tokens_per_s"] else None}


def ask(url: str, prompt: str, n: int) -> dict:
    body = json.dumps({"prompt": f"<|im_start|>user\n{prompt}<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n", "n_predict": n, "temperature": 0, "seed": 1, "cache_prompt": False}).encode()
    t0 = time.time()
    with urllib.request.urlopen(urllib.request.Request(url.rstrip("/") + "/completion", data=body, headers={"Content-Type": "application/json"}), timeout=1800) as r:
        d = json.loads(r.read())
    tm = d.get("timings", {})
    return {"text": d.get("content", ""), "predicted_n": tm.get("predicted_n", d.get("tokens_predicted", 0)), "predicted_ms": tm.get("predicted_ms", 0.0), "prompt_n": tm.get("prompt_n", 0),
            "prompt_ms": tm.get("prompt_ms", 0.0), "draft_n": tm.get("draft_n"), "draft_accepted": tm.get("draft_n_accepted"), "wall_s": time.time() - t0}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", required=True)
    p.add_argument("--spec", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--n", type=int, default=128)
    a = p.parse_args(argv)
    base = [ask(a.base, q, a.n) for q in PROMPTS]
    spec = [ask(a.spec, q, a.n) for q in PROMPTS]
    res = compare(base, spec)
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "differences"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
