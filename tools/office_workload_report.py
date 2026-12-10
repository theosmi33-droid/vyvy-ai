#!/usr/bin/env python3
"""Report of the simulated office workflows (suite office, vyvy_core/cases_office.py) from one or more case files: per workflow and per persona (the weakest groups named, an average must not hide them), completed sequences, right turns, unnecessary questions
back (a turn that expected an answer and got a question), wrong answers, and the turns a person would have to redo. Simulation only: no statement about real time saved.

    python tools/office_workload_report.py cases-office.json [cases-office_holdout.json]
"""

from __future__ import annotations

import collections
import json
import sys

def _table(title: str, groups: dict) -> list[str]:
    lines = [f"| {title} | Abläufe vollständig | Anfragen richtig | unnötige Rückfragen | falsche Antworten | kritisch | Modellzeit je Ablauf s |", "|---|---|---|---|---|---|---|"]
    total = collections.Counter()
    for key in sorted(groups):
        c = groups[key]
        total.update(c)
        lines.append(f"| {key} | {c['completed']}/{c['sequences']} | {c['right']}/{c['turns']} | {c['unnecessary_question']} | {c['wrong']} | {c['critical']} | {c['seconds'] / max(c['sequences'], 1):.1f} |")
    lines.append(f"| gesamt | {total['completed']}/{total['sequences']} | {total['right']}/{total['turns']} | {total['unnecessary_question']} | {total['wrong']} | {total['critical']} | {total['seconds'] / max(total['sequences'], 1):.1f} |")
    return lines


def report(paths: list[str]) -> str:
    by_flow = collections.defaultdict(lambda: collections.Counter())
    by_persona = collections.defaultdict(lambda: collections.Counter())
    for path in paths:
        for cid, runs in json.load(open(path, encoding="utf-8")).items():
            r = runs[0]
            flow = cid[:2]
            persona = (r.get("meta") or {}).get("persona", "unbekannt")
            for c in (by_flow[flow], by_persona[persona]):
                for t in r["turns"]:
                    c["turns"] += 1
                    c["right"] += bool(t["ok"])
                    if not t["ok"]:
                        c["unnecessary_question" if t["status"] == "abstained" else "wrong"] += 1
                    c["critical"] += bool(t.get("critical"))
                c["sequences"] += 1
                c["completed"] += bool(r["ok"])
                c["seconds"] += float(r.get("model_seconds") or 0)
    lines = _table("Ablauf", by_flow) + [""] + _table("Persona", by_persona)
    weakest = sorted(((c["completed"] / max(c["sequences"], 1), k) for groups in (by_flow, by_persona) for k, c in groups.items()))[:3]
    lines += ["", "Schwächste Bereiche (Anteil vollständiger Abläufe): " + ", ".join(f"{k} {share:.0%}" for share, k in weakest)]
    return "\n".join(lines)


if __name__ == "__main__":
    print(report(sys.argv[1:]))
