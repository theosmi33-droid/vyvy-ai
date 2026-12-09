"""The directory of free compute resources (research/free_compute_registry.json) as data for the cost guard and the quota ledger, and rendered as research/FREE_COMPUTE_REGISTRY.md.

    python tools/free_compute/registry.py render     # (re)write the Markdown file from the JSON
    python tools/free_compute/registry.py check      # exit 1 when the Markdown is out of date or an entry breaks the zero-cost rules
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
JSON_PATH = ROOT / "research" / "free_compute_registry.json"
MD_PATH = ROOT / "research" / "FREE_COMPUTE_REGISTRY.md"
STATUS_TEXT = {"verfuegbar": "verfügbar", "anmeldung_erforderlich": "Anmeldung erforderlich", "blockiert": "blockiert", "ausgeschlossen": "ausgeschlossen"}
FIELDS = (("free_quota", "Kostenloses Kontingent"), ("architecture", "CPU-Architektur"), ("cores", "Kerne"), ("ram", "RAM"), ("storage", "Speicherplatz"), ("max_runtime", "Maximale Laufzeit"), ("concurrency", "Parallelität"),
          ("automation", "Automatisierung (CLI/API)"), ("persistence", "Persistenz"), ("network", "Netzwerkzugang"), ("restrictions", "Nutzungsbeschränkungen"), ("eligibility", "Berechtigung unseres Projekts"))


def load(path: Path = JSON_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def for_guard(doc: dict) -> dict[str, dict]:
    """provider id -> the entry as tools/free_compute/cost_guard.py reads it (with the date of verification)."""
    return {pid: {**p, "verified_on": doc["verified_on"]} for pid, p in doc["providers"].items()}


def quota_limits(doc: dict) -> dict[str, dict]:
    return {pid: p["limits"] for pid, p in doc["providers"].items() if p.get("limits")}


def problems(doc: dict) -> list[str]:
    out = []
    for pid, p in doc["providers"].items():
        if p["status"] not in STATUS_TEXT:
            out.append(f"{pid}: Status {p['status']!r} unbekannt")
        if p["status"] == "verfuegbar" and (p["billing_required"] is not False or p["credit_card_required"] is not False):
            out.append(f"{pid}: 'verfügbar' ohne belegtes 'kein Billing, keine Kreditkarte'")
        if p["status"] == "verfuegbar" and not p.get("sources"):
            out.append(f"{pid}: 'verfügbar' ohne Quelle")
        if (p["billing_required"] is True or p["credit_card_required"] is True) and p["status"] != "ausgeschlossen":
            out.append(f"{pid}: Billing oder Kreditkarte nötig, aber nicht 'ausgeschlossen'")
        if p.get("limits") and p["status"] != "verfuegbar":
            out.append(f"{pid}: Grenzen für einen nicht verfügbaren Anbieter")
    return out


def _yn(v) -> str:
    return "ja" if v is True else "nein" if v is False else "UNBELEGT"


def render(doc: dict) -> str:
    lines = ["# Verzeichnis kostenloser Rechenressourcen", "", f"Stand der Verifizierung: {doc['verified_on']}. Quelle der Daten: `research/free_compute_registry.json` (diese Datei wird daraus erzeugt: `python tools/free_compute/registry.py render`). "
             "Regeln und Grenzen: `research/ZERO_COST_POLICY.md`.", "", doc["note"], "", "## Übersicht", "", "| Anbieter | Status | Billing | Kreditkarte | Kerne | RAM | Beleg |", "|---|---|---|---|---|---|---|"]
    order = {"verfuegbar": 0, "anmeldung_erforderlich": 1, "blockiert": 2, "ausgeschlossen": 3}
    items = sorted(doc["providers"].items(), key=lambda kv: (order[kv[1]["status"]], kv[0]))
    for pid, p in items:
        lines.append(f"| [{p['name']}](#{pid}) | {STATUS_TEXT[p['status']]} | {_yn(p['billing_required'])} | {_yn(p['credit_card_required'])} | {p['cores']} | {p['ram']} | {p['evidence']} |")
    for pid, p in items:
        lines += ["", f"## <a id=\"{pid}\"></a>{p['name']}", "", f"- Offizielle URL: {p['url']}", f"- Status: **{STATUS_TEXT[p['status']]}**; Billing erforderlich: {_yn(p['billing_required'])}; Kreditkarte erforderlich: {_yn(p['credit_card_required'])}; zuletzt verifiziert: {doc['verified_on']} (Belegstufe {p['evidence']})"]
        lines += [f"- {label}: {p[key]}" for key, label in FIELDS]
        lines.append("- Quellen: " + "; ".join(p["sources"]))
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    doc = load()
    if argv[:1] == ["render"]:
        MD_PATH.write_text(render(doc), encoding="utf-8")
        print(f"{MD_PATH.relative_to(ROOT)} geschrieben")
        return 0
    if argv[:1] == ["check"]:
        bad = problems(doc)
        if not MD_PATH.exists() or MD_PATH.read_text(encoding="utf-8") != render(doc):
            bad.append("FREE_COMPUTE_REGISTRY.md ist nicht aktuell")
        print("\n".join(bad) or "ok")
        return 1 if bad else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
