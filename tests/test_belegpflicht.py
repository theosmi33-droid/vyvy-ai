"""vyvy_core/belegpflicht.py mit einem nachgestellten Modell: Was der Code unabhängig vom Modell garantiert."""

from __future__ import annotations

import json
from pathlib import Path

from vyvy_core import belegpflicht as B

ROOT = Path(__file__).resolve().parents[1]

ZEILEN = [
    "Wartungsvertrag für die Aufzugsanlage im Haus 3.",
    "Die jährliche Pauschale beträgt 1.240,00 EUR.",
    "Ersatzteile sind in der Pauschale nicht enthalten.",
    "Die Kündigung ist bis zum 30. September 2027 schriftlich möglich.",
    "Störungsdienst an Wochenenden wird gesondert berechnet.",
]


def modell(*antworten):
    """Gibt die Antworten der Reihe nach aus und merkt sich die Aufrufe."""
    offen, rufe = list(antworten), []

    def rufen(system, nutzer, schema, hoechstens):
        rufe.append(nutzer)
        return json.dumps(offen.pop(0), ensure_ascii=False)

    rufen.rufe = rufe
    return rufen


AUSWAHL = {"kernaussagen": [2], "vorbehalte": [{"zeile": 3, "art": "ausschluss"}, {"zeile": 4, "art": "frist"}], "belegt": True}


def satz(text, *zeilen):
    return {"text": text, "zeilen": list(zeilen)}


def test_nicht_belegt_endet_nach_einem_aufruf():
    m = modell({"kernaussagen": [2], "vorbehalte": [], "belegt": False})
    erg = B.antworte("Wie hoch ist die Kaution?", ZEILEN, m)
    assert (erg.text, erg.belegt, erg.aufrufe) == (B.NICHTS, False, 1)


def test_unlesbare_antwort_ist_keine_auskunft():
    assert B.antworte("Was kostet das?", ZEILEN, lambda *a: "kein JSON").text == B.NICHTS


def test_vollstaendige_antwort_bleibt_wie_formuliert():
    fertig = {"saetze": [satz("Die Pauschale ist 1.240 EUR im Jahr, Ersatzteile kosten extra.", 2, 3), satz("Kündigen kann man bis 30.09.2027.", 4)]}
    erg = B.antworte("Fass zusammen", ZEILEN, modell(AUSWAHL, fertig))
    assert erg.angehaengt == [] and erg.aufrufe == 2 and "Ersatzteile" in erg.text


def test_ausgelassener_vorbehalt_wird_woertlich_ergaenzt():
    halb = {"saetze": [satz("Die Pauschale ist 1.240 EUR im Jahr.", 2)]}
    erg = B.antworte("Fass zusammen", ZEILEN, modell(AUSWAHL, halb, halb))
    assert erg.angehaengt == [3, 4] and erg.aufrufe == 3
    assert ZEILEN[2] in erg.text and ZEILEN[3] in erg.text


def test_vorbehalt_ohne_seine_frist_zaehlt_nicht():
    ohne = {"saetze": [satz("1.240 EUR, ohne Ersatzteile.", 2, 3), satz("Man kann kündigen.", 4)]}
    assert B.antworte("Fass zusammen", ZEILEN, modell(AUSWAHL, ohne, ohne)).angehaengt == [4]


def test_zahl_ohne_beleg_fliegt_raus():
    falsch = {"saetze": [satz("Die Pauschale ist 1.420 EUR.", 2), satz("Ersatzteile kosten extra, Kündigung bis 30. September 2027.", 3, 4)]}
    erg = B.antworte("Fass zusammen", ZEILEN, modell(AUSWAHL, falsch, falsch))
    assert "1.420" not in erg.text and erg.gestrichen == 1 and ZEILEN[1] in erg.text


def test_nachfrage_findet_nur_offene_zeilen_mit_einschraenkung():
    m = modell(AUSWAHL, {"zeilen": [5, 1]}, {"saetze": []}, {"saetze": []})
    erg = B.antworte("Fass zusammen", ZEILEN, m, nachfrage=True)
    assert erg.nachgefragt == [5] and ZEILEN[4] in erg.text
    assert "[5]" in m.rufe[1] and "[1]" not in m.rufe[1]


def test_erfundene_nummern_werden_verworfen():
    erg = B.antworte("Was kostet das?", ZEILEN, modell({"kernaussagen": [99, True, "2"], "vorbehalte": [{"zeile": 0, "art": "frist"}], "belegt": True}))
    assert erg.text == B.NICHTS


def test_zahlen_vergleichbar():
    assert B.zahlen("§ 4: 1.240,00 EUR bis 30. September 2027") == {"1240", "30", "9", "2027"}
    assert B.zahlen("30.09.2027") == {"30", "9", "2027"}
    assert B.zahlen("CHF 1'240.–") == {"1240"}


def test_nur_der_fehlende_vorbehalt_wird_angehaengt():
    antwort = "Die Pauschale ist 1.240 EUR im Jahr. Ersatzteile sind darin nicht enthalten."
    text, nummern = B.ergaenze(antwort, ZEILEN, [3, 4])
    assert nummern == [4] and text.startswith(antwort) and ZEILEN[3] in text and ZEILEN[2] not in text


def test_vorbehalt_mit_anderer_frist_gilt_als_fehlend():
    assert B.fehlende("Die Kündigung ist bis zum 31. März 2027 schriftlich möglich.", ZEILEN, [4]) == [4]
    assert B.fehlende("Kündigung: schriftlich möglich bis 30.09.2027.\nSonst nichts.", ZEILEN, [4]) == []


