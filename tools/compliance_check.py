#!/usr/bin/env python3
"""Compliance register check (owner decision 09.12.2026, compliance by design): every requirement of core/compliance_register.json names its technical evidence, and the evidence is looked up.

A requirement is `umgesetzt` only with at least one piece of evidence, each a file that exists and contains the named text; `teilweise` and `offen` must say what is missing (`gap`). The legal review
(`legal_review`) is never set by this tool: `offen` until the owner or qualified staff confirm (`bestätigt` with `confirmed_by` and `confirmed_on`). The register assigns requirements to evidence; it is
not legal advice and not a proof of conformity.

    python tools/compliance_check.py [--md research/reports/COMPLIANCE.md]      exit 1 on a broken entry
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATUS = ("umgesetzt", "teilweise", "offen")
REVIEW = ("offen", "bestätigt")


def check(reg: dict, root: Path = ROOT) -> list[str]:
    bad, seen = [], set()
    for q in reg.get("requirements", []):
        i = q.get("id", "?")
        if i in seen:
            bad.append(f"{i}: doppelte Kennung")
        seen.add(i)
        for k in ("id", "area", "refs", "requirement", "status", "evidence", "legal_review"):
            if k not in q:
                bad.append(f"{i}: Feld {k} fehlt")
        if q.get("status") not in STATUS:
            bad.append(f"{i}: Status {q.get('status')!r} unzulässig")
        if q.get("legal_review") not in REVIEW or (q.get("legal_review") == "bestätigt" and not (q.get("confirmed_by") and q.get("confirmed_on"))):
            bad.append(f"{i}: Rechtsprüfung unzulässig (bestätigt braucht confirmed_by und confirmed_on)")
        if q.get("status") == "umgesetzt" and (not q.get("evidence") or q.get("gap")):
            bad.append(f"{i}: umgesetzt braucht Nachweis und keine Lücke")
        if q.get("status") in ("teilweise", "offen") and not q.get("gap"):
            bad.append(f"{i}: {q.get('status')} braucht die Angabe, was fehlt (gap)")
        if q.get("status") == "teilweise" and not q.get("evidence"):
            bad.append(f"{i}: teilweise braucht den vorhandenen Teil als Nachweis")
        for e in q.get("evidence", []):
            f = root / e.get("file", "")
            if not f.is_file():
                bad.append(f"{i}: Datei {e.get('file')} fehlt")
            elif e.get("contains", "") not in f.read_text(encoding="utf-8", errors="replace"):
                bad.append(f"{i}: {e.get('file')} enthält {e.get('contains')!r} nicht")
    return bad


def markdown(reg: dict) -> str:
    rs = reg["requirements"]
    n = {s: sum(q["status"] == s for q in rs) for s in STATUS}
    out = ["# Compliance-Register", "", f"Stand {reg['stand']}. {reg['note']}", "", f"{len(rs)} Anforderungen: {n['umgesetzt']} umgesetzt, {n['teilweise']} teilweise, {n['offen']} offen. Rechtsprüfung bestätigt: "
           f"{sum(q['legal_review'] == 'bestätigt' for q in rs)} von {len(rs)}.", "", "| Kennung | Bereich | Bezug | Status | Was fehlt |", "|---|---|---|---|---|"]
    out += [f"| {q['id']} | {q['area']} | {'; '.join(q['refs'])} | {q['status']} | {q.get('gap', '-')} |" for q in rs]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--md", type=Path)
    a = ap.parse_args(argv)
    reg = json.loads((ROOT / "core" / "compliance_register.json").read_text(encoding="utf-8"))
    bad = check(reg)
    if a.md:
        a.md.write_text(markdown(reg), encoding="utf-8")
    print(json.dumps({"requirements": len(reg["requirements"]), "problems": bad}, ensure_ascii=False))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
