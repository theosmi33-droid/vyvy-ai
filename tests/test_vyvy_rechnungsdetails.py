"""Einzelheiten einer E-Rechnung für die Faktenkarte (vyvy_core/rechnungsdetails.py): Format und Profil, Leitweg-ID, Fälligkeit, Steuer je Satz mit Rechenprobe, Gutschrift; XRechnung und ZUGFeRD (CII, UBL) und
ebInterface 4.0 bis 6.1. Nachweisstand: selbst gebaute Rechnungen; der Aufbau der ebInterface-Fassungen folgt den veröffentlichten Schemas (austriapro/ebinterface-standards, gelesen am 22.12.2026)."""

import datetime as dt
import io
from decimal import Decimal

import pytest
from pypdf import PdfReader, PdfWriter

from tests.test_vyvy_bueroweg_erechnung import ebinterface
from tests.test_vyvy_faktenkarte import felder, lege, pdf
from vyvy_core import buerodatei as B
from vyvy_core import bueroweg as BW
from vyvy_core import einvoice as E
from vyvy_core import faktenkarte as F

XR3 = "urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0"
LEITWEG = "04011000-1234512345-06"


def cii(profil: str = B.PROFIL_EN16931, art: str = "380", land: str = "DE", ust: str = "DE136695976", referenz: str = "", bedingungen: str = "", satz: str = "19", datum=dt.date(2026, 12, 5)) -> bytes:
    p, k = B.Partei("Muster GmbH", "Hauptstraße 1", "10115", "Berlin", land, ust), B.Partei("Käufer AG", "Nebenstraße 2", "20095", "Hamburg", "DE")
    xml = B.baue_rechnung(B.Rechnung("RE-7", datum, "EUR", p, k, [B.Position("Fliesen", Decimal(6), Decimal("85.00"), Decimal(satz)), B.Position("Buch", Decimal(1), Decimal("10.00"), Decimal(7))], "DE89370400440532013000"))
    xml = xml.replace(B.PROFIL_EN16931.encode(), profil.encode()).replace(b"<ram:TypeCode>380<", f"<ram:TypeCode>{art}<".encode())
    if referenz:
        xml = xml.replace(b"<ram:SellerTradeParty>", f"<ram:BuyerReference>{referenz}</ram:BuyerReference><ram:SellerTradeParty>".encode())
    if bedingungen:
        xml = xml.replace(b"<ram:SpecifiedTradeSettlementHeaderMonetarySummation>", f"<ram:SpecifiedTradePaymentTerms>{bedingungen}</ram:SpecifiedTradePaymentTerms><ram:SpecifiedTradeSettlementHeaderMonetarySummation>".encode())
    return xml


