#!/usr/bin/env python3
"""Task times of real runs against the user-experience targets (owner decision 09.12.2026), from the per-turn records of the engine suites (cases-*.json).

Targets: short office task under 5 s, e-mail summary under 8 s, e-mail draft under 12 s, long mail chain under 15 s, first meaningful text under 2 s for short requests. Every turn is sorted by what it did
(tool of the route; the family D05 is the long mail chain), P50/P95/P99 and the share of turns under the target are reported per class. The time to the first token of the first model call stands in for the first
visible text only where the product streams; the engine answers when the tool and the check are done, so the task time is the honest number. Nothing here pretends a target met: a class without turns shows no value.

    python tools/ux_report.py <cases-*.json or directory> ... [--out report.md]
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

TARGETS = {"kurze Büroaufgabe": 5.0, "E-Mail-Zusammenfassung": 8.0, "E-Mail-Entwurf": 12.0, "lange Mailkette": 15.0}
FIRST_TOKEN_TARGET = 2.0


def classify(case_id: str, turn: dict) -> str:
    if case_id.startswith("D05"):
        return "lange Mailkette"
    tool = turn.get("tool")
    if tool == "mail_summary":
        return "E-Mail-Zusammenfassung"
    if tool == "mail_draft":
        return "E-Mail-Entwurf"
    return "kurze Büroaufgabe"


def pct(values: list[float], q: float) -> float | None:
    v = sorted(values)
    return round(v[max(0, min(len(v) - 1, math.ceil(q / 100 * len(v)) - 1))], 2) if v else None


def turns_of(doc: dict):
    for case_id, attempts in doc.items():
        if not isinstance(attempts, list):
            continue
        for a in attempts:
            for t in a.get("turns") or []:
                if isinstance(t.get("seconds"), (int, float)):
                    yield case_id, t


def report(docs: list[dict]) -> dict:
    classes: dict[str, dict] = {c: {"seconds": [], "ttft": []} for c in TARGETS}
    no_model = 0
    total = 0
    for doc in docs:
        for case_id, t in turns_of(doc):
            total += 1
            c = classify(case_id, t)
            classes[c]["seconds"].append(float(t["seconds"]))
            calls = ((t.get("telemetry") or {}).get("calls")) or []
            if not calls:
                no_model += 1
            first = (t.get("telemetry") or {}).get("ttft_s")
            if first is not None:
                classes[c]["ttft"].append(float(first))
    out = {"turns": total, "turns_without_model_call": no_model, "classes": {}}
    for c, d in classes.items():
        s = d["seconds"]
        out["classes"][c] = {"n": len(s), "target_s": TARGETS[c], "p50": pct(s, 50), "p95": pct(s, 95), "p99": pct(s, 99), "under_target": round(sum(x < TARGETS[c] for x in s) / len(s), 3) if s else None,
                             "first_token_p50": pct(d["ttft"], 50), "first_token_p95": pct(d["ttft"], 95)}
    return out


def markdown(r: dict, title: str = "") -> str:
    f = lambda v: "-" if v is None else v  # noqa: E731
    lines = [f"### Aufgabenzeiten gegen die Ziele{(' – ' + title) if title else ''}", "", f"{r['turns']} Züge, davon {r['turns_without_model_call']} ohne Modellaufruf.", "",
             "| Klasse | Ziel s | Züge | P50 | P95 | P99 | Anteil unter Ziel | erstes Token P50/P95 (Zeit bis zum ersten Token des ersten Modellaufrufs) |", "|---|---|---|---|---|---|---|---|"]
    for c, d in r["classes"].items():
        lines.append(f"| {c} | {d['target_s']:g} | {d['n']} | {f(d['p50'])} | {f(d['p95'])} | {f(d['p99'])} | {f(d['under_target'])} | {f(d['first_token_p50'])}/{f(d['first_token_p95'])} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("paths", nargs="+", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--title", default="")
    a = p.parse_args(argv)
    files = [f for p_ in a.paths for f in ([p_] if p_.is_file() else sorted(p_.rglob("cases-*.json")))]
    docs = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    text = markdown(report(docs), a.title)
    if a.out:
        a.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
