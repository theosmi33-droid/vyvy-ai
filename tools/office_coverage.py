#!/usr/bin/env python3
"""Coverage of the recurring office tasks (core/office_coverage.json): what the core replaces of a cloud workflow and with which evidence. Checks the register against the code and writes the report.

    python3 tools/office_coverage.py check
    python3 tools/office_coverage.py report [--out research/reports/CLOUD_REPLACEMENT.md]

Rules the check enforces: every named tool, action and module exists; a state is one of entwicklungsfaelle | teilweise | offen; an entry with the state `entwicklungsfaelle` names suites; the replacement
quota is never stated as a number without customer evidence (`target.claim_status` stays `nicht belegt` until `customer_evidence` lists runs and an independent assessment); no entry claims equivalence to a
general-purpose cloud model.
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
STATES = {"entwicklungsfaelle", "teilweise", "offen"}
SUITES = {"clean", "human", "dach", "isolation", "lab"}
FORBIDDEN = re.compile(r"(?i)gleichwertig(?:keit)?\s+(?:mit|zu)\s+(?:chatgpt|gemini|claude|gpt)|ersetzt\s+(?:chatgpt|gemini|claude)|\b\d{2,3}\s*(?:%|prozent)\s+(?:der|aller)\s+(?:büro|ki)")


def load() -> dict:
    return json.loads((ROOT / "core" / "office_coverage.json").read_text(encoding="utf-8"))


def check(doc: dict) -> list[str]:
    from vyvy_core import actions, tools

    bad = []
    t = doc.get("target", {})
    if t.get("claim_status") != "nicht belegt" and not t.get("customer_evidence"):
        bad.append("target: Quote ohne Kundenbeleg als belegt gesetzt")
    for c in doc.get("categories", []):
        cid = c.get("id", "?")
        if c.get("state") not in STATES:
            bad.append(f"{cid}: Zustand {c.get('state')!r}")
        for tool in c.get("tools", []):
            if tool not in tools.TOOLS:
                bad.append(f"{cid}: Werkzeug {tool} fehlt")
        for act in c.get("actions", []):
            if act not in actions.CATALOGUE:
                bad.append(f"{cid}: Aktion {act} fehlt")
        for mod in c.get("modules", []):
            try:
                importlib.import_module(f"vyvy_core.{mod}")
            except ImportError:
                bad.append(f"{cid}: Modul {mod} fehlt")
        if not set(c.get("suites", [])) <= SUITES:
            bad.append(f"{cid}: unbekannte Prüfmenge")
        if c.get("state") == "entwicklungsfaelle" and not c.get("suites"):
            bad.append(f"{cid}: Entwicklungsfälle ohne Prüfmenge")
        if c.get("state") != "offen" and not c.get("gaps"):
            bad.append(f"{cid}: keine offenen Punkte genannt")
        if FORBIDDEN.search(json.dumps(c, ensure_ascii=False)):
            bad.append(f"{cid}: Gleichwertigkeitsbehauptung")
    ok = {"implementiert und getestet", "teilweise", "offen"}
    for land in ("DE", "AT", "CH"):
        items = doc.get("dach_countries", {}).get(land)
        if not items:
            bad.append(f"dach_countries: {land} fehlt")
            continue
        for it in items:
            if it.get("state") not in ok or not it.get("evidence"):
                bad.append(f"{land}: {it.get('item', '?')[:40]}: Zustand oder Beleg")
            if it.get("state") == "implementiert und getestet":
                m = re.search(r"tests/[\w./]+\.py", it["evidence"])
                if not m or not (ROOT / m.group(0)).is_file():
                    bad.append(f"{land}: {it['item'][:40]}: genannter Test fehlt")
    return bad


def markdown(doc: dict) -> str:
    n = {s: sum(1 for c in doc["categories"] if c["state"] == s) for s in ("entwicklungsfaelle", "teilweise", "offen")}
    out = ["# Ersatz wiederkehrender Büroaufgaben: Abdeckung und Belege", "", f"Stand {doc['stand']}. {doc['note']}", "",
           f"**Zielvorschlag:** {doc['target']['proposal']}. Status: **{doc['target']['claim_status']}**. Voraussetzung: " + "; ".join(doc["target"]["needs"]) + ".", "",
           f"**Methodik:** {doc['method']['principle']}. {doc['method']['infrastructure']}. {doc['method']['regression']}. {doc['method']['protected_data']}.", "",
           f"Aufgabenarten: {n['entwicklungsfaelle']} mit Entwicklungsfällen, {n['teilweise']} teilweise, {n['offen']} offen (zehn Arten, nicht gewichtet; kein Anteil an den Aufgaben eines Büros).", "",
           "| Aufgabenart | Zustand | Beleg (Entwicklungsdaten) | Offen |", "|---|---|---|---|"]
    for c in doc["categories"]:
        out.append(f"| {c['name']} | {c['state']} | {c['result']} | {'; '.join(c.get('gaps', [])) or '-'} |")
    land = doc.get("dach_countries")
    if land:
        out += ["", "## DACH je Land", "", land["note"], ""]
        for k, name in (("DE", "Deutschland"), ("AT", "Österreich"), ("CH", "Schweiz")):
            n = Counter(i["state"] for i in land[k])
            out += [f"### {name}: " + ", ".join(f"{v} {s}" for s, v in n.items()), "", "| Punkt | Zustand | Beleg |", "|---|---|---|"] + [f"| {i['item']} | {i['state']} | {i['evidence']} |" for i in land[k]] + [""]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    r = sub.add_parser("report")
    r.add_argument("--out", type=Path, default=ROOT / "research" / "reports" / "CLOUD_REPLACEMENT.md")
    a = ap.parse_args(argv)
    doc = load()
    bad = check(doc)
    if a.cmd == "check":
        print(json.dumps({"categories": len(doc["categories"]), "problems": bad}, ensure_ascii=False))
        return 1 if bad else 0
    if bad:
        print("\n".join(bad))
        return 1
    a.out.write_text(markdown(doc), encoding="utf-8")
    print(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
