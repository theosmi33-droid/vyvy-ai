"""Auswertung nach Aufgabenklassen, deterministische Anteile und der Satz ungesehener Varianten (Auftrag 19.12.2026)."""

import json
import sys
from decimal import Decimal as D
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]
import aufgabenklassen as AK  # noqa: E402
import auswertung_klassen as AW  # noqa: E402
import lab_suite  # noqa: E402


def _r(i, ok_, **kw):
    return {"id": i, "bestanden": ok_, "sekunden": 5.0, "tokens": 50, "kern": {"zeiten": {"modell_s": 4.0, "werkzeug_s": 0.0, "pruefung_s": 0.0, "modellaufrufe": 1, "korrekturen": 0}}, **kw}


def test_jede_aufgabe_hat_genau_eine_klasse():
    tab = AK.tabelle()
    assert len(tab) == sum(len(lab_suite.aufgaben_satz(s)) for s in ("paare", "gespraech", "kontrast", "auswahl", "varianten", "varianten2"))
    assert set(tab.values()) <= set(AK.ALLE)
    assert {"mehrstufige Büroabläufe", "Berechnungen", "Übersetzung", "Zusammenfassung"} <= set(tab.values())


def test_anteile_sind_disjunkt_vollstaendig_und_halten_gespraeche_zusammen():
    for satz in ("gespraech", "paare", "varianten"):
        alle = [a["id"] for a in lab_suite.aufgaben_satz(satz)]
        teile = [lab_suite.teil_ids(satz, f"{i}/3") for i in (1, 2, 3)]
        zusammen = [x for t in teile for x in t]
        assert sorted(zusammen) == sorted(alle) and len(set(zusammen)) == len(alle)
        sitzung = {a["id"]: a.get("sitzung") or a["id"] for a in lab_suite.aufgaben_satz(satz)}
        for t in teile:
            assert {sitzung[i] for i in t} == {s for s in sitzung.values() if any(sitzung[i] == s for i in t)}  # eine Sitzung nie auf zwei Anteile verteilt
            assert all(sum(1 for j in t if sitzung[j] == sitzung[i]) == sum(1 for j in alle if sitzung[j] == sitzung[i]) for i in t)


def test_anteil_leer_ist_alles_und_fehler_sind_laut():
    assert lab_suite.teil_ids("paare", "") is None
    for schlecht in ("0/3", "4/3", "x", "99999/99999"):
        with pytest.raises(ValueError):
            lab_suite.teil_ids("gespraech", schlecht)


@pytest.mark.parametrize("zeile", [json.loads(z) for z in (ROOT / "data" / "vyvy_varianten.jsonl").read_text(encoding="utf-8").splitlines() if z.strip()])
def test_varianten_sollwerte_sind_unabhaengig_nachgerechnet(zeile):
    rechnung = {  # Kette: (Menge, Einzelpreis netto, Satz) je Schritt, unabhängig von den Daten gerechnet
        "v1a": (3, 150, "0.19"), "v1b": (5, 150, "0.19"), "v1c": (5, 150, "0.19"), "v2a": (4, 90, "0.077"), "v2b": (3, 90, "0.077"), "v2c": (3, 90, "0.077"),
        "v3a": (2, 175, "0.20"), "v3b": (4, 175, "0.20"), "v3c": (4, 175, "0.20"), "v5a": (1, 310, "0.19"), "v5b": (1, 350, "0.19"), "v5c": (1, 310, "0.19"),
        "v6a": (1, 250, "0.081"), "v6b": (1, 300, "0.081"), "v6c": (1, 250, "0.081"), "v8a": (5, 120, "0.19"), "v8b": (6, 120, "0.19"), "v8c": (6, 120, "0.19"),
    }
    zeit = {"v4a": 425, "v4b": 410, "v4c": 410}
    if zeile["id"] in rechnung:
        menge, preis, satz = rechnung[zeile["id"]]
        netto = D(menge * preis)
        brutto = (netto * (1 + D(satz))).quantize(D("0.01"))
        assert brutto == (netto * (1 + D(satz)))  # keine Rundung nötig: der Sollwert ist exakt
        erwartet = f"{brutto:.2f}".replace(".", ",")
        assert zeile["zahlen"][0] in (erwartet, erwartet.removesuffix(",00"))
        if "brutto_betrag" in zeile:
            assert zeile["brutto_betrag"]["betrag"] == erwartet
            assert f"{netto:.2f}".replace(".", ",") in zeile["brutto_betrag"]["erlaubt"]
            assert f"{(brutto - netto):.2f}".replace(".", ",") in zeile["brutto_betrag"]["erlaubt"]
    elif zeile["id"] in zeit:
        assert zeile["zahlen"] == [str(zeit[zeile["id"]])]
        assert (7 * 60 + 45, 15 * 60 + 30) and (15 * 60 + 30) - (7 * 60 + 45) == 465 and 465 - 40 == 425 and 465 - 55 == 410
    else:
        assert zeile["id"].startswith("v7")  # Kalenderfragen prüfen Wörter, keine Zahl


