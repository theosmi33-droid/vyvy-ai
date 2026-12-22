"""Schweizer QR-Rechnung auf der Faktenkarte (vyvy_core/qrrechnung.py): Angaben aus dem Zahlteil als Text, Prüfziffern und Widersprüche zum Rechnungstext. Der QR-Code selbst wird nicht gelesen, und die Karte
sagt das. Nachweisstand: selbst gebaute PDFs mit dem Text eines Zahlteils; Beispielnummern aus den Schweizer Zahlungsstandards."""

import pytest

from tests.test_vyvy_bueroweg_qr import NORMALE_IBAN, QR_IBAN, QR_IBAN_FALSCH, REF, REF_FALSCH
from tests.test_vyvy_faktenkarte import felder, lege, pdf
from tests.test_vyvy_rechnungsdetails import gut, offen
from vyvy_core import faktenkarte as F
from vyvy_core import qrrechnung as Q

SCOR = "RF18 5390 0754 7034"
KOPF = ("Muster Bau AG", "CHE-116.281.710 MWST", "Rechnungsnummer: 2026-117", "Rechnungsdatum: 05.12.2026", "Nettobetrag CHF 1'803.65", "MWST 8,1 % CHF 146.10", "Gesamtbetrag CHF 1'949.75")


def zahlteil(iban: str = QR_IBAN, referenz: str | None = REF, betrag: str = "1 949.75", waehrung: str = "CHF", name: str = "Muster Bau AG") -> list[str]:
    block = ["Konto / Zahlbar an", iban, name, "Bahnhofstrasse 1", "8001 Zürich", *(["Referenz", referenz] if referenz else [])]
    return ["Empfangsschein", *block, "Währung Betrag", f"{waehrung} {betrag}", "Annahmestelle", "Zahlteil", "Währung Betrag", f"{waehrung} {betrag}", *block]


def karte(tmp_path, *zeilen: str) -> dict:
    return F.karte(lege(tmp_path, "q.pdf", pdf(*zeilen)))


def test_die_angaben_des_zahlteils_stehen_auf_der_karte(tmp_path):
    k = karte(tmp_path, *KOPF, *zahlteil())
    f = felder(k)
    assert (f["Konto im Zahlteil (QR-IBAN)"], f["Referenz"], f["Betrag im Zahlteil"], f["Zahlungsempfänger"]) == (QR_IBAN, REF, "1.949,75 CHF", "Muster Bau AG")
    assert offen(k) == [] and any("QR-Referenz" in t and "Prüfziffer stimmt" in t for t in gut(k)) and "Betrag im Zahlteil gleich Rechnungsbetrag" in gut(k)
    assert any("QR-Code" in h and "nicht gelesen" in h for h in k["hinweise"])


def test_eine_rf_referenz_zur_gewoehnlichen_iban(tmp_path):
    k = karte(tmp_path, *KOPF, *zahlteil(NORMALE_IBAN, SCOR))
    assert felder(k)["Konto im Zahlteil (IBAN)"] == NORMALE_IBAN and felder(k)["Referenz"] == SCOR and offen(k) == []
    k = karte(tmp_path, *KOPF, *zahlteil(NORMALE_IBAN, "RF19 5390 0754 7034"))
    assert len(offen(k)) == 1 and "RF19 5390 0754 7034" in offen(k)[0] and "Prüfziffer" in offen(k)[0]


@pytest.mark.parametrize("iban,referenz,wort", [(QR_IBAN_FALSCH, REF, "IBAN"), (QR_IBAN, REF_FALSCH, "QR-Referenz"), (NORMALE_IBAN, REF, "gewöhnlichen IBAN")])
def test_falsche_pruefziffern_und_unpassende_paare_sind_offen(tmp_path, iban, referenz, wort):
    assert any(wort in t for t in offen(karte(tmp_path, *KOPF, *zahlteil(iban, referenz))))


def test_ein_anderer_betrag_im_zahlteil_wird_mit_dem_unterschied_genannt(tmp_path):
    k = karte(tmp_path, *KOPF, *zahlteil(betrag="1 984.75"))
    assert any("1.984,75 CHF" in t and "1.949,75" in t and "35,00" in t for t in offen(k))


