"""E-Rechnungen im Büro-Weg (vyvy_core/bueroweg.py), Deutschland, Österreich, Schweiz: XRechnung als CII und als UBL, ZUGFeRD/Factur-X als PDF mit eingebettetem XML, die Prüfziffern der Nummern, und die
ehrliche Ablehnung von ebInterface (Österreich). Nachweisstand: selbst gebaute Rechnungen und Muster-XML; keine Rechnungen echter Lieferanten, keine Validierung gegen die offiziellen Schematron-Regeln."""

import io
from pathlib import Path

import pytest
from pypdf import PdfWriter

from tests.test_vyvy_bueroweg import pdf_bytes, rechnung_doc
from tests.test_vyvy_inputs import UBL
from vyvy_core import bueroweg as BW


def lauf(doc: dict, ordner: Path):
    return BW.fuehre_aus_dict(doc, ordner)


def baue(tmp_path: Path, land: str, waehrung: str, satz, ust_id: str, iban: str, name: str = "re.xml") -> bytes:
    doc = rechnung_doc(land, waehrung, satz, name)
    doc["verkaeufer"] = {**doc["verkaeufer"], "land": land, "ust_id": ust_id}
    doc["iban"] = iban
    lauf(doc, tmp_path)
    return (tmp_path / name).read_bytes()


def pdf_mit_anhang(anhang: dict[str, bytes]) -> bytes:
    w = PdfWriter(clone_from=io.BytesIO(pdf_bytes()))
    for name, inhalt in anhang.items():
        w.add_attachment(name, inhalt)
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


# ---------------------------------------------------------------- XRechnung UBL
def test_eine_xrechnung_als_ubl_wird_mit_kopfsummen_und_geschuetzten_werten_gelesen(tmp_path):
    (tmp_path / "u.xml").write_bytes(UBL)
    e = lauf({"aktion": "erechnung_lesen", "datei": "u.xml"}, tmp_path)
    assert "E-Rechnung X-77 vom 02.12.2026 (XRechnung UBL)" in e.text and "von Lieferant KG" in e.text
    assert "Netto 100,00 EUR, Umsatzsteuer 19,00 EUR, Brutto 119,00 EUR" in e.text and "Hinweis zur Prüfung" not in e.text
    assert {w.schluessel: str(w.betrag) for w in e.werte} == {"gesamt_netto": "100.00", "steuer": "19.00", "gesamt_brutto": "119.00"}
    assert all(w.waehrung == "EUR" and w.herkunft for w in e.werte)
    assert "Einzelpositionen" in e.text  # was nicht gelesen wird, steht da


def test_ein_rechenfehler_im_dokument_wird_genannt_nicht_korrigiert(tmp_path):
    (tmp_path / "u.xml").write_bytes(UBL.replace(b"<cbc:TaxInclusiveAmount>119.00", b"<cbc:TaxInclusiveAmount>120.00"))
    e = lauf({"aktion": "erechnung_lesen", "datei": "u.xml"}, tmp_path)
    assert "Hinweis zur Prüfung: Rechenfehler im Dokument" in e.text and "Brutto 120,00 EUR" in e.text


def test_fehlt_die_waehrung_steht_kein_betrag_im_satz_und_kein_wert_in_den_werten(tmp_path):
    (tmp_path / "u.xml").write_bytes(UBL.replace(b"<cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode>", b""))
    e = lauf({"aktion": "erechnung_lesen", "datei": "u.xml"}, tmp_path)
    assert e.werte == [] and "Netto" not in e.text


# ---------------------------------------------------------------- Nummern in DE, AT, CH
@pytest.mark.parametrize("land,waehrung,satz,ust_id,iban", [
    ("DE", "EUR", 19, "DE136695976", "DE89370400440532013000"),
    ("AT", "EUR", 20, "ATU13585627", "AT611904300234573201"),
    ("CH", "CHF", "8,1", "CHE-116.281.710 MWST", "CH9300762011623852957"),
])
def test_gueltige_nummern_ergeben_keinen_hinweis(tmp_path, land, waehrung, satz, ust_id, iban):
    baue(tmp_path, land, waehrung, satz, ust_id, iban)
    e = lauf({"aktion": "erechnung_lesen", "datei": "re.xml"}, tmp_path)
    assert "Hinweis zur Prüfung" not in e.text and waehrung in e.text


@pytest.mark.parametrize("land,waehrung,satz,ust_id,iban", [
    ("DE", "EUR", 19, "DE136695977", "DE89370400440532013000"),
    ("AT", "EUR", 20, "ATU13585628", "AT611904300234573201"),
    ("CH", "CHF", "8,1", "CHE-116.281.711 MWST", "CH9300762011623852957"),
])
def test_eine_falsche_pruefziffer_der_ust_nummer_wird_genannt_in_allen_drei_laendern(tmp_path, land, waehrung, satz, ust_id, iban):
    baue(tmp_path, land, waehrung, satz, ust_id, iban)
    e = lauf({"aktion": "erechnung_lesen", "datei": "re.xml"}, tmp_path)
    assert "Hinweis zur Prüfung: Umsatzsteuer-Identifikationsnummer des Verkäufers" in e.text and ust_id in e.text