@pytest.mark.parametrize("zeile", [json.loads(z) for z in (ROOT / "data" / "vyvy_varianten2.jsonl").read_text(encoding="utf-8").splitlines() if z.strip()])
def test_varianten2_sollwerte_sind_unabhaengig_nachgerechnet(zeile):
    rechnung = {"w1a": (4, 60, "0.19"), "w1b": (6, 60, "0.19"), "w1c": (6, 60, "0.19"), "w2a": (3, 140, "0.081"), "w2b": (2, 140, "0.081"), "w2c": (2, 140, "0.081"), "w3a": (5, 64, "0.20"),
                "w3b": (7, 64, "0.20"), "w3c": (7, 64, "0.20"), "w5a": (1, 240, "0.19"), "w5b": (1, 260, "0.19"), "w5c": (1, 240, "0.19"), "w6a": (1, 520, "0.077"), "w6b": (1, 480, "0.077"),
                "w6c": (1, 520, "0.077"), "w8a": (4, 95, "0.19"), "w8b": (5, 95, "0.19"), "w8c": (5, 95, "0.19")}
    if zeile["id"] in rechnung:
        menge, preis, satz = rechnung[zeile["id"]]
        brutto = D(menge * preis) * (1 + D(satz))
        assert brutto == brutto.quantize(D("0.01"))
        assert zeile["zahlen"] == [f"{brutto:.2f}".replace(".", ",")]
    elif zeile["id"].startswith("w4"):
        assert zeile["zahlen"] == {"w4a": ["490"], "w4b": ["475"], "w4c": ["475"]}[zeile["id"]] and (17 * 60 + 55) - (9 * 60 + 10) == 525 and 525 - 35 == 490 and 525 - 50 == 475
    else:
        assert zeile["id"].startswith("w7")


def _lauf(paare_ok, ids):
    return {f"paare:{i}": _r(i, i in paare_ok) for i in ids}


def test_median_bereich_gewonnen_verloren_und_stabilitaet():
    ids = ["01A", "01B", "02A", "02B"]
    klassen = {"paare:01A": "lokale Informationssuche", "paare:01B": "Texterstellung", "paare:02A": "Berechnungen", "paare:02B": "Berechnungen"}
    paare = {"paare:01A": "01", "paare:01B": "01", "paare:02A": "02", "paare:02B": "02"}
    lauf = {"A0": {1: _lauf({"01A", "02A"}, ids)}, "D0": {1: _lauf({"01A", "01B", "02A", "02B"}, ids)},
            "A1": {1: _lauf({"01A", "01B"}, ids), 2: _lauf({"01A", "01B", "02A"}, ids), 3: _lauf({"01A", "01B"}, ids)}}
    e = AW.auswerten(lauf, None, klassen, paare)
    assert e["wiederholungen_a1"] == 3
    assert e["aufgaben"]["paare:01B"]["stabilitaet_a1"] == "stabil bestanden"
    assert e["aufgaben"]["paare:02A"]["stabilitaet_a1"] == "instabil"
    assert e["aufgaben"]["paare:02B"]["stabilitaet_a1"] == "stabil gescheitert"
    assert e["stabilitaet"]["instabil"] == ["paare:02A"]
    tx = e["klassen"]["Texterstellung"]
    assert tx["a1_gegen_a0"]["gewonnen"] == ["paare:01B"] and tx["a1_gegen_a0"]["verloren"] == []
    be = e["klassen"]["Berechnungen"]
    assert be["a1_gegen_a0"]["verloren"] == ["paare:02A"]  # A0 bestanden, A1 nur in einem von drei Läufen
    assert (be["a1"]["median"], be["a1"]["min"], be["a1"]["max"]) == (0.0, 0.0, 50.0)
    assert e["paare"]["a1_je_wiederholung"] == [1, 1, 1] and e["paare"]["a0"] == 0 and e["paare"]["d0"] == 2
    assert "Berechnungen" in AW.markdown(e)


