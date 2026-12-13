#!/usr/bin/env python3
"""Compliance register check (owner decision 09.12.2026, compliance by design): every requirement of core/compliance_register.json names its technical evidence, and the evidence is looked up.

A requirement is `umgesetzt` only with at least one piece of evidence, each a file that exists and contains the named text; `teilweise` and `offen` must say what is missing (`gap`). The legal review
(`legal_review`) is never set by this tool: `offen` until the owner or qualified staff confirm (`bestätigt` with `confirmed_by` and `confirmed_on`). The register assigns requirements to evidence; it is
not legal advice and not a proof of conformity.

    python tools/compliance_check.py [--md research/reports/COMPLIANCE.md]      exit 1 on a broken entry
    python tools/compliance_check.py --register core/release_readiness.json [--md research/reports/READINESS.md]
        the same evidence check for the release readiness register (definition of done, 17 points): VERIFIED / PARTIAL / OPEN / BLOCKED; VERIFIED needs evidence in the repository AND measured runs
        and no open gap; every other status says what is missing; BLOCKED names who or what blocks it.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATUS = ("umgesetzt", "teilweise", "offen")
REVIEW = ("offen", "bestätigt")


INSTRUMENTS = [  # (reference prefix, instrument, official source); the article is the rest of the reference text
    ("DSGVO", "Verordnung (EU) 2016/679 (DSGVO)", "https://eur-lex.europa.eu/eli/reg/2016/679/oj"),
    ("KI-VO", "Verordnung (EU) 2024/1689 (KI-Verordnung)", "https://eur-lex.europa.eu/eli/reg/2024/1689/oj"),
    ("Verordnung (EU) 2024/2847", "Verordnung (EU) 2024/2847 (Cyber Resilience Act)", "https://digital-strategy.ec.europa.eu/en/policies/cra-summary"),
    ("BDSG", "Bundesdatenschutzgesetz (Deutschland)", "https://www.gesetze-im-internet.de/bdsg_2018/"),
    ("DSG (AT)", "Datenschutzgesetz (Österreich)", "https://www.ris.bka.gv.at/"),
    ("DSG-CH", "Datenschutzgesetz (Schweiz)", "https://www.fedlex.admin.ch/"),
    ("DSG (CH)", "Datenschutzgesetz (Schweiz)", "https://www.fedlex.admin.ch/"),
    ("UrhG", "Urheberrechtsgesetz (Deutschland)", "https://www.gesetze-im-internet.de/urhg/"),
    ("Apache-2.0", "Apache License 2.0", "https://spdx.org/licenses/Apache-2.0.html"),
    ("MIT", "MIT License", "https://spdx.org/licenses/MIT.html"),
]
VALID_AS_OF = "UNBELEGT: Fassung und Gültigkeitsstand vor der Freigabe durch die Fachstelle bestätigen lassen"


def enrich(reg: dict) -> dict:
    """Derive per requirement the legal sources (instrument, article, official URL, validity), the applicability and whether a technical test backs it. Nothing here is a legal finding: applicability and validity say
    what is still to be confirmed, and `legal_review` is never touched."""
    for q in reg["requirements"]:
        srcs = []
        for ref in q["refs"]:
            for prefix, name, url in INSTRUMENTS:
                if ref.startswith(prefix):
                    srcs.append({"instrument": name, "article": ref[len(prefix):].strip(" ;,") or "gesamt", "url": url, "valid_as_of": VALID_AS_OF})
                    break
        q["legal_sources"] = srcs
        q["applicability"] = "zu prüfen (Rolle als Anbieter oder Betreiber und Einsatz im Einzelfall; fachliche Freigabe)" if srcs else "keine Rechtsquelle im Sinn des Registers (Eigentümerentscheid oder Auskunftsgrenze)"
        q["technically_tested"] = any(str(e.get("file", "")).startswith("tests/") for e in q.get("evidence", []))
        q["needs_legal_release"] = True
    return reg


def check_sources(reg: dict) -> list[str]:
    """Legal sources, applicability and test relation of every requirement of the compliance register (not of the readiness register)."""
    bad = []
    for q in reg.get("requirements", []):
        i = q.get("id", "?")
        for k in ("legal_sources", "applicability", "technically_tested", "needs_legal_release"):
            if k not in q:
                bad.append(f"{i}: Feld {k} fehlt (python3 tools/compliance_check.py --enrich)")
        for ls in q.get("legal_sources", []):
            if not str(ls.get("url", "")).startswith("https://") or not ls.get("instrument") or not ls.get("article") or not ls.get("valid_as_of"):
                bad.append(f"{i}: Rechtsquelle unvollständig")
        if q.get("technically_tested") is True and not any(str(e.get("file", "")).startswith("tests/") for e in q.get("evidence", [])):
            bad.append(f"{i}: technically_tested ohne Test als Nachweis")
        if q.get("needs_legal_release") is not True or q.get("legal_review") == "bestätigt" and not q.get("confirmed_by"):
            bad.append(f"{i}: rechtliche Freigabe nicht als erforderlich geführt oder ohne Bestätiger")
    return bad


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
           f"{sum(q['legal_review'] == 'bestätigt' for q in rs)} von {len(rs)}.", "", "| Kennung | Bereich | Rechtsquelle (Artikel) | Status | Durch Test gesichert | Rechtliche Freigabe | Was fehlt |", "|---|---|---|---|---|---|---|"]
    out += [f"| {q['id']} | {q['area']} | " + ("; ".join(f"[{ls['instrument']}]({ls['url']}): {ls['article']}" for ls in q.get("legal_sources", [])) or "; ".join(q["refs"])) + f" | {q['status']} | {'ja' if q.get('technically_tested') else 'nein'} | {q['legal_review']} | {q.get('gap', '-')} |" for q in rs]
    out += ["", "Gültigkeitsstand der Fassungen: nicht belegt, vor der Freigabe durch die Fachstelle zu bestätigen. Kein Eintrag ist eine juristische Selbstzertifizierung; grüne Tests belegen nur die technische Seite."]
    return "\n".join(out) + "\n"


READINESS = ("VERIFIED", "PARTIAL", "OPEN", "BLOCKED")
EVIDENCE_CLASSES = ("NOT_EXERCISED", "SIMULATED", "CLOUD_VERIFIED", "REAL_HARDWARE_VERIFIED", "PRODUCT_QUALIFIED")  # the strongest evidence that EXISTS for the substance of the requirement; a stronger class is never inferred from a test of another property
TRACKING = ("evidence_class", "checked_commit", "model_artifact", "platform", "measures", "owner", "next")  # schema 2: what the status rests on and what happens next


def check_readiness(reg: dict, root: Path = ROOT) -> list[str]:
    bad, seen = [], set()
    for q in reg.get("items", []):
        i = f"DoD {q.get('dod', '?')}"
        if q.get("dod") in seen:
            bad.append(f"{i}: doppelt")
        seen.add(q.get("dod"))
        for k in ("dod", "group", "requirement", "status", "evidence"):
            if k not in q:
                bad.append(f"{i}: Feld {k} fehlt")
        st = q.get("status")
        if st not in READINESS:
            bad.append(f"{i}: Status {st!r} unzulässig")
        if st == "VERIFIED" and (not q.get("evidence") or not q.get("runs") or q.get("gap")):
            bad.append(f"{i}: VERIFIED braucht Nachweis, gemessene Läufe und keine offene Lücke")
        if st in ("PARTIAL", "OPEN", "BLOCKED") and not q.get("gap"):
            bad.append(f"{i}: {st} braucht die Angabe, was fehlt (gap)")
        if st == "BLOCKED" and not q.get("blocked_by"):
            bad.append(f"{i}: BLOCKED braucht blocked_by")
        if st == "PARTIAL" and not q.get("evidence"):
            bad.append(f"{i}: PARTIAL braucht den vorhandenen Teil als Nachweis")
        if reg.get("schema", 1) >= 2:
            for k in TRACKING:
                if not q.get(k):
                    bad.append(f"{i}: Feld {k} fehlt (Schema 2)")
            cls = q.get("evidence_class")
            if cls not in EVIDENCE_CLASSES:
                bad.append(f"{i}: Evidenzklasse {cls!r} unzulässig")
            if not re.fullmatch(r"[0-9a-f]{7,40}", str(q.get("checked_commit", ""))):
                bad.append(f"{i}: checked_commit ist keine Commit-Kennung")
            if st == "VERIFIED" and cls != "PRODUCT_QUALIFIED":
                bad.append(f"{i}: VERIFIED verlangt die Evidenzklasse PRODUCT_QUALIFIED (unabhängige Abnahme), nicht {cls}")
            if st == "PARTIAL" and cls == "NOT_EXERCISED":
                bad.append(f"{i}: PARTIAL mit der Klasse NOT_EXERCISED widerspricht sich")
            if cls == "PRODUCT_QUALIFIED" and "uditor" not in str(q.get("owner", "")):
                bad.append(f"{i}: PRODUCT_QUALIFIED verlangt die unabhängige Abnahme durch einen Auditor im Feld owner")
            if cls in ("CLOUD_VERIFIED", "REAL_HARDWARE_VERIFIED") and not q.get("runs"):
                bad.append(f"{i}: {cls} braucht Läufe (runs)")
        bad += check({"requirements": [{**q, "id": i, "area": "x", "refs": ["x"], "requirement": "x", "status": "offen", "legal_review": "offen", "gap": "x"}]}, root)
    if len(reg.get("items", [])) != 17:
        bad.append(f"{len(reg.get('items', []))} statt 17 Punkte der Definition of Done")
    return bad


def markdown_readiness(reg: dict) -> str:
    it = reg["items"]
    n = {s: sum(q["status"] == s for q in it) for s in READINESS}
    out = ["# Release-Reife (Definition of Done)", "", f"Stand {reg['stand']}. {reg['note']}", "", f"{len(it)} Punkte: " + ", ".join(f"{n[s]} {s}" for s in READINESS) + ".", "", "| Nr. | Bereich | Anforderung | Status | Was fehlt | Blockiert durch |", "|---|---|---|---|---|---|"]
    out += [f"| {q['dod']} | {q['group']} | {q['requirement']} | {q['status']} | {q.get('gap', '-')} | {q.get('blocked_by', '-')} |" for q in it]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--md", type=Path)
    ap.add_argument("--register", type=Path, default=ROOT / "core" / "compliance_register.json")
    ap.add_argument("--enrich", action="store_true", help="write legal sources, applicability and test relation into the compliance register")
    a = ap.parse_args(argv)
    reg = json.loads(a.register.read_text(encoding="utf-8"))
    readiness = "items" in reg
    if a.enrich and not readiness:
        a.register.write_text(json.dumps(enrich(reg), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    bad = check_readiness(reg) if readiness else check(reg) + check_sources(reg)
    if a.md:
        a.md.write_text(markdown_readiness(reg) if readiness else markdown(reg), encoding="utf-8")
    print(json.dumps({("items" if readiness else "requirements"): len(reg["items" if readiness else "requirements"]), "problems": bad}, ensure_ascii=False))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
