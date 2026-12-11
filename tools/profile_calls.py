#!/usr/bin/env python3
"""Where the time of a request goes: model calls by role (router, extractor, writer), prefill against decode, the share of the deterministic engine, per tool and per kind of result - from the result files of a suite run
(cases-*.json of tools/litert_onengine runs, vyvy_core/cases.run). Measured values only: every number is a sum or a quantile of what the run recorded; nothing is estimated.

What it separates (economic root cause analysis):
  generative   the answer text was WRITTEN by the model (status written / fallback): the model's writing is the work
  proposal     an extraction call fills fields, the engine validates and proposes (needs_confirmation)
  deterministic  the engine composed the answer from data (status answered): the model was only needed to choose the tool
  other        abstained, refused, partial: no product result
For a deterministic turn every second of the router call is routing and orchestration work, not text generation: that is the share a cheaper router could save.

    python3 tools/profile_calls.py cases-office.json cases-human.json [...]         table to stdout, exit 0
    python3 tools/profile_calls.py --json out.json cases-*.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict


def quantile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    k = (len(v) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return round(v[lo] + (v[hi] - v[lo]) * (k - lo), 3)


def kind_of(turn: dict) -> str:
    s = turn.get("status")
    if s in ("written", "fallback"):
        return "generative"
    if s == "needs_confirmation":
        return "proposal"
    if s == "answered":
        return "deterministic"
    return "other"


def turns_of(data) -> list[tuple[str, dict]]:
    out = []
    for cid, v in (data.items() if isinstance(data, dict) else ((c.get("id", str(i)), c) for i, c in enumerate(data))):
        rec = v[-1] if isinstance(v, list) else v
        out += [(cid, t) for t in rec.get("turns", [])]
    return out


def profile(paths: list[str]) -> dict:
    rows = []
    for p in paths:
        with open(p, encoding="utf-8") as fh:
            rows += [(p, cid, t) for cid, t in turns_of(json.load(fh))]
    by_kind: dict[str, dict] = defaultdict(lambda: {"turns": 0, "total_s": [], "route_s": [], "calls": [], "router_s": 0.0, "extract_s": 0.0, "writer_s": 0.0, "engine_s": 0.0, "prefill_s": 0.0, "decode_s": 0.0, "prefill_tokens": 0, "decode_tokens": 0})
    by_tool: dict[str, dict] = defaultdict(lambda: {"turns": 0, "total_s": []})
    for _, _, t in rows:
        tel = t.get("telemetry") or {}
        calls = tel.get("calls") or []
        k = by_kind[kind_of(t)]
        k["turns"] += 1
        k["total_s"].append(float(tel.get("total_s") or t.get("seconds") or 0))
        k["route_s"].append(float((tel.get("spans") or {}).get("route") or 0))
        k["calls"].append(len(calls))
        k["engine_s"] += float(tel.get("engine_s") or 0)
        for c in calls:
            role = {"router": "router_s", "router_free": "router_s", "extract": "extract_s", "writer": "writer_s"}.get(c["role"], "writer_s")
            k[role] += float(c.get("wall_s") or 0)
            k["prefill_s"] += float(c.get("prompt_ms") or 0) / 1000
            k["decode_s"] += float(c.get("predicted_ms") or 0) / 1000
            k["decode_tokens"] += int(c.get("predicted_n") or 0)
        bt = by_tool[str(t.get("tool"))]
        bt["turns"] += 1
        bt["total_s"].append(float(tel.get("total_s") or t.get("seconds") or 0))
    free_turns = [(t.get("telemetry") or {}).get("calls") or [] for _, _, t in rows]
    free_accepted = sum(1 for c in free_turns if any(x["role"] == "router_free" for x in c) and not any(x["role"] == "router" for x in c))
    free_rejected = sum(1 for c in free_turns if any(x["role"] == "router_free" for x in c) and any(x["role"] == "router" for x in c))
    out = {"turns": len(rows), "route_free": {"accepted": free_accepted, "rejected": free_rejected}, "kinds": {}, "tools": {}}
    for name, k in by_kind.items():
        model_s = k["router_s"] + k["extract_s"] + k["writer_s"]
        out["kinds"][name] = {"turns": k["turns"], "calls_per_turn": round(sum(k["calls"]) / k["turns"], 2), "zero_call_turns": sum(1 for c in k["calls"] if c == 0),
                              "total_p50_s": quantile(k["total_s"], 0.5), "total_p95_s": quantile(k["total_s"], 0.95), "route_p50_s": quantile(k["route_s"], 0.5), "route_p95_s": quantile(k["route_s"], 0.95),
                              "router_share": round(k["router_s"] / model_s, 3) if model_s else 0.0, "extract_share": round(k["extract_s"] / model_s, 3) if model_s else 0.0, "writer_share": round(k["writer_s"] / model_s, 3) if model_s else 0.0,
                              "engine_share_of_total": round(k["engine_s"] / sum(k["total_s"]), 4) if sum(k["total_s"]) else 0.0,
                              "prefill_share_of_model_calls": round(k["prefill_s"] / (k["prefill_s"] + k["decode_s"]), 3) if (k["prefill_s"] + k["decode_s"]) else 0.0, "decode_tokens_per_turn": round(k["decode_tokens"] / k["turns"], 1)}
    for name, b in by_tool.items():
        out["tools"][name] = {"turns": b["turns"], "total_p50_s": quantile(b["total_s"], 0.5), "total_p95_s": quantile(b["total_s"], 0.95)}
    det = out["kinds"].get("deterministic")
    all_s = sum(sum(k["total_s"]) for k in by_kind.values())
    router_det_s = by_kind["deterministic"]["router_s"] if "deterministic" in by_kind else 0.0
    out["avoidable"] = {"router_seconds_on_deterministic_turns": round(router_det_s, 1), "share_of_all_time": round(router_det_s / all_s, 3) if all_s else 0.0,
                        "router_seconds_on_all_turns": round(sum(k["router_s"] for k in by_kind.values()), 1), "share_router_of_all_time": round(sum(k["router_s"] for k in by_kind.values()) / all_s, 3) if all_s else 0.0,
                        "note": "router time on turns whose answer the engine composed from data; a cheaper router can save at most this, and only if it chooses the same tool"}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="+")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    p = profile(a.files)
    print(f"{p['turns']} Züge" + (f", freie Routenzeile angenommen {p['route_free']['accepted']}, abgelehnt {p['route_free']['rejected']}" if p["route_free"]["accepted"] + p["route_free"]["rejected"] else ""))
    print(f"{'Art':14s} {'Züge':>5s} {'Aufrufe':>8s} {'ohne':>5s} {'p50 s':>7s} {'p95 s':>7s} {'Route p50':>10s} {'Router%':>8s} {'Extr.%':>7s} {'Writer%':>8s} {'Prefill%':>9s} {'Dec-Tok':>8s}")
    for name, k in sorted(p["kinds"].items()):
        print(f"{name:14s} {k['turns']:5d} {k['calls_per_turn']:8.2f} {k['zero_call_turns']:5d} {k['total_p50_s']:7.2f} {k['total_p95_s']:7.2f} {k['route_p50_s']:10.2f} {100*k['router_share']:7.1f}% {100*k['extract_share']:6.1f}% {100*k['writer_share']:7.1f}% {100*k['prefill_share_of_model_calls']:8.1f}% {k['decode_tokens_per_turn']:8.1f}")
    print(json.dumps(p["avoidable"], ensure_ascii=False))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(p, fh, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
