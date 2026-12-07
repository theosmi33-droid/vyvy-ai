#!/usr/bin/env python3
"""Where does the time of a COMPLETE office task go? Per task type: wall time, and per model request the prompt tokens (new / from cache), time to first token (prompt time), prefill speed, generated
tokens and generation speed, from the timings the server itself reports.

Hypothesis record (docs/hypothesis-record.md): Problem: a summary or draft takes 20 to 40 s on a 4-thread runner, a deterministic task 3 to 6 s; the Edge target is 30 tokens/s generation.
Cause (hypothesis): generation is memory-bandwidth bound (about 30 GB/s on the runner), writing tasks are dominated by prefill of the mail text, routing by the ~25 generated JSON tokens.
Reference: the product flags of the class. Method: 10 task types x n cases of vyvy_core/cases.py (seed 1), one server, server-reported timings. Success: a table that names, per task type, the share of
prefill, generation and engine time, so that the next change targets the largest share. Maximum cost: one job per variant (about 20 minutes). Abort: server does not start.

    python tools/perf_tasks.py --url http://127.0.0.1:8080 --n 3 --out perf.json
"""

from __future__ import annotations

import argparse
import json
import statistics as st
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import cases  # noqa: E402
from vyvy_core.timed_llm import TimedServer  # noqa: E402


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 2) if xs else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8080")
    ap.add_argument("--n", type=int, default=3)
    ap.add_argument("--out", default="perf.json")
    ap.add_argument("--schema", choices=["default", "per_tool"], default="default", help="route output schema: the shared one of the engine or one shape per tool (vyvy_core/route_schema.py)")
    a = ap.parse_args(argv)
    if a.schema == "per_tool":
        from vyvy_core import route_schema, router

        router.ROUTE_SCHEMA = route_schema.per_tool_schema()  # in this process only: the engine's own constant is not changed on disk
    chat = TimedServer(a.url)
    chat.complete([{"role": "user", "content": "Hallo"}], max_tokens=2)  # warm start, not counted
    per_type: dict[str, list[dict]] = {}
    for c in cases.generate(a.n, 1):
        chat.records.clear()
        t0 = time.time()
        res = cases.run(chat, [c])
        wall = time.time() - t0
        recs = list(chat.records)
        per_type.setdefault(c.task, []).append({"ok": res[c.id][0]["ok"], "wall_s": wall, "requests": recs, "model_s": sum(r["wall_s"] for r in recs)})
    out = {}
    for t, runs in sorted(per_type.items()):
        reqs = [r for run in runs for r in run["requests"]]
        by = lambda kind: [r for r in reqs if r["kind"] == kind]  # noqa: E731
        out[t] = {"cases": len(runs), "ok": sum(r["ok"] for r in runs), "wall_s_median": med(r["wall_s"] for r in runs), "model_s_median": med(r["model_s"] for r in runs), "requests_per_case": round(len(reqs) / len(runs), 2),
                  "route": {"prompt_tokens": med(r["prompt_tokens"] for r in by("route")), "cached": med(r["cache_tokens"] for r in by("route")), "prompt_ms": med(r["prompt_ms"] for r in by("route")), "gen_tokens": med(r["gen_tokens"] for r in by("route")), "gen_ms": med(r["gen_ms"] for r in by("route")), "gen_tps": med(r["gen_tps"] for r in by("route"))},
                  "write": {"prompt_tokens": med(r["prompt_tokens"] for r in by("write")), "cached": med(r["cache_tokens"] for r in by("write")), "prompt_ms": med(r["prompt_ms"] for r in by("write")), "prefill_tps": med(r["prompt_tps"] for r in by("write")), "gen_tokens": med(r["gen_tokens"] for r in by("write")), "gen_ms": med(r["gen_ms"] for r in by("write")), "gen_tps": med(r["gen_tps"] for r in by("write"))} if by("write") else None}
    allreq = [r for rs in per_type.values() for run in rs for r in run["requests"]]
    summary = {"generation_tps_median": med(r["gen_tps"] for r in allreq), "prefill_tps_median": med(r["prompt_tps"] for r in allreq if (r["prompt_new_tokens"] or 0) >= 50), "ttft_ms_median_route": med(r["prompt_ms"] for r in allreq if r["kind"] == "route")}
    Path(a.out).write_text(json.dumps({"schema": a.schema, "summary": summary, "per_type": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary))
    for t, v in out.items():
        print(f"{t}: Zeit {v['wall_s_median']} s ({v['requests_per_case']} Modellanfragen), Route: {v['route']['prompt_ms']} ms Prompt ({v['route']['cached']} aus Cache), {v['route']['gen_tokens']} Token in {v['route']['gen_ms']} ms; Schreiben: {v['write']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
