#!/usr/bin/env python3
"""Throughput of the development pipeline, measured from the run records of the repository (public data, read only): per workflow the number of runs, the share without success, queue time (created to started), run time
(started to updated) and, over the whole period, how many runs were active at the same time. The question is not "how many jobs ran" but where the time goes: waiting in the queue, computing, or waiting for an evaluation.
A run's wall time is NOT the runner time of its jobs (matrix jobs run side by side): the sums below are lower bounds of runner minutes and are labelled so.

    python tools/pipeline_metrics.py --since 2026-12-09 --out research/reports/PIPELINE_METRICS.json [--md research/reports/PIPELINE_METRICS.md]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import statistics
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

REPO = "theosmi33-droid/vyvy-ai"


def parse(ts: str | None) -> dt.datetime | None:
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts else None


def pct(values: list[float], p: float) -> float:
    s = sorted(values)
    return round(s[min(len(s) - 1, int(p * (len(s) - 1) + 0.5))], 1) if s else 0.0


def summarise(runs: list[dict]) -> dict:
    """Per workflow and over everything. Only completed runs carry a duration; a run that never started has no queue time."""
    per: dict[str, dict] = defaultdict(lambda: {"runs": 0, "not_success": 0, "queue_s": [], "run_s": []})
    spans = []
    for r in runs:
        w = per[r["name"]]
        w["runs"] += 1
        created, started, updated = parse(r.get("created_at")), parse(r.get("run_started_at")), parse(r.get("updated_at"))
        if r.get("status") == "completed":
            w["not_success"] += r.get("conclusion") != "success"
            if started and updated:
                w["run_s"].append((updated - started).total_seconds())
                spans.append((started, updated))
        if created and started:
            w["queue_s"].append(max(0.0, (started - created).total_seconds()))
    table = {}
    for name, w in per.items():
        table[name] = {"runs": w["runs"], "not_success": w["not_success"], "queue_p50_s": pct(w["queue_s"], 0.5), "queue_p95_s": pct(w["queue_s"], 0.95), "run_p50_s": pct(w["run_s"], 0.5), "run_p95_s": pct(w["run_s"], 0.95),
                       "wall_minutes_total": round(sum(w["run_s"]) / 60, 1)}
    events = sorted([(a, 1) for a, _ in spans] + [(b, -1) for _, b in spans])
    cur = peak = 0
    for _, d in events:
        cur += d
        peak = max(peak, cur)
    period = (max(b for _, b in spans) - min(a for a, _ in spans)).total_seconds() if spans else 0
    busy = sum((b - a).total_seconds() for a, b in spans)
    return {"workflows": dict(sorted(table.items(), key=lambda kv: -kv[1]["wall_minutes_total"])), "runs": len(runs), "peak_parallel_runs": peak, "mean_parallel_runs": round(busy / period, 2) if period else 0.0}


def fetch(since: str) -> list[dict]:
    out = subprocess.run(["gh", "api", f"repos/{REPO}/actions/runs?per_page=100&created=>={since}", "--paginate", "--jq", ".workflow_runs[]|{name,status,conclusion,created_at,run_started_at,updated_at}"], capture_output=True, text=True, check=True).stdout
    return [json.loads(line) for line in out.splitlines() if line.strip()]


def render(res: dict, since: str) -> str:
    lines = [f"# Durchsatz der Entwicklungskette (seit {since}, aus den Laufprotokollen)", "", f"Läufe: {res['runs']}; gleichzeitig aktive Läufe: Spitze {res['peak_parallel_runs']}, Mittel {res['mean_parallel_runs']} (Läufe, nicht Aufträge: Matrixaufträge laufen nebeneinander, die Laufzeit ist eine Untergrenze der Rechenzeit).", "",
             "| Ablauf | Läufe | ohne Erfolg | Wartezeit p50 / p95 (s) | Laufzeit p50 / p95 (s) | Summe Laufzeit (min) |", "|---|---:|---:|---:|---:|---:|"]
    for n, w in list(res["workflows"].items())[:25]:
        lines.append(f"| {n} | {w['runs']} | {w['not_success']} | {w['queue_p50_s']} / {w['queue_p95_s']} | {w['run_p50_s']} / {w['run_p95_s']} | {w['wall_minutes_total']} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--since", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--md", type=Path)
    a = ap.parse_args(argv)
    res = summarise(fetch(a.since))
    a.out.write_text(json.dumps({"since": a.since, **res}, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.md:
        a.md.write_text(render(res, a.since), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("runs", "peak_parallel_runs", "mean_parallel_runs")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
