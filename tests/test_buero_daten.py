"""Übungsdaten für die Zeilenauswahl (training/buero_daten.py): erfunden, wiederholbar, Übung und Prüfung getrennt, gelesen wie im Produkt."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "training"))
pytest.importorskip("docx")
import buero_daten as B  # noqa: E402

from vyvy_core import mikro_fundstelle as MF  # noqa: E402


@pytest.fixture(scope="module")
def daten():
    return {teil: B.erzeuge(teil, 240) for teil in B.TEILE}


def test_jedes_beispiel_hat_das_format_des_produkts_und_passt_zu_seinen_zeilen(daten):
    for teil, (beispiele, beschnitten) in daten.items():
        assert beschnitten["person"] <= 2, f"Die Personensperre nimmt harmlosem Bürotext zu oft Zeilen weg: {beschnitten}"
        for x in beispiele:
            system, nutzer, antwort = x["messages"]
            assert system == {"role": "system", "content": MF.AUFTRAG} and len(system["content"]) + len(nutzer["content"]) <= MF.MAX_ZEICHEN
            zeilen = [z for z in nutzer["content"].split("\n") if z.split(":", 1)[0].isdigit()]
            soll = json.loads(antwort["content"])
            assert MF.lies_wahl(antwort["content"], len(zeilen)) == ([] if soll["zeilen"] == "keine" else soll["zeilen"])


def test_ohne_treffer_heisst_der_baustein_fehlt_und_beides_kommt_vor(daten):
    beispiele = daten["uebung"][0]
    ohne = 0
    for x in beispiele:
        d = B.unterlage(x["startwert"], x["teil"])
        leer = '"enthalten": false' in x["messages"][-1]["content"]
        assert leer == (x["baustein"] in d["fehlt"])
        ohne += leer
    assert 0.2 < ohne / len(beispiele) < 0.5
    assert {x["art"] for x in beispiele} == set(B.DOKUMENTE) and {x["land"] for x in beispiele} == set(B.LAENDER)
    assert any(len(json.loads(x["messages"][-1]["content"])["zeilen"]) >= 3 for x in beispiele if "true" in x["messages"][-1]["content"]), "auch mehrzeilige Angaben"


def test_wiederholbar(daten):
    assert B.erzeuge("uebung", 30)[0] == daten["uebung"][0][:30]


def test_die_pruefung_hat_eigene_wortlaute():
    for _, bausteine in B.DOKUMENTE.values():
        for b in bausteine:
            assert len(b.saetze) >= 3 and len(b.fragen) >= 3 and b.saetze[-1] not in b.saetze[:-1] and b.fragen[-1] not in b.fragen[:-1]
    fragen = {teil: {B._formen(b.fragen, teil, __import__("random").Random(i)) for _, bs in B.DOKUMENTE.values() for b in bs for i in range(20)} for teil in B.TEILE}
    assert not fragen["uebung"] & fragen["pruefung"]


def test_keine_zeile_stammt_aus_den_offenen_pruefsaetzen(daten):
    offen = [p for p in (ROOT / "research" / "acceptance").rglob("*.json") if not any(w in str(p).lower() for w in ("versiegelt", "sealed"))]  # Versiegeltes wird nicht geöffnet
    bekannt = "\n".join(p.read_text(encoding="utf-8") for p in offen)
    zeilen = {z for teil in B.TEILE for x in daten[teil][0] for z in x["messages"][1]["content"].split("\n") if z.split(":", 1)[0].isdigit()}
    treffer = [z for z in (z.split(": ", 1)[1] for z in zeilen) if len(z.split()) >= 6 and z in bekannt]
    assert not treffer, treffer[:5]


def test_die_basismessung_hat_zu_jeder_aufgabe_ein_passendes_soll(monkeypatch):
    sys.path.insert(0, str(ROOT / "tools" / "live"))
    import mikro_fundstelle as T

    monkeypatch.setattr(T, "BASIS_ANZAHL", 30)
    liste, soll = T.basis()
    T.pruefe(liste, soll)
    assert len({a["id"] for a in liste}) == 30 and {a["id"] for a in liste} == set(soll)
    richtig = {"stufe": "x", "aufgaben": [{"id": a["id"], "wahl": soll[a["id"]]["noetig"], "sekunden": 1.0} for a in liste]}
    assert "falsche Zeile" in T.auswerten([richtig], soll) and all(T.klasse(a["wahl"], soll[a["id"]]) in ("richtig", "erkannt") for a in richtig["aufgaben"])


def test_eine_reine_umbruchzeile_ist_erlaubt_aber_nicht_noetig(daten):
    beispiele = daten["pruefung"][0]
    mit = [x for x in beispiele if x["fortsetzung"]]
    assert mit, "der Umbruch kommt vor"
    for x in mit:
        zeilen = [z["text"] for z in x["aufgabe"]["zeilen"]]
        for n in x["fortsetzung"]:
            assert n in x["soll"] and n - 1 in x["soll"] and not zeilen[n - 2].rstrip().endswith((".", ":", ";", "!", "?"))
        assert min(x["soll"]) not in x["fortsetzung"]