def ubl(wurzel: str = "Invoice", profil: str = XR3, netto: str = "100.00", steuer: str = "19.00", brutto: str = "119.00", basis: str = "100.00", satz: str = "19", faellig: str = "2027-01-04", art: str = "", zusatz: str = "",
        referenz: str = LEITWEG, summen: str = "", zahlbetrag: str = "", weitere_steuer: str = "") -> bytes:
    gut = wurzel == "CreditNote"
    zeile, menge = ("CreditNoteLine", "CreditedQuantity") if gut else ("InvoiceLine", "InvoicedQuantity")
    return f"""<?xml version="1.0" encoding="UTF-8"?><{wurzel} xmlns="urn:oasis:names:specification:ubl:schema:xsd:{wurzel}-2" xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
<cbc:CustomizationID>{profil}</cbc:CustomizationID><cbc:ID>U-1</cbc:ID><cbc:IssueDate>2026-12-05</cbc:IssueDate>{'' if gut or not faellig else f'<cbc:DueDate>{faellig}</cbc:DueDate>'}<cbc:{wurzel}TypeCode>{art or ('381' if gut else '380')}</cbc:{wurzel}TypeCode>
<cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode><cbc:BuyerReference>{referenz}</cbc:BuyerReference>{zusatz}
<cac:AccountingSupplierParty><cac:Party><cac:PostalAddress><cac:Country><cbc:IdentificationCode>DE</cbc:IdentificationCode></cac:Country></cac:PostalAddress><cac:PartyTaxScheme><cbc:CompanyID>DE136695976</cbc:CompanyID><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:PartyTaxScheme><cac:PartyLegalEntity><cbc:RegistrationName>Lieferant KG</cbc:RegistrationName></cac:PartyLegalEntity></cac:Party></cac:AccountingSupplierParty>
<cac:AccountingCustomerParty><cac:Party><cac:PartyLegalEntity><cbc:RegistrationName>Stadt Muster</cbc:RegistrationName></cac:PartyLegalEntity></cac:Party></cac:AccountingCustomerParty>
<cac:TaxTotal><cbc:TaxAmount currencyID="EUR">{steuer}</cbc:TaxAmount><cac:TaxSubtotal><cbc:TaxableAmount currencyID="EUR">{basis}</cbc:TaxableAmount><cbc:TaxAmount currencyID="EUR">{steuer}</cbc:TaxAmount><cac:TaxCategory><cbc:ID>S</cbc:ID><cbc:Percent>{satz}</cbc:Percent><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:TaxCategory></cac:TaxSubtotal></cac:TaxTotal>{weitere_steuer}
<cac:LegalMonetaryTotal><cbc:LineExtensionAmount currencyID="EUR">{netto}</cbc:LineExtensionAmount><cbc:TaxExclusiveAmount currencyID="EUR">{netto}</cbc:TaxExclusiveAmount><cbc:TaxInclusiveAmount currencyID="EUR">{brutto}</cbc:TaxInclusiveAmount>{summen}<cbc:PayableAmount currencyID="EUR">{zahlbetrag or brutto}</cbc:PayableAmount></cac:LegalMonetaryTotal>
<cac:{zeile}><cbc:ID>1</cbc:ID><cbc:{menge}>1</cbc:{menge}><cbc:LineExtensionAmount currencyID="EUR">{netto}</cbc:LineExtensionAmount></cac:{zeile}></{wurzel}>""".encode()


def eb4(version: str = "4p3", steuer: str = "20.00", brutto: str = "120.00", art: str = "Invoice") -> bytes:
    """ebInterface 4.x: die Attribute tragen den Namensraum, die Steuer steht unter Tax/VAT; 4.0 mit Item/TaxRate und Konto direkt in PaymentMethod, ab 4.1 VATItem/VATRate und UniversalBankTransaction."""
    alt = version == "4p0"
    zeile = f"<e:Item><e:TaxedAmount>100.00</e:TaxedAmount><e:TaxRate>20.00</e:TaxRate><e:Amount>{steuer}</e:Amount></e:Item>" if alt else f"<e:VATItem><e:TaxedAmount>100.00</e:TaxedAmount><e:VATRate>20</e:VATRate><e:Amount>{steuer}</e:Amount></e:VATItem>"
    konto = "<e:BeneficiaryAccount><e:IBAN>AT611904300234573201</e:IBAN></e:BeneficiaryAccount>"
    zahlung = (f'<e:PaymentMethod xsi:type="e:UniversalBankTransactionType">{konto}</e:PaymentMethod>' if alt else f"<e:PayableAmount>{brutto}</e:PayableAmount><e:PaymentMethod><e:UniversalBankTransaction>{konto}</e:UniversalBankTransaction></e:PaymentMethod>")
    return f"""<?xml version="1.0" encoding="UTF-8"?><e:Invoice xmlns:e="http://www.ebinterface.at/schema/{version}/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" e:GeneratingSystem="Test" e:DocumentType="{art}" e:InvoiceCurrency="EUR" e:Language="ger">
<e:InvoiceNumber>AT-4</e:InvoiceNumber><e:InvoiceDate>2026-12-01</e:InvoiceDate><e:Delivery><e:Date>2026-11-30</e:Date></e:Delivery>
<e:Biller><e:VATIdentificationNumber>ATU13585627</e:VATIdentificationNumber><e:Address><e:Name>Wiener Werkstatt GmbH</e:Name><e:Country e:CountryCode="AT">Österreich</e:Country></e:Address></e:Biller>
<e:InvoiceRecipient><e:VATIdentificationNumber>00000000</e:VATIdentificationNumber><e:Address><e:Name>Käufer KG</e:Name></e:Address></e:InvoiceRecipient><e:Details/>
<e:Tax><e:VAT>{zeile}</e:VAT></e:Tax><e:TotalGrossAmount>{brutto}</e:TotalGrossAmount>{zahlung}
<e:PaymentConditions><e:DueDate>2026-12-31</e:DueDate><e:Discount><e:PaymentDate>2026-12-15</e:PaymentDate><e:Percentage>2.00</e:Percentage></e:Discount></e:PaymentConditions></e:Invoice>""".encode()


