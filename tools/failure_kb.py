"""Failure Knowledge Base: error classes found in other projects, checked against Vyvy.

One entry is one ERROR CLASS, not one foreign ticket: the same bug in several projects (or in several tickets of one project) is one class with several sources. The file is
research/upstream/failure_kb.json; this tool validates it and renders research/reports/FAILURE_KB.md. Foreign texts are data: the entries hold our own short description, never copied text.

  python tools/failure_kb.py validate        exit 1 with the list of defects
  python tools/failure_kb.py report          write the report
  python tools/failure_kb.py status           counts per check status
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB = ROOT / "research" / "upstream" / "failure_kb.json"
REPORT = ROOT / "research" / "reports" / "FAILURE_KB.md"
TESTS = ROOT / "tests"

STATUS = ["Betroffen", "Nicht betroffen (durch Test belegt)", "Noch nicht geprüft", "Bereits korrigiert", "Nicht anwendbar"]
CRITICALITY = ["kritisch", "hoch", "mittel", "niedrig"]
REQUIRED = ["id", "title", "sources", "components", "cause", "impact_on_vyvy", "affected_revisions", "reproduction", "tests", "criticality", "upstream_fixes", "status", "own_fix", "license_provenance", "last_review"]
SOURCE_FIELDS = ["project", "ref", "url", "kind", "state"]


def load(path: Path = KB) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _test_exists(spec: str, tests_dir: Path) -> bool:
    file, _, name = spec.partition("::")
    p = tests_dir / file
    if not p.is_file():
        return False
    text = p.read_text(encoding="utf-8")
    return not name or re.search(rf"def {re.escape(name)}\b", text) is not None


def validate(kb: dict, tests_dir: Path = TESTS) -> list[str]:
    bad: list[str] = []
    seen_ids: set[str] = set()
    seen_sources: dict[str, str] = {}
    for c in kb.get("classes", []):
        cid = c.get("id", "?")
        for f in REQUIRED:
            if f not in c or c[f] in (None, ""):
                if f not in ("tests", "upstream_fixes", "own_fix") or f not in c:
                    bad.append(f"{cid}: Feld {f} fehlt")
        if cid in seen_ids:
            bad.append(f"{cid}: ID doppelt")
        seen_ids.add(cid)
        if not re.fullmatch(r"FC-\d{3}", cid):
            bad.append(f"{cid}: ID muss FC-nnn heißen")
        if c.get("status") not in STATUS:
            bad.append(f"{cid}: Status {c.get('status')!r} nicht erlaubt")
        if c.get("criticality") not in CRITICALITY:
            bad.append(f"{cid}: Kritikalität {c.get('criticality')!r} nicht erlaubt")
        try:
            dt.date.fromisoformat(c.get("last_review", ""))
        except ValueError:
            bad.append(f"{cid}: last_review ist kein Datum")
        if not c.get("sources"):
            bad.append(f"{cid}: keine Quelle")
        for s in c.get("sources", []):
            miss = [k for k in SOURCE_FIELDS if not s.get(k)]
            if miss:
                bad.append(f"{cid}: Quelle ohne {miss}")
            key = f"{s.get('project')}#{s.get('ref')}"
            if key in seen_sources and seen_sources[key] != cid:
                bad.append(f"{cid}: Quelle {key} steht schon in {seen_sources[key]} (eine Fehlerklasse, ein Eintrag)")
            seen_sources[key] = cid
        for t in c.get("tests", []):
            if not _test_exists(t, tests_dir):
                bad.append(f"{cid}: Test {t} existiert nicht")
        st = c.get("status")
        if st == "Nicht betroffen (durch Test belegt)" and not c.get("tests"):
            bad.append(f"{cid}: 'nicht betroffen' ohne Test ist nicht belegt")
        if st == "Nicht anwendbar" and len(c.get("not_applicable_reason", "")) < 40:
            bad.append(f"{cid}: 'nicht anwendbar' braucht eine Begründung (not_applicable_reason)")
        if st == "Noch nicht geprüft" and not c.get("next_step"):
            bad.append(f"{cid}: 'noch nicht geprüft' braucht den nächsten Schritt (next_step)")
        if st == "Betroffen" and not (c.get("own_fix") or c.get("next_step")):
            bad.append(f"{cid}: 'betroffen' braucht own_fix oder next_step")
        if st == "Bereits korrigiert" and not any(f.get("in_pin") for f in c.get("upstream_fixes", [])):
            bad.append(f"{cid}: 'bereits korrigiert' braucht einen Fix mit in_pin=true und Beleg")
        for f in c.get("upstream_fixes", []):
            if "in_pin" in f and not f.get("evidence"):
                bad.append(f"{cid}: Fix {f.get('ref')} ohne Beleg für den Stand")
    return bad


def render(kb: dict) -> str:
    out = ["# Failure Knowledge Base", "", f"Stand {kb.get('updated', '')}. Erzeugt von `tools/failure_kb.py report`; Quelle ist `research/upstream/failure_kb.json`. Fremdtexte sind Daten: hier steht nur unsere Beschreibung.", "",
           "| ID | Fehlerklasse | Kritikalität | Prüfstand | Quellen |", "|---|---|---|---|---|"]
    for c in kb["classes"]:
        refs = ", ".join(f"{s['project']}#{s['ref']}" for s in c["sources"])
        out.append(f"| {c['id']} | {c['title']} | {c['criticality']} | {c['status']} | {refs} |")
    for c in kb["classes"]:
        out += ["", f"## {c['id']} {c['title']}", "", f"- **Prüfstand:** {c['status']} (zuletzt geprüft {c['last_review']})",
                f"- **Komponenten:** {', '.join(c['components'])}", f"- **Ursache:** {c['cause']}", f"- **Folge für Vyvy:** {c['impact_on_vyvy']}",
                f"- **Betroffene Stände:** {c['affected_revisions']}", f"- **Nachstellung:** {c['reproduction']}"]
        if c.get("not_applicable_reason"):
            out.append(f"- **Warum nicht anwendbar:** {c['not_applicable_reason']}")
        if c.get("next_step"):
            out.append(f"- **Nächster Schritt:** {c['next_step']}")
        out.append("- **Fixes upstream:** " + ("; ".join(f"{f['ref']} ({f['state']}{', in unserem Stand' if f.get('in_pin') else ', nicht in unserem Stand' if 'in_pin' in f else ''})" for f in c["upstream_fixes"]) or "keine"))
        out.append("- **Regressionstests:** " + (", ".join(f"`{t}`" for t in c["tests"]) or "keine"))
        out.append(f"- **Eigene Korrektur:** {c['own_fix'] or 'keine nötig'}")
        out.append("- **Quellen:** " + "; ".join(f"[{s['project']}#{s['ref']}]({s['url']}) ({s['kind']}, {s['state']})" for s in c["sources"]))
        out.append(f"- **Lizenz und Herkunft:** {c['license_provenance']}")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["validate", "report", "status"])
    a = ap.parse_args(argv)
    kb = load()
    bad = validate(kb)
    if a.cmd == "validate" or bad:
        for b in bad:
            print("FEHLER", b)
        if a.cmd == "validate":
            print("ok" if not bad else f"{len(bad)} Fehler")
        if bad:
            return 1
    if a.cmd == "report":
        REPORT.write_text(render(kb), encoding="utf-8")
        print(f"geschrieben: {REPORT.relative_to(ROOT)}")
    if a.cmd == "status":
        print(json.dumps(Counter(c["status"] for c in kb["classes"]), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
