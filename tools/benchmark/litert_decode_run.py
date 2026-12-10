#!/usr/bin/env python3
"""A fixed German decode workload on the native LiteRT-LM interface, small enough to run under `perf`: the engine starts (time reported, cold or warm cache), one conversation writes a mail draft of about
150 tokens with greedy sampling; prints start seconds, time to the first chunk, tokens and the decode rate after the first chunk. Nothing else: so every sample that `perf record` takes belongs to the decode
path of the engine and its kernels.

    python tools/benchmark/litert_decode_run.py --model m.litertlm --threads 4 [--cache-dir /tmp/litert-cache] [--repeat 2] [--context-filler 1500]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

PROMPT = ("Schreibe einen höflichen Antwortentwurf (Anrede, Text, Gruß, etwa 120 Wörter) auf diese E-Mail: Sehr geehrte Frau Muster, wir bestätigen Ihren Auftrag über 12 Hubwagen zum Preis von "
          "4.380,00 Euro. Lieferung am 18.12.2026, Zahlung innerhalb von 14 Tagen. Bitte bestätigen Sie die Lieferadresse. Mit freundlichen Grüßen, Peter Becker, Lindner Bau")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--cache-dir", default="/tmp/litert-cache")
    ap.add_argument("--repeat", type=int, default=2)
    ap.add_argument("--context-filler", type=int, default=0, help="words of neutral filler in front of the request (context length scaling)")
    ap.add_argument("--ynnpack", choices=["default", "on", "off"], default="default", help="the engine option enable_ynnpack (successor kernel library)")
    ap.add_argument("--max-num-tokens", type=int, default=0, help="engine option max_num_tokens (allocated context); 0 = the model default")
    a = ap.parse_args(argv)
    import litert_lm as L

    os.makedirs(a.cache_dir, exist_ok=True)
    t0 = time.time()
    eng = L.Engine(a.model, backend=L.Backend.CPU(thread_count=a.threads), cache_dir=a.cache_dir, **({} if a.ynnpack == "default" else {"enable_ynnpack": a.ynnpack == "on"}), **({"max_num_tokens": a.max_num_tokens} if a.max_num_tokens else {})).__enter__()
    start = round(time.time() - t0, 2)
    prompt = (("Dies ist ein neutraler Abschnitt ohne Bedeutung. " * (a.context_filler // 7 + 1)) if a.context_filler else "") + PROMPT
    rows = []
    try:
        for _ in range(a.repeat):
            conv = eng.create_conversation(thinking_config=L.ThinkingConfig(enable_thinking=False), sampler_config=L.SamplerConfig(temperature=0.0, seed=1)).__enter__()
            t = time.time()
            first, out = None, ""
            for chunk in (getattr(conv, "send_message_stream", None) or conv.send_message_async)(prompt):
                first = first if first is not None else time.time() - t
                out += chunk if isinstance(chunk, str) else "".join(p.get("text", "") for p in chunk["content"] if isinstance(p, dict))
            total = time.time() - t
            n = len(eng.tokenize(out))
            rows.append({"prompt_tokens": len(eng.tokenize(prompt)), "tokens": n, "first_s": round(first or 0, 3), "seconds": round(total, 2), "decode_tok_s_after_first": round((n - 1) / max(total - (first or 0), 1e-6), 2)})
            conv.__exit__(None, None, None)
    finally:
        eng.__exit__(None, None, None)
    print(json.dumps({"engine_start_s": start, "runs": rows}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