def test_rundung_auf_fuenf_rappen_anzahlung_und_mehrere_zahlteile_sind_kein_widerspruch(tmp_path):
    rund = (*KOPF[:4], "Nettobetrag CHF 1'803.63", "MWST 8,1 % CHF 146.10", "Gesamtbetrag CHF 1'949.73")
    assert offen(karte(tmp_path, *rund, *zahlteil())) == []
    assert len(offen(karte(tmp_path, *[z.replace("CHF", "EUR") for z in rund], *zahlteil(waehrung="EUR")))) == 1, "in Euro wird nicht auf fünf Rappen gerundet"
    assert offen(karte(tmp_path, *KOPF, "abzüglich Anzahlung CHF 949.75", *zahlteil(betrag="1 000.00"))) == []
    k = karte(tmp_path, *KOPF, *zahlteil(betrag="974.90"), *zahlteil(betrag="974.85"))
    assert offen(k) == [] and "Betrag im Zahlteil" not in felder(k)


def test_das_wort_empfangsschein_im_satz_und_ein_zahlteil_vor_dem_text_kosten_keine_angaben(tmp_path):
    f = felder(karte(tmp_path, "Bitte nutzen Sie den beiliegenden Empfangsschein.", *KOPF, f"IBAN {QR_IBAN}"))
    assert f["Rechnungsnummer"] == "2026-117" and f["Brutto"] == "1.949,75" and "Zahlungsempfänger" not in f
    k = karte(tmp_path, *zahlteil(betrag="1 000.00"), *KOPF)
    assert felder(k)["Rechnungsnummer"] == "2026-117" and offen(k) == [], "steht der Zahlteil vorn, bleibt der Vergleich weg"


def test_der_betrag_wird_auch_mit_skonto_im_text_bestaetigt(tmp_path):
    k = karte(tmp_path, *KOPF, "Skonto 2 % innerhalb von 10 Tagen", *zahlteil())
    assert "Betrag im Zahlteil gleich Rechnungsbetrag" in gut(k) and offen(k) == []


def test_eine_andere_iban_derselben_art_im_text_ist_ein_widerspruch_eine_qr_iban_daneben_nicht(tmp_path):
    andere = "CH56 0483 5012 3456 7800 9"
    k = karte(tmp_path, *KOPF, f"IBAN {andere}", *zahlteil(NORMALE_IBAN, None))
    assert any("andere IBAN" in t and andere.replace(" ", "") in t for t in offen(k))
    assert offen(karte(tmp_path, *KOPF, f"IBAN {andere}", *zahlteil())) == [], "gewöhnliche IBAN und QR-IBAN desselben Kontos sind verschieden"


def test_ein_leerer_betrag_und_ein_brief_ergeben_keine_angabe(tmp_path):
    k = karte(tmp_path, *KOPF, *[z for z in zahlteil() if "949.75" not in z])
    assert "Betrag im Zahlteil" not in felder(k) and offen(k) == []
    assert Q.lies(["Sehr geehrte Damen und Herren, bitte überweisen Sie auf " + QR_IBAN]) is None


@pytest.mark.parametrize("kopf,konto,geld", [("Section paiement", "Compte / Payable à", "Monnaie Montant"), ("Sezione pagamento", "Conto / Pagabile a", "Valuta Importo"), ("Payment part", "Account / Payable to", "Currency Amount")])
def test_die_anderen_landessprachen(kopf, konto, geld):
    z = Q.lies(["\n".join(["Récépissé", kopf, geld, "CHF 1 949.75", konto, QR_IBAN, "Muster Bau AG", REF])])
    assert z is not None and (z.betrag is not None and str(z.betrag) == "1949.75") and z.empfaenger == "Muster Bau AG" and z.waehrung == "CHF"


def test_der_mwst_satz_wird_am_rechnungsdatum_gemessen(tmp_path):
    assert any("8,1 %" in t and "Schweiz" in t for t in gut(karte(tmp_path, *KOPF)))
    alt = [z.replace("8,1 %", "7,7 %") for z in KOPF]
    assert any("7,7 %" in t and "31.12.2023" in t for t in offen(karte(tmp_path, *alt)))
