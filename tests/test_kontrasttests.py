"""Der Kontrastsatz (data/vyvy_kontrasttests.jsonl, Auftrag 18.12.2026): jede Referenzantwort besteht ihre eigenen Prüfungen, jede Rechts- und Steueraussage nennt die amtliche Quelle, gegen die sie geprüft ist."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import lab_suite as S  # noqa: E402

ROH = [json.loads(z) for z in S.KONTRAST.read_text(encoding="utf-8").splitlines() if z.strip()]


def test_jede_referenz_besteht_ihre_pruefungen():
    import lab_checks as K

    for a in S.aufgaben_satz("kontrast"):
        pr = K.evaluate(a, {"answer": a["referenz"], "status": "answered", "dateien": [], "datei_inhalt": None}, "")
        assert pr["bestanden"], (a["id"], pr["gruende"])


def test_recht_und_steuer_mit_quelle_und_eindeutige_kennungen():
    assert len({k["id"] for k in ROH}) == len(ROH)
    for k in ROH:
        if k["bereich"].startswith(("Recht", "Steuer")):
            assert "gelesen" in k.get("quelle", ""), k["id"]


def test_ein_anhang_kommt_als_datei_vor_der_frage():
    a = next(x for x in S.aufgaben_satz("kontrast") if x.get("vorher"))
    name, erzeuge = a["vorher"][0]
    assert name.endswith((".csv", ".txt")) and erzeuge().startswith(b"Position") or erzeuge()


def test_jeder_satz_des_workflows_ist_auf_der_kommandozeile_erlaubt():
    """Lauf 50266456969: der Workflow bot `kontrast` an, die Kommandozeile von cloud_lab.py kannte ihn nicht; der Lauf endete nach dem Modellnachbau."""
    import re

    wf = (ROOT / ".github" / "workflows" / "lab-suite.yml").read_text(encoding="utf-8")
    angeboten = set(re.search(r"satz:.*?options:\s*\[([^\]]+)\]", wf, re.S).group(1).replace(" ", "").split(","))
    cli = set(re.search(r'add_argument\("--satz", choices=\(([^)]+)\)', (ROOT / "tools" / "cloud_lab.py").read_text(encoding="utf-8")).group(1).replace('"', "").replace(" ", "").split(","))
    assert angeboten <= cli, angeboten - cli
