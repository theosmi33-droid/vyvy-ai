"""Summary of a finished cloud run (tools/experiment_summary.py): gates, criticals, the A/B difference; reads files only."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import experiment_summary as S  # noqa: E402


def case(ok=True, critical=False, status="answered", route=6.0, total=6.0, calls=(("router", 6.0),)):
    t = {"index": 0, "utterance": "x", "status": status, "answer": "Termine heute", "tool": "calendar_day", "executed_action": False, "seconds": total,
         "telemetry": {"total_s": total, "engine_s": 0.01, "spans": {"route": route}, "calls": [{"role": r, "wall_s": w, "prompt_ms": w * 950, "predicted_ms": w * 50, "predicted_n": 5} for r, w in calls]}}
    return [{"ok": ok, "critical": critical, "turns": [t]}]


def write(folder: Path, suite: str, cases: dict):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"cases-{suite}.json").write_text(json.dumps(cases), encoding="utf-8")


def test_the_gates_are_checked_against_the_binding_counts_and_a_critical_error_turns_the_row_red(tmp_path):
    write(tmp_path / "run", "clean", {f"A{i}": case() for i in range(30)})
    write(tmp_path / "run", "human", {**{f"H{i}": case() for i in range(56)}, "H56": case(ok=False)})
    write(tmp_path / "run", "dach", {f"D{i}": case(critical=(i == 0)) for i in range(10)})
    md, data = S.render(str(tmp_path))
    assert "| clean | 30 | 30 | 0 | Tor erreicht |" in md and "Tor verfehlt (56/57)" in md and "ROT (kritisch)" in md
    assert data["groups"]["run"]["critical_total"] == 1


def test_two_modes_in_one_run_give_an_ab_table_and_name_a_suite_that_got_worse(tmp_path):
    write(tmp_path / "out-current", "office", {f"W{i}": case(route=6.0, total=6.0) for i in range(4)})
    write(tmp_path / "out-clone", "office", {**{f"W{i}": case(route=2.0, total=2.0, calls=(("router", 2.0),)) for i in range(3)}, "W3": case(ok=False, route=2.0, total=2.0, calls=(("router", 2.0),))})
    md, data = S.render(str(tmp_path))
    assert "A/B auf einer VM" in md and "6.0 → 2.0 (-67 %)" in md and data["ab"]["clone"]["router_seconds"] == [24.0, 8.0]
    assert data["ab"]["clone"]["quality_worse"] == {"office": [[4, 4], [3, 4]]} and "schlechter in office 4/4→3/4" in md


def test_an_empty_folder_reports_that_there_are_no_result_files(tmp_path):
    assert S.render(str(tmp_path))[0].strip() == "" and S.groups(str(tmp_path)) == {}