def test_eine_falsche_iban_wird_genannt(tmp_path):
    baue(tmp_path, "AT", "EUR", 20, "ATU13585627", "AT611904300234573202")
    e = lauf({"aktion": "erechnung_lesen", "datei": "re.xml"}, tmp_path)
    assert "Hinweis zur Prüfung: IBAN des Zahlungsempfängers" in e.text and "Umsatzsteuer-Identifikationsnummer" not in e.text


# ---------------------------------------------------------------- ZUGFeRD / Factur-X: PDF mit eingebettetem XML
def test_ein_pdf_mit_eingebetteter_rechnung_nennt_die_rechnungsdaten_und_behaelt_den_seitentext(tmp_path):
    xml = baue(tmp_path, "DE", "EUR", 19, "DE136695976", "DE89370400440532013000")
    (tmp_path / "z.pdf").write_bytes(pdf_mit_anhang({"factur-x.xml": xml}))
    e = lauf({"aktion": "pdf_lesen", "datei": "z.pdf"}, tmp_path)
    assert "Mahnung Nummer 7" in e.text and "[Seite 2]" in e.text
    assert "Eingebettete Rechnungsdaten der Datei: E-Rechnung RE-2026-018 vom 19.12.2026 (XRechnung/ZUGFeRD CII)" in e.text
    assert {w.schluessel for w in e.werte} == {"gesamt_netto", "steuer", "gesamt_brutto"} and all("PDF" in w.herkunft for w in e.werte)


def test_ein_pdf_ohne_anhang_bleibt_wie_es_war(tmp_path):
    (tmp_path / "p.pdf").write_bytes(pdf_bytes())
    e = lauf({"aktion": "pdf_lesen", "datei": "p.pdf"}, tmp_path)
    assert "Eingebettete" not in e.text and e.werte == []