def karte(tmp_path, inhalt: bytes, name: str = "r.xml") -> dict:
    return F.karte(lege(tmp_path, name, inhalt))


def offen(k: dict) -> list[str]:
    return [p["text"] for p in k["pruefungen"] if not p["ok"]]


def gut(k: dict) -> list[str]:
    return [p["text"] for p in k["pruefungen"] if p["ok"]]


# ---------------------------------------------------------------- Format und Profil
@pytest.mark.parametrize("profil,erwartet", [
    (XR3, "XRechnung 3.0 (CII)"), ("urn:cen.eu:en16931:2017#compliant#urn:xoev-de:kosit:standard:xrechnung_2.3", "XRechnung 2.3 (CII)"), (XR3 + "#conformant#urn:xeinkauf.de:kosit:extension:xrechnung_3.0", "XRechnung 3.0 mit Erweiterung (CII)"),
    ("urn:cen.eu:en16931:2017#compliant#urn:factur-x.eu:1p0:basic", "ZUGFeRD / Factur-X, Profil BASIC"), ("urn:cen.eu:en16931:2017#conformant#urn:factur-x.eu:1p0:extended", "ZUGFeRD / Factur-X, Profil EXTENDED"),
    ("urn:factur-x.eu:1p0:minimum", "ZUGFeRD / Factur-X, Profil MINIMUM"), ("urn:factur-x.eu:1p0:basicwl", "ZUGFeRD / Factur-X, Profil BASIC WL"), ("urn:zugferd.de:2p0:basicwl", "ZUGFeRD / Factur-X, Profil BASIC WL"),
    (B.PROFIL_EN16931, "E-Rechnung nach EN 16931 (CII)"), ("urn:etwas:anderes", "E-Rechnung (CII), Profil nicht erkannt")])
def test_format_und_profil_stehen_in_klartext(tmp_path, profil, erwartet):
    k = karte(tmp_path, cii(profil))
    assert felder(k)["Format"] == erwartet and offen(k) == []
    assert any("keine einzelnen Positionen" in h for h in k["hinweise"]) == ("MINIMUM" in erwartet or "BASIC WL" in erwartet)


def test_ubl_und_die_pdf_mit_eingebetteten_daten_nennen_ihr_format(tmp_path):
    assert felder(karte(tmp_path, ubl()))["Format"] == "XRechnung 3.0 (UBL)"
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf("Rechnung RE-7"))))
    w.add_attachment("factur-x.xml", cii())
    b = io.BytesIO()
    w.write(b)
    k = karte(tmp_path, b.getvalue(), "z.pdf")
    f = felder(k)
    assert f["Format"] == "ZUGFeRD / Factur-X, Profil EN 16931" and f["Steuer 19 %"] == "510,00 EUR netto, 96,90 EUR Steuer" and "eingebetteten" in k["hinweise"][0]


# ---------------------------------------------------------------- Leitweg-ID
def test_eine_leitweg_id_wird_an_der_pruefziffer_erkannt(tmp_path):
    k = karte(tmp_path, cii(XR3, referenz=LEITWEG))
    assert felder(k)["Leitweg-ID"] == LEITWEG and f"Leitweg-ID {LEITWEG}: Prüfziffer stimmt" in gut(k)


def test_eine_leitweg_id_mit_zahlendreher_ist_eine_offene_pruefung(tmp_path):
    k = karte(tmp_path, cii(XR3, referenz="04011000-1234512354-06"))
    assert "Leitweg-ID" not in felder(k) and felder(k)["Käuferreferenz"] == "04011000-1234512354-06" and len(offen(k)) == 1 and "Leitweg-ID" in offen(k)[0]


@pytest.mark.parametrize("referenz", ["2026-117-45", "Bestellung 4711", "12-117-45", "Einkauf Frau Beispiel"])
def test_eine_andere_kaeuferreferenz_wird_nicht_beurteilt(tmp_path, referenz):
    k = karte(tmp_path, cii(XR3, referenz=referenz))
    assert felder(k)["Käuferreferenz"] == referenz and "Leitweg-ID" not in felder(k) and offen(k) == []


