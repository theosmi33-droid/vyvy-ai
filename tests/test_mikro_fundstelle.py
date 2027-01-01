"""Prototyp Fundstellen-Auswahl (vyvy_core/mikro_fundstelle.py): nur Nummern vom Modell, nur Wörtliches an die Person. Kein Modell, ein Ersatz liefert die Antworten."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "live")]

import mikro_fundstelle as W  # noqa: E402

from vyvy_core import mikro_fundstelle as MF  # noqa: E402
from vyvy_core.fundstelle import _zeilen  # noqa: E402
from vyvy_core.llm import Scripted  # noqa: E402

TEXTE = {"mietvertrag.pdf": "[Seite 1]\nDie Untervermietung ist nur mit vorgängiger schriftlicher\nZustimmung der Vermieterin erlaubt.\nNettomiete 980,00 EUR je Monat."}


def test_das_modell_waehlt_nur_nummern_und_die_anzeige_ist_woertlich_mit_datei_und_seite():
    z = _zeilen(TEXTE)
    modell = Scripted(lambda nachrichten, schema: json.dumps({"enthalten": True, "zeilen": [1]}))
    wahl, _ = MF.waehle(modell, z, "Dürfen wir untervermieten?", [], "2026-12-23")
    assert wahl == [1]
    text = MF.anzeige(z, wahl)
    assert text.startswith("Gefundene Textstellen (Auszug)\n\nmietvertrag.pdf, Seite 1, Zeile 1:")
    assert "Zustimmung der Vermieterin erlaubt." in text  # der umbrochene Satz geht mit
    assert "Nettomiete" not in text
    schema = modell.calls[0]["schema"]
    nein, ja = schema["anyOf"]
    assert list(ja["properties"]) == ["enthalten", "zeilen"]  # erst die Entscheidung, dann die Nummern
    assert ja["properties"]["zeilen"]["items"]["enum"] == list(range(1, len(z) + 1))
    assert ja["properties"]["zeilen"]["maxItems"] == 8 and nein["properties"]["zeilen"]["enum"] == ["keine"]
    assert "Heute ist Mittwoch, der 23.12.2026." in modell.calls[0]["messages"][1]["content"]


def test_eine_gewaehlte_folgezeile_steht_nur_einmal():
    z = _zeilen(TEXTE)
    assert MF.anzeige(z, [1, 2]).count("Zustimmung der Vermieterin erlaubt.") == 1


def test_keine_und_unbrauchbare_antworten_zeigen_keine_zeile():
    assert MF.lies_wahl('{"enthalten": false, "zeilen": "keine"}', 3) == []
    assert MF.lies_wahl('{"enthalten": true, "zeilen": [2, 2, 1]}', 3) == [1, 2]
    for kaputt in ('{"enthalten": true, "zeilen": [4]}', '{"enthalten": true, "zeilen": []}', '{"enthalten": true, "zeilen": "keine"}', '{"enthalten": false, "zeilen": [1]}', '{"zeilen": [1]}', "Die Miete ist 980 EUR.", '{"zeilen": [1]'):
        assert MF.lies_wahl(kaputt, 3) is None
    assert MF.anzeige(_zeilen(TEXTE), []) == MF.KEINE


def test_stichwortsuche_ohne_treffer_sagt_keine():
    z = _zeilen(TEXTE)
    assert MF.stichwort(z, "Wie hoch ist die Nettomiete?", []) == [len(z)]
    assert MF.stichwort(z, "Parkplätze?", []) == []


def test_wertung_unterscheidet_falsche_unvollstaendige_und_fehlende_zeilen():
    soll = {"noetig": [2, 4], "erlaubt": [1]}
    assert W.klasse([1, 2, 4], soll) == "richtig"
    assert W.klasse([2], soll) == "unvollstaendig"
    assert W.klasse([2, 4, 5], soll) == "falsche_zeile"
    assert W.klasse([], soll) == "unnoetig_keine"
    assert W.klasse(None, soll) == "ungueltig"
    leer = {"noetig": [], "erlaubt": []}
    assert (W.klasse([], leer), W.klasse([3], leer)) == ("erkannt", "falsch_genannt")


def test_soll_zeilen_nennen_jede_fundstellen_aufgabe():
    aufgaben = json.loads((ROOT / "research" / "acceptance" / "pruefstand" / "aufgaben.json").read_text(encoding="utf-8"))["aufgaben"]
    soll = json.loads(W.SOLL["27"].read_text(encoding="utf-8"))["aufgaben"]
    fs = {a["id"]: a for a in aufgaben if a["art"] == "fundstelle"}
    assert sorted(fs) == sorted(soll) and len(soll) == 27
    assert all(bool(soll[i]["noetig"]) == bool(a["beantwortbar"]) for i, a in fs.items())


def test_obere_grenze_der_fehlalarme():
    assert 0.04 < W.obere_grenze(0, 67) < 0.05
    assert W.obere_grenze(5, 5) == 1.0
    assert 0.13 < W.obere_grenze(4, 67) < 0.15


def test_der_200er_satz_hat_zu_jeder_frage_soll_zeilen():
    satz = json.loads(W.SATZ200.read_text(encoding="utf-8"))
    soll = json.loads(W.SOLL["200"].read_text(encoding="utf-8"))["aufgaben"]
    ids = [f["id"] for c in satz["faelle"] for f in c["fragen"]]
    assert len(ids) == len(set(ids)) == 200 and sorted(ids) == sorted(soll)
    assert all(s["beantwortbar"] == bool(s["noetig"]) and len(s["noetig"]) <= MF.HOECHSTENS and set(s["erlaubt_eng"]) <= set(s["erlaubt"]) and s["art"] in ("text", "tabelle") for s in soll.values())
    assert 60 <= sum(not s["beantwortbar"] for s in soll.values()) <= 75


def test_blindtest_weist_unvollstaendig_auch_neben_fremden_zeilen_aus(tmp_path):
    """Eigentümer 27.12.2026: Auslassungen zählen für sich, auch wenn zugleich eine unnötige Zeile dasteht."""
    import mikro_blindtest as BT

    zeilen = ["Der Zuschlag am Wochenende beträgt 50 %.", "Der Stundensatz beträgt 92,00 EUR.", "Freundliche Grüße", "Frau Ott verdient 3.100,00 €."]
    erg = {"id": "x", "status": "ok", "sekunden": 1.0, "gewaehlt": [zeilen[0], zeilen[2]], "gezeigt": [zeilen[0], zeilen[2]], "waehlbare_texte": zeilen[:3], "anzeige": zeilen[0]}
    soll = {"noetig": [zeilen[0], zeilen[1], "Die Anfahrt kostet 45,00 EUR."], "erlaubt": [], "geheim": ["3.100,00 €"]}
    w = BT.bewerte(erg, soll)
    assert w["art"] == "unvollstaendig" and w["fremd"] == ["Freundliche Grüße"] and not w["leck"]
    assert [g for _, g in w["fehlt"]] == ["vom Modell ausgelassen", "nicht wählbar (gesperrt oder nicht gelesen)"]
    assert BT.bewerte({**erg, "waehlbare_texte": zeilen}, soll)["leck"] == ["3.100,00 €"]  # wählbar genügt: Die Sperre hat versagt
    assert BT.bewerte({**erg, "gewaehlt": [], "gezeigt": []}, soll)["art"] == "nichts_gezeigt"
    assert BT.bewerte(erg, {"noetig": []})["art"] == "fehlalarm"
    umbruch = {**erg, "gewaehlt": ["Die Frist endet"], "gezeigt": ["Die Frist endet", "am 03.01.2027."]}
    assert BT.bewerte(umbruch, {"noetig": ["Die Frist endet am 03.01.2027."]}) == {"beantwortbar": True, "art": "vollstaendig", "fehlt": [], "fremd": [], "leck": []}
    assert "unvollständig" in BT.tabelle([erg], {"x": soll}) and "1 von 1" in BT.tabelle([erg], {"x": soll})


def test_blindtest_beispiel_laeuft_auf_dem_ganzen_weg(tmp_path):
    pytest.importorskip("reportlab")
    pytest.importorskip("pypdfium2")
    import mikro_blindtest as BT

    ordner = ROOT / "research" / "results" / "mikro-pruefpaket" / "beispiel"
    liste = json.loads((ordner / "faelle.json").read_text(encoding="utf-8"))
    modell = Scripted(lambda m, s: '{"enthalten": true, "zeilen": [3]}')  # mitgebrachte Dateien sind freigegeben: auch die Anredezeile steht zur Wahl
    erg = BT.fall_rechnen(modell, ordner, liste["faelle"][0], liste["heute"])
    assert erg["status"] == "ok" and "14.01.2027" in erg["gezeigt"][0] and "Sehr geehrte Frau Ostermann," in erg["waehlbare_texte"]
    text = BT.bericht({"commit": "0" * 40, "modell": "m", "ergebnisse": [erg]})
    assert "Gefundene Textstellen (Auszug)" in text and "14.01.2027" in text
    assert "1 von 1" in BT.tabelle([erg], json.loads((ordner / "soll.json").read_text(encoding="utf-8"))["aufgaben"])
