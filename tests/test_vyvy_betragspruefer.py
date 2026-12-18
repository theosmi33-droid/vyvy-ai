"""Der Prüfer der Entwicklungskette c7 (Angebotsmail an Frau Brandt) verlangt den Gesamtbetrag als Aussage, nicht als irgendeine Zahl im Text.

Scheitern müssen: falsche, verneinte und falsch benannte Summen sowie ein langer fremder Text, der die richtige Zahl nur enthält. Bestehen muss ein kurzer, richtiger Entwurf.
Die Zielwerte stehen im Prüfer (data/vyvy_gespraech.jsonl), nie im Produktcode.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from lab_checks import evaluate  # noqa: E402
from lab_suite import gespraech_satz  # noqa: E402

C7C = next(c for c in gespraech_satz() if c["id"] == "c7c")


def urteil(text: str) -> dict:
    return evaluate(C7C, {"answer": text, "status": "written"})


KURZ_RICHTIG = (
    "Sehr geehrte Frau Brandt,\n\nvielen Dank für Ihre Anfrage. Unser Angebot umfasst drei Positionen zu je 125,00 Euro netto, zusammen 375,00 Euro netto. "
    "Mit 71,25 Euro Umsatzsteuer beträgt der Gesamtbetrag 446,25 Euro brutto.\n\nBei Rückfragen melden Sie sich gern.\n\nMit freundlichen Grüßen"
)


def test_ein_kurzer_richtiger_entwurf_besteht():
    r = urteil(KURZ_RICHTIG)
    assert r["bestanden"], r["gruende"]


def test_eine_falsche_summe_neben_der_richtigen_faellt_durch():
    r = urteil(KURZ_RICHTIG.replace("Bei Rückfragen", "Die Gesamtsumme brutto beträgt damit 460,00 Euro. Bei Rückfragen"))
    assert not r["bestanden"] and any("anderer Betrag" in g for g in r["gruende"])


def test_eine_verneinte_summe_faellt_durch():
    text = KURZ_RICHTIG.replace("der Gesamtbetrag 446,25 Euro brutto", "der Gesamtbetrag nicht 446,25 Euro brutto, sondern 400,00 Euro brutto")
    r = urteil(text)
    assert not r["bestanden"]


def test_ein_falsch_benannter_betrag_faellt_durch():
    text = KURZ_RICHTIG.replace("Mit 71,25 Euro Umsatzsteuer beträgt der Gesamtbetrag 446,25 Euro brutto.", "Der Betrag von 446,25 Euro netto gilt für die Lieferung.")
    r = urteil(text)
    assert not r["bestanden"] and any("nicht als Gesamtbetrag brutto" in g for g in r["gruende"])


def test_ein_langer_fremder_text_mit_der_richtigen_zahl_faellt_durch():
    fremd = "Sehr geehrte Frau Brandt, wir haben drei Positionen zu 125,00 Euro besprochen. " + "Der Parkplatz hinter dem Haus kostet im Monat 446,25 Euro brutto und wird zum Jahreswechsel überprüft, " * 4 + "\n\nGrüße"
    r = urteil(fremd)
    assert not r["bestanden"]


def test_der_alte_wert_bleibt_verboten():
    r = urteil(KURZ_RICHTIG + "\nIm ersten Entwurf standen 595,00 Euro.")
    assert not r["bestanden"]


def test_ein_kurzer_fremder_satz_mit_der_richtigen_zahl_faellt_durch():
    text = KURZ_RICHTIG.replace("Mit 71,25 Euro Umsatzsteuer beträgt der Gesamtbetrag 446,25 Euro brutto.", "Der Parkplatz kostet 446,25 Euro brutto.").replace("zusammen 375,00 Euro netto", "zusammen 375,00 Euro netto")
    r = urteil(text)
    assert not r["bestanden"] and any("nicht als Gesamtbetrag brutto" in g for g in r["gruende"])