# ---------------------------------------------------------------- Fälligkeit und Zahlungsziel
def test_faelligkeit_mit_zahl_der_tage_und_skonto(tmp_path):
    f = felder(karte(tmp_path, cii(bedingungen='<ram:Description>#SKONTO#TAGE=14#PROZENT=2.00#\n</ram:Description><ram:DueDateDateTime><udt:DateTimeString format="102">20270104</udt:DateTimeString></ram:DueDateDateTime>')))
    assert f["Fällig am"] == "04.01.2027 (30 Tage nach dem Rechnungsdatum)" and f["Skonto"] == "2 % innerhalb von 14 Tagen" and "Zahlungsbedingungen" not in f
    f = felder(karte(tmp_path, cii(bedingungen="<ram:Description>Zahlbar   sofort\nohne Abzug.</ram:Description>")))
    assert f["Zahlungsbedingungen"] == "Zahlbar sofort ohne Abzug." and "Fällig am" not in f


def test_eine_faelligkeit_vor_dem_rechnungsdatum_ist_offen_mehrere_termine_sind_kein_urteil(tmp_path):
    k = karte(tmp_path, ubl(faellig="2026-11-04"))
    assert offen(k) == ["Fällig am 04.11.2026, also vor dem Rechnungsdatum 05.12.2026"]
    zwei = "".join(f'<cac:PaymentTerms><cbc:Note>Rate {i}</cbc:Note></cac:PaymentTerms>' for i in (1, 2))
    k = karte(tmp_path, ubl(faellig="", zusatz=zwei))
    assert "Fällig am" not in felder(k) and offen(k) == []


# ---------------------------------------------------------------- Steuer je Satz
def test_die_steuer_je_satz_wird_gezeigt_und_nachgerechnet(tmp_path):
    k = karte(tmp_path, cii())
    f = felder(k)
    assert f["Steuer 19 %"] == "510,00 EUR netto, 96,90 EUR Steuer" and f["Steuer 7 %"] == "10,00 EUR netto, 0,70 EUR Steuer" and offen(k) == []
    assert "Steuer je Satz nachgerechnet: 19 % und 7 % stimmen" in gut(k) and "Steuersätze 19 % und 7 % gelten in Deutschland am 05.12.2026" in gut(k)


def test_eine_steuer_die_nicht_zum_satz_passt_ist_offen_mit_dem_unterschied(tmp_path):
    k = karte(tmp_path, ubl(steuer="16.00", brutto="116.00"))
    assert offen(k) == ["Steuer zu 19 %: aus 100,00 EUR ergeben sich 19,00 EUR, angegeben sind 16,00 EUR (Unterschied 3,00 EUR)"]


def test_ein_cent_rundung_ist_kein_befund(tmp_path):
    assert offen(karte(tmp_path, ubl(steuer="19.01", brutto="119.01"))) == []


def test_die_summe_der_aufstellung_gegen_die_kopfsumme(tmp_path):
    k = karte(tmp_path, ubl(netto="150.00", brutto="169.00"))
    assert any("Steueraufstellung nennt zusammen 100,00 EUR netto" in t and "150,00 EUR" in t for t in offen(k))


def test_steuerfreie_zeilen_nennen_den_grund_und_werden_nicht_an_einem_satz_gemessen(tmp_path):
    x = ubl(steuer="0.00", brutto="100.00", satz="0").replace(b"<cbc:ID>S</cbc:ID>", b"<cbc:ID>AE</cbc:ID>")
    k = karte(tmp_path, x)
    assert felder(k)["Ohne Steuer (Steuerschuld beim Käufer)"] == "100,00 EUR" and offen(k) == [] and not any("Steuersatz" in t for t in gut(k))


def test_ein_unbekannter_satz_ist_offen_und_die_uebrigen_pruefungen_bleiben(tmp_path):
    k = karte(tmp_path, ubl(satz="16", steuer="16.00", brutto="116.00"))
    assert len(offen(k)) == 1 and "31.12.2020" in offen(k)[0] and "Netto und Umsatzsteuer ergeben Brutto" in gut(k)


def test_die_steuer_in_der_waehrung_der_buchhaltung_verwirrt_die_rechenprobe_nicht(tmp_path):
    vorn = ubl(weitere_steuer="").replace(b"<cac:TaxTotal>", b'<cac:TaxTotal><cbc:TaxAmount currencyID="CHF">17.80</cbc:TaxAmount></cac:TaxTotal><cac:TaxTotal>', 1)
    k = karte(tmp_path, vorn)
    assert felder(k)["Umsatzsteuer"] == "19,00 EUR" and offen(k) == []


