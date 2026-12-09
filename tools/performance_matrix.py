#!/usr/bin/env python3
"""Performance matrix of the acceleration work (owner order 09.12.2026): one row per optimisation with the starting value, the new value, the change, the memory effect, quality, security and a status that says
exactly how far it is: implemented | measured | qualified | estimated | open. The data are in core/performance_matrix.json; this tool checks them and writes research/reports/PERFORMANCE_MATRIX.md.

Rules the check enforces: `measured` and `qualified` name a run id or a reproducible tool; `qualified` also names the quality evidence (a run with the 97 development cases); a number that is only calculated is
marked `estimated`; speed figures say whether they are MODEL speed (generated model tokens per second) or APPLICATION-side saving (requests without a model call): the two are never added.

    python3 tools/performance_matrix.py check
    python3 tools/performance_matrix.py report
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "core" / "performance_matrix.json"
REPORT = ROOT / "research" / "reports" / "PERFORMANCE_MATRIX.md"
STATUS = ("implemented", "measured", "qualified", "estimated", "open")
KIND = ("model_speed", "application_saving", "memory", "pipeline", "security")


def check(doc: dict) -> list[str]:
    bad = []
    for r in doc.get("rows", []):
        i = r.get("id", "?")
        for k in ("id", "optimisation", "kind", "baseline", "new", "change", "ram", "quality", "security", "status", "evidence"):
            if k not in r:
                bad.append(f"{i}: Feld {k} fehlt")
        if r.get("status") not in STATUS:
            bad.append(f"{i}: Status {r.get('status')!r}")
        if r.get("kind") not in KIND:
            bad.append(f"{i}: Art {r.get('kind')!r}")
        if r.get("status") in ("measured", "qualified") and not r.get("evidence"):
            bad.append(f"{i}: {r['status']} ohne Lauf oder Werkzeug")
        if r.get("status") == "qualified" and not r.get("quality_runs"):
            bad.append(f"{i}: qualified ohne Qualitätsläufe")
        if r.get("status") == "estimated" and r.get("kind") == "model_speed" and "Schätzung" not in str(r.get("new")):
            bad.append(f"{i}: berechnete Geschwindigkeit nicht als Schätzung gekennzeichnet")
    return bad


def markdown(doc: dict) -> str:
    out = ["# Performance-Matrix der Beschleunigung", "", doc["note"], "", "| Optimierung | Art | Ausgangswert | Neuer Messwert | Verbesserung | RAM | Qualität | Sicherheit | Status | Beleg |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in doc["rows"]:
        out.append(f"| {r['optimisation']} | {r['kind']} | {r['baseline']} | {r['new']} | {r['change']} | {r['ram']} | {r['quality']} | {r['security']} | **{r['status']}** | {r['evidence']} |")
    out += ["", "## Nächste messbare Optimierungen (nach erwartetem Nutzen)", ""] + [f"{n}. {x}" for n, x in enumerate(doc["next"], 1)]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["check", "report"])
    a = ap.parse_args(argv)
    doc = json.loads(DATA.read_text(encoding="utf-8"))
    bad = check(doc)
    if a.cmd == "check" or bad:
        print(json.dumps({"rows": len(doc["rows"]), "problems": bad}, ensure_ascii=False))
        return 1 if bad else 0
    REPORT.write_text(markdown(doc), encoding="utf-8")
    print(REPORT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