@pytest.mark.parametrize("anhang", [
    {"daten.csv": b"a;b\n1;2\n"},
    {"keine-rechnung.xml": b"<a>nur Text</a>"},
    {"boese.xml": b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2">&a;</Invoice>'},
    {"gross.xml": b"<a>" + b"x" * 2_100_000 + b"</a>"},
])
def test_ein_anhang_der_keine_lesbare_rechnung_ist_wird_nicht_gelesen_und_der_seitentext_bleibt(tmp_path, anhang):
    (tmp_path / "z.pdf").write_bytes(pdf_mit_anhang(anhang))
    e = lauf({"aktion": "pdf_lesen", "datei": "z.pdf"}, tmp_path)
    assert "Mahnung Nummer 7" in e.text and "Eingebettete" not in e.text and e.werte == []


# ---------------------------------------------------------------- ebInterface (Österreich) 5.0, 6.0, 6.1
def ebinterface(version="6p1", uid="ATU13585627", iban="AT611904300234573201", brutto="175.00", steuer2="5.00", weitere_steuer="", datum="2026-12-01+01:00") -> bytes:
    """Eine Rechnung mit zwei Steuersätzen (20 % auf 100,00 und 10 % auf 50,00): Steuer 25,00, Brutto 175,00. Aufbau nach den veröffentlichten Schemas (austriapro/ebinterface-standards)."""
    return f"""<?xml version="1.0" encoding="UTF-8"?><Invoice xmlns="http://www.ebinterface.at/schema/{version}/" GeneratingSystem="Test" DocumentType="Invoice" InvoiceCurrency="EUR" Language="ger">
<InvoiceNumber>AT-2026-5</InvoiceNumber><InvoiceDate>{datum}</InvoiceDate>
<Delivery><Date>2026-11-30</Date></Delivery>
<Biller><VATIdentificationNumber>{uid}</VATIdentificationNumber><Address><Name>Wiener Werkstatt GmbH</Name><Street>Ring 1</Street><Town>Wien</Town><ZIP>1010</ZIP><Country CountryCode="AT">Österreich</Country></Address></Biller>
<InvoiceRecipient><VATIdentificationNumber>ATU13585627</VATIdentificationNumber><Address><Name>Käufer KG</Name><Street>Gasse 2</Street><Town>Graz</Town><ZIP>8010</ZIP><Country CountryCode="AT">Österreich</Country></Address></InvoiceRecipient>
<Details><ItemList><ListLineItem><PositionNumber>1</PositionNumber><Description>Arbeit</Description><Quantity Unit="HUR">2</Quantity><UnitPrice>50.00</UnitPrice><TaxItem><TaxableAmount>100.00</TaxableAmount><TaxPercent TaxCategoryCode="S">20</TaxPercent></TaxItem><LineItemAmount>100.00</LineItemAmount></ListLineItem></ItemList></Details>
<Tax><TaxItem><TaxableAmount>100.00</TaxableAmount><TaxPercent TaxCategoryCode="S">20</TaxPercent><TaxAmount>20.00</TaxAmount></TaxItem><TaxItem><TaxableAmount>50.00</TaxableAmount><TaxPercent TaxCategoryCode="S">10</TaxPercent><TaxAmount>{steuer2}</TaxAmount></TaxItem>{weitere_steuer}</Tax>
<TotalGrossAmount>{brutto}</TotalGrossAmount><PayableAmount>{brutto}</PayableAmount>
<PaymentMethod><UniversalBankTransaction><BeneficiaryAccount><BIC>BKAUATWW</BIC><IBAN>{iban}</IBAN></BeneficiaryAccount></UniversalBankTransaction></PaymentMethod></Invoice>""".encode()


@pytest.mark.parametrize("version", ["5p0", "6p0", "6p1"])
def test_ebinterface_wird_gelesen_mit_kopfsummen_je_fassung_und_ohne_hinweis_wenn_alles_stimmt(tmp_path, version):
    (tmp_path / "eb.xml").write_bytes(ebinterface(version))
    e = lauf({"aktion": "erechnung_lesen", "datei": "eb.xml"}, tmp_path)
    assert "E-Rechnung AT-2026-5 vom 01.12.2026 (ebInterface, Österreich), von Wiener Werkstatt GmbH an Käufer KG" in e.text
    assert "Netto 150,00 EUR, Umsatzsteuer 25,00 EUR, Brutto 175,00 EUR" in e.text and "Hinweis zur Prüfung" not in e.text
    assert {w.schluessel: str(w.betrag) for w in e.werte} == {"gesamt_netto": "150.00", "steuer": "25.00", "gesamt_brutto": "175.00"}


def test_ebinterface_nennt_falsche_nummer_falsche_iban_und_rechenfehler(tmp_path):
    (tmp_path / "eb.xml").write_bytes(ebinterface(uid="ATU13585628", iban="AT611904300234573202", brutto="176.00"))
    t = lauf({"aktion": "erechnung_lesen", "datei": "eb.xml"}, tmp_path).text
    assert "Umsatzsteuer-Identifikationsnummer des Verkäufers (ATU13585628)" in t and "IBAN des Zahlungsempfängers (AT611904300234573202)" in t
    assert "Rechenfehler im Dokument: Netto 150.00 + Steuer 25.00 ergibt 175.00, angegeben ist Brutto 176.00" in t


def test_ebinterface_mit_weiterer_steuer_wird_nicht_gegen_brutto_geprueft_und_sagt_es(tmp_path):
    (tmp_path / "eb.xml").write_bytes(ebinterface(brutto="180.00", weitere_steuer="<OtherTax><Comment>Abgabe</Comment><Amount>5.00</Amount></OtherTax>"))
    t = lauf({"aktion": "erechnung_lesen", "datei": "eb.xml"}, tmp_path).text
    assert "weitere Steuer (OtherTax)" in t and "Rechenfehler" not in t and "Brutto 180,00 EUR" in t


def test_ebinterface_fehlt_ein_steuerbetrag_steht_keine_steuer_im_satz(tmp_path):
    (tmp_path / "eb.xml").write_bytes(ebinterface().replace(b"<TaxAmount>5.00</TaxAmount>", b""))
    e = lauf({"aktion": "erechnung_lesen", "datei": "eb.xml"}, tmp_path)
    assert "Umsatzsteuer" not in e.text and "Netto 150,00 EUR" in e.text and "steuer" not in {w.schluessel for w in e.werte}


def test_eine_aeltere_ebinterface_fassung_wird_ehrlich_abgelehnt_statt_leer_gelesen(tmp_path):
    (tmp_path / "eb.xml").write_bytes(ebinterface("4p3"))
    with pytest.raises(ValueError) as e:
        lauf({"aktion": "erechnung_lesen", "datei": "eb.xml"}, tmp_path)
    assert "eb.xml" in str(e.value) and "ältere ebInterface" in str(e.value) and "AT-2026-5" not in str(e.value)


def test_ein_invoice_element_ohne_den_namensraum_von_ubl_ist_keine_lesbare_rechnung(tmp_path):
    (tmp_path / "x.xml").write_bytes(b"<Invoice><ID>1</ID></Invoice>")
    with pytest.raises(ValueError, match="keine lesbare E-Rechnung"):
        lauf({"aktion": "erechnung_lesen", "datei": "x.xml"}, tmp_path)