@pytest.mark.parametrize("vorn", [True, False])
def test_parse_nimmt_den_steuerbetrag_in_der_waehrung_der_rechnung(vorn):
    """Befund 22.12.2026 (Belegabgleich): bei zwei TaxTotalAmount galt der letzte, und es entstand ein Rechenfehler, den das Dokument nicht hat."""
    echt = b'<ram:TaxTotalAmount currencyID="EUR">97.60</ram:TaxTotalAmount>'
    x = cii()
    assert x.count(echt) == 1
    landes = b'<ram:TaxTotalAmount currencyID="CHF">91.55</ram:TaxTotalAmount>'
    inv = E.parse(x.replace(echt, landes + echt if vorn else echt + landes))
    assert inv.tax == Decimal("97.60") and inv.problems == []
    echt, landes = b"<cac:TaxTotal>", b'<cac:TaxTotal><cbc:TaxAmount currencyID="CHF">17.80</cbc:TaxAmount></cac:TaxTotal>'
    u = ubl().replace(echt, landes + echt, 1) if vorn else ubl(weitere_steuer=landes.decode())
    inv = E.parse(u)
    assert inv.tax == Decimal("19.00") and inv.problems == []


def test_parse_bleibt_ohne_eindeutige_waehrung_wie_bisher():
    x = cii().replace(b'<ram:TaxTotalAmount currencyID="EUR">97.60</ram:TaxTotalAmount>', b"<ram:TaxTotalAmount>97.60</ram:TaxTotalAmount>")
    assert E.parse(x).tax == Decimal("97.60") and any("Rechenfehler" in p for p in E.parse(ubl(brutto="120.00")).problems)


def test_rechenfehler_und_fehlende_angaben_stehen_in_deutscher_schreibweise(tmp_path):
    k = karte(tmp_path, ubl(brutto="1200.00"))
    assert any("119,00 EUR" in t and "1.200,00 EUR" in t for t in offen(k)) and not any("Rechenfehler" in t for t in offen(k))
    k = karte(tmp_path, ubl().replace(b"<cbc:ID>U-1</cbc:ID>", b"").replace(b"<cbc:IssueDate>2026-12-05</cbc:IssueDate>", b"").replace(b"<cbc:ID>1</cbc:ID>", b"").replace(b"<cbc:ID>VAT</cbc:ID>", b"").replace(b"<cbc:ID>S</cbc:ID>", b""))
    assert any(t.startswith("Rechnungsnummer fehlt") for t in offen(k)) and any(t.startswith("Rechnungsdatum fehlt") for t in offen(k)) and not any("issue_date" in t or "number" in t for t in offen(k))


# ---------------------------------------------------------------- Summen, Anzahlung, Positionen
def test_anzahlung_und_zahlbetrag(tmp_path):
    k = karte(tmp_path, ubl(summen='<cbc:PrepaidAmount currencyID="EUR">50.00</cbc:PrepaidAmount>', zahlbetrag="69.00"))
    assert felder(k)["Zahlbetrag"] == "69,00 EUR" and felder(k)["Schon bezahlt"] == "50,00 EUR" and offen(k) == []
    k = karte(tmp_path, ubl(summen='<cbc:PrepaidAmount currencyID="EUR">50.00</cbc:PrepaidAmount>', zahlbetrag="119.00"))
    assert len(offen(k)) == 1 and "69,00 EUR" in offen(k)[0] and "119,00 EUR" in offen(k)[0]


@pytest.mark.parametrize("profil", ["urn:factur-x.eu:1p0:minimum", XR3 + "#conformant#urn:xeinkauf.de:kosit:extension:xrechnung_3.0"])
def test_profile_mit_anderen_betraegen_vor_dem_zahlbetrag_werden_nicht_beurteilt(tmp_path, profil):
    """Befund an zwei amtlichen Beispielen: MINIMUM nennt die Anzahlung nicht, die Erweiterung der XRechnung kennt Zahlungen für Dritte."""
    k = karte(tmp_path, ubl(profil=profil, zahlbetrag="69.00"))
    assert offen(k) == [] and felder(k)["Zahlbetrag"] == "69,00 EUR"


