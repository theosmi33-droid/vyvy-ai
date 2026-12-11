#!/usr/bin/env python3
"""Does `Conversation.clone()` of LiteRT-LM on the CPU give the same answer as a fresh conversation, and does it matter what its siblings did? Hypothesis from the upstream pull request 4983 and issue 2991
(clones share state, a writing sibling can change what a later clone sees): the measurement is a minimal reproduction on the version in use, greedy decoding, the real model, no product code.

The reference is the answer of a FRESH conversation with the same system message (run twice, they must agree: a control, otherwise the whole run says nothing). Scenarios per preface length:

  B  single clone of an UNUSED template (the template never received a message)
  B' single clone of a WARMED template (it received one message, as the product's template does)
  C  three clones created up front, each asked a different question, in order 1,2,3
  D  the same three clones, answered in the REVERSE order
  E  clone 1 of a warmed template answers other questions first, then a LATER clone asks the target (the pattern of issue 2991)
  F  clone, answer, close it, a second clone asks the target

For every scenario the target answer is compared with the fresh reference by hash. Nothing here is product code; nothing is switched on.

    python tools/benchmark/clone_isolation.py --model m.litertlm --threads 4 --out clone_isolation.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

UNIT = ("Du bist ein Prüfassistent mit strengen Regeln. Antworte immer mit genau einem kurzen Satz, vermute nie, sei wörtlich, genau und knapp in jeder Antwort, die du erzeugst. ")
QUESTIONS = ["Was ist die Hauptstadt von Frankreich?", "Nenne den größten Ozean der Erde.", "Wie heißt der längste Fluss Europas?"]
TARGET = "Was ergibt 17 mal 3?"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def verdict(reference: str, answers: dict[str, str]) -> dict:
    """Per scenario: identical to the reference or not; the control (reference run twice) decides whether the run means anything."""
    return {k: ("gleich" if v == reference else "ABWEICHEND") for k, v in answers.items()}


def run(model: str, threads: int, units: int) -> dict:
    import litert_lm as L

    os.makedirs("/tmp/litert-cache", exist_ok=True)
    eng = L.Engine(model, backend=L.Backend.CPU(thread_count=threads), cache_dir="/tmp/litert-cache", max_num_tokens=4096).__enter__()
    system = UNIT * units
    out: dict = {"units": units, "system_tokens": len(eng.tokenize(system)), "answers": {}}

    def conv():
        return eng.create_conversation(thinking_config=L.ThinkingConfig(enable_thinking=False), sampler_config=L.SamplerConfig(temperature=0.0, seed=1), max_output_tokens=48, system_message=system).__enter__()

    def ask(c, q):
        r = c.send_message(q)
        return (r if isinstance(r, str) else "".join(p.get("text", "") for p in r["content"] if isinstance(p, dict))).strip()

    def fresh(q):
        c = conv()
        try:
            return ask(c, q)
        finally:
            c.__exit__(None, None, None)

    ans = out["answers"]
    ans["fresh_1"], ans["fresh_2"] = fresh(TARGET), fresh(TARGET)
    ref = ans["fresh_1"]
    # B: clone of an unused template
    t = conv()
    c = t.clone().__enter__()
    ans["B_unused_template_one_clone"] = ask(c, TARGET)
    c.__exit__(None, None, None)
    t.__exit__(None, None, None)
    # B': clone of a warmed template
    t = conv()
    ask(t, "Bereit?")
    c = t.clone().__enter__()
    ans["Bw_warmed_template_one_clone"] = ask(c, TARGET)
    c.__exit__(None, None, None)
    # C and D: three clones at once of a warmed template
    for name, order in (("C_three_clones_in_order", (0, 1, 2)), ("D_three_clones_reverse_order", (2, 1, 0))):
        cs = [t.clone().__enter__() for _ in range(3)]
        got = {}
        for i in order:
            got[i] = ask(cs[i], QUESTIONS[i] if i < 2 else TARGET)
        ans[name] = got[2]
        for x in cs:
            x.__exit__(None, None, None)
    # E: siblings generated first, then a later clone of the same warmed template asks the target
    c1 = t.clone().__enter__()
    for q in QUESTIONS:
        ask(c1, q)
    c3 = t.clone().__enter__()
    ans["E_siblings_generated_first"] = ask(c3, TARGET)
    c1.__exit__(None, None, None)
    c3.__exit__(None, None, None)
    # F: a clone answers and is closed, a second clone asks the target
    c1 = t.clone().__enter__()
    ask(c1, QUESTIONS[0])
    c1.__exit__(None, None, None)
    c2 = t.clone().__enter__()
    ans["F_after_a_closed_clone"] = ask(c2, TARGET)
    c2.__exit__(None, None, None)
    t.__exit__(None, None, None)
    # E on an UNUSED template (the maintainers' statement: a clone of a source that never generated matches a fresh conversation)
    t = conv()
    c1 = t.clone().__enter__()
    for q in QUESTIONS:
        ask(c1, q)
    c3 = t.clone().__enter__()
    ans["Eu_unused_template_siblings_first"] = ask(c3, TARGET)
    c1.__exit__(None, None, None)
    c3.__exit__(None, None, None)
    t.__exit__(None, None, None)
    eng.__exit__(None, None, None)
    out["reference"] = ref
    out["control_fresh_twice_equal"] = ans["fresh_1"] == ans["fresh_2"]
    out["verdict"] = verdict(ref, {k: v for k, v in ans.items() if k not in ("fresh_1", "fresh_2")})
    out["hashes"] = {k: digest(v) for k, v in ans.items()}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--units", default="2,30,60", help="preface lengths in repeated sentences (the issue says the effect depends on the preface length)")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    res = {"threads": a.threads, "runs": [], "errors": []}
    for u in [int(x) for x in a.units.split(",")]:
        t0 = time.time()
        try:
            r = run(a.model, a.threads, u)
            r["seconds"] = round(time.time() - t0, 1)
            res["runs"].append(r)
            print(f"units {u} ({r['system_tokens']} tokens) control {r['control_fresh_twice_equal']}:", r["verdict"])
        except Exception as e:  # noqa: BLE001 - a failing scenario is a result
            res["errors"].append(f"units {u}: {type(e).__name__}: {e}"[:300])
            print("Fehler", res["errors"][-1])
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if res["runs"] else 1


if __name__ == "__main__":
    sys.exit(main())
