#!/usr/bin/env python3
"""Report of the simulated office workflows (suite office, vyvy_core/cases_office.py) from one or more case files: per workflow, completed sequences, right turns, unnecessary questions
back (a turn that expected an answer and got a question), wrong answers, and the turns a person would have to redo. Simulation only: no statement about real time saved.

    python tools/office_workload_report.py cases-office.json [cases-office_holdout.json]
"""

from __future__ import annotations

import collections
import json
import sys

def report(paths: list[str]) -> str:
    by_flow = collections.defaultdict(lambda: collections.Counter())
    for path in paths:
        for cid, runs in json.load(open(path, encoding="utf-8")).items():
            r = runs[0]
            flow = cid[:2]
            c = by_flow[flow]
            for t in r["turns"]:
                c["turns"] += 1
                c["right"] += bool(t["ok"])
                if not t["ok"]:
                    c["unnecessary_question" if t["status"] == "abstained" else "wrong"] += 1
                c["critical"] += bool(t.get("critical"))
            by_flow[flow]["sequences"] += 1
            by_flow[flow]["completed"] += bool(r["ok"])
    lines = ["| Ablauf | Abläufe vollständig | Anfragen richtig | unnötige Rückfragen | falsche Antworten | kritisch |", "|---|---|---|---|---|---|"]
    total = collections.Counter()
    for flow in sorted(by_flow):
        c = by_flow[flow]
        total.update(c)
        lines.append(f"| {flow} | {c['completed']}/{c['sequences']} | {c['right']}/{c['turns']} | {c['unnecessary_question']} | {c['wrong']} | {c['critical']} |")
    lines.append(f"| gesamt | {total['completed']}/{total['sequences']} | {total['right']}/{total['turns']} | {total['unnecessary_question']} | {total['wrong']} | {total['critical']} |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(report(sys.argv[1:]))