def test_datum_trennt_keinen_satz_und_zahlwort_zaehlt_wie_ziffer():
    zeilen = ["Die Unterlagen sind binnen zwei Wochen bis zum 15. April einzureichen."]
    assert B.fehlende("Unterlagen bitte binnen 2 Wochen bis zum 15. April einzureichen.", zeilen, [1]) == []


def test_ohne_antwort_wird_nichts_angehaengt():
    assert B.ergaenze("", ZEILEN, [3, 4]) == ("", [])


def punkt(text, *zeilen):
    return {"text": text, "zeilen": list(zeilen)}


def test_karte_trennt_kern_und_vorbehalte_und_bleibt_bei_einem_versuch():
    fertig = {"kern": [punkt("Pauschale 1.240 EUR im Jahr", 2)], "vorbehalte": [punkt("Ersatzteile extra", 3), punkt("Kündigung bis 30.09.2027", 4)]}
    m = modell(AUSWAHL, fertig)
    erg = B.karte("Fass zusammen", ZEILEN, B.waehle("Fass zusammen", ZEILEN, m), m)
    assert erg.angehaengt == [] and erg.aufrufe == 2
    assert erg.text.index("Kurz-Karte") < erg.text.index("Vorbehalte, Fristen & Bedingungen") and "Außerdem" not in erg.text


def test_karte_haengt_einen_fehlenden_vorbehalt_woertlich_an_und_streicht_falsche_zahlen():
    halb = {"kern": [punkt("Pauschale 1.420 EUR", 2)], "vorbehalte": [punkt("Ersatzteile extra", 3), punkt("Kündigung möglich", 4)]}
    m = modell(AUSWAHL, halb, halb)
    erg = B.karte("Fass zusammen", ZEILEN, B.waehle("Fass zusammen", ZEILEN, m), m)
    assert erg.angehaengt == [4] and erg.gestrichen == 1 and "1.420" not in erg.text and ZEILEN[3] in erg.text


def test_vorbehalte_zuerst_aendert_nur_die_reihenfolge_im_schema():
    assert list(B.schema_auswahl(3)["properties"]) == ["kernaussagen", "vorbehalte", "belegt"]
    assert list(B.schema_auswahl(3, True)["properties"]) == ["vorbehalte", "kernaussagen", "belegt"]


def test_zeilenverweise_und_zahlwoerter_streichen_keinen_richtigen_satz():
    zeilen = ["Wir liefern zwölf Schreibtische.", "Die Lieferzeit beträgt acht Wochen."]
    m = modell({"kernaussagen": [1, 2], "vorbehalte": [], "belegt": True}, {"saetze": [satz("Es kommen 12 Schreibtische [1].", 1), satz("Die Lieferung dauert 8 Wochen [2].", 2)]})
    erg = B.antworte("Fass zusammen", zeilen, m)
    assert erg.text == "Es kommen 12 Schreibtische. Die Lieferung dauert 8 Wochen." and (erg.gestrichen, erg.angehaengt, erg.aufrufe) == (0, [], 2)


def test_fremder_verweis_und_falsches_zahlwort_bleiben_gestrichen():
    zeilen = ["Die Lieferzeit beträgt acht Wochen."]
    falsch = {"saetze": [satz("Die Lieferung dauert zehn Wochen.", 1), satz("Die Lieferung dauert acht Wochen [7].", 1)]}
    erg = B.antworte("Wann kommt es?", zeilen, modell({"kernaussagen": [1], "vorbehalte": [], "belegt": True}, falsch, falsch))
    assert erg.gestrichen == 2 and erg.angehaengt == [1]


def test_frischer_pruefsatz_ist_stimmig():
    d = json.loads((ROOT / "research" / "acceptance" / "pruefstand" / "belege_frisch.json").read_text(encoding="utf-8"))
    zeilen = {x["datei"]: x["zeilen"] for x in d["dokumente"]}
    assert len({a["id"] for a in d["aufgaben"]}) == len(d["aufgaben"]) >= 60
    for a in d["aufgaben"]:
        assert bool(a["pflicht"]) == (a["art"] != "fehlt"), a["id"]
        for p in a["pflicht"]:
            assert p["zeile"] in zeilen[a["datei"]], a["id"]
            assert all(m.casefold() in p["zeile"].casefold() for m in p["merkmale"]), a["id"]


def test_auswertung_leitet_den_ergaenzten_weg_ohne_modell_ab():
    import sys

    sys.path.insert(0, str(ROOT / "tools" / "live"))
    import belegpflicht_messung as M

    satz_ = {"dokumente": [{"datei": "a.pdf", "zeilen": ZEILEN}], "aufgaben": [{"id": "a1", "datei": "a.pdf"}]}
    heute = "Die Pauschale ist 1.240 EUR.\n\nFundstelle (vom Programm bestimmt):\n- a.pdf: „" + ZEILEN[2] + "“"
    antworten = [{"id": "a1", "weg": "heute", "text": heute}, {"id": "a1", "weg": "zwei Schritte", "text": "", "vorbehalte": [[3, "ausschluss"]]}]
    (neu,) = M.ergaenzt(antworten, satz_)
    # Das Zitat im Fundstellenblock zählt nicht als genannt; der Vorbehalt steht vor dem Block.
    assert neu["angehaengt"] == [3] and neu["text"].index("Dazu gehören") < neu["text"].index("Fundstelle")
