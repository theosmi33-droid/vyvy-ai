"""Die Rechenschritte des Vergleichs in tools/live/ordnersuche_hybrid.py, ohne Modell, und die Form des frischen Satzes."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

import ordnersuche_hybrid as H  # noqa: E402

KLEIN = {"dokumente": [
    {"datei": "urlaub.pdf", "zeilen": ["Der Erholungsurlaub ist vier Wochen vorher zu beantragen."]},
    {"datei": "heizung.pdf", "zeilen": ["Die Heizungsanlage wird jedes Jahr im Herbst geprüft."]},
], "fragen": [
    {"id": "f1", "datei": "urlaub.pdf", "frage": "Wann muss ich Ferien anmelden?", "art": "umschrieben", "noetig": ["Der Erholungsurlaub ist vier Wochen vorher zu beantragen."]},
    {"id": "f2", "datei": "heizung.pdf", "frage": "Wann wird die Heizung geprüft?", "art": "woertlich", "noetig": ["Die Heizungsanlage wird jedes Jahr im Herbst geprüft."]},
]}


@pytest.fixture
def klein(tmp_path):
    pfad = tmp_path / "satz.json"
    pfad.write_text(json.dumps(KLEIN, ensure_ascii=False), encoding="utf-8")
    return H.lade_satz(pfad)


def test_beide_ranglisten_zaehlen():
    assert H.zusammen([1, 2, 3], [3, 2, 9])[:3] == [3, 2, 1]


def test_auswahl_haelt_die_zeichengrenze():
    teile = [{"text": "a" * 40, "datei": "x"} for _ in range(3)]
    assert len(H.waehle([0, 1, 2], teile, 100)) == 2


def test_ohne_gemeinsames_wortstueck(klein):
    _, fragen = klein
    assert [H.ohne_gemeinsames_stueck(f["frage"], f["noetig"]) for f in fragen] == [True, False]


def test_suchwoerter_und_einbettung_schliessen_die_luecke(klein):
    teile, fragen = klein
    worte = {"qwen": {"fragen": {"f1": {"woerter": ["Erholungsurlaub", "Urlaubsantrag"]}, "f2": {"woerter": []}}}}
    urlaub = next(i for i, a in enumerate(teile) if a["datei"] == "urlaub.pdf")
    vek = {"granite": {"fragen": {"f1": {"rang": [urlaub, 1 - urlaub]}, "f2": {"rang": [1 - urlaub, urlaub]}}}}
    alle = H.raenge(teile, fragen, worte, vek)
    f1 = fragen[0]
    assert not H.gefunden(alle["Grundlage: Wortstücke"]["f1"], teile, f1, 7000)
    for name in ("Weg 1 qwen, ODER", "Weg 1 qwen, zwei Ranglisten", "Weg 2 granite", "zusätzlich: qwen + granite"):
        assert H.gefunden(alle[name]["f1"], teile, f1, 7000), name


def test_modelle_laufen_nur_in_der_cloud(monkeypatch, tmp_path):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(SystemExit):
        H.Server(tmp_path / "x.gguf", [], tmp_path / "log")


def test_frischer_satz_ist_stimmig():
    d = json.loads(H.SATZ.read_text(encoding="utf-8"))
    zeilen = {x["datei"]: x["zeilen"] for x in d["dokumente"]}
    assert len(zeilen) == len(d["dokumente"]) >= 40
    assert len({f["id"] for f in d["fragen"]}) == len(d["fragen"]) >= 100
    assert all(t in zeilen[f["datei"]] for f in d["fragen"] for t in f["noetig"])
    teile, fragen = H.lade_satz()
    for f in fragen:  # keine nötige Zeile geht beim Aufteilen verloren
        assert H.gefunden(list(range(len(teile))), teile, f, 10**9), f["id"]
