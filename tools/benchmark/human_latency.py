#!/usr/bin/env python3
"""Latency as a person feels it, measured on the real turns of the engine's own suites (`cases-*.json` of a qualification run, per-turn telemetry). A raw decode rate says little about it: a lookup answer
(calendar, tasks, hours, a figure from a table) is waited for as a WHOLE and should feel instant, a written text is read while it appears, so what counts is the first word and a stream that is faster than
reading. The budgets below follow the common limits of human-computer interaction (about 0.1 s feels immediate, about 1 s keeps the flow of thought, about 10 s loses attention) and a German reading speed of
about 200 to 250 words per minute (roughly 6 to 8 tokens per second). They are a HYPOTHESE about expectations, set by this project and checkable against real users; they do not replace and do not lower the
decode target of 50 tokens per second, which stays a separate engineering requirement.

    python tools/benchmark/human_latency.py <folder with cases-*.json> [--md out.md]     # exit 1 when a budget is missed
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

#: class -> budgets in seconds / tokens per second: p50 and p95 of the whole turn, p50 of the time to the first token (writing only), minimum stream rate (writing only)
BUDGETS = {
    "lookup": {"total_p50": 1.0, "total_p95": 3.0},
    "writing": {"ttft_p50": 1.5, "total_p95": 20.0, "stream_min": 8.0},
    "refusal_or_question": {"total_p50": 1.0, "total_p95": 3.0},
}
WRITING_TOOLS = {"mail_summary", "mail_draft", "text_edit"}
LOOKUP_TOOLS = {"calendar_day", "calendar_find", "tasks_overdue", "tasks_find", "time_sum", "sheet_sum", "pdf_find", "doc_compare", "project_gaps", "task_from_note"}


def classify(turn: dict) -> str:
    tool = turn.get("tool") or (turn.get("model_decision") or {}).get("tool")
    if turn.get("status") in ("refused", "abstained", "needs_info", "unavailable") or turn.get("status") == "asked":
        return "refusal_or_question"
    if tool in WRITING_TOOLS:
        return "writing"
    if tool in LOOKUP_TOOLS:
        return "lookup"
    return "refusal_or_question"


def collect(folder: Path) -> dict[str, dict[str, list[float]]]:
    out: dict[str, dict[str, list[float]]] = {k: {"total": [], "ttft": [], "stream": []} for k in BUDGETS}
    for f in sorted(folder.glob("cases-*.json")):
        for runs in json.loads(f.read_text(encoding="utf-8")).values():
            for r in runs:
                for t in r.get("turns", []):
                    tel = t.get("telemetry") or {}
                    if "total_s" not in tel:
                        continue
                    cls = classify(t)
                    out[cls]["total"].append(tel["total_s"])
                    if tel.get("ttft_s") is not None:
                        out[cls]["ttft"].append(tel["ttft_s"])
                    gen = tel.get("generation") or {}
                    if gen.get("tokens", 0) >= 12 and gen.get("seconds", 0) > 0:  # a stream rate only over a text of some length
                        out[cls]["stream"].append(gen["tokens"] / gen["seconds"])
    return out


def pct(values: list[float], p: float) -> float | None:
    return round(sorted(values)[max(0, min(len(values) - 1, int(p * len(values)) - (1 if p == 1 else 0)))], 2) if values else None


def evaluate(data: dict[str, dict[str, list[float]]]) -> list[dict]:
    rows = []
    for cls, b in BUDGETS.items():
        d = data[cls]
        n = len(d["total"])
        res = {"class": cls, "turns": n, "total_p50": round(statistics.median(d["total"]), 2) if n else None, "total_p95": pct(d["total"], 0.95), "ttft_p50": round(statistics.median(d["ttft"]), 2) if d["ttft"] else None,
               "stream_median": round(statistics.median(d["stream"]), 1) if d["stream"] else None, "violations": []}
        for key, limit in b.items():
            if key == "stream_min":
                v = res["stream_median"]
                if v is not None and v < limit:
                    res["violations"].append(f"Stream {v} tok/s < {limit}")
            else:
                v = res[key]
                if v is not None and v > limit:
                    res["violations"].append(f"{key} {v} s > {limit} s")
        rows.append(res)
    return rows


def render(rows: list[dict]) -> str:
    out = ["| Klasse | Turns | gesamt p50 s | gesamt p95 s | erstes Wort p50 s | Stream tok/s (Median) | Budget |", "|---|---:|---:|---:|---:|---:|---|"]
    for r in rows:
        b = BUDGETS[r["class"]]
        text = ", ".join(f"{k} {v}" for k, v in b.items())
        out.append(f"| {r['class']} | {r['turns']} | {r['total_p50']} | {r['total_p95']} | {r['ttft_p50'] if r['ttft_p50'] is not None else '–'} | {r['stream_median'] if r['stream_median'] is not None else '–'} | {'erfüllt' if not r['violations'] else 'verfehlt: ' + '; '.join(r['violations'])} ({text}) |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--md", type=Path)
    a = ap.parse_args(argv)
    rows = evaluate(collect(a.folder))
    text = render(rows)
    if a.md:
        a.md.write_text(text, encoding="utf-8")
    print(text)
    return 1 if any(r["violations"] for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
