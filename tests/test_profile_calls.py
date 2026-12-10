"""Profiling of the model calls (tools/profile_calls.py): sums and quantiles of recorded values, deterministic turns separated from generative ones, nothing estimated."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import profile_calls as P  # noqa: E402


def turn(status, tool, calls, total, engine=0.005, route=None):
    return {"status": status, "tool": tool, "seconds": total, "telemetry": {"total_s": total, "engine_s": engine, "spans": {"route": route if route is not None else sum(c[1] for c in calls if c[0] == "router")},
            "calls": [{"role": r, "wall_s": w, "prompt_ms": p * 1000, "predicted_ms": d * 1000, "predicted_n": n} for r, w, p, d, n in calls]}}


def write(tmp_path, turns):
    f = tmp_path / "cases.json"
    f.write_text(json.dumps({f"X-{i}": [{"turns": [t]}] for i, t in enumerate(turns)}), encoding="utf-8")
    return str(f)


def test_a_deterministic_turn_spends_its_model_time_in_the_router_and_in_prefill(tmp_path):
    det = turn("answered", "calendar_day", [("router", 6.0, 5.8, 0.2, 5)], 6.01)
    gen = turn("written", "mail_draft", [("router", 6.0, 5.8, 0.2, 5), ("writer", 4.0, 0.7, 3.3, 120)], 10.0)
    p = P.profile([write(tmp_path, [det, det, gen])])
    k = p["kinds"]
    assert k["deterministic"]["turns"] == 2 and k["deterministic"]["router_share"] == 1.0 and k["deterministic"]["writer_share"] == 0.0
    assert k["generative"]["writer_share"] == 0.4 and k["generative"]["calls_per_turn"] == 2.0 and k["generative"]["decode_tokens_per_turn"] == 125.0
    assert p["avoidable"]["router_seconds_on_deterministic_turns"] == 12.0 and p["avoidable"]["router_seconds_on_all_turns"] == 18.0


def test_a_turn_without_a_model_call_counts_as_zero_call_and_adds_no_router_time(tmp_path):
    p = P.profile([write(tmp_path, [turn("answered", "calendar_day", [], 0.01, route=0.0)])])
    assert p["kinds"]["deterministic"]["zero_call_turns"] == 1 and p["avoidable"]["router_seconds_on_all_turns"] == 0.0


def test_quantiles_and_kinds_of_result():
    assert P.quantile([1, 2, 3, 4], 0.5) == 2.5 and P.quantile([], 0.5) == 0.0 and P.quantile([5.0], 0.95) == 5.0
    assert [P.kind_of({"status": s}) for s in ("written", "fallback", "needs_confirmation", "answered", "abstained", "refused")] == ["generative", "generative", "proposal", "deterministic", "other", "other"]
