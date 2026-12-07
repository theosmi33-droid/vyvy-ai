#!/usr/bin/env python3
"""Should the product loop hold back a new Kaggle training run so that the own MicroMoE pilots go first?

Owner switch: research/control.json `own_pilots_first` (true/false) and `own_pilot_tasks` (the pilot task ids). Directive of 05.12.2026: no further automatic long 7B
run while T-205, T-301, T-360 and T-302 wait for their first training. A run that is already going is never touched; this only decides about starting a new one.

Exit 0 = hold back (the reason is printed), exit 1 = go ahead. It never holds back for a pilot that the free minutes cannot pay (it could not start either), and never when the state cannot be read.

    python tools/own_pilots_first.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import quota_plan  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WAITING = ("pending", "retry", "blocked", "queued", "active")


def hold_back(control: dict, state: dict, queue: dict) -> tuple[bool, str]:
    """Hold the product loop back while an own pilot waits whose own need fits into the free minutes of the week (a pilot that could not start anyway holds nothing back,
    and no fixed number of minutes decides it: the need of each waiting pilot does, see tools/quota_plan.py)."""
    if not control.get("own_pilots_first"):
        return False, "own_pilots_first is off"
    gpu = state.get("gpu") or {}
    if gpu.get("total") is None or gpu.get("used") is None:
        return False, "quota not read: no hold"
    free = quota_plan.free_minutes(gpu["total"], gpu["used"], gpu.get("reserved", 0))
    by_id = {t["id"]: t for t in queue.get("tasks", [])}
    waiting = [tid for tid in control.get("own_pilot_tasks", []) if tid in by_id and not by_id[tid].get("disabled") and (state.get("tasks", {}).get(tid) or {}).get("status", "pending") in WAITING]
    fits = [tid for tid in waiting if float(by_id[tid].get("est_gpu_minutes", 0)) <= free]
    if fits:
        return True, f"own pilots first: {', '.join(fits)} ({free:.0f} min free)"
    return False, ("no own pilot is waiting" if not waiting else f"the waiting pilots need more than the {free:.0f} free minutes: no hold")


def main() -> int:
    try:
        control = json.loads((ROOT / "research" / "control.json").read_text(encoding="utf-8"))
        state = json.loads((ROOT / "research" / "state.json").read_text(encoding="utf-8"))
        queue = json.loads((ROOT / "research" / "queue.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"state not readable ({type(exc).__name__}): no hold")
        return 1
    hold, why = hold_back(control, state, queue)
    print(why)
    return 0 if hold else 1


if __name__ == "__main__":
    sys.exit(main())
