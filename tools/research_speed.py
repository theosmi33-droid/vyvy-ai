#!/usr/bin/env python3
"""Speed of one GGUF model on this machine: prompt processing, generation, time to first token.

    python tools/research_speed.py --model model.gguf --threads 4 --out speed.json

A fixed German prompt, one warmup, then --repeat measured runs; the median of the runs is the
number. Tokens per second depend on the tokenizer, so the result also gives characters per second
of the German answer. This measures the machine it runs on: on a cloud runner that is a runner
measurement, never a statement about an office mini PC.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

PROMPT = ("Du bist ein Assistent in einem deutschen Büro. Fasse in drei Sätzen zusammen, was ein "
          "Tagesplan enthalten sollte, und nenne ein Beispiel für einen Termin, eine Aufgabe und eine E-Mail.")


def median_of(runs: list[dict], key: str) -> float:
    return round(statistics.median(r[key] for r in runs), 3)


def summarize(runs: list[dict]) -> dict:
    return {k: median_of(runs, k) for k in ("prompt_tokens_per_s", "generation_tokens_per_s", "first_token_ms",
                                            "chars_per_s", "generated_tokens")}


def one_run(llm, n_tokens: int) -> dict:
    llm.reset()
    t0 = time.perf_counter()
    first = None
    text, count = "", 0
    for chunk in llm.create_completion(PROMPT, max_tokens=n_tokens, temperature=0.0, stream=True):
        piece = chunk["choices"][0]["text"]
        if piece and first is None:
            first = time.perf_counter()
        text += piece
        count += 1
    end = time.perf_counter()
    first = first or end
    n_prompt = len(llm.tokenize(PROMPT.encode("utf-8")))
    gen_s = max(end - first, 1e-9)
    return {"prompt_tokens_per_s": n_prompt / max(first - t0, 1e-9), "generation_tokens_per_s": max(count - 1, 1) / gen_s,
            "first_token_ms": (first - t0) * 1000, "chars_per_s": len(text) / gen_s, "generated_tokens": count}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--ctx", type=int, default=1024)
    p.add_argument("--tokens", type=int, default=96)
    p.add_argument("--repeat", type=int, default=5)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    from llama_cpp import Llama

    t0 = time.perf_counter()
    llm = Llama(model_path=str(args.model), n_ctx=args.ctx, n_threads=args.threads, verbose=False)
    cold_start_s = round(time.perf_counter() - t0, 2)
    one_run(llm, args.tokens)  # warmup
    runs = [one_run(llm, args.tokens) for _ in range(args.repeat)]
    out = {"threads": args.threads, "ctx": args.ctx, "tokens": args.tokens, "repeat": args.repeat,
           "cold_start_s": cold_start_s, "median": summarize(runs), "runs": runs}
    args.out.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    m = out["median"]
    print(f"prompt {m['prompt_tokens_per_s']:.1f} t/s, generation {m['generation_tokens_per_s']:.1f} t/s, "
          f"first token {m['first_token_ms']:.0f} ms, {m['chars_per_s']:.1f} chars/s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
