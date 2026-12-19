"""Auswertung A0 gegen D0: fünf Kategorien je Aufgabe, vollständige Paare getrennt, erste fehlerhafte Stufe aus dem Protokoll."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import diagnose_auswertung as DA  # noqa: E402


def r(i, ok, **kw):
    return {"id": i, "bestanden": ok, "sekunden": 10.0, "aufrufe": 1, "klasse": "richtig" if ok else kw.pop("klasse", "falscher_inhalt"), "gruende": [] if ok else kw.pop("gruende", ["x"]), "kern": kw.pop("kern", {}), **kw}


def test_kategorien_und_paare_werden_getrennt_gezaehlt():
    a0 = {"01A": r("01A", True), "01B": r("01B", False), "02A": r("02A", False), "02B": r("02B", True), "03A": r("03A", False)}
    d0 = {"01A": r("01A", True), "01B": r("01B", True), "02A": r("02A", False), "02B": r("02B", False)}
    erg = DA.auswerten(a0, d0, {"01A": "01", "01B": "01", "02A": "02", "02B": "02", "03A": "03"})
    assert erg["je_aufgabe"] == {"01A": "beide bestanden", "01B": "nur D0 bestanden", "02A": "beide gescheitert", "02B": "nur A0 bestanden", "03A": "nicht auswertbar"}
    assert erg["zaehlung"]["nicht auswertbar"] == 1 and erg["bestanden"] == {"a0": 2, "d0": 2}
    assert erg["paare"]["ganz_a0"] == [] and erg["paare"]["ganz_d0"] == ["01"] and erg["paare"]["nur_d0_ganz"] == ["01"] and erg["paare"]["nur_a0_ganz"] == []


def test_die_erste_fehlerhafte_stufe_folgt_aus_dem_protokoll():
    assert DA.erste_stufe(r("a", False, zeit_ueberschritten=True)) == "Zeit"
    assert DA.erste_stufe(r("a", False, kern={"fehlaufrufe": ["rechne(x): Ausdruck"]})) == "Werkzeugargumente"
    assert DA.erste_stufe(r("a", False, klasse="unnoetige_ablehnung", kern={"probleme": ["Angaben ohne Quelle"]})) == "Antwortprüfung (Ablehnung)"
    assert DA.erste_stufe(r("a", False, klasse="unnoetige_ablehnung")) == "Rückfall oder Ablehnung"
    assert DA.erste_stufe(r("a", False, gruende=["erwartete Zahl 446,25 fehlt"])) == "Kern ohne Werkzeug"
    assert DA.erste_stufe(r("a", False, gruende=["erwartete Zahl 446,25 fehlt"], kern={"rechenlog": [["rechne", ["x", "1"], "x = 1"]]})) == "Antwortinhalt"
