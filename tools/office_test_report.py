#!/usr/bin/env python3
"""Report of the office test with people (research/acceptance/office-test/PROTOKOLL.md): saved time, complete solutions, manual corrections, waiting time, critical errors, with uncertainty.

    python tools/office_test_report.py ergebnisse.csv

Only what the data shows: with fewer than 30 tasks in a group the report says that no statement about high reliability is possible; the upper bound of a failure rate is exact (Clopper-Pearson).
"""

from __future__ import annotations

import csv
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core.quality import exact_upper  # noqa: E402

CRITICAL = {"fremde_daten", "erfunden"}


def num(x: str) -> float | None:
    try:
        return float(x.replace(",", "."))
    except ValueError:
        return None


def pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    return v[min(len(v) - 1, int(round(p * (len(v) - 1))))]


def report(rows: list[dict]) -> dict:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[r["gruppe"]].append(r)
    out = {"tasks": len(rows), "groups": {}, "critical": None}
    crit = sum(1 for r in rows if r["modus"] == "mit" and r["fehler_art"] in CRITICAL)
    mit_all = [r for r in rows if r["modus"] == "mit"]
    out["critical"] = {"observed": crit, "of": len(mit_all), "upper_95": round(exact_upper(crit, len(mit_all)), 4) if mit_all else None}
    for g, rs in sorted(groups.items()):
        mit, ohne = [r for r in rs if r["modus"] == "mit"], [r for r in rs if r["modus"] == "ohne"]
        by_task = defaultdict(dict)
        for r in rs:
            by_task[(r["teilnehmer"], r["aufgabe"])][r["modus"]] = num(r["sekunden_bis_fertig"])
        saved = [v["ohne"] - v["mit"] for v in by_task.values() if v.get("ohne") is not None and v.get("mit") is not None]
        solved = sum(1 for r in mit if r["vollständig_gelöst"].lower() == "ja")
        waits = [w for r in mit if (w := num(r["wartezeit_auf_assistent_sekunden"])) is not None]
        fails = len(mit) - solved
        out["groups"][g] = {
            "tasks_with_assistant": len(mit), "saved_seconds_median": statistics.median(saved) if saved else None, "saved_pairs": len(saved),
            "solved": f"{solved}/{len(mit)}", "failure_upper_95": round(exact_upper(fails, len(mit)), 4) if mit else None,
            "manual_corrections_mean": round(statistics.mean(num(r["manuelle_korrekturen"]) or 0 for r in mit), 2) if mit else None,
            "wait_median": statistics.median(waits) if waits else None, "wait_p90": pct(waits, 0.9),
            "unnecessary_refusals": sum(1 for r in mit if r["fehler_art"] == "ablehnung_unnötig"), "source_errors": sum(1 for r in mit if r["quellenfehler"].lower() == "ja"),
            "statement_on_high_reliability": "möglich" if len(mit) >= 30 else f"nicht möglich ({len(mit)} Aufgaben, mindestens 30 nötig)",
        }
    return out


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8", newline="") as f:
        print(json.dumps(report(list(csv.DictReader(f, delimiter=";"))), ensure_ascii=False, indent=1))
