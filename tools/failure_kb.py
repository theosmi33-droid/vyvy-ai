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

STATUS = ["Betroffen", "Nicht betroffen (durch Test belegt)", "Noch nicht geprüft", "Bereits korrigiert", "Nicht anwendbar",
          "Neu", "Klassifiziert", "Potenziell betroffen", "Reproduziert", "Korrektur verfügbar", "Korrektur geprüft", "Korrigiert", "Regressionstest vorhanden", "Blockiert"]  # the lifecycle of a finding; the first five are the older vocabulary
NEW_SCHEMA_FROM = 15  # classes from FC-015 on carry per source the licence and the time of the last update, and the fields related, reproducible and last_evidence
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
        if int(re.sub(r"\D", "", cid) or 0) >= NEW_SCHEMA_FROM:
            for s in c.get("sources", []):
                if not s.get("license") or not s.get("updated_at"):
                    bad.append(f"{cid}: Quelle {s.get('project')}#{s.get('ref')} ohne Lizenz oder Aktualisierungszeit")
            if not isinstance(c.get("related"), list) or c.get("reproducible") not in ("ja", "nein", "fremd", "nicht prüfbar") or not c.get("last_evidence"):
                bad.append(f"{cid}: related (Liste), reproducible (ja|nein|fremd|nicht prüfbar) und last_evidence fehlen")
        if st in ("Korrigiert", "Regressionstest vorhanden", "Korrektur geprüft", "Reproduziert") and not c.get("tests"):
            bad.append(f"{cid}: Status {st} braucht mindestens einen verknüpften Test")
        if st == "Nicht betroffen (durch Test belegt)" and not c.get("tests"):
            bad.append(f"{cid}: 'nicht betroffen' ohne Test ist nicht belegt")
        if st == "Nicht anwendbar" and len(c.get("not_applicable_reason", "")) < 40:
            bad.append(f"{cid}: 'nicht anwendbar' braucht eine Begründung (not_applicable_reason)")
        if not c.get("next_step") or not re.search(r"python|pytest|tools/|\.yml|Familie|Lauf", c.get("next_step", "")):
            bad.append(f"{cid}: next_step fehlt oder nennt keinen ausführbaren Befehl, Test, Lauf oder Familie")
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
        for m in c.get("measurements", []):
            out.append(f"- **Messung (Lauf {m['run']}):** {m['what']}: {m['result']}. Grenze: {m['limit']}")
        out.append("- **Fixes upstream:** " + ("; ".join(f"{f['ref']} ({f['state']}{', in unserem Stand' if f.get('in_pin') else ', nicht in unserem Stand' if 'in_pin' in f else ''})" for f in c["upstream_fixes"]) or "keine"))
        out.append("- **Regressionstests:** " + (", ".join(f"`{t}`" for t in c["tests"]) or "keine"))
        out.append(f"- **Eigene Korrektur:** {c['own_fix'] or 'keine nötig'}")
        out.append("- **Quellen:** " + "; ".join(f"[{s['project']}#{s['ref']}]({s['url']}) ({s['kind']}, {s['state']})" for s in c["sources"]))
        out.append(f"- **Lizenz und Herkunft:** {c['license_provenance']}")
    return "\n".join(out) + "\n"


def recheck(kb: dict, fork: str, upstream: str, api=None) -> list[dict]:
    """For every upstream fix named in the base: is its merge commit contained in the given revisions? (GitHub compare, read only.) The result is printed, never written back by itself."""
    import subprocess

    def default_api(path: str) -> dict:
        r = subprocess.run(["gh", "api", path], capture_output=True, text=True)
        return json.loads(r.stdout) if r.returncode == 0 else {"error": r.stderr.strip()[:120]}

    api = api or default_api
    out = []
    for c in kb["classes"]:
        for f in c.get("upstream_fixes", []):
            m = re.fullmatch(r"([\w.-]+/[\w.-]+)#(\d+)", f.get("ref", ""))
            if not m or "in_pin" not in f:
                continue
            repo, n = m.groups()
            pr = api(f"repos/{repo}/pulls/{n}")
            sha = pr.get("merge_commit_sha") if pr.get("merged") else None
            row = {"class": c["id"], "fix": f["ref"], "recorded_in_pin": f["in_pin"], "merged": bool(sha)}
            for name, pin in (("fork", fork), ("upstream", upstream)):
                cmp = api(f"repos/{'PrismML-Eng/llama.cpp' if name == 'fork' else repo}/compare/{sha}...{pin}") if sha else {}
                row[name] = cmp.get("status", "unbekannt")  # ahead or identical: contained; diverged or behind: not contained
            out.append(row)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["validate", "report", "status", "recheck"])
    ap.add_argument("--fork", default="")
    ap.add_argument("--upstream", default="")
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
    if a.cmd == "recheck":
        if not (a.fork and a.upstream):
            print("--fork und --upstream angeben")
            return 2
        for row in recheck(kb, a.fork, a.upstream):
            print(json.dumps(row, ensure_ascii=False))
    if a.cmd == "status":
        print(json.dumps(Counter(c["status"] for c in kb["classes"]), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
