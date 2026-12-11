#!/usr/bin/env python3
"""Why does the Python interface decode at about 28.7 tok/s on three different CPUs (spec-qualify, E-075) while the `litert-lm benchmark` CLI reached 40 to 42 tok/s on a Zen 5 VM? Same CPU in the three cells
is suspicious: a software limit (stream chunks, Python callback, prompt length in the KV cache) looks the same everywhere, a bandwidth limit does not. This tool measures, in ONE process on ONE VM, the same
model with the same thread count and greedy sampling, only one thing changing at a time:

  stream_short    chat message of about 30 tokens, answer until the token limit, streamed (the product way)
  stream_long     chat message of about 1000 tokens, same answer length (decode with a longer KV cache)
  blocking_short  the same short message through `send_message` (no per-chunk Python work)

The decode rate is (tokens - 1) / (total - time to the first chunk); tokens are counted with the engine's tokenizer. The CLI numbers come from the workflow next to it (decode-gap.yml).

    python tools/benchmark/decode_gap.py --model m.litertlm --threads 4 --reps 3 --max-tokens 192 --out gap.json
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

SHORT = "Schreibe eine ausführliche, zusammenhängende Beschreibung eines typischen Arbeitstags in einem kleinen Handwerksbetrieb mit Büro, Lager und Baustelle. Erzähle ohne Aufzählung."
LONG_UNIT = "Der Betrieb liefert Hubwagen, Regale und Verpackungsmaterial an Kunden in Oberösterreich, Bayern und der Nordschweiz; Bestellungen kommen per Telefon, E-Mail und Formular. "


def tps(tokens: int, total: float, first: float) -> float:
    """Decode rate after the first chunk; a run with fewer than two tokens has no rate."""
    return round((tokens - 1) / max(total - first, 1e-6), 1) if tokens >= 2 else 0.0


def summarise(rows: list[dict]) -> dict:
    out: dict = {}
    for mode in sorted({r["mode"] for r in rows}):
        v = [r["tps"] for r in rows if r["mode"] == mode and r["tps"] > 0]
        t = [r["tokens"] for r in rows if r["mode"] == mode]
        if v:
            out[mode] = {"n": len(v), "tps_median": round(statistics.median(v), 1), "tps_min": min(v), "tps_max": max(v), "tokens_median": int(statistics.median(t)),
                         "first_s_median": round(statistics.median(r["first_s"] for r in rows if r["mode"] == mode), 3)}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--max-tokens", type=int, default=192)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    import litert_lm as L

    os.makedirs("/tmp/litert-cache", exist_ok=True)
    eng = L.Engine(a.model, backend=L.Backend.CPU(thread_count=a.threads), cache_dir="/tmp/litert-cache", max_num_tokens=2048).__enter__()
    long_prompt = "Lies den folgenden Text und beschreibe danach ausführlich einen Arbeitstag.\n" + LONG_UNIT * 28
    rows: list[dict] = []
    errors: list[str] = []
    try:
        for rep in range(a.reps):
            for mode, text, blocking in (("stream_short", SHORT, False), ("stream_long", long_prompt, False), ("blocking_short", SHORT, True)):
                try:
                    conv = eng.create_conversation(thinking_config=L.ThinkingConfig(enable_thinking=False), sampler_config=L.SamplerConfig(temperature=0.0, seed=1), max_output_tokens=a.max_tokens).__enter__()
                    t0, first, out = time.time(), None, ""
                    if blocking:
                        r = conv.send_message(text)
                        out = r if isinstance(r, str) else "".join(p.get("text", "") for p in r["content"] if isinstance(p, dict))
                        total = time.time() - t0
                        first = 0.0  # no first-chunk time in blocking mode: the rate below includes the prefill and is a LOWER bound
                    else:
                        stream = getattr(conv, "send_message_stream", None) or conv.send_message_async
                        for chunk in stream(text):
                            first = first if first is not None else time.time() - t0
                            out += chunk if isinstance(chunk, str) else "".join(p.get("text", "") for p in chunk["content"] if isinstance(p, dict))
                        total = time.time() - t0
                    conv.__exit__(None, None, None)
                    n = len(eng.tokenize(out))
                    rows.append({"mode": mode, "rep": rep, "tokens": n, "prompt_tokens": len(eng.tokenize(text)), "first_s": round(first or 0, 3), "seconds": round(total, 3), "tps": tps(n, total, first or 0.0)})
                except Exception as e:  # noqa: BLE001 - one failed call is a result, not the end of the run
                    errors.append(f"{mode}/{rep}: {type(e).__name__}: {e}"[:200])
    finally:
        eng.__exit__(None, None, None)
    res = {"threads": a.threads, "reps": a.reps, "summary": summarise(rows), "errors": errors, "rows": rows}
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for mode, s in res["summary"].items():
        print(mode, s)
    return 0 if rows else 1


if __name__ == "__main__":
    sys.exit(main())