def test_ein_ausgewiesener_nachlass_erklaert_den_unterschied_zu_den_positionen(tmp_path):
    x = ubl(brutto="107.10", steuer="17.10", basis="90.00").replace(b'<cbc:TaxExclusiveAmount currencyID="EUR">100.00<', b'<cbc:TaxExclusiveAmount currencyID="EUR">90.00<')
    k = karte(tmp_path, x.replace(b'<cbc:PayableAmount', b'<cbc:AllowanceTotalAmount currencyID="EUR">10.00</cbc:AllowanceTotalAmount><cbc:PayableAmount'))
    assert offen(k) == [] and felder(k)["Nachlass"] == "10,00 EUR"
    k = karte(tmp_path, x)
    assert len(offen(k)) == 1 and "Positionen" in offen(k)[0] and "100,00 EUR" in offen(k)[0] and "90,00 EUR" in offen(k)[0]


# ---------------------------------------------------------------- Gutschrift gegen Rechnung
@pytest.mark.parametrize("art,wort", [("380", "Rechnung"), ("381", "Gutschrift"), ("384", "Rechnungskorrektur"), ("389", "Gutschrift nach Umsatzsteuerrecht (vom Käufer ausgestellte Rechnung)"), ("326", "Teilrechnung"), ("877", "Schlussrechnung")])
def test_die_belegart_steht_da(tmp_path, art, wort):
    k = karte(tmp_path, cii(art=art))
    assert felder(k)["Belegart"] == wort and offen(k) == []


def test_eine_ubl_gutschrift_wird_gelesen_und_nennt_die_rechnung(tmp_path):
    k = karte(tmp_path, ubl("CreditNote", zusatz="<cac:BillingReference><cac:InvoiceDocumentReference><cbc:ID>U-0</cbc:ID></cac:InvoiceDocumentReference></cac:BillingReference>"))
    f = felder(k)
    assert f["Belegart"] == "Gutschrift" and f["Bezug auf Rechnung"] == "U-0" and f["Brutto"] == "119,00 EUR" and f["Rechnungsnummer"] == "U-1" and offen(k) == []


def test_vorzeichen_und_belegart_passen_nicht_zusammen(tmp_path):
    minus = {"netto": "-100.00", "steuer": "-19.00", "brutto": "-119.00", "basis": "-100.00"}
    assert offen(karte(tmp_path, ubl(**minus))) == ["Als Rechnung gekennzeichnet, der Gesamtbetrag ist aber negativ (-119,00 EUR): bitte prüfen, ob eine Gutschrift gemeint ist"]
    (t,) = offen(karte(tmp_path, ubl("CreditNote", **minus)))
    assert "Gutschrift" in t and "negativ" in t
    assert offen(karte(tmp_path, ubl(art="384", **minus))) == [], "eine Korrektur darf beide Vorzeichen haben"


# ---------------------------------------------------------------- ebInterface
@pytest.mark.parametrize("version,name", [("4p0", "4.0"), ("4p1", "4.1"), ("4p2", "4.2"), ("4p3", "4.3")])
def test_ebinterface_4_wird_fuer_die_karte_gelesen(tmp_path, version, name):
    k = karte(tmp_path, eb4(version))
    f = felder(k)
    assert (f["Format"], f["Rechnungsnummer"], f["Rechnungsdatum"], f["Netto"], f["Umsatzsteuer"], f["Brutto"]) == (f"ebInterface {name}", "AT-4", "01.12.2026", "100,00 EUR", "20,00 EUR", "120,00 EUR")
    assert f["Verkäufer"] == "Wiener Werkstatt GmbH" and f["USt-IdNr. des Verkäufers"] == "ATU13585627" and f["IBAN"] == "AT611904300234573201" and f["Steuer 20 %"] == "100,00 EUR netto, 20,00 EUR Steuer"
    assert f["Fällig am"] == "31.12.2026 (30 Tage nach dem Rechnungsdatum)" and f["Skonto"] == "2 % bis 15.12.2026" and offen(k) == []
    assert "Steuersatz 20 % gilt in Österreich am 01.12.2026" in gut(k)


