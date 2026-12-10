#!/usr/bin/env python3
"""Where do the seconds of a WARM routing call go once the fixed instruction is reused? Measured on the product class (vyvy_core.litert_engine.LiteRtEngine, prefix_clone=True), the real compact route prompt with
a static system message and the real grammar.

`prompt_ms` of the engine is the time to the first chunk. It holds: the clone of the template, the prefill of the DYNAMIC part (catalog listing, earlier request, the request itself, chat-template tokens), the
constraint (the grammar of the person's identifiers becomes a regular expression that LLGuidance compiles) and the first token. This tool separates them by changing ONE thing at a time on the same engine:

  size       the dynamic part in 4 sizes (no catalog, 3 mails, 10 mails and 5 documents, 25 mails): the slope in seconds per token is the prefill, the constant is everything else
  constraint the same request with the real grammar and without any constraint (free text, same prompt): the difference is the cost of the constraint
  grammar    the same constraint twice in a row with the same identifiers against a changed identifier set: whether the compile is cached

Greedy sampling, 5 repetitions per cell, the first repetition of a new template is reported apart (building the template is the cost that was moved, not removed). One JSON object, no answers are judged.

    python tools/benchmark/route_latency_split.py --model m.litertlm --threads 4 --out split.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

QUESTION = "Welche Termine habe ich morgen?"


def catalog(mails: int, docs: int, offset: int = 0) -> dict:
    return {"mails": {f"m{i + offset}": f"E-Mail von Max Muster{i}: Anfrage zu Angebot Nummer {1000 + i} Lieferung" for i in range(mails)}, "docs": {f"d{i + offset}": f"Vertrag Kunde {i} Version {i}.pdf" for i in range(docs)}}


def messages(cat: dict, utterance: str = QUESTION) -> list[dict]:
    from vyvy_core.router import compact_messages

    listing = "\n".join(f"{k}: " + "; ".join(f"{i} ({t})" for i, t in v.items()) for k, v in cat.items() if v)
    return compact_messages(utterance, listing, "", True)


def cell(eng, msgs, grammar, reps: int) -> dict:
    """prompt_ms (time to the first chunk) and decode of `reps` calls; the first call of a configuration is the template build and is reported apart."""
    rows = []
    for _ in range(reps + 1):
        t0 = time.time()
        out = eng.complete(msgs, grammar=grammar, max_tokens=48)
        rows.append({"first_ms": round(out.timings["prompt_ms"], 1), "decode_ms": round(out.timings["predicted_ms"], 1), "n": out.timings["predicted_n"], "wall_ms": round(1000 * (time.time() - t0), 1)})
    warm = rows[1:]
    return {"template_build_first_call": rows[0], "warm_first_ms_median": statistics.median(r["first_ms"] for r in warm), "warm_first_ms_min": min(r["first_ms"] for r in warm), "warm_first_ms_max": max(r["first_ms"] for r in warm),
            "warm_decode_ms_median": statistics.median(r["decode_ms"] for r in warm), "warm_wall_ms_median": statistics.median(r["wall_ms"] for r in warm)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    from vyvy_core.litert_engine import LiteRtEngine
    from vyvy_core.route_schema import compact_grammar

    eng = LiteRtEngine(a.model, threads=a.threads, prefix_clone=True, isolation_verified=True)
    res: dict = {"threads": a.threads, "size": {}, "constraint": {}, "grammar": {}}
    try:
        sizes = {"no_catalog": catalog(0, 0), "3_mails": catalog(3, 0), "10_mails_5_docs": catalog(10, 5), "25_mails": catalog(25, 0)}
        for name, cat in sizes.items():
            msgs = messages(cat)
            user = [m["content"] for m in msgs if m["role"] == "user"][0]
            system = [m["content"] for m in msgs if m["role"] == "system"][0]
            res["size"][name] = {"dynamic_tokens": len(eng.engine.tokenize(user)), "static_tokens": len(eng.engine.tokenize(system)), **cell(eng, msgs, compact_grammar(cat), a.reps)}
        cat = sizes["3_mails"]
        msgs = messages(cat)
        res["constraint"]["with_grammar"] = cell(eng, msgs, compact_grammar(cat), a.reps)
        res["constraint"]["free_text"] = cell(eng, msgs, None, a.reps)
        other = catalog(3, 0, offset=50)  # other identifiers: a changed regular expression, the same sizes
        res["grammar"]["same_identifiers_again"] = cell(eng, msgs, compact_grammar(cat), a.reps)
        res["grammar"]["changed_identifiers"] = cell(eng, messages(other), compact_grammar(other), a.reps)
        res["clones"], res["template_builds"], res["clone_errors"] = eng.clones, eng.template_builds, eng.clone_errors
        # the slope: seconds per dynamic token, from the smallest and the largest cell
        lo, hi = res["size"]["no_catalog"], res["size"]["25_mails"]
        d = hi["dynamic_tokens"] - lo["dynamic_tokens"]
        res["prefill_ms_per_token_from_sizes"] = round((hi["warm_first_ms_median"] - lo["warm_first_ms_median"]) / d, 3) if d > 0 else None
        res["constant_ms_at_zero_catalog"] = lo["warm_first_ms_median"]
        res["constraint_cost_ms"] = round(res["constraint"]["with_grammar"]["warm_first_ms_median"] - res["constraint"]["free_text"]["warm_first_ms_median"], 1)
    finally:
        eng.close()
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("prefill_ms_per_token_from_sizes", "constant_ms_at_zero_catalog", "constraint_cost_ms")}, ensure_ascii=False))
    for k, v in res["size"].items():
        print(k, v["dynamic_tokens"], "Tokens dynamisch,", v["warm_first_ms_median"], "ms bis zum ersten Chunk, Decode", v["warm_decode_ms_median"], "ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
