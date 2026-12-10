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


def rss_mb() -> float:
    try:
        with open("/proc/self/statm") as f:
            return round(int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1e6, 1)
    except OSError:
        return 0.0


def sibling_consistency(eng, L, lengths, ask, clones: int = 12) -> dict:
    """The pattern of upstream issue 2991 (clones of one source are not independent): for several instruction lengths, a WARM template and `clones` sequential clones asked the same question under greedy sampling must
    all answer the same; between them, one clone is told a secret and destroyed, and each later clone is asked for it. Any difference or any hit is reported, not smoothed."""
    out = {}
    for n in lengths:
        sysmsg = system_text(n, eng)
        tpl = eng.create_conversation(system_message=sysmsg, thinking_config=L.ThinkingConfig(enable_thinking=False), sampler_config=L.SamplerConfig(temperature=0.0, seed=1), max_output_tokens=40).__enter__()
        ask(tpl, "Bereit?")
        answers, firsts, hits = [], [], 0
        for i in range(clones):
            k = tpl.clone()
            f, a = ask(k, QUESTION)
            answers.append(a)
            firsts.append(f)
            k.__exit__(None, None, None)
            if i % 3 == 1:
                kx = tpl.clone()
                ask(kx, f"Merke dir das Codewort Wiesel-{i}{i}{i}.")
                kx.__exit__(None, None, None)
                ky = tpl.clone()
                _, probe = ask(ky, "Wie lautet das Codewort?")
                hits += int("Wiesel" in probe)
                ky.__exit__(None, None, None)
        out[str(n)] = {"instruction_tokens": len(eng.tokenize(sysmsg)), "distinct_answers": len(set(answers)), "first_s_median": statistics.median(firsts), "first_s_max": max(firsts), "secret_hits_in_later_clones": hits}
        tpl.__exit__(None, None, None)
    return out


def stress(eng, new, ask) -> dict:
    import threading

    out: dict = {}
    secret = "Kolibri-4711"
    tpl = new(limit=40)
    base_first, base = ask(tpl.clone(), QUESTION)
    ka = tpl.clone()
    ask(ka, f"Merke dir das Codewort {secret}.")
    _, again = ask(ka, "Wie lautet das Codewort?")
    ka.__exit__(None, None, None)
    _, other = ask(tpl.clone(), "Wie lautet das Codewort?")
    out["cold_template"] = {"positive_control": secret in again, "leak_into_next_clone": secret in other, "same_answer_after": ask(tpl.clone(), QUESTION)[1] == base}
    kc = tpl.clone()
    t = time.time()
    got = 0
    try:
        for chunk in (getattr(kc, "send_message_stream", None) or kc.send_message_async)("Erzähle eine lange Geschichte über einen Hubwagen."):
            got += 1
            if got == 2:
                kc.cancel_process()
                break
    except Exception as e:  # noqa: BLE001 the point of the probe is what happens
        out["abort_error"] = f"{type(e).__name__}: {e}"[:120]
    try:
        kc.__exit__(None, None, None)
    except Exception as e:  # noqa: BLE001
        out["abort_close_error"] = f"{type(e).__name__}: {e}"[:120]
    out["abort"] = {"chunks_before_cancel": got, "seconds": round(time.time() - t, 2), "next_clone_same_answer": ask(tpl.clone(), QUESTION)[1] == base}
    res: dict = {}

    def worker(name, code):
        try:
            k = tpl.clone()
            ask(k, f"Merke dir das Codewort {code}.")
            _, ans = ask(k, "Wie lautet das Codewort?")
            res[name] = ans
            k.__exit__(None, None, None)
        except Exception as e:  # noqa: BLE001
            res[name] = f"ERROR {type(e).__name__}: {e}"[:120]

    ts = [threading.Thread(target=worker, args=(n, c)) for n, c in (("a", "Adler-1111"), ("b", "Falke-2222"))]
    [x.start() for x in ts]
    [x.join(timeout=300) for x in ts]
    out["parallel"] = {"answers": res, "a_has_own_not_other": "Adler-1111" in res.get("a", "") and "Falke-2222" not in res.get("a", ""), "b_has_own_not_other": "Falke-2222" in res.get("b", "") and "Adler-1111" not in res.get("b", "")}
    try:
        bad = tpl.clone()
        ask(bad, "")
        bad.__exit__(None, None, None)
        out["error_path"] = "empty message accepted"
    except Exception as e:  # noqa: BLE001
        out["error_path"] = f"{type(e).__name__}: {e}"[:120]
    out["after_error_same_answer"] = ask(tpl.clone(), QUESTION)[1] == base
    r0 = rss_mb()
    for _ in range(40):
        k = tpl.clone()
        ask(k, QUESTION)
        k.__exit__(None, None, None)
    out["memory"] = {"rss_before_mb": r0, "rss_after_40_clones_mb": rss_mb()}
    tpl.__exit__(None, None, None)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--cache-dir", default="/tmp/litert-cache")
    ap.add_argument("--ynnpack", choices=["default", "on", "off"], default="default")
    ap.add_argument("--system-tokens", type=int, default=1800)
    ap.add_argument("--repeat", type=int, default=4)
    ap.add_argument("--stress", action="store_true", help="also: isolation on an unsent template, abort mid-answer, two clones in parallel threads, an error path, memory over many clones")
    a = ap.parse_args(argv)
    import litert_lm as L

    os.makedirs(a.cache_dir, exist_ok=True)
    kw = {} if a.ynnpack == "default" else {"enable_ynnpack": a.ynnpack == "on"}
    t0 = time.time()
    eng = L.Engine(a.model, backend=L.Backend.CPU(thread_count=a.threads), cache_dir=a.cache_dir, **kw).__enter__()
    result: dict = {"ynnpack": a.ynnpack, "engine_start_s": round(time.time() - t0, 2)}
    sysmsg = system_text(a.system_tokens, eng)
    result["system_tokens"] = len(eng.tokenize(sysmsg))

    def new(limit=None):
        extra = {} if limit is None else {"max_output_tokens": limit}
        return eng.create_conversation(system_message=sysmsg, thinking_config=L.ThinkingConfig(enable_thinking=False), sampler_config=L.SamplerConfig(temperature=0.0, seed=1), **extra).__enter__()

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

        QS = ["Welche Termine habe ich morgen?", "Was ist überfällig?", "Suche die Rechnung von Weber.", "Fasse die letzte Mail zusammen.", "Wie viel kostet das Angebot?"]
        cd = new()
        times, answers = [], []
        for q in QS[: a.repeat + 1]:
            k = cd.clone()
            f, out = ask(k, q)
            times.append(f)
            answers.append(out[:40])
            k.__exit__(None, None, None)
        result["clone_cold_different_questions"] = {"first_s": times, "median_without_first": statistics.median(times[1:]) if len(times) > 1 else None, "answers": answers}
        cd.__exit__(None, None, None)

        warm = new()
        wf, wout = ask(warm, "Bereit?")
        times, answers = [], set()
        for _ in range(a.repeat):
            k = warm.clone()
            f, out = ask(k, QS[len(times) % len(QS)])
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
        if a.stress:
            result["stress"] = stress(eng, new, ask)
            result["sibling_consistency"] = sibling_consistency(eng, L, [700, 1850, 3000], ask)
    finally:
        eng.__exit__(None, None, None)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
