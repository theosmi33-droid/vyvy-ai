#!/usr/bin/env python3
"""Why does a follow-up turn of the office suite (W3-000: first "Was möchte der Kunde in der E-Mail von Herrn Hoffmann?", then "Formuliere eine Antwort auf die E-Mail") end as a summary plus a draft with the constant
system message, although the follow-up prompt is byte-identical to the one of the default layout (layout e, E-083)? The suite result says WHAT failed, not which model call said what. This tool runs the cases of the given ids
with the real model under several configurations IN ONE PROCESS and logs for every model call the messages that went in and the text that came out, so that the configurations can be compared call by call.

    python tools/benchmark/w3_trace.py --model m.litertlm --threads 4 --ids W3-000,W3-001 --out w3_trace.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

CONFIGS = {
    "current": {"VYVY_STATIC_SYSTEM": "0", "VYVY_STATIC_LAYOUT": "a"},
    "static_a": {"VYVY_STATIC_SYSTEM": "1", "VYVY_STATIC_LAYOUT": "a"},
    "static_e": {"VYVY_STATIC_SYSTEM": "1", "VYVY_STATIC_LAYOUT": "e"},
    "static_f": {"VYVY_STATIC_SYSTEM": "1", "VYVY_STATIC_LAYOUT": "f"},
    "static_g": {"VYVY_STATIC_SYSTEM": "1", "VYVY_STATIC_LAYOUT": "g"},
}


class Tracer:
    """Wraps the engine: every `complete` call is logged with its messages and its answer, everything else is passed through."""

    def __init__(self, inner) -> None:
        self.inner, self.calls = inner, []

    def complete(self, messages, **kw):
        out = self.inner.complete(messages, **kw)
        self.calls.append({"messages": [{"role": m["role"], "content": m["content"]} for m in messages], "kw": {k: (v if isinstance(v, (str, int, float, type(None))) else "<object>") for k, v in kw.items()}, "text": getattr(out, "text", str(out))})
        return out

    def __getattr__(self, name):
        return getattr(self.inner, name)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--ids", default="W3-000")
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    os.environ.setdefault("VYVY_COMPACT_ROUTE", "1")
    from vyvy_core import cases_office
    from vyvy_core.cases import run
    from vyvy_core.litert_engine import LiteRtEngine

    ids = set(a.ids.split(","))
    cs = [c for c in cases_office.generate(a.n, a.seed) if c.id in ids]
    eng = LiteRtEngine(a.model, a.threads, "off", prefix_clone=False, max_num_tokens=0)
    res: dict = {"ids": sorted(ids), "configs": {}}
    try:
        for name, env in CONFIGS.items():
            os.environ.update(env)
            tr = Tracer(eng)
            out = run(tr, cs, route_chat=tr)
            res["configs"][name] = {"env": env, "results": {cid: {"ok": v[-1]["ok"], "status": v[-1]["status"], "why": v[-1]["why"], "turns": [{"u": t.get("utterance"), "tool": t.get("tool"), "status": t.get("status")} for t in v[-1]["turns"]]} for cid, v in out.items()},
                                    "calls": tr.calls}
            print(name, {cid: (v[-1]["ok"], v[-1]["status"]) for cid, v in out.items()}, "model calls:", len(tr.calls), flush=True)
    finally:
        eng.close()
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
