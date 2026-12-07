#!/usr/bin/env python3
"""Should the product loop hold back a new Kaggle training run so that the own MicroMoE pilots go first?

Owner switch: research/control.json `own_pilots_first` (true/false) and `own_pilot_tasks` (the pilot task ids). Directive of 05.12.2026: no further automatic long 7B
run while T-205, T-301, T-360 and T-302 wait for their first training. A run that is already going is never touched; this only decides about starting a new one.

Exit 0 = hold back (the reason is printed), exit 1 = go ahead. It never holds back when the week has fewer than MIN_FREE_MIN GPU minutes left (the pilots could not
start either, and both would starve; the loop could not start a round of 600 minutes with 150 left, so its reserve must not keep the pilots out), and never when the state cannot be read.

    python tools/own_pilots_first.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIN_FREE_MIN = 90  # the smallest pilot needs about 90 minutes; below that the pilots could not start either. 150 was too high: with 149.9 minutes left (07.12.2026) the loop reserve of 700 kept the pilots at "0 free"
WAITING = ("pending", "retry", "blocked", "queued", "active")


def hold_back(control: dict, state: dict, queue: dict) -> tuple[bool, str]:
    if not control.get("own_pilots_first"):
        return False, "own_pilots_first is off"
    gpu = state.get("gpu") or {}
    if gpu.get("total") is None or gpu.get("used") is None:
        return False, "quota not read: no hold"
    if gpu["total"] - gpu["used"] < MIN_FREE_MIN:
        return False, f"only {gpu['total'] - gpu['used']:.0f} GPU minutes left this week: no hold"
    disabled = {t["id"] for t in queue.get("tasks", []) if t.get("disabled")}
    waiting = [tid for tid in control.get("own_pilot_tasks", []) if tid not in disabled and (state.get("tasks", {}).get(tid) or {}).get("status", "pending") in WAITING]
    if waiting:
        return True, "own pilots first: " + ", ".join(waiting)
    return False, "no own pilot is waiting"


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
