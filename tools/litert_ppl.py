#!/usr/bin/env python3
"""Perplexity of a LiteRT-LM container on German text, by the windowed method of llama-perplexity (E-128): the text is cut into windows of 512 tokens; the first half of a window is read as context
(prefill, no prompt template), the log-likelihood of the second half is scored with `Session.run_text_scoring`; perplexity = exp(- sum of log-likelihoods / number of scored tokens).

    python tools/litert_ppl.py --model m.litertlm --text eval.txt --chunks 40 --out ppl.json

What the number is and is not: the same eval text, the same window length and the same half-window rule as `llama-perplexity -c 512` on the GGUF side, but the window boundaries are found with the engine's
own tokenizer and the halves are passed as TEXT (detokenize, then tokenize again inside the engine). Two LiteRT containers measured with THIS tool are compared like with like; a comparison with the
llama-perplexity value of a GGUF file is an approximation and is reported as such. KL divergence against the BF16 model is NOT available here (the public interface does not return the distribution).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True)
    ap.add_argument("--text", required=True, type=Path)
    ap.add_argument("--window", type=int, default=512)
    ap.add_argument("--chunks", type=int, default=40)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args(argv)
    import litert_lm as L

    text = a.text.read_text(encoding="utf-8")
    eng = L.Engine(a.model, backend=L.Backend.CPU(thread_count=a.threads), cache_dir=tempfile.mkdtemp(prefix="ppl-cache-"), max_num_tokens=4096)  # the container's own cache length: a smaller value than its prefill and cache signatures make the allocation fail (run 49438148787)
    rows, total_ll, total_tok = [], 0.0, 0
    try:
        toks = list(eng.tokenize(text))
        bos = eng.bos_token_id
        if bos is not None and toks and toks[0] == bos:
            toks = toks[1:]
        half = a.window // 2
        n = min(a.chunks, len(toks) // a.window)
        for c in range(n):
            w = toks[c * a.window:(c + 1) * a.window]
            ctx, tgt = eng.detokenize(w[:half]), eng.detokenize(w[half:])
            with eng.create_session(apply_prompt_template=False, sampler_config=L.SamplerConfig(temperature=0.0, seed=1)) as s:
                s.run_prefill([ctx])
                r = s.run_text_scoring([tgt], store_token_lengths=True)
            ll = float(r.scores[0])
            nt = int(r.token_lengths[0]) if r.token_lengths else len(w) - half
            rows.append({"chunk": c, "log_likelihood": round(ll, 4), "tokens": nt})
            total_ll += ll
            total_tok += nt
    finally:
        eng.__exit__(None, None, None)
    ppl = math.exp(-total_ll / total_tok) if total_tok else None
    rep = {"model": Path(a.model).name, "window": a.window, "chunks": len(rows), "scored_tokens": total_tok, "perplexity": round(ppl, 4) if ppl else None,
           "method": "windowed, second half scored, text halves re-tokenised by the engine; like-for-like only between LiteRT containers", "rows": rows}
    a.out.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: rep[k] for k in ("model", "chunks", "scored_tokens", "perplexity")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
