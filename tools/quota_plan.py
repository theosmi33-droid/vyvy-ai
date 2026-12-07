#!/usr/bin/env python3
"""The weekly GPU quota as one decision per task, not as fixed thresholds.

A task may start when the minutes that are really free pay for ITS need. What counts:
  * free      = total - used (the provider's own figure) - minutes reserved for runs that already hold a lease;
  * need      = the measured wall time of an earlier run of the same task (plus 15 % for what a run can add: queue-independent start, evaluation, an export) or, without a
                measurement, the task's estimate (est_gpu_minutes);
  * the product loop's reserve (control.json loop_gpu_reserve_min, about 700 for one 7B round) counts ONLY while the week can still pay such a round, that is while
    free >= reserve, and never while an own pilot waits (owner order own_pilots_first). A reserve nobody can use must not keep small research runs out.
Boundary cases are tested in tests/test_quota_plan.py (free just below, equal to and above the need; reserve just below, equal to and above the free minutes).
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEASURED_MARGIN = 1.15


def free_minutes(total: float, used: float, reserved: float = 0.0) -> float:
    return max(0.0, total - used - reserved)


def effective_loop_reserve(free: float, loop_reserve: float, loop_open: bool, pilots_waiting: bool) -> float:
    """Minutes the product loop may keep back: its whole reserve while a round still fits into the free minutes, otherwise nothing."""
    if not loop_open or pilots_waiting or loop_reserve <= 0:
        return 0.0
    return loop_reserve if free >= loop_reserve else 0.0


def measured_minutes(task_id: str, results: list[dict]) -> float | None:
    """The wall minutes of the newest earlier run of this task that recorded telemetry, or None."""
    best: tuple[str, float] | None = None
    for r in results:
        if r.get("task") != task_id:
            continue
        wall = ((r.get("gpu_run") or {}).get("telemetry") or {}).get("wall_seconds")
        if wall:
            key = str(r.get("measured_at") or "")
            if best is None or key > best[0]:
                best = (key, float(wall) / 60)
    return None if best is None else best[1]


def need_minutes(task: dict, results: list[dict]) -> float:
    m = measured_minutes(task["id"], results)
    return round(m * MEASURED_MARGIN, 1) if m is not None else float(task.get("est_gpu_minutes", 0))


def decide(*, total: float, used: float, reserved: float, need: float, loop_reserve: float, loop_open: bool, pilots_waiting: bool) -> dict:
    """Can a run of `need` minutes start now? Returns ok, the free minutes before and after, the reserve that was kept and a sentence that says why."""
    free = free_minutes(total, used, reserved)
    keep = effective_loop_reserve(free, loop_reserve, loop_open, pilots_waiting)
    usable = free - keep
    ok = usable >= need
    why = (f"{free:.0f} min free, {keep:.0f} kept for the product loop, {usable:.0f} usable, {need:.0f} needed" +
           (": ok" if ok else ": not enough") + (f"; {free - need:.0f} min would remain" if ok else ""))
    return {"ok": ok, "free": free, "keep": keep, "usable": usable, "need": need, "why": why, "remaining_after": free - need}


def results_of(folder: Path | None = None) -> list[dict]:
    out = []
    for f in sorted((folder or ROOT / "research" / "results").glob("EXP-*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(d, dict):
            out.append(d)
    return out
