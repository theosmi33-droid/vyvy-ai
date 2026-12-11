"""Pure parts of the speculative decoding measurement (tools/benchmark/spec_equiv.py): rotated order, summary with identical-text check."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "benchmark"))

import spec_equiv as S  # noqa: E402


def row(task, mode, tps, sha="a", rep=0, first=0.25, tokens=100):
    return {"task": task, "mode": mode, "rep": rep, "tps": tps, "sha": sha, "first_s": first, "tokens": tokens}


def test_no_mode_is_always_first():
    firsts = [S.attempt_order(r)[0] for r in range(6)]
    assert set(firsts) == set(S.MODES) and all(sorted(S.attempt_order(r)) == sorted(S.MODES) for r in range(6))


def test_the_summary_gives_medians_the_speedup_and_the_identical_text_check():
    rows = [row("t", "off", 40.0), row("t", "off", 42.0, rep=1), row("t", "on", 60.0), row("t", "on", 64.0, rep=1), row("t", "adaptive", 58.0)]
    s = S.summarise(rows)["t"]
    assert s["modes"]["off"]["tps_median"] == 41.0 and s["modes"]["on"]["tps_median"] == 62.0 and s["same_text_in_all_runs"] and s["speedup_median"]["on"] == 1.51
    assert s["modes"]["on"]["tps_min"] == 60.0 and s["modes"]["on"]["tps_max"] == 64.0 and s["distinct_texts"] == 1


def test_a_different_text_under_speculation_is_reported_not_hidden():
    s = S.summarise([row("t", "off", 40.0, sha="a"), row("t", "on", 70.0, sha="b")])["t"]
    assert not s["same_text_in_all_runs"] and s["distinct_texts"] == 2  # a faster run with another text is no speed-up of the same answer


def test_the_tasks_cover_long_prompts_and_short_ones_and_the_document_is_long():
    assert len(S.TASKS) >= 7 and len(S.TASKS["summary_long"]) > 2500 and len(S.TASKS["extraction"]) < 200
