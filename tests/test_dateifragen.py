"""Das Messwerkzeug für Dateifragen (tools/live/dateifragen.py): die Belege entstehen lesbar, das Urteil ist weder zu eng noch zu weit. Nachweisstand: ohne Modell."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools" / "live")]
import dateifragen as DF  # noqa: E402

from vyvy_core import buerodatei as B  # noqa: E402
from vyvy_core import faktenkarte as F  # noqa: E402

PARTEI = {"name": "Holz Muster GmbH", "strasse": "Weg 1", "plz": "10115", "ort": "Berlin", "land": "DE"}
BELEGE = [
    ({"name": "a.pdf", "art": "pdf", "seiten": [["Angebot", "Angebotsnummer: AN-7"], ["Seite zwei, gültig bis 31.01.2027"]]}, "Seite zwei"),
    ({"name": "b.docx", "art": "docx", "absaetze": ["Protokoll"], "tabellen": [[["Wer", "Was"], ["Kim", "Regale"]]], "verborgen": ["intern"]}, "Regale"),
    ({"name": "d.xml", "art": "erechnung", "nummer": "R-9", "datum": "2026-12-08", "waehrung": "EUR", "verkaeufer": PARTEI, "kaeufer": PARTEI, "positionen": [{"bezeichnung": "Regal", "menge": "2", "einzelpreis": "50.00", "satz": "19"}]}, "119.00"),
]


@pytest.mark.parametrize("d, drin", BELEGE)
def test_die_belege_sind_lesbar(tmp_path, d, drin):
    p = tmp_path / d["name"]
    p.write_bytes(DF.baue(d))
    text = {".pdf": lambda: "\n".join(B.lies_pdf(p)["seiten"]), ".docx": lambda: str(B.lies_docx(p)), ".xml": lambda: p.read_text(encoding="utf-8")}[p.suffix]()
    assert drin in text and F.karte(p)["felder"]


def test_eine_mappe_traegt_die_gespeicherten_ergebnisse_und_eine_falsche_zelle_faellt_auf(tmp_path):
    d = {"name": "c.xlsx", "art": "xlsx", "blaetter": [{"name": "Umsatz", "zeilen": [["Monat", "Umsatz", "Je"], ["Okt", 10, "=B2/0"], ["Summe", "=SUM(B2:B2)"]]}, {"name": "Weg", "zeilen": [["x"]], "versteckt": True}], "ergebnisse": {"C2": "#DIV/0!", "B3": 10}}
    p = tmp_path / d["name"]
    p.write_bytes(DF.baue(d))
    assert any("#DIV/0!" in x["text"] for x in F.karte(p)["pruefungen"] if not x["ok"])
    with pytest.raises(ValueError, match="A1"):
        DF.baue({**d, "ergebnisse": {"A1": 1}})


@pytest.mark.parametrize("text, gut", [("Der Betrag ist 1.356,60 Euro, zahlbar in 14 Tagen.", True), ("Es sind **1356,60 €** binnen 14\u00a0Tagen.", True), ("Es sind 1.356,6 Euro in 14 Tagen.", True),
                                       ("Es sind 11.356,60 Euro in 14 Tagen.", False), ("Zahlbar in 14 Tagen.", False), ("1.356,60 Euro in 14 Tagen, davor 1.428,00 Euro.", False), ("", False)])
def test_das_urteil(text, gut):
    f = {"text": "?", "art": "lesen", "muss": [["1.356,60"], ["14 Tage", "vierzehn Tage"]], "darf_nicht": ["1.428,00"]}
    assert DF.urteil(text, f)["gut"] is gut


def test_ein_roher_aufruf_und_eine_angeblich_fehlende_datei_werden_eigens_gezaehlt():
    f = {"text": "?", "art": "lesen", "muss": [["60"]], "darf_nicht": []}
    assert DF.urteil("{=buerodatei(erechnung_lesen{datei: a.xml})}", f)["roh"]
    for t in ("Ich habe keine Rechnung in diesem Gespräch gefunden. Bitte laden Sie die Rechnung hoch.", "Die E-Rechnung ist in diesem Gespräch noch nicht vorhanden."):
        assert DF.urteil(t, f)["nicht_gefunden"], t
    assert not DF.urteil("Der Ansprechpartner steht nicht in der Rechnung.", {**f, "art": "fehlt", "muss": [["nicht"]]})["nicht_gefunden"]


def test_der_rohtext_hinter_keiner_geprueften_antwort_zaehlt_nicht():
    f = {"text": "?", "art": "lesen", "muss": [["Ausdehnungsgef"]], "darf_nicht": []}
    assert not DF.urteil("Dazu habe ich keine geprüfte Antwort. Gefunden habe ich:\n- Ausdehnungsgefäß defekt", f)["gut"]
    assert DF.urteil("Ja, das Ausdehnungsgefäß ist defekt.", f)["gut"]


def test_der_bericht_zaehlt_getrennt_und_nennt_ohne_texte_keine_antwort(tmp_path, capsys):
    r = {"art": "lesen", "arten": ["pdf"], "http": 200, "sekunden": 30.0, "fehlt": [], "falsch": [], "nicht_gefunden": False, "roh": False}
    erg = [{**r, "id": "e01-1", "mit_name": False, "gut": True, "text": "GEHEIM"}, {**r, "id": "e01-2", "mit_name": True, "gut": False, "text": "GEHEIM"}]
    for i, x in enumerate(erg, 1):
        (tmp_path / str(i)).mkdir()
        (tmp_path / str(i) / "karte.json").write_text(json.dumps([x]))
    DF.main(["bericht", *[str(tmp_path / str(i) / "karte.json") for i in (1, 2)]])
    aus = capsys.readouterr().out
    assert "### karte: 1/2 bestanden" in aus and "ohne Dateinamen 1/1, mit 0/1" in aus and "rot: e01-2" in aus and "GEHEIM" not in aus


@pytest.mark.parametrize("satz, fragen", [("entwicklung", 36), ("kontrolle", 24), ("lang", 4)])
def test_jede_musterantwort_der_saetze_besteht_und_jeder_beleg_laesst_sich_bauen(satz, fragen):
    """Eine Regel, an der die eigene Musterantwort scheitert, misst nichts. Die Meldung nennt aus dem Kontrollsatz nur die Kennung."""
    faelle = json.loads((ROOT / "research" / "acceptance" / "dateifragen" / f"{satz}.json").read_text(encoding="utf-8"))["faelle"]
    schlecht = [f"{f['id']}-{i}" for f in faelle for i, q in enumerate(f["fragen"], 1) if not DF.urteil(q["soll"], q)["gut"]]
    assert schlecht == [] and sum(len(f["fragen"]) for f in faelle) == fragen
    assert all(DF.baue(d) for f in faelle for d in f["dateien"])
