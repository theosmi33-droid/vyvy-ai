#!/usr/bin/env python3
"""The requirements traceability matrix between the host application and the Vyvy AI engine, generated from what the repository already holds (nothing invented, nothing from the host's private sources):

  * the 16 commitments the engine relies on (tools/host_contract.py, with the evidence there is for each)
  * the 17 points of the definition of done (core/release_readiness.json)
  * the interface inventory (docs/product-interfaces.md, the table 'Bedarf / Vertrag / Stand für Vyvy')
  * the engine's own contract (core/answer.schema.json and the tests that hold it)

Status words follow the integration order: VERIFIED, IMPLEMENTED_UNVERIFIED, PARTIAL, MISSING, INCOMPATIBLE, BLOCKED, NOT_APPLICABLE. Every status here is a PROPOSAL of the executor; the column
'Auditor' stays 'ausstehend' until the product auditor has assessed the evidence himself. A commitment is VERIFIED only by a run against an authorised test instance: none exists, so none is.

    python tools/requirements_matrix.py            # writes research/PRODUCT_REQUIREMENTS_MATRIX.md
    python tools/requirements_matrix.py --check    # exit 1 if the committed file is stale
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
OUT = ROOT / "research" / "PRODUCT_REQUIREMENTS_MATRIX.md"

HC_PRIORITY = {"objektrechte": "P0", "anmeldung": "P0", "wissenssuche": "P0", "aktionen": "P0", "audit": "P1", "cache": "P1", "kalender": "P1", "e-mail": "P1", "ablage": "P1"}
HC_AI = {"kalender": "vyvy_core/partner_data_http.py (Kalender-Adapter)", "e-mail": "vyvy_core/partner_data_http.py, vyvy_core/attachments.py", "ablage": "vyvy_core/attachments.py", "anmeldung": "vyvy_core/partner_http.py (sendet nie Identität)",
         "wissenssuche": "vyvy_core/partner_http.py, vyvy_core/rag.py", "objektrechte": "vyvy_core/auth.py, vyvy_core/verify.py (ForeignDataBlocked)", "aktionen": "vyvy_core/router.py (confirm), vyvy_core/actions.py", "cache": "vyvy_core/cache.py",
         "audit": "vyvy_core/audit.py"}


def md_cell(text: object) -> str:
    return re.sub(r"\s+", " ", str(text or "–")).replace("|", "/").strip()


def host_rows() -> list[dict]:
    import host_contract

    rows = []
    for r in host_contract.status():
        rows.append({"id": f"RQ-{r['id']}", "desc": r["relied_on"], "source": "tools/host_contract.py (Quelltext der Partneranwendung nur gelesen, 08.12.2026)", "product": f"Partneranwendung, Bereich {r['area']}", "ai": HC_AI.get(r["area"], "–"),
                     "interface": "Partneranwendung /api (siehe docs/product-interfaces.md)", "status": "BLOCKED", "criteria": r["open_question"], "tests": "tests/test_host_contract.py (Simulation mit Negativprobe; echte Instanz über VYVY_HOST_FIXTURE)",
                     "security": "Mandanten- und Personentrennung hängt am Filter des Hosts" if r["area"] in ("objektrechte", "wissenssuche", "anmeldung", "kalender", "e-mail", "ablage") else "–", "risk": r["evidence_today"],
                     "prio": HC_PRIORITY.get(r["area"], "P1"), "evidence": "keine Instanz-Lauf (Testinstanz nicht zugesagt)"})
    return rows


def dod_rows() -> list[dict]:
    d = json.loads((ROOT / "core" / "release_readiness.json").read_text(encoding="utf-8"))
    mapped = {"PARTIAL": "PARTIAL", "BLOCKED": "BLOCKED", "OPEN": "MISSING"}  # OPEN: nothing evidenced yet (says nothing about the product's own code)
    rows = []
    for it in d["items"]:
        ev = "; ".join(e.get("file", "") for e in it.get("evidence", [])) or "–"
        rows.append({"id": f"RQ-DOD-{int(it['dod']):02d}", "desc": it["requirement"], "source": f"core/release_readiness.json (Stand {d['stand']}, Owner-Entscheid 09.12.2026)", "product": it.get("group", "–"), "ai": "siehe Quelle",
                     "interface": "–", "status": mapped.get(it["status"], "PARTIAL"), "criteria": it.get("next", "–"), "tests": f"Läufe {', '.join(map(str, it.get('runs', [])[:3]))}" if it.get("runs") else "–", "security": "–",
                     "risk": it.get("gap", "–"), "prio": "P0" if it["status"] == "BLOCKED" else "P1", "evidence": ev})
    return rows


def interface_rows() -> list[dict]:
    text = (ROOT / "docs" / "product-interfaces.md").read_text(encoding="utf-8")
    rows = []
    for line in text.splitlines()[:40]:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 3 or cells[0] in ("Bedarf", "---") or set(cells[0]) <= {"-"}:
            continue
        need, contract, state = cells
        low = (contract + " " + state).lower()
        status = "BLOCKED" if "blocker" in low else "NOT_APPLICABLE" if "nicht beansprucht" in low else "IMPLEMENTED_UNVERIFIED" if ("adapter" in low or "passt" in low or "lesen" in low) else "PARTIAL"
        rows.append({"id": f"RQ-IF-{len(rows) + 1:02d}", "desc": f"Schnittstelle: {need}", "source": "docs/product-interfaces.md (Vertrag der Partneranwendung, `schema.d.ts`, nur gelesen)", "product": "Partneranwendung", "ai": "vyvy_core/partner_http.py, partner_data_http.py",
                     "interface": contract, "status": status, "criteria": "Vertragstest gegen die Beschreibung (tools/partner_contract_check.py) und Lauf gegen eine autorisierte Testinstanz", "tests": "tests/test_partner_contract_check.py; Adapter-Tests", "security": "Identität und Mandant nie vom Client",
                     "risk": state, "prio": "P1" if status == "BLOCKED" else "P2", "evidence": "Beschreibung gelesen; kein Lauf gegen den Dienst"})
    return rows


def engine_rows() -> list[dict]:
    spec = [
        ("RQ-AI-01", "Jede Antwort der Engine hat Form und Status nach core/answer.schema.json; eine Rückfrage trägt nie den Status answered", "core/answer.schema.json", "tests/test_contract_answer.py (alle Suiten, perfekter Router)", "IMPLEMENTED_UNVERIFIED", "P0"),
        ("RQ-AI-02", "Ein Ausfall der Laufzeit erreicht die Anwendung nur als Status unavailable; keine Ausnahme überquert die Grenze", "vyvy_core/router.py (ask), vyvy_core/litert_engine.py (EngineError)", "tests/test_benchmark_tools.py (RuntimeError als OSError)", "IMPLEMENTED_UNVERIFIED", "P0"),
        ("RQ-AI-03", "Aktionen werden nur vorgeschlagen (needs_confirmation); Ausführung nur durch Bestätigung mit erneuter Berechtigung, einmalig", "vyvy_core/router.py (confirm), docs/engine-layers.md", "tests/test_vyvy_core.py", "IMPLEMENTED_UNVERIFIED", "P0"),
        ("RQ-AI-04", "Extraktionsfelder: der JSON-Wert null und die Platzhalter-Zeichenfolgen null/none/-/keine im Feld person bedeuten keine Person; ein echter fremder Name wird abgelehnt", "vyvy_core/tools.py (task_from_note)", "tests/test_vyvy_dach.py", "IMPLEMENTED_UNVERIFIED", "P1"),
        ("RQ-AI-05", "Datumsformen DACH: 9.12., 9.12.26, 9. Dez., 25/12/2026, Jänner/Feber; Vorname Jan und Bruch 1/2 sind keine Daten", "vyvy_core/tools.py (date_cues)", "tests/test_vyvy_dach.py, Suite dach_v", "IMPLEMENTED_UNVERIFIED", "P1"),
        ("RQ-AI-06", "Beträge in DE, AT, CH (1.234,56 €, € 1.234,56, CHF 1'234.50, 1’234.50, 1 234,56)", "vyvy_core/tools.py (parse_amount)", "tests/test_vyvy_dach.py, Suite dach_v", "IMPLEMENTED_UNVERIFIED", "P1"),
        ("RQ-AI-07", "Abbruch einer laufenden KI-Operation (Fortschrittsmeldung offen)", "Assistant.cancel, LiteRtEngine.cancel (EngineCancelled, Status unavailable); gemessen: Annahme 0,1 ms, Ende in der Erzeugung 38 bis 42 ms, im Prefill eines langen Prompts erst nach dem Prefill (6,5 s x86, 9,7 s ARM)", "tests/test_benchmark_tools.py; litert-lifecycle (Lauf 48542180716)", "PARTIAL", "P1"),
        ("RQ-AI-08", "Der Prozess der Laufzeit beendet sich sauber (Exit 0)", "LiteRtEngine.close: Unterhaltungen vor der Engine, auch beim Prozessende (Ursache Exit 139 per gdb: litert_lm_conversation_delete nach freigegebener Engine)", "litert-lifecycle (Lauf 48542180716): 10 Szenarien je 3 Mal Exit 0 auf x86 und ARM; Windows und macOS ungeprüft", "PARTIAL", "P1"),
        ("RQ-AI-09", "Antworten tragen Provenienz (ai_generated, deterministic, human_edited) und Audit-Zeile ohne Text", "vyvy_core/ai_act.py, vyvy_core/audit.py", "tests/test_vyvy_ai_act*.py, tests/test_audit*.py", "IMPLEMENTED_UNVERIFIED", "P1"),
        ("RQ-AI-10", "Nutzer- und Sitzungsisolation innerhalb der Engine (Gesprächszustand, Cache der Laufzeit)", "vyvy_core/conversation_store.py, vyvy_core/litert_engine.py", "litert_prefix_clone.py, litert_isolation_test.py (Läufe 48511941351, 48513035638)", "PARTIAL", "P0"),
    ]
    return [{"id": i, "desc": d, "source": "Engine-Vertrag (diese Runde); keine Anforderung der Partneranwendung", "product": "–", "ai": c, "interface": "core/answer.schema.json" if "schema" in c else "Python-API der Engine", "status": st, "criteria": d,
             "tests": t, "security": "–", "risk": "–", "prio": p, "evidence": t} for i, d, c, t, st, p in spec]


EXTRA_NEEDS = [  # (id, assumption of the engine, file in this repository that carries it, what it blocks TODAY)
    ("ZU-01", "Die Partneranwendung stellt eine autorisierte Testinstanz mit erfundenen Daten bereit (Lauf der 16 Zusagen, Ende-zu-Ende-Läufe).", "tools/host_contract.py, tests/test_host_contract.py (VYVY_HOST_FIXTURE)", "Gates D und E (Ende-zu-Ende, Personentrennung); keine Architekturentscheidung"),
    ("ZU-02", "Das Feld person der Aufgabenextraktion ist im Vertrag typisiert nullable; die Zeichenfolgen null/none/-/keine sind kein Wert.", "docs/VYVY_AI_INTEGRATION_CONTRACT.md Abschnitt 5, vyvy_core/tools.py (_NO_PERSON)", "nur die Endfassung der Normalisierung; die begrenzte Fassung gilt bis zur Antwort"),
    ("ZU-03", "Die Anwendung will einen Abbruch und eine Fortschrittsmeldung laufender KI-Operationen.", "docs/VYVY_AI_INTEGRATION_CONTRACT.md Abschnitt 4 (RQ-AI-07)", "Schnittstellenentwurf der Engine (Abbruch mit Frist)"),
    ("ZU-04", "Die Anwendung ruft die Engine im Prozess (Bibliothek), nicht über HTTP.", "docs/VYVY_AI_INTEGRATION_CONTRACT.md Abschnitt 1", "Wahl zwischen Vertragstest im Prozess und Pact (HTTP); heute im Prozess angenommen, ungeprüft"),
    ("ZU-05", "Der Anwendungsdienst startet die Engine neu, wenn der native Prozess nach dem Beenden mit einem Fehlercode endet.", "docs/VYVY_AI_INTEGRATION_CONTRACT.md Abschnitt 4 (RQ-AI-08)", "Freigabe der Laufzeit LiteRT-LM als einzige Engine"),
    ("ZU-06", "Messung des Gesamtprodukts (Anwendung plus KI) auf 4, 8 und 16 GB braucht die Anwendung selbst und eine Testumgebung.", "research/experiments.json (E-033)", "Gate F; Budgets für Anwendungsstart und Gesamtlatenz"),
]


def commitments_table(rows: list[dict]) -> list[str]:
    out = ["", "## Zusagen, die das Produkt geben muss (Annahme, tragende Datei, Blockade heute)", "",
           "Alle Zeilen sind **ungeprüfte Annahmen der Engine**, keine Anforderungen des Produkts. Keine Architekturentscheidung stützt sich auf sie.", "",
           "| ID | Annahme der Engine | Tragende Datei in diesem Repository | Blockiert heute |", "|---|---|---|---|"]
    for r in rows:
        if r["id"].startswith("RQ-HC-"):
            out.append(f"| {r['id']} | {md_cell(r['desc'])} | tools/host_contract.py, tests/test_host_contract.py | Release-Freigabe (Gates D, E); keine Architekturentscheidung |")
    for r in rows:
        if r["id"].startswith("RQ-IF-") and r["status"] == "BLOCKED":
            out.append(f"| {r['id']} | {md_cell(r['desc'])}: {md_cell(r['risk'])[:160]} | docs/product-interfaces.md | Adapter für diesen Bereich (Kalender, Mail, Rechte-Zähler, Statusabfrage); die übrigen Bereiche laufen |")
    for i, assumption, file, blocks in EXTRA_NEEDS:
        out.append(f"| {i} | {md_cell(assumption)} | {md_cell(file)} | {md_cell(blocks)} |")
    return out


def render() -> str:
    rows = host_rows() + dod_rows() + interface_rows() + engine_rows()
    counts = collections.Counter(r["status"] for r in rows)
    head = ["# Anforderungsmatrix Partneranwendung und Vyvy AI", "",
            "Erzeugt von `tools/requirements_matrix.py` aus `tools/host_contract.py`, `core/release_readiness.json`, `docs/product-interfaces.md` und dem Engine-Vertrag; nicht von Hand ändern. Alle Status sind **Vorschläge des Executors**, Spalte Auditor: ausstehend. "
            "VERIFIED gibt es nur mit einem Lauf gegen eine autorisierte Testinstanz oder eine unabhängige Abnahme: keine Zeile hat das. Nichts in dieser Datei stammt aus privaten Quellen der Partneranwendung.", "",
            "Zähler: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) + f" (gesamt {len(rows)} Anforderungen). Die Tabelle der Zusagen am Ende nennt 19 dieser Zeilen ein zweites Mal (16 Hostzusagen, 3 Schnittstellen-Blocker) und 6 weitere Annahmen ZU-01 bis ZU-06; sie sind keine zusätzlichen Anforderungen.", "",
            "| ID | Beschreibung | Quelle | Produktkomponente | KI-Komponente | Schnittstelle | Status (Vorschlag) | Akzeptanz / offene Frage | Tests | Sicherheit | Risiko | Prio | Auditor | Nachweis |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    body = [f"| {r['id']} | {md_cell(r['desc'])} | {md_cell(r['source'])} | {md_cell(r['product'])} | {md_cell(r['ai'])} | {md_cell(r['interface'])[:160]} | {r['status']} | {md_cell(r['criteria'])[:220]} | {md_cell(r['tests'])} | {md_cell(r['security'])} | {md_cell(r['risk'])[:220]} | {r['prio']} | ausstehend | {md_cell(r['evidence'])} |" for r in rows]
    return "\n".join(head + body + commitments_table(rows)) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    text = render()
    if a.check:
        return 0 if OUT.exists() and OUT.read_text(encoding="utf-8") == text else 1
    OUT.write_text(text, encoding="utf-8")
    print(f"written {OUT}: {len(host_rows()) + len(dod_rows()) + len(interface_rows()) + len(engine_rows())} requirements")
    return 0


if __name__ == "__main__":
    sys.exit(main())
