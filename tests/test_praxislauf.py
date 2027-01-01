"""tools/live/praxislauf.py: die Sätze sind in sich stimmig, und die Bewertung liest die Anzeige richtig. Ohne Modell."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "live"))

import praxislauf as P  # noqa: E402

from vyvy_core import mikro_fundstelle as MF  # noqa: E402

ZEILEN = [{"datei": "Kunden/Angebot.pdf", "ort": {"seite": 1, "zeile": 3}, "text": "Gesamtbetrag: 1.250,00 Euro"},
          {"datei": "Kunden/Vertrag.docx", "ort": {"absatz": 7}, "text": "Kündigung bis zum 31.03.2027: schriftlich."}]


def test_gezeigt_liest_die_anzeige():
    assert P.gezeigt(MF.anzeige(ZEILEN, [1, 2]) + "\n\nZu beachten:\n- Alle 2 Dateien durchsucht.") == [{"datei": z["datei"], "text": z["text"]} for z in ZEILEN]


def test_urteil():
    text = MF.anzeige(ZEILEN, [1])
    f = {"noetig": ["1.250,00 Euro"]}
    assert P.urteil(f, "Kunden/Angebot.pdf", "ok", text) == "richtig"
    assert P.urteil(f, "Kunden/Vertrag.docx", "ok", text) == "anderes gezeigt"
    assert P.urteil(f, None, "ok", text) == "anderes gezeigt"
    assert P.urteil(f, None, "keine", "") == "richtig"
    assert P.urteil(f, "Kunden/Angebot.pdf", "keine", "") == "nichts gezeigt"
    assert P.urteil(f, "Kunden/Angebot.pdf", "zeit", "") == "Zeit oder Fehler"


@pytest.mark.parametrize("name", P.SAETZE)
def test_saetze_sind_stimmig(name):
    """Nur Kennungen in den Meldungen: Der Kontrollsatz soll nicht über ein Testprotokoll gelesen werden."""
    doc = P.satz(name)
    texte = {d["pfad"]: [*d.get("zeilen", []), *[str(x) for r in [(d.get("tabelle") or {}).get("kopf", []), *(d.get("tabelle") or {}).get("zeilen", [])] for x in r]] for d in doc["dokumente"]}
    assert len(texte) == len(doc["dokumente"]), "doppelter Pfad"
    assert not [d["pfad"] for d in doc["dokumente"] if d["format"] not in ("docx", "pdf", "scan", "xlsx")]
    ids = [x["id"] for k in ("fragen", "bitten", "aufgaben") for x in doc[k]]
    assert len(ids) == len(set(ids))
    falsch = [f["id"] for f in doc["fragen"] if (f["datei"] is None) != (not f["noetig"]) or (f["datei"] is not None and not (f["datei"] in texte and all(any(n in z for z in texte[f["datei"]]) for n in f["noetig"])))]
    assert not falsch
    assert not [b["id"] for b in doc["bitten"] if b.get("datei") and b["datei"] not in texte]


def test_massstab_zeigt_jede_antwort_mit_soll_und_hinweisen():
    doc = P.satz("massstab")
    assert not doc["fragen"] and not doc["bitten"] and len(doc["aufgaben"]) == 36
    assert all(a["soll"] or a["art"] in ("nicht beantwortbar",) for a in doc["aufgaben"])
    assert P.soll_da(["2.332,40"], "Überweisung: 2332,40 Euro.") and not P.soll_da(["2.332,40"], "2.332,00 Euro")
    assert P.soll_da(["1.999,85"], "Gesamt 1'999,85 CHF")
    antwort = {**doc["aufgaben"][0], "status": "answered", "s": 1.0, "text": "Ihr zahlt 2.332,40 Euro.\nZweite Zeile.", "hinweise": ["Die Formel hat die KI gewählt."]}
    text = P.volltext([antwort])
    assert "Zweite Zeile." in text and "Hinweis: Die Formel hat die KI gewählt." in text and "Soll wörtlich da" in text


def test_unterlagen_werden_geschrieben(tmp_path):
    zeilen, tabelle = ["Angebot Nr. 4711", "Gültig bis zum 31.03.2027."], {"kopf": ["Pos", "Preis"], "zeilen": [["Farbe", "12,50"]]}
    doc = {"dokumente": [{"pfad": f"A/{a}", "format": a, "zeilen": zeilen, "tabelle": tabelle} for a in ("docx", "pdf", "scan", "xlsx")]}
    namen = P.schreibe(doc, tmp_path)
    assert namen == {"A/docx": "A/docx.docx", "A/pdf": "A/pdf.pdf", "A/scan": "A/scan.pdf", "A/xlsx": "A/xlsx.xlsx"}
    assert all((tmp_path / n).stat().st_size for n in namen.values())


def test_im_dienst_kein_hinweis_auf_eine_websuche():
    from vyvy_core import dienst, kern

    assert dienst._NETZHINWEIS in Path(kern.__file__).read_text(encoding="utf-8")  # ändert der Kern den Satz, fällt das hier auf
    assert dienst.ohne_netzhinweis("Gefunden habe ich:\n- 19.01.2027" + dienst._NETZHINWEIS) == "Gefunden habe ich:\n- 19.01.2027"


def test_entwurfssaetze_zeigen_jeden_text_mit_kennzeichnung():
    a, b = P.satz("entwuerfe"), P.satz("entwuerfe2")
    c = P.satz("entwuerfe3")
    assert (len(a["aufgaben"]), len(b["aufgaben"]), len(c["aufgaben"])) == (32, 24, 24)
    assert len({x["bitte"] for s in (a, b, c) for x in s["aufgaben"]}) == 80
    antwort = {**a["aufgaben"][0], "status": "answered", "s": 1.0, "text": "Guten Tag Frau Weber,\nletzte Zeile.", "hinweise": []}
    assert "letzte Zeile." in P.volltext([{**antwort, "entwurf": True}]) and "als Entwurf gekennzeichnet" in P.volltext([{**antwort, "entwurf": True}])
    assert "NICHT als Entwurf gekennzeichnet" in P.volltext([{**antwort, "entwurf": False}])
