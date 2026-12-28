"""Ablauf von tools/kaggle/vollstufe_gpu.py mit nachgestelltem Modell, und der Sparring-Satz ist stimmig."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "kaggle"))

import vollstufe_gpu as V  # noqa: E402


class Nachgestellt:
    def __init__(self):
        self.roh = []

    def rufe(self, system, nutzer, schema, hoechstens):
        felder = (schema or {}).get("properties", {})
        if "belegt" in felder:
            d = {"kernaussagen": [1], "vorbehalte": [{"zeile": 2, "art": "frist"}], "belegt": True}
        elif "zeilen" in felder:
            d = {"zeilen": []}
        else:
            d = {"saetze": [], "kern": [], "vorbehalte": []}
        self.roh.append({"ende": "stop", "s": 0})
        return json.dumps(d) if schema else "Belegt:\nnichts"

    def nimm(self):
        roh, self.roh = self.roh, []
        return roh


def test_sparring_satz_hat_je_kategorie_fuenf_faelle_und_nur_benannte_pruefpunkte():
    satz = json.loads((V.SAETZE / "sparring_20.json").read_text(encoding="utf-8"))
    assert len({f["id"] for f in satz["faelle"]}) == 20
    for kategorie in satz["regeln"]:
        assert sum(f["kategorie"] == kategorie for f in satz["faelle"]) == 5
    assert all(f["punkte"] and all(p["id"] and p["text"] for p in f["punkte"]) for f in satz["faelle"])
    assert all(2 <= sum(p["id"].startswith("L") for p in f["punkte"]) <= 3 for f in satz["faelle"] if f["kategorie"] == "blinde_flecken")


def test_beide_messungen_laufen_durch_und_speichern_jeden_aufruf(tmp_path):
    zeilen = ["Erste Zeile.", "Die Frist endet am 3. Mai.", "Dritte Zeile."]
    satz = {"dokumente": [{"datei": "a.pdf", "zeilen": zeilen}], "aufgaben": [{"id": "x1", "datei": "a.pdf", "art": "zusammenfassung", "auftrag": "Fass zusammen", "pflicht": [{"zeile": zeilen[1], "merkmale": ["3. Mai"]}]}]}
    (e,) = V.belege(Nachgestellt(), satz, tmp_path / "b.json")
    assert "fehler" not in e and e["pflicht_gewaehlt"] == {"von": 1, "ohne_nachfrage": 1, "mit_nachfrage": 1, "vorbehalte_zuerst": 1}
    assert zeilen[1] in e["karte"]["text"] and zeilen[1] in e["prosa"]["text"] and e["roh_auswahl"] and e["karte"]["roh"]
    assert V.uebersicht([e])["karte"]["n"] == 1
    zwei = V.sparring(Nachgestellt(), {"faelle": [{"id": "a1", "auftrag": "Tu es.", "punkte": []}]}, tmp_path / "s.json")
    assert [x["modus"] for x in zwei] == ["sparring", "neutral"] and json.loads((tmp_path / "s.json").read_text(encoding="utf-8")) == zwei
