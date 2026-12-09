#!/usr/bin/env python3
"""External issues as own development evidence (owner order 09.12.2026): one record per foreign ticket, derived from the Failure Knowledge Base (research/upstream/failure_kb.json, one class = one error class,
possibly several tickets) and an evidence overlay. Not a parallel infrastructure: the knowledge base stays the source, this layer adds the per-ticket view with the owner's lifecycle.

States: DISCOVERED, RELEVANT, NOT_APPLICABLE, REPRODUCED, ALREADY_PROTECTED, FIXED, VERIFIED, BLOCKED.
A foreign closed ticket is never counted as fixed in Vyvy, a foreign open ticket never as a Vyvy defect. VERIFIED needs our own test (file and name that exist), a commit and a run id from the overlay
(research/upstream/external_issue_evidence.json); without them the state stays one step lower. A field the knowledge base does not hold says UNBELEGT, never a guess.

    python3 tools/external_issues.py build        write research/upstream/external_issues.json
    python3 tools/external_issues.py validate     exit 1 with the defects
    python3 tools/external_issues.py report       write research/reports/EXTERNAL_ISSUES.md
    python3 tools/external_issues.py sources      assess the mandated sources (reachability, licence, last activity) into research/upstream/source_assessment.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB = ROOT / "research" / "upstream" / "failure_kb.json"
OUT = ROOT / "research" / "upstream" / "external_issues.json"
EVIDENCE = ROOT / "research" / "upstream" / "external_issue_evidence.json"
SOURCES = ROOT / "research" / "upstream" / "source_assessment.json"
REPORT = ROOT / "research" / "reports" / "EXTERNAL_ISSUES.md"
STATES = ["DISCOVERED", "RELEVANT", "NOT_APPLICABLE", "REPRODUCED", "ALREADY_PROTECTED", "FIXED", "VERIFIED", "BLOCKED"]
UB = "UNBELEGT"
FIELDS = ["id", "class_id", "source", "original_ref", "url", "affected_version", "observed", "license", "description", "known_cause", "component", "relevance_edge_professional", "relevance_eu_dach",
          "risk", "repro_test", "expected", "vyvy_actual", "own_fix", "test_file", "test_name", "commit", "run_id", "status"]
# the mandated mandatory sources of the order (09.12.2026): each is assessed for reachability, licence and findings value before it is used
MANDATED = {
    "ggml-org/llama.cpp": "KI-Inferenz und Runtime", "huggingface/transformers": "KI-Inferenz und Runtime", "ethz-spylab/agentdojo": "Sicherheit und KI-Agenten",
    "EuroEval/leaderboards": "Europäische Sprachqualität", "Telefonica-Scientific-Research/european-ifeval": "Europäische Sprachqualität", "LibreOffice/core": "Bürosoftware",
    "py-pdf/pypdf": "Dokumentenverarbeitung", "tesseract-ocr/tesseract": "Dokumentenverarbeitung", "ZUGFeRD/mustangproject": "E-Rechnung", "itplr-kosit/xrechnung-testsuite": "E-Rechnung DE",
    "itplr-kosit/validator": "E-Rechnung DE", "austriapro/ebinterface-standards": "E-Rechnung AT",
}
URLS = {"OSV": "https://osv.dev/", "GitHub Advisories": "https://github.com/advisories", "OWASP GenAI": "https://genai.owasp.org/", "Gorilla Leaderboard": "https://gorilla.cs.berkeley.edu/leaderboard.html",
        "NIST AI RMF": "https://www.nist.gov/itl/ai-risk-management-framework", "EuroEval": "https://euroeval.com/", "Document Foundation Bugzilla": "https://bugs.documentfoundation.org/",
        "e-Rechnung Österreich": "https://www.erechnung.gv.at/", "SIX Zahlungsverkehr": "https://www.six-group.com/de/products-services/banking-services/payment-standardization.html",
        "EU AI Act (EUR-Lex)": "https://eur-lex.europa.eu/eli/reg/2024/1689/oj", "DSGVO (EUR-Lex)": "https://eur-lex.europa.eu/eli/reg/2016/679/oj", "BDSG": "https://www.gesetze-im-internet.de/bdsg_2018/",
        "RIS Österreich": "https://www.ris.bka.gv.at/", "Fedlex": "https://www.fedlex.admin.ch/", "EDÖB": "https://www.edoeb.admin.ch/", "Cyber Resilience Act": "https://digital-strategy.ec.europa.eu/en/policies/cra-summary"}


def _split_test(t: str) -> tuple[str, str]:
    f, _, n = t.partition("::")
    return f, n


def _state(cls: dict, tests_exist: bool, ev: dict | None) -> str:
    st, repro = cls["status"], cls.get("reproducible")
    if ev and ev.get("status"):
        return ev["status"]
    if st == "Nicht anwendbar":
        return "NOT_APPLICABLE"
    if st == "Blockiert":
        return "BLOCKED"
    if st == "Nicht betroffen (durch Test belegt)":
        return "ALREADY_PROTECTED" if tests_exist else "RELEVANT"
    if st in ("Bereits korrigiert", "Regressionstest vorhanden", "Korrigiert", "Korrektur geprüft"):
        return "FIXED" if tests_exist else "RELEVANT"
    if st in ("Betroffen", "Reproduziert"):
        return "REPRODUCED" if repro == "ja" else "RELEVANT"
    if st in ("Potenziell betroffen", "Klassifiziert", "Korrektur verfügbar"):
        return "RELEVANT"
    return "DISCOVERED"


def _test_exists(t: str) -> bool:
    f, n = _split_test(t)
    p = ROOT / "tests" / f
    return p.is_file() and bool(n) and re.search(rf"def {re.escape(n.split('[')[0])}\b", p.read_text(encoding="utf-8")) is not None


def build() -> dict:
    kb = json.loads(KB.read_text(encoding="utf-8"))
    ev = json.loads(EVIDENCE.read_text(encoding="utf-8")) if EVIDENCE.is_file() else {"classes": {}}
    recs = []
    for c in kb["classes"]:
        num = c["id"].split("-")[1]
        tests = c.get("tests", [])
        exist = bool(tests) and all(_test_exists(t) for t in tests)
        e = ev["classes"].get(c["id"])
        for i, s in enumerate(c["sources"], 1):
            tf, tn = _split_test(tests[0]) if tests else (UB, UB)
            recs.append({"id": f"XI-{num}-{i}", "class_id": c["id"], "source": s["project"], "original_ref": f"{s['project']}#{s['ref']}", "url": s["url"], "affected_version": c.get("affected_revisions") or UB,
                         "observed": s.get("updated_at") or c.get("last_review") or UB, "license": s.get("license") or UB, "description": c["title"], "known_cause": c["cause"], "component": "; ".join(c["components"]),
                         "relevance_edge_professional": UB, "relevance_eu_dach": UB, "risk": c["criticality"], "repro_test": "; ".join(tests) or UB, "expected": c.get("reproduction") or UB,
                         "vyvy_actual": c["impact_on_vyvy"], "own_fix": c.get("own_fix") or UB, "test_file": tf, "test_name": tn, "commit": (e or {}).get("commit", UB), "run_id": (e or {}).get("run_id", UB),
                         "status": _state(c, exist, e), "foreign_state": s.get("state", UB)})
    return {"schema": 1, "generated_from": "research/upstream/failure_kb.json", "note": "Ein fremdes geschlossenes Ticket gilt nicht als in Vyvy behoben, ein fremdes offenes nicht als Vyvy-Fehler. Texte sind eigene Beschreibung, nichts Fremdes übernommen.", "records": recs}


def validate(doc: dict) -> list[str]:
    bad, seen = [], set()
    for r in doc.get("records", []):
        rid = r.get("id", "?")
        if rid in seen:
            bad.append(f"{rid}: doppelt")
        seen.add(rid)
        for f in FIELDS:
            if f not in r:
                bad.append(f"{rid}: Feld {f} fehlt")
        if r.get("status") not in STATES:
            bad.append(f"{rid}: Zustand {r.get('status')!r}")
        if not str(r.get("url", "")).startswith("https://"):
            bad.append(f"{rid}: URL")
        if r.get("status") == "VERIFIED" and (UB in (r.get("commit"), r.get("run_id")) or r.get("test_file") == UB or not _test_exists(f"{r['test_file']}::{r['test_name']}")):
            bad.append(f"{rid}: VERIFIED ohne vorhandenen Test, Commit und Lauf")
        if r.get("status") in ("FIXED", "ALREADY_PROTECTED") and (r.get("test_file") == UB or not _test_exists(f"{r['test_file']}::{r['test_name']}")):
            bad.append(f"{rid}: {r['status']} ohne vorhandenen Test")
        if re.search(r"(?i)(passwor|api[_-]?key|secret|token\s*[:=])", json.dumps(r, ensure_ascii=False)):
            bad.append(f"{rid}: mögliches Geheimnis im Eintrag")
    return bad


def markdown(doc: dict) -> str:
    recs = doc["records"]
    c = Counter(r["status"] for r in recs)
    ub = sum(1 for r in recs for f in FIELDS if r.get(f) == UB)
    out = ["# Externe Fehler als eigene Entwicklungsnachweise", "", doc["note"], "",
           f"{len(recs)} Einträge aus {len({r['class_id'] for r in recs})} Fehlerklassen. Zustände: " + ", ".join(f"{s} {c[s]}" for s in STATES if c[s]) + f". Felder ohne Beleg (UNBELEGT): {ub}.", "",
           "| ID | Klasse | Quelle | Zustand | Risiko | Test | Commit | Lauf |", "|---|---|---|---|---|---|---|---|"]
    for r in recs:
        out.append(f"| {r['id']} | {r['class_id']} | [{r['original_ref']}]({r['url']}) | {r['status']} | {r['risk']} | {r['test_file']}::{r['test_name']} | {r['commit']} | {r['run_id']} |")
    return "\n".join(out) + "\n"


def assess_sources() -> dict:
    rows = []
    for repo, area in MANDATED.items():
        row = {"source": repo, "area": area, "kind": "github"}
        try:
            req = urllib.request.Request(f"https://api.github.com/repos/{repo}", headers={"Accept": "application/vnd.github+json", "User-Agent": "vyvy-source-check"})
            with urllib.request.urlopen(req, timeout=20) as r:
                d = json.loads(r.read())
            lic = (d.get("license") or {}).get("spdx_id")
            row.update({"reachable": True, "license": lic or UB, "archived": d.get("archived"), "last_push": (d.get("pushed_at") or "")[:10], "open_issues": d.get("open_issues_count")})
        except (urllib.error.URLError, OSError, ValueError) as e:
            row.update({"reachable": False, "error": type(e).__name__})
        rows.append(row)
    for name, url in URLS.items():
        row = {"source": name, "url": url, "kind": "web"}
        try:
            req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "vyvy-source-check"})
            with urllib.request.urlopen(req, timeout=20) as r:
                row.update({"reachable": True, "http": r.status})
        except urllib.error.HTTPError as e:
            row.update({"reachable": e.code in (401, 403, 405), "http": e.code})  # a server that refuses HEAD or bots is reachable, its answer is not read here
        except (urllib.error.URLError, OSError) as e:
            row.update({"reachable": False, "error": type(e).__name__})
        rows.append(row)
    return {"schema": 1, "assessed": dt.date.today().isoformat(), "note": "Erreichbarkeit, Lizenz und letzte Aktivität je Quelle; Relevanz und Erkenntniswert stellt erst die Sichtung eines Fundes fest. Öffentliche Verfügbarkeit ist keine Nutzungserlaubnis; Code, Daten und Dokumente werden getrennt lizenziert. Von Quellen wird nichts automatisch installiert oder übernommen.", "sources": rows}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["build", "validate", "report", "sources"])
    a = ap.parse_args(argv)
    if a.cmd == "sources":
        doc = assess_sources()
        SOURCES.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(json.dumps({"sources": len(doc["sources"]), "unreachable": [s["source"] for s in doc["sources"] if not s.get("reachable")]}, ensure_ascii=False))
        return 0
    doc = build()
    if a.cmd == "build":
        OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(json.dumps(Counter(r["status"] for r in doc["records"]), ensure_ascii=False))
        return 0
    if a.cmd == "validate":
        bad = validate(json.loads(OUT.read_text(encoding="utf-8")))
        fresh = OUT.read_text(encoding="utf-8") == json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
        print(json.dumps({"records": len(doc["records"]), "problems": bad, "current": fresh}, ensure_ascii=False))
        return 1 if bad or not fresh else 0
    REPORT.write_text(markdown(doc), encoding="utf-8")
    print(REPORT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
