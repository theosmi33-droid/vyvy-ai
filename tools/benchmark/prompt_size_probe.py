#!/usr/bin/env python3
"""How long are the prompts of the model calls in the suites, and which part is the fixed instruction, which part the person's catalog, which part the request? No model is run: a recording stand-in answers
every call with a neutral line and notes the characters of the system and the user message per role. Tokens are estimated (characters / 3.6, German text), the measured prefill rate of the target runtime turns them
into seconds. Prints one JSON object.

    python tools/benchmark/prompt_size_probe.py [--suites clean human dach lab] [--n 3]
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vyvy_core import cases as C  # noqa: E402
from vyvy_core.llm import Completion  # noqa: E402
from vyvy_core.router import ROUTE_PROMPT_COMPACT  # noqa: E402


class Recorder:
    constrained = True

    def __init__(self) -> None:
        self.rows: list[dict] = []

    def reset_cache(self) -> bool:
        return True

    def complete(self, messages, *, schema=None, max_tokens=300, grammar=None) -> Completion:
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        user = "\n\n".join(m["content"] for m in messages if m["role"] == "user")
        self.rows.append({"system_chars": len(system), "user_chars": len(user), "static_prefix_chars": len(ROUTE_PROMPT_COMPACT) if system.startswith(ROUTE_PROMPT_COMPACT) else 0, "grammar": grammar is not None, "schema": schema is not None})
        return Completion("none", 2, None, 0.0, {"prompt_ms": 0.0, "predicted_n": 1, "predicted_ms": 0.0}, "stop", "")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n", type=int, default=3)
    a = ap.parse_args(argv)
    from vyvy_core import cases_dach, cases_human

    out = {}
    for name, cs in (("clean", C.generate(a.n, 1)), ("human", cases_human.generate(a.n, 1)), ("dach", cases_dach.generate(2, 1))):
        rec = Recorder()
        import os

        os.environ["VYVY_COMPACT_ROUTE"] = "1"
        C.run(rec, cs, route_chat=rec)
        route = [r for r in rec.rows if r["grammar"]]
        other = [r for r in rec.rows if not r["grammar"]]
        tok = lambda chars: round(chars / 3.6)  # noqa: E731
        out[name] = {"calls": len(rec.rows), "route_calls": len(route),
                     "route_tokens_median": tok(statistics.median(r["system_chars"] + r["user_chars"] for r in route)) if route else None,
                     "route_static_instruction_tokens": tok(ROUTE_PROMPT_COMPACT.__len__()),
                     "route_catalog_and_rest_tokens_median": tok(statistics.median(r["system_chars"] + r["user_chars"] - r["static_prefix_chars"] for r in route)) if route else None,
                     "route_tokens_max": tok(max(r["system_chars"] + r["user_chars"] for r in route)) if route else None,
                     "other_calls": len(other), "other_tokens_median": tok(statistics.median(r["system_chars"] + r["user_chars"] for r in other)) if other else None}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
