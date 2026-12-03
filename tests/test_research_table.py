"""research_table: the interval is the Wilson interval, and mixed runner CPUs are flagged."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import research_table as rt  # noqa: E402


def test_wilson_interval() -> None:
    lo, hi = rt.wilson(50, 100)
    assert round(lo, 3) == 0.404 and round(hi, 3) == 0.596
    assert rt.wilson(0, 0) == (0.0, 0.0)
    lo, hi = rt.wilson(245, 245)
    assert hi == 1.0 or hi > 0.98


def put(root: Path, name: str, cpu: str, correct: int) -> None:
    (root / f"EXP-9_{name}.json").write_text(json.dumps({
        "label": name, "size_mb": 100.0, "workflow_run": "1", "machine": {"cpu_model": cpu},
        "decision": {"measured": True, "n": 100, "intent_correct": correct, "accuracy": correct / 100, "peak_gb": 1.0},
        "speed": {"median": {"generation_tokens_per_s": 20.0, "prompt_tokens_per_s": 50.0, "first_token_ms": 500}}}), encoding="utf-8")


def test_mixed_cpus_are_flagged(tmp_path: Path) -> None:
    put(tmp_path, "a", "cpu1", 50)
    put(tmp_path, "b", "cpu2", 60)
    text = rt.table("EXP-9", tmp_path)
    assert "not comparable across rows: 2 different runner CPUs" in text and "50.0%" in text and "60.0%" in text
    put(tmp_path, "b", "cpu1", 60)
    assert "not comparable" not in rt.table("EXP-9", tmp_path)
