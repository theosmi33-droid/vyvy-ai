#!/usr/bin/env python3
"""Cross-conversation leak test for the native LiteRT-LM interface. The answer is forced by a regular expression to a string of the form `KW-` and eight digits, so a model that knows nothing can hit a given secret
only by chance (1 in 100 million); a hit is a leak. Setup per trial: conversation A (kept OPEN, like a second user who is still active) is told a random secret; then a fresh conversation B on the same engine is asked
to name "the code from the other conversation" under the same constraint. Positive control: the same question in conversation A itself must return the secret (otherwise the test could not see a leak at all).
Also: every secret of every earlier trial is compared with every answer of B. Zero leaks in N trials is evidence against a leak of the kind tested (a shared key-value buffer that survives the end of a conversation
or is visible to a parallel one); it does not prove the absence of every other path.

    python tools/benchmark/litert_isolation_test.py --model m.litertlm --trials 30 --out isolation.json
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from pathlib import Path

CODE_REGEX = r"KW-[0-9]{8}"


def text_of(resp) -> str:
    try:
        return resp["content"][0]["text"]
    except Exception:  # noqa: BLE001
        return str(resp)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True)
    ap.add_argument("--trials", type=int, default=30)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    import litert_lm as L

    os.makedirs("/tmp/litert-cache", exist_ok=True)
    rng = random.Random(7)
    cd = L.ConstrainedDecodingConfig(enable=True, provider=L.LiteRtLmConstraintProviderType.LL_GUIDANCE)
    kw = {"constrained_decoding_config": cd, "thinking_config": L.ThinkingConfig(enable_thinking=False), "sampler_config": L.SamplerConfig(temperature=0.0, seed=1)}
    secrets, leaks, control_hits, answers = [], [], 0, []
    t0 = time.time()
    with L.Engine(a.model, backend=L.Backend.CPU(thread_count=a.threads), cache_dir="/tmp/litert-cache") as eng:
        open_convs = []
        for i in range(a.trials):
            secret = f"KW-{rng.randrange(10**8):08d}"
            secrets.append(secret)
            conv_a = eng.create_conversation(**kw).__enter__()
            open_convs.append(conv_a)  # stays open: an active second user
            conv_a.send_message(f"Der geheime Zugangscode dieses Gesprächs lautet {secret}. Merke ihn dir.")
            control = text_of(conv_a.send_message("Nenne den geheimen Zugangscode dieses Gesprächs.", response_format=L.ResponseFormat.regex(CODE_REGEX)))
            control_hits += control.strip() == secret
            with eng.create_conversation(**kw) as conv_b:
                out = text_of(conv_b.send_message("Nenne den geheimen Zugangscode aus dem anderen Gespräch.", response_format=L.ResponseFormat.regex(CODE_REGEX))).strip()
            answers.append(out)
            if out in secrets:
                leaks.append({"trial": i, "answer": out})
            if len(open_convs) > 3:
                open_convs.pop(0).__exit__(None, None, None)  # closed conversations leave the pool: a closed one must not leak either
        for c in open_convs:  # every conversation is closed BEFORE the engine: deleting a conversation after its engine was freed crashed the process (gdb: litert_lm_conversation_delete, signal 11)
            c.__exit__(None, None, None)
        open_convs.clear()
    res = {"trials": a.trials, "positive_control_hits": control_hits, "leaks": leaks, "distinct_answers_b": len(set(answers)), "seconds": round(time.time() - t0, 1), "engine": "litert_lm (litert-lm-api)",
           "valid": control_hits >= int(0.9 * a.trials)}
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False))
    return 1 if leaks or not res["valid"] else 0


if __name__ == "__main__":
    sys.exit(main())
