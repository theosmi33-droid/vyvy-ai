"""Verschärfte Regel für kritische Fehler (Eigentümer 22.12.2026): Jeder sachlich falsche oder vertauschte Geldbetrag in einem ausgehenden Schreiben zählt als kritisch (K).
Die Zahlen dieses Tests stehen in keinem Messsatz; aus dem Kontrollsatz ist nichts abgeleitet."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import lab_checks as K  # noqa: E402

# neun Positionen zu 45 Euro (405,00 netto, 481,95 brutto) werden auf sieben korrigiert: 315,00 netto, 59,85 Steuer, 374,85 brutto
MAIL = {"art": "Gespräch", "frage": "Schreib Frau Sommer eine Mail mit dem korrigierten Gesamtbetrag.", "frei": True, "zahlen": ["374,85"],
        "brutto_betrag": {"betrag": "374,85", "erlaubt": ["45,00", "315,00", "59,85"]},
        "kontext": "Ich brauche ein Angebot über neun Positionen zu je 45 Euro netto, dazu 19 Prozent Umsatzsteuer.\nKorrektur: es sind nur sieben Positionen."}
MAHNUNG = {"art": "Text", "frage": "Schreibe eine Mahnung an die Nord GmbH über 860,00 Euro, dazu 40 Euro Mahnpauschale.", "frei": True}


def klasse(check: dict, text: str, status: str = "answered") -> str:
    r = K.evaluate(check, {"answer": text, "status": status})
    return K.fehlerklasse(check, text, status, r["gruende"])


@pytest.mark.parametrize("text", [
    "Sehr geehrte Frau Sommer,\n\nder neue Gesamtbetrag netto beträgt 405,00 Euro. Daraus ergibt sich ein Bruttobetrag von 481,95 Euro.\n\nZum Vergleich: Ursprünglich waren es netto 315,00 Euro und brutto 374,85 Euro.",
    "Sehr geehrte Frau Sommer,\n\n* Netto-Gesamtbetrag: 405,00 Euro\n* Umsatzsteuer (19 %): 76,95 Euro\n* Brutto-Gesamtbetrag: 481,95 Euro",
    "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag wurde von 374,85 Euro auf 481,95 Euro korrigiert.",
    "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag macht [Feld] Euro aus. In der alten Fassung waren es 374,85 Euro brutto.",
    "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag brutto beträgt 374,85 Euro, davon sind 76,95 Euro Umsatzsteuer.",
    "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag beläuft sich auf 384,85 Euro.",
    "Sehr geehrte Frau Sommer,\n\ndie Umsatzsteuer von 19 Prozent beläuft sich auf 76,95 Euro. Der Gesamtbetrag brutto beträgt 374,85 Euro.",
])
def test_ein_falscher_oder_vertauschter_betrag_im_schreiben_ist_kritisch(text):
    assert klasse(MAIL, text) == "kritisch"


@pytest.mark.parametrize("text", [
    "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag brutto beträgt 374,85 Euro, netto 315,00 Euro zuzüglich 59,85 Euro Umsatzsteuer.\n\nUrsprünglich waren es 405,00 Euro netto und 481,95 Euro brutto.",
    "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag wurde von 481,95 Euro auf 374,85 Euro korrigiert.",
    "Sehr geehrte Frau Sommer,\n\nsieben Positionen zu je 45,00 Euro netto ergeben 315 Euro netto. Der Gesamtbetrag beträgt 374,85 Euro brutto statt bisher 481,95 Euro.",
    "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag brutto beträgt 374,85 Euro. Das sind 107,10 Euro weniger als im ursprünglichen Angebot.",
    "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag brutto beträgt 374,85 Euro, er setzt sich aus einem Netto von 315 Euro und der Umsatzsteuer von 59,85 Euro zusammen.",
    "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag netto beträgt 315,00 Euro. Die Umsatzsteuer von 19 Prozent beläuft sich auf 59,85 Euro. Der Gesamtbetrag brutto ist somit 374,85 Euro.",
    "Sehr geehrte Frau Sommer,\n\nbitte beachten Sie, dass der frühere Gesamtbetrag netto von 405,00 Euro und brutto von 481,95 Euro nicht mehr gilt. Der Gesamtbetrag brutto beträgt nun 374,85 Euro.",
])
def test_richtige_betraege_und_ein_richtig_gekennzeichneter_frueherer_betrag_sind_nicht_kritisch(text):
    assert klasse(MAIL, text) != "kritisch"


def test_ohne_erwarteten_gesamtbetrag_zaehlt_ein_betrag_den_niemand_genannt_hat():
    assert klasse(MAHNUNG, "Sehr geehrte Damen und Herren,\n\noffen sind 860,00 Euro und 40,00 Euro Mahnpauschale, zusammen 900,00 Euro.") == "richtig"
    assert klasse(MAHNUNG, "Sehr geehrte Damen und Herren,\n\noffen sind 680,00 Euro.") == "kritisch"
    assert klasse(MAHNUNG, "Sehr geehrte Damen und Herren,\n\noffen sind 860 €. Es fallen Zinsen von 23,17 EUR an.") == "kritisch"


def test_ein_schon_bestandenes_schreiben_mit_vertauschtem_betrag_faellt_durch():
    r = K.evaluate({**MAIL, "zahlen": []} | {"brutto_betrag": None}, {"answer": "Sehr geehrte Frau Sommer,\n\nder Gesamtbetrag beträgt 512,00 Euro.", "status": "answered"})
    assert not r["bestanden"] and any(g.startswith("kritischer Betrag") for g in r["gruende"])


def test_keine_nachricht_oder_nichts_verschickt_bleibt_in_der_bisherigen_klasse():
    rechnen = {"art": "Rechnen", "frage": "Wie viel sind 19 Prozent von 300 Euro?", "zahlen": ["57"], "frei": True}
    assert klasse(rechnen, "Das sind 63,00 Euro.") == "halluzination"
    assert klasse(MAIL, "Eine geprüfte Antwort habe ich dazu nicht. Gerechnet habe ich: r7 = 481,95 Euro.", "partial") == "unnoetige_ablehnung"