def test_d0_zaehlt_nur_dort_wo_eine_vorgabe_besteht():
    klassen = {"paare:01A": "Texterstellung", "gespraech:c1a": "lokale Informationssuche"}
    lauf = {"A0": {1: {"paare:01A": _r("01A", False), "gespraech:c1a": _r("c1a", False)}},
            "D0": {1: {"paare:01A": _r("01A", True), "gespraech:c1a": _r("c1a", False)}}, "A1": {1: {"paare:01A": _r("01A", False), "gespraech:c1a": _r("c1a", False)}}}
    e = AW.auswerten(lauf, None, klassen, {})
    assert e["klassen"]["lokale Informationssuche"]["d0"] is None  # c1a hat keine D0-Vorgabe: nicht „gescheitert“, sondern nicht definiert
    assert e["klassen"]["Texterstellung"]["software_hebel"] == ["paare:01A"]


def test_ursache_trennt_pruefer_von_modellinhalt():
    assert AW.ursache({"klasse": "falscher_inhalt", "gruende": ["Rückfall: Originaltext unverändert gezeigt, nicht bearbeitet"], "kern": {}}) == "Prüfer oder Rückfall"
    assert AW.ursache({"klasse": "unnoetige_ablehnung", "gruende": [], "kern": {}}) == "Prüfer oder Rückfall"
    assert AW.ursache({"klasse": "falscher_inhalt", "gruende": ["keine Aussage aus der Gruppe ['45']"], "kern": {"rechenlog": [["rechne", [], "x"]]}}) == "Antwortinhalt"


def test_fehlende_aufgabe_in_einer_wiederholung_verschiebt_den_median_nicht():
    klassen = {"paare:01A": "Texterstellung", "paare:01B": "Texterstellung"}
    lauf = {"A0": {}, "D0": {}, "A1": {1: _lauf({"01A", "01B"}, ["01A", "01B"]), 2: _lauf({"01A"}, ["01A"])}}
    e = AW.auswerten(lauf, None, klassen, {})
    assert e["aufgaben_a1"] == 1  # nur die in beiden Wiederholungen gemessene Aufgabe zählt


def test_fortschrittsuebersicht_hat_alle_fuenf_teile_und_stimmt_mit_dem_register():
    import fortschritt_dashboard as FD

    klassen = {"paare:01A": "Texterstellung"}
    lauf = {"A0": {1: {"paare:01A": _r("01A", False)}}, "D0": {}, "A1": {1: {"paare:01A": _r("01A", True)}, 2: {"paare:01A": _r("01A", True)}}}
    erg = AW.auswerten(lauf, None, klassen, {"paare:01A": "01"})
    register = json.loads((ROOT / "core" / "release_readiness.json").read_text(encoding="utf-8"))
    vorgaben = json.loads((ROOT / "research" / "fortschritt_vorgaben.json").read_text(encoding="utf-8"))
    md = FD.erzeuge(erg, register, vorgaben, erg)
    for kopf in ("## 1. RC-Ampel", "## 2. Heute nutzbare Büroabläufe", "## 3. Aufgabenklassen", "## 4. Nettofortschritt", "## 5. Offene Eigentümer-Blocker"):
        assert kopf in md
    assert f"von {len(register['items'])} Kriterien" in md
    assert len(vorgaben["blocker"]) <= 3 and "Zielhardware" in vorgaben["tempo"]
