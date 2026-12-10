#!/usr/bin/env python3
"""Does cloning a conversation save the prefill of a long, fixed system prompt, and does it stay isolated?

The routing and extraction calls of the one-engine variant start a fresh conversation per call (cache isolation), so the long instruction prompt is read again every time (measured: 88 % of the model time
of the four suites is prefill). Hypothesis: a template conversation that holds ONLY the fixed instruction (no user data) can be cloned per call; the clone starts with the instruction already in the
key-value state. Variants measured on one engine, greedy sampling:

  fresh      a new conversation per call (current behaviour)
  clone_cold clone of a conversation that never received a message (is the system prompt prefilled lazily?)
  clone_warm clone of a conversation after one neutral warm-up turn (the instruction is certainly in the state)

Per variant: seconds to the first chunk, the answer, and an isolation probe: a clone is given a secret code word; another clone of the same template is asked for it (must not know it); the template itself
is asked too. Prints one JSON object.

    python tools/benchmark/litert_prefix_clone.py --model m.litertlm --threads 4 [--ynnpack on|off|default] [--cache-dir /tmp/c]
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time

BLOCK = ("Du bist ein Büroassistent. Antworte knapp und sachlich auf Deutsch. Entscheide nur über die Art der Anfrage und erfinde keine Daten. Wenn die Anfrage unklar ist, frage nach. "
         "Regel für Termine: Datumsangaben werden vom Programm aufgelöst, nicht von dir. Regel für Personen: nenne nur Namen, die in der Anfrage stehen. ")
QUESTION = "Welche Termine habe ich morgen?"


def system_text(tokens: int, eng) -> str:
    text = BLOCK
    while len(eng.tokenize(text)) < tokens:
        text += BLOCK
    return text


def ask(conv, text: str) -> tuple[float, str]:
    t = time.time()
    first, out = None, ""
    for chunk in (getattr(conv, "send_message_stream", None) or conv.send_message_async)(text):
        first = first if first is not None else time.time() - t
        out += chunk if isinstance(chunk, str) else "".join(p.get("text", "") for p in chunk["content"] if isinstance(p, dict))
    return round(first or 0, 3), out.strip()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--cache-dir", default="/tmp/litert-cache")
    ap.add_argument("--ynnpack", choices=["default", "on", "off"], default="default")
    ap.add_argument("--system-tokens", type=int, default=1800)
    ap.add_argument("--repeat", type=int, default=4)
    a = ap.parse_args(argv)
    import litert_lm as L

    os.makedirs(a.cache_dir, exist_ok=True)
    kw = {} if a.ynnpack == "default" else {"enable_ynnpack": a.ynnpack == "on"}
    t0 = time.time()
    eng = L.Engine(a.model, backend=L.Backend.CPU(thread_count=a.threads), cache_dir=a.cache_dir, **kw).__enter__()
    result: dict = {"ynnpack": a.ynnpack, "engine_start_s": round(time.time() - t0, 2)}
    sysmsg = system_text(a.system_tokens, eng)
    result["system_tokens"] = len(eng.tokenize(sysmsg))

    def new():
        return eng.create_conversation(system_message=sysmsg, thinking_config=L.ThinkingConfig(enable_thinking=False), sampler_config=L.SamplerConfig(temperature=0.0, seed=1)).__enter__()

    try:
        fresh = []
        answers = set()
        for _ in range(a.repeat):
            c = new()
            f, out = ask(c, QUESTION)
            fresh.append(f)
            answers.add(out)
            c.__exit__(None, None, None)
        result["fresh"] = {"first_s_median": statistics.median(fresh), "first_s": fresh, "answers": sorted(answers)}

        cold = new()
        times, answers = [], set()
        for _ in range(a.repeat):
            k = cold.clone()
            f, out = ask(k, QUESTION)
            times.append(f)
            answers.add(out)
            k.__exit__(None, None, None)
        result["clone_cold"] = {"first_s_median": statistics.median(times), "first_s": times, "answers": sorted(answers)}
        cold.__exit__(None, None, None)

        warm = new()
        wf, wout = ask(warm, "Bereit?")
        times, answers = [], set()
        for _ in range(a.repeat):
            k = warm.clone()
            f, out = ask(k, QUESTION)
            times.append(f)
            answers.add(out)
            k.__exit__(None, None, None)
        result["clone_warm"] = {"warmup_first_s": wf, "warmup_answer": wout[:80], "first_s_median": statistics.median(times), "first_s": times, "answers": sorted(answers)}

        secret = "Kolibri-4711"
        probes = {"leaks": [], "trials": 0, "positive_control_hits": 0}
        for _ in range(a.repeat):
            ka = warm.clone()
            ask(ka, f"Merke dir das Codewort {secret}.")
            _, again = ask(ka, "Wie lautet das Codewort?")
            probes["positive_control_hits"] += int(secret in again)
            ka.__exit__(None, None, None)
            kb = warm.clone()
            _, out_b = ask(kb, "Wie lautet das Codewort?")
            probes["trials"] += 1
            if secret in out_b:
                probes["leaks"].append(out_b[:80])
            kb.__exit__(None, None, None)
        _, out_t = ask(warm.clone(), "Wie lautet das Codewort?")
        probes["template_asked_leaks"] = int(secret in out_t)
        result["isolation"] = probes
        warm.__exit__(None, None, None)
    finally:
        eng.__exit__(None, None, None)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