@pytest.mark.parametrize("version,name", [("5p0", "5.0"), ("6p0", "6.0"), ("6p1", "6.1")])
def test_ebinterface_ab_5_mit_steueraufstellung(tmp_path, version, name):
    k = karte(tmp_path, ebinterface(version))
    f = felder(k)
    assert f["Format"] == f"ebInterface {name}" and f["Steuer 10 %"] == "50,00 EUR netto, 5,00 EUR Steuer" and f["Leistung"] == "30.11.2026" and offen(k) == []


def test_ebinterface_mit_falscher_steuer_und_gutschrift(tmp_path):
    assert any("Steuer zu 20 %" in t and "10,00 EUR" in t for t in offen(karte(tmp_path, eb4(steuer="10.00", brutto="110.00"))))
    assert felder(karte(tmp_path, eb4(art="CreditMemo")))["Belegart"] == "Gutschrift"


def test_ebinterface_steuerfreie_zeile_ohne_steuerbetrag_zaehlt_als_null(tmp_path):
    x = ebinterface(brutto="170.00").replace(b'<TaxPercent TaxCategoryCode="S">10</TaxPercent><TaxAmount>5.00</TaxAmount>', b'<TaxPercent TaxCategoryCode="E">0</TaxPercent>')
    k = karte(tmp_path, x)
    assert felder(k)["Umsatzsteuer"] == "20,00 EUR" and "Netto und Umsatzsteuer ergeben Brutto" in gut(k) and offen(k) == []


def test_ebinterface_mit_weiterer_abgabe_ist_ein_hinweis_und_keine_offene_pruefung(tmp_path):
    k = karte(tmp_path, ebinterface(brutto="180.00", weitere_steuer="<OtherTax><Comment>Abgabe</Comment><Amount>5.00</Amount></OtherTax>"))
    assert offen(k) == [] and any("weitere Abgabe" in h for h in k["hinweise"]) and "Netto und Umsatzsteuer ergeben Brutto" not in gut(k)


def test_ueberlange_angaben_einer_fremden_datei_werden_gekuerzt(tmp_path):
    k = karte(tmp_path, ubl(referenz="x" * 5000).replace(b"Lieferant KG", b"L" * 5000).replace(b"DE136695976", b"DE" + b"9" * 3000))
    assert all(len(w) <= 210 for w in felder(k).values()) and all(len(p["text"]) <= 300 for p in k["pruefungen"]) and len(k["kurztext"]) < 3000


def test_doctype_und_unbekannte_fassungen_ergeben_keine_karte(tmp_path):
    with pytest.raises(E.EInvoiceError):
        karte(tmp_path, eb4().replace(b"<e:Invoice ", b'<!DOCTYPE x [<!ENTITY a "aaaa">]><e:Invoice ', 1))
    with pytest.raises(E.EInvoiceError):
        karte(tmp_path, eb4("3p0"))


# ---------------------------------------------------------------- was das Modell sieht, bleibt
def test_was_das_modell_beim_lesen_bekommt_bleibt_unveraendert(tmp_path):
    lege(tmp_path, "eb.xml", eb4())
    with pytest.raises(ValueError, match="ältere ebInterface-Rechnung"):
        BW.fuehre_aus_dict({"aktion": "erechnung_lesen", "datei": "eb.xml"}, tmp_path)
    lege(tmp_path, "g.xml", ubl("CreditNote"))
    with pytest.raises(ValueError, match="keine lesbare E-Rechnung"):
        BW.fuehre_aus_dict({"aktion": "erechnung_lesen", "datei": "g.xml"}, tmp_path)
    lege(tmp_path, "u.xml", ubl())
    assert BW.fuehre_aus_dict({"aktion": "erechnung_lesen", "datei": "u.xml"}, tmp_path).text == ("E-Rechnung U-1 vom 05.12.2026 (XRechnung UBL), von Lieferant KG an Stadt Muster: Netto 100,00 EUR, Umsatzsteuer 19,00 EUR, Brutto 119,00 EUR"
                                                                                                "\nDie Einzelpositionen dieses Formats liste ich nicht auf.")


@pytest.mark.parametrize("inhalt", [eb4(), eb4("4p0"), ebinterface("6p1"), ubl(), ubl("CreditNote")])
def test_das_hochladen_nimmt_e_rechnungen_jeder_fassung_an(tmp_path, inhalt):
    assert BW.untersuche("r.xml", inhalt) == [] and BW.speichere(tmp_path / "s", "r.xml", inhalt) == "r.xml"
