"""Belegabgleich (vyvy_core/belegabgleich.py) und seine Oberfläche: Angabe für Angabe nebeneinander, ohne Sprachmodell. Was nicht eindeutig gelesen wurde, ist nie „gleich“ und nie „abweichend“.

Nachweisstand: selbst erzeugte Dateien (PDF, Word, Excel, E-Rechnung), Texterkennung als Attrappe; keine echten Belege. Das Verhalten der Seite ist hier nur am Quelltext geprüft."""

import datetime as dt
import io
import re
import time
from decimal import Decimal
from pathlib import Path

import pytest

from vyvy_core import belegabgleich as A
from vyvy_core import buerodatei as B
from vyvy_core import faktenkarte as F

SEITE = Path(__file__).resolve().parent.parent / "vyvy_core" / "web" / "index.html"
IBAN = "DE89 3704 0044 0532 0130 00"


def pdf(*zeilen: str, anhang: bytes | None = None) -> bytes:
    from pypdf import PdfReader, PdfWriter
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4)
    for i, z in enumerate(zeilen):
        c.drawString(72, 780 - 20 * i, z)
    c.save()
    if anhang is None:
        return b.getvalue()
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(b.getvalue())))
    w.add_attachment("factur-x.xml", anhang)
    aus = io.BytesIO()
    w.write(aus)
    return aus.getvalue()


def xml(nummer="RE-7", waehrung="EUR", satz="19", preis="1000.00", menge="1", iban=IBAN.replace(" ", ""), positionen=None) -> bytes:
    p = B.Partei("Muster GmbH", "Hauptstraße 1", "10115", "Berlin", "DE", "DE136695976")
    k = B.Partei("Käufer AG", "Nebenstraße 2", "20095", "Hamburg", "DE")
    pos = positionen or [B.Position("Fliesen", Decimal(menge), Decimal(preis), Decimal(satz))]
    return B.baue_rechnung(B.Rechnung(nummer, dt.date(2026, 12, 5), waehrung, p, k, pos, iban))


def rechnung(nummer="RE-7", netto="1.000,00", satz="19", steuer="190,00", brutto="1.190,00", w="EUR", mehr=()) -> tuple[str, ...]:
    return ("Rechnung", f"Rechnungsnummer: {nummer}", "Rechnungsdatum: 05.12.2026", f"Nettobetrag {netto} {w}", f"Umsatzsteuer {satz} % {steuer} {w}", f"Gesamtbetrag {brutto} {w}", f"IBAN {IBAN}",
            "USt-IdNr. DE136695976", *mehr)


ANGEBOT = ("Angebot", "Angebotsnummer: AN-12", "Datum: 01.11.2026", "Netto 1.000,00 EUR", "zzgl. 19 % MwSt. 190,00 EUR", "Gesamtbetrag 1.190,00 EUR")


@pytest.fixture()
def ab(tmp_path):
    def lauf(**dateien):
        pfade = []
        for name, inhalt in dateien.items():
            stamm, endung = name.rsplit("_", 1)
            p = tmp_path / f"{stamm}.{endung}"
            if isinstance(inhalt, bytes):
                p.write_bytes(inhalt)
            elif isinstance(inhalt, tuple):
                p.write_bytes(pdf(*inhalt))
            else:
                inhalt.save(str(p))
            pfade.append(p)
        return A.vergleiche(pfade)

    return lauf


def zeile(erg: dict, angabe: str) -> dict:
    return next(z for z in erg["zeilen"] if z["angabe"] == angabe)


def urteile(erg: dict) -> dict:
    return {z["angabe"]: z["urteil"] for z in erg["zeilen"]}


# ---------------------------------------------------------------- die Urteile
def test_gleiche_belege_sind_in_jeder_angabe_gleich_und_die_form_stimmt(ab):
    e = ab(a_pdf=rechnung(), b_pdf=rechnung())
    assert set(e) == {"dateien", "zeilen", "zusammenfassung", "hinweise", "kurztext"} and [d["name"] for d in e["dateien"]] == ["a.pdf", "b.pdf"] and all("PDF" in d["art"] for d in e["dateien"])
    assert set(urteile(e).values()) == {"gleich"} and {"Rechnungsnummer", "Rechnungsdatum", "Netto", "Umsatzsteuer", "Steuersatz", "Brutto", "IBAN", "USt-IdNr."} <= set(urteile(e))
    assert all(set(z) == {"angabe", "werte", "urteil", "hinweis"} and len(z["werte"]) == 2 for z in e["zeilen"]) and "Keine Abweichung" in e["zusammenfassung"]
    assert zeile(e, "Brutto")["werte"] == ["1.190,00 EUR"] * 2 and zeile(e, "Rechnungsdatum")["werte"][0] == "05.12.2026"


def test_ein_anderer_bruttobetrag_wird_mit_differenz_festgestellt_ohne_vorwurf(ab):
    e = ab(angebot_pdf=ANGEBOT, rechnung_pdf=rechnung(netto="1.100,00", steuer="209,00", brutto="1.309,00"))
    z = zeile(e, "Brutto")
    assert z["urteil"] == "abweichend" and z["werte"] == ["1.190,00 EUR", "1.309,00 EUR"] and "119,00 EUR" in z["hinweis"]
    assert zeile(e, "Netto")["urteil"] == "abweichend" and zeile(e, "Steuersatz")["urteil"] == "gleich"
    assert "Brutto" in e["zusammenfassung"] and "1.190,00 EUR" in e["kurztext"] and "1.309,00 EUR" in e["kurztext"] and "119,00 EUR" in e["kurztext"]
    alles = (e["kurztext"] + e["zusammenfassung"] + " ".join(x["hinweis"] for x in e["zeilen"])).lower()
    assert not re.search(r"falsch|fehlerhaft|zu viel|zu hoch|sehr geehrte|guten tag|betrug", alles)


def test_verschiedene_nummernarten_und_daten_sind_keine_abweichung(ab):
    u = urteile(ab(angebot_pdf=ANGEBOT, rechnung_pdf=rechnung()))
    for angabe in ("Angebotsnummer", "Rechnungsnummer", "Angebotsdatum", "Rechnungsdatum"):
        assert u[angabe] == "nur in einer Datei gefunden", angabe
    assert "abweichend" not in u.values()


def test_nennt_die_rechnung_die_angebotsnummer_wird_sie_verglichen(ab):
    u = urteile(ab(angebot_pdf=ANGEBOT, rechnung_pdf=rechnung(mehr=("gemäß Angebot AN-12 vom 01.11.2026",))))
    assert u["Angebotsnummer"] == u["Angebotsdatum"] == "gleich"
    u = urteile(ab(angebot_pdf=ANGEBOT, rechnung_pdf=rechnung(mehr=("gemäß Angebot AN-13 vom 01.11.2026",))))
    assert u["Angebotsnummer"] == "abweichend" and u["Angebotsdatum"] == "gleich"


def test_ein_anderer_steuersatz_ist_eine_abweichung(ab):
    e = ab(a_pdf=rechnung(), b_pdf=rechnung(satz="7", steuer="70,00", brutto="1.070,00"))
    assert zeile(e, "Steuersatz") == {"angabe": "Steuersatz", "werte": ["19 %", "7 %"], "urteil": "abweichend", "hinweis": ""}
    e = ab(c_pdf=rechnung(), d_pdf=("Rechnung", "Rechnungsnummer: RE-7", "Netto 1.000,00 EUR", "USt 7 % 7,00 EUR", "USt 19 % 171,00 EUR", "Brutto 1.178,00 EUR"))
    assert zeile(e, "Steuersatz")["werte"] == ["19 %", "7 %, 19 %"] and zeile(e, "Umsatzsteuer")["werte"][1] == "178,00 EUR"


def test_eine_fehlende_angabe_ist_nur_in_einer_datei_gefunden_keine_abweichung(ab):
    e = ab(a_pdf=rechnung(), b_pdf=[z for z in rechnung() if "IBAN" not in z] and tuple(z for z in rechnung() if "IBAN" not in z))
    z = zeile(e, "IBAN")
    assert z["urteil"] == "nur in einer Datei gefunden" and z["werte"] == [IBAN, None] and "IBAN" not in e["kurztext"]


@pytest.mark.parametrize("zeilen", [
    ("Rechnung", "Gesamtbetrag 1.190,00 EUR", "Gesamtbetrag 1.309,00 EUR"),
    ("Rechnung", "Netto 1.000,00 EUR", "MwSt 19 % 190,00 EUR", "Brutto 1.900,00 EUR"),
    ("Rechnung", "Summe 1.190,00 EUR"),
    ("Angebot", "Gesamtbetrag 1.190,00 EUR", "Alle Preise zuzüglich der gesetzlichen Umsatzsteuer"),
    ("Rechnung", "Gesamtbetrag 1 190,00 EUR"),
    ("Rechnung", "Gesamtbetrag - 1.190,00 EUR"),
    ("Rechnung", "Gesamtbetrag 1.190,00"),
])
def test_ein_nicht_eindeutiger_betrag_ist_weder_gleich_noch_abweichend(ab, zeilen):
    for brutto, netto, steuer in (("1.190,00", "1.000,00", "190,00"), ("2.380,00", "2.000,00", "380,00")):
        z = zeile(ab(a_pdf=rechnung(netto=netto, steuer=steuer, brutto=brutto), b_pdf=zeilen), "Brutto")
        assert z["urteil"] == "nicht eindeutig" and z["hinweis"] and z["werte"][1], z


def test_euro_und_franken_werden_nie_verrechnet(ab):
    e = ab(a_pdf=rechnung(), b_pdf=rechnung(w="CHF"))
    z = zeile(e, "Brutto")
    assert z["urteil"] == "abweichend" and z["werte"] == ["1.190,00 EUR", "1.190,00 CHF"] and "Währung" in z["hinweis"] and "Differenz 0" not in z["hinweis"]
    z = zeile(ab(c_pdf=rechnung(), d_pdf=rechnung(netto="1.100,00", steuer="209,00", brutto="1.309,00", w="CHF")), "Brutto")
    assert z["urteil"] == "abweichend" and "119,00" not in z["hinweis"]


def test_ein_umgerechneter_betrag_in_fremder_waehrung_stoert_nicht(ab):
    e = ab(a_pdf=rechnung(w="CHF"), b_pdf=rechnung(w="CHF", mehr=("Gegenwert Gesamtbetrag EUR 1.250,00",)))
    assert zeile(e, "Brutto")["werte"] == ["1.190,00 CHF"] * 2 and zeile(e, "Brutto")["urteil"] == "gleich"


def test_drei_dateien_und_die_groesste_differenz(ab):
    e = ab(a_pdf=ANGEBOT, b_pdf=rechnung(), c_xml=xml(preis="1100.00"))
    z = zeile(e, "Brutto")
    assert z["werte"] == ["1.190,00 EUR", "1.190,00 EUR", "1.309,00 EUR"] and z["urteil"] == "abweichend" and "119,00 EUR" in z["hinweis"]
    assert zeile(e, "Rechnungsnummer")["werte"] == [None, "RE-7", "RE-7"] and zeile(e, "Rechnungsnummer")["urteil"] == "gleich" and "Nicht in allen" in zeile(e, "Rechnungsnummer")["hinweis"]


def test_eine_unklare_dritte_datei_verdeckt_keine_abweichung_und_macht_nichts_gleich(ab):
    unklar = ("Rechnung", "Gesamtbetrag 1.190,00 EUR", "Gesamtbetrag 1.309,00 EUR")
    assert zeile(ab(a_pdf=rechnung(), b_pdf=rechnung(), c_pdf=unklar), "Brutto")["urteil"] == "nicht eindeutig"
    z = zeile(ab(d_pdf=rechnung(), e_pdf=rechnung(netto="1.100,00", steuer="209,00", brutto="1.309,00"), f_pdf=unklar), "Brutto")
    assert z["urteil"] == "abweichend" and "f.pdf" in z["hinweis"]


# ---------------------------------------------------------------- Formate
def test_e_rechnung_gegen_pdf(ab):
    e = ab(a_xml=xml(), b_pdf=rechnung())
    u = urteile(e)
    assert all(u[k] == "gleich" for k in ("Rechnungsnummer", "Rechnungsdatum", "Netto", "Umsatzsteuer", "Steuersatz", "Brutto", "IBAN", "USt-IdNr.")), u
    assert e["dateien"][0]["art"] == "E-Rechnung" and any("Positionen" in h and "nicht verglichen" in h for h in e["hinweise"])
    assert zeile(ab(c_xml=xml(iban="AT611904300234573201"), d_pdf=rechnung()), "IBAN")["urteil"] == "abweichend"


def test_eine_gutschrift_traegt_ihre_eigene_nummernart_und_nur_das_vorzeichen_ist_keine_differenz(ab):
    gutschrift = xml("GS-3").replace(b"<ram:TypeCode>380<", b"<ram:TypeCode>381<")
    from docx import Document

    d = Document()
    for z in ("Gutschrift", "Gutschriftsnummer: GS-3", "Netto -1.000,00 EUR", "MwSt 19 % -190,00 EUR", "Brutto -1.190,00 EUR"):
        d.add_paragraph(z)
    e = ab(a_xml=gutschrift, b_docx=d)
    assert urteile(e)["Gutschriftsnummer"] == "gleich" and "Rechnungsnummer" not in urteile(e) and zeile(e, "Brutto")["hinweis"] == "Nur das Vorzeichen ist verschieden."


UBL = b"""<?xml version="1.0"?><Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2" xmlns:a="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" xmlns:b="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
<b:ID>RE-7</b:ID><b:IssueDate>2026-12-05</b:IssueDate><b:DueDate>2026-12-19</b:DueDate><b:DocumentCurrencyCode>EUR</b:DocumentCurrencyCode><a:OrderReference><b:ID>B-118</b:ID></a:OrderReference>
<a:AccountingSupplierParty><a:Party><a:PartyTaxScheme><b:CompanyID>DE136695976</b:CompanyID><a:TaxScheme><b:ID>VAT</b:ID></a:TaxScheme></a:PartyTaxScheme><a:PartyTaxScheme><b:CompanyID>12/345/67890</b:CompanyID><a:TaxScheme><b:ID>FC</b:ID></a:TaxScheme></a:PartyTaxScheme></a:Party></a:AccountingSupplierParty>
<a:TaxTotal><b:TaxAmount currencyID="EUR">190.00</b:TaxAmount><a:TaxSubtotal><a:TaxCategory><b:Percent>19</b:Percent></a:TaxCategory></a:TaxSubtotal></a:TaxTotal>
<a:LegalMonetaryTotal><b:TaxExclusiveAmount>1000.00</b:TaxExclusiveAmount><b:TaxInclusiveAmount>1190.00</b:TaxInclusiveAmount></a:LegalMonetaryTotal>
<a:InvoiceLine><b:ID>1</b:ID><b:InvoicedQuantity>1</b:InvoicedQuantity><b:LineExtensionAmount>1000.00</b:LineExtensionAmount><a:Item><b:Name>Fliesen</b:Name></a:Item><a:Price><b:PriceAmount>10000.00</b:PriceAmount><b:BaseQuantity>10</b:BaseQuantity></a:Price></a:InvoiceLine></Invoice>"""
EBINTERFACE = """<?xml version="1.0"?><Invoice xmlns="http://www.ebinterface.at/schema/6p1/" InvoiceCurrency="EUR"><InvoiceNumber>RE-7</InvoiceNumber><InvoiceDate>2026-12-05</InvoiceDate>
<Biller><VATIdentificationNumber>ATU13585627</VATIdentificationNumber></Biller><InvoiceRecipient><VATIdentificationNumber>00000000</VATIdentificationNumber><OrderReference><OrderID>B-118</OrderID></OrderReference></InvoiceRecipient>
<Details><ItemList><ListLineItem><Description>Fliesen</Description><Quantity Unit="STK">1</Quantity><UnitPrice>1000.00</UnitPrice><LineItemAmount>1000.00</LineItemAmount></ListLineItem></ItemList></Details>
<Tax><TaxItem><TaxableAmount>1000.00</TaxableAmount><TaxPercent TaxCategoryCode="S">20</TaxPercent><TaxAmount>200.00</TaxAmount></TaxItem></Tax><TotalGrossAmount>1200.00</TotalGrossAmount><PayableAmount>1200.00</PayableAmount></Invoice>""".encode()


def test_alle_drei_formate_der_e_rechnung_werden_mit_ihren_positionen_gelesen(ab):
    e = ab(a_xml=xml(), b_xml=UBL, c_xml=EBINTERFACE)
    assert zeile(e, "Steuersatz")["werte"] == ["19 %", "19 %", "20 %"] and zeile(e, "Bestellnummer")["werte"] == [None, "B-118", "B-118"] and zeile(e, "USt-IdNr.")["werte"] == ["DE136695976", "DE136695976", "ATU13585627"]
    assert zeile(e, "Positionen")["urteil"] == "gleich" and zeile(e, "Fällig am")["werte"][1] == "19.12.2026" and zeile(e, "Brutto")["hinweis"].startswith("Differenz 10,00 EUR")


def test_die_andere_schreibweise_einer_nummer_bleibt_offen(ab):
    assert urteile(ab(a_xml=xml("RE-2026-017"), b_pdf=rechnung("RE2026017")))["Rechnungsnummer"] == "nicht eindeutig"
    assert urteile(ab(c_xml=xml("RE-2026-017"), d_pdf=rechnung("RE-2026-018")))["Rechnungsnummer"] == "abweichend"


def test_die_steuer_einer_e_rechnung_kommt_aus_der_waehrung_der_rechnung(ab):
    doppelt = xml().replace(b'<ram:TaxTotalAmount currencyID="EUR">190.00</ram:TaxTotalAmount>', b'<ram:TaxTotalAmount currencyID="EUR">190.00</ram:TaxTotalAmount><ram:TaxTotalAmount currencyID="CHF">177.00</ram:TaxTotalAmount>')
    assert doppelt.count(b"<ram:TaxTotalAmount") == 2
    assert zeile(ab(a_xml=doppelt, b_pdf=rechnung()), "Umsatzsteuer") == {"angabe": "Umsatzsteuer", "werte": ["190,00 EUR", "190,00 EUR"], "urteil": "gleich", "hinweis": ""}


def test_widersprechen_sich_text_und_rechnungsdaten_einer_pdf_bleibt_die_angabe_offen(ab):
    z = zeile(ab(a_pdf=pdf(*rechnung(netto="1.100,00", steuer="209,00", brutto="1.309,00"), anhang=xml()), b_xml=xml()), "Brutto")
    assert z["urteil"] == "nicht eindeutig" and "1.309,00" in z["werte"][0] and "1.190,00" in z["werte"][0]
    assert urteile(ab(c_pdf=pdf(*rechnung(), anhang=xml()), d_xml=xml()))["Brutto"] == "gleich"


def test_word_und_excel_werden_gelesen(ab):
    from docx import Document
    from openpyxl import Workbook

    d = Document()
    for z in ANGEBOT[:3]:
        d.add_paragraph(z)
    t = d.add_table(rows=0, cols=2)
    for k, v in (("Netto", "1.000,00 €"), ("Umsatzsteuer 19 %", "190,00 €"), ("Gesamtbetrag", "1.190,00 €")):
        r = t.add_row().cells
        r[0].text, r[1].text = k, v
    wb = Workbook()
    ws = wb.active
    for r in (["Rechnungsnummer", "RE-7"], ["Rechnungsdatum", dt.date(2026, 12, 5)], ["Netto", 1000], ["Umsatzsteuer 19 %", "=ROUND(B3*0.19,2)"], ["Brutto", "=B3+B4"]):
        ws.append(r)
    for c in ("B3", "B4", "B5"):
        ws[c].number_format = '#,##0.00\\ "€"'
    e = ab(a_docx=d, b_xlsx=wb)
    assert [x["art"] for x in e["dateien"]] == ["Angebot, Word", "Excel"]
    assert zeile(e, "Brutto") == {"angabe": "Brutto", "werte": ["1.190,00 EUR", "1.190,00 EUR"], "urteil": "gleich", "hinweis": ""} and urteile(e)["Steuersatz"] == "gleich"


def tabelle(*positionen):
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.append(["Angebot AN-12"])
    wb.active.append(["Pos.", "Bezeichnung", "Menge", "Einzelpreis in EUR", "Gesamt"])
    for i, (name, menge, preis) in enumerate(positionen, 1):
        wb.active.append([i, name, menge, preis, f"=C{i + 2}*D{i + 2}"])
    return wb


def test_positionen_werden_verglichen_wenn_beide_seiten_sie_eindeutig_liefern(ab):
    pos = [B.Position("Fliesen", Decimal(6), Decimal("85.00"), Decimal(19)), B.Position("Kleber", Decimal(2), Decimal("12.50"), Decimal(19)), B.Position("Anfahrt", Decimal(1), Decimal("40.00"), Decimal(19))]
    e = ab(a_xlsx=tabelle(("Fliesen", 5, 85), ("Kleber", 2, 12.5), ("Fugenmasse", 1, 9)), b_xml=xml(positionen=pos))
    z = zeile(e, "Position „Fliesen“")
    assert z["urteil"] == "abweichend" and z["werte"] == ["5 × 85,00 EUR = 425,00 EUR", "6 × 85,00 EUR = 510,00 EUR"] and "Menge" in z["hinweis"]
    assert urteile(e)["Position „Fugenmasse“"] == urteile(e)["Position „Anfahrt“"] == "nur in einer Datei gefunden"
    assert zeile(e, "Positionen")["werte"] == ["3", "3"] and "Position „Kleber“" not in urteile(e) and not any("nicht verglichen" in h for h in e["hinweise"])
    gleich = ab(c_xlsx=tabelle(("Fliesen", 6, 85), ("Kleber", 2, 12.5), ("Anfahrt", 1, 40)), d_xml=xml(positionen=pos))
    assert zeile(gleich, "Positionen")["urteil"] == "gleich"


def test_doppelte_oder_ganz_andere_bezeichnungen_werden_nicht_zugeordnet(ab):
    e = ab(a_xlsx=tabelle(("Fliesen", 5, 85), ("Fliesen", 2, 85)), b_xml=xml())
    assert not any(z["angabe"].startswith("Position") for z in e["zeilen"]) and any("nicht verglichen" in h for h in e["hinweise"])
    e = ab(c_xlsx=tabelle(("Wandbelag", 1, 1000)), d_xml=xml())
    assert not any(z["angabe"].startswith("Position") for z in e["zeilen"]) and any("nicht verglichen" in h for h in e["hinweise"])


# ---------------------------------------------------------------- Karte und Abgleich
def karte_und_abgleich(tmp_path, name: str, inhalt: bytes) -> tuple[dict, dict]:
    p = tmp_path / name
    p.write_bytes(inhalt)
    return {f["bezeichnung"]: f["wert"] for f in F.karte(p)["felder"]}, A._lies(p).angaben


def widersprueche(karte: dict, angaben: dict) -> list[str]:
    """Angaben, zu denen die Karte etwas nennt, der Abgleich aber eindeutig etwas anderes oder gar nichts; Nummer und Datum dürfen im Abgleich genauer heißen (Gutschriftsnummer statt Rechnungsnummer)."""
    aus = []
    for a in ("Rechnungsnummer", "Rechnungsdatum", *A._GELD):
        soll, f = karte.get(a), angaben.get(a)
        if soll is None or (f is not None and f.wert is None):
            continue
        genannt = [f.zeige] if f else [] if a in A._GELD else [x.zeige for x in angaben.values()]
        if not any(z == soll or z.split(" ")[0] == soll for z in genannt):
            aus.append(f"{a}: Karte {soll}, Abgleich {f and f.zeige}")
    return aus


def test_karte_und_abgleich_nennen_fuer_pdf_e_rechnung_und_qr_rechnung_dieselben_werte(tmp_path):
    from tests.test_vyvy_qrrechnung import KOPF, zahlteil

    for name, inhalt, soll in (("r.pdf", pdf(*rechnung()), ("RE-7", "05.12.2026", "1.000,00", "190,00", "1.190,00")), ("r.xml", xml(), ("RE-7", "05.12.2026", "1.000,00", "190,00", "1.190,00")),
                               ("qr.pdf", pdf(*KOPF, *zahlteil()), ("2026-117", "05.12.2026", "1.803,65", "146,10", "1.949,75"))):
        karte, angaben = karte_und_abgleich(tmp_path, name, inhalt)
        for a, wert in zip(("Rechnungsnummer", "Rechnungsdatum", *A._GELD), soll):
            assert karte[a].split(" ")[0] == wert and angaben[a].wert is not None and angaben[a].zeige.split(" ")[0] == wert, (name, a)


@pytest.mark.parametrize("zeilen", [
    ("Rechnung RE-2026-1", "Netto 1.000 €", "MwSt 19 % 190 €", "Brutto 1.190 €"),
    ("Rechnung", "Rechnungsnummer: RE-12345", "Netto 7 % 100,00 €", "Netto 19 % 200,00 €", "MwSt 7 % 7,00 €", "MwSt 19 % 38,00 €", "Gesamtbetrag 345,00 €"),
    ("Rechnung Nr. 2026-311", "Total exkl. MWST CHF 1'000.00", "MWST 8.1% CHF 81.00", "Total inkl. MWST CHF 1'081.00"),
    ("Rechnung RE-2026-1", "Gesamtbetrag inkl. 19 % MwSt. 1.190,00 €"),
    ("Rechnung RE-2026-1", "Nettopreis 12,50 €", "Gesamtpreis netto 125,00 €", "Gesamtpreis brutto 148,75 €"),
    ("Gutschrift", "Gutschriftsnummer: GS-2026-3", "Gutschriftsdatum: 05.12.2026", "Netto -50,00 €", "USt 19 % -9,50 €", "Gesamtbetrag -59,50 €"),
    ("Gutschrift GS-2026-3 zu Rechnung RE-2026-17 vom 01.12.2026", "Netto -50,00 €", "USt 19 % -9,50 €", "Gesamt -59,50 €"),
    ("Lieferschein LS-77", "Datum: 28.11.2026", "Rechnung folgt", "Bruttogewicht 14,00 kg", "Nettogewicht 12,00 kg"),
    ("Rechnung", "Beleg-Nr. 2026-4711", "Belegdatum: 05.12.2026", "Gesamtbetrag 11,00 €"),
    ("Rechnung RE-2026-1", "Netto 1.000,00 €", "MwSt 19 % 190,00 €", "Brutto 1.190,00 €", "Rechnung RE-2026-2", "Netto 100,00 €", "MwSt 19 % 19,00 €", "Brutto 119,00 €"),
])
def test_nennt_die_karte_etwas_anderes_bleibt_der_abgleich_offen(tmp_path, zeilen):
    karte, angaben = karte_und_abgleich(tmp_path, "r.pdf", pdf(*zeilen))
    assert widersprueche(karte, angaben) == []


@pytest.mark.parametrize("name", ["eb4", "gutschrift", "kreditnote", "zugferd", "zugferd_anders"])
def test_karte_und_abgleich_lesen_dieselben_formate_der_e_rechnung(tmp_path, name):
    inhalt = {"eb4": EBINTERFACE.replace(b"schema/6p1", b"schema/4p3").replace(b"TaxableAmount", b"TaxedAmount").replace(b'TaxPercent TaxCategoryCode="S"', b"VATRate").replace(b"TaxPercent", b"VATRate")
              .replace(b"<Tax><TaxItem>", b"<Tax><VAT><VATItem>").replace(b"</TaxItem></Tax>", b"</VATItem></VAT></Tax>").replace(b"TaxAmount>", b"Amount>"),
              "gutschrift": xml("GS-3").replace(b"<ram:TypeCode>380<", b"<ram:TypeCode>381<"), "zugferd": pdf(*rechnung(), anhang=xml()),
              "kreditnote": UBL.replace(b"Invoice-2", b"CreditNote-2").replace(b"<Invoice ", b"<CreditNote ").replace(b"</Invoice>", b"</CreditNote>").replace(b"InvoiceLine", b"CreditNoteLine").replace(b"InvoicedQuantity", b"CreditedQuantity"),
              "zugferd_anders": pdf(*rechnung("RE-9", netto="1.100,00", steuer="209,00", brutto="1.309,00"), anhang=xml())}[name]
    karte, angaben = karte_und_abgleich(tmp_path, "r.pdf" if inhalt.startswith(b"%PDF") else "r.xml", inhalt)
    assert set(A._GELD) <= set(karte) and widersprueche(karte, angaben) == []
    assert (angaben["Brutto"].wert is None) is (name == "zugferd_anders") and angaben["Steuersatz"].zeige == ("20 %" if name == "eb4" else "19 %")
    if name == "kreditnote":
        assert angaben["Gutschriftsnummer"].zeige == "RE-7" and len(A._lies(tmp_path / "r.xml").positionen) == 1


# ---------------------------------------------------------------- Scan
@pytest.fixture()
def scan(monkeypatch):
    texte = []
    monkeypatch.setattr(B, "ocr_verfuegbar", lambda: True)
    monkeypatch.setattr(B, "_seite_als_bild", lambda *a: None)
    monkeypatch.setattr(B, "_erkenne_text", lambda bild: texte[0])
    return texte


def test_aus_einem_scan_ist_nur_abweichend_was_rechenprobe_oder_pruefziffer_bestaetigt(ab, scan):
    scan.append("\n".join(rechnung("RE-1O7", netto="1.100,00", steuer="209,00", brutto="1.309,00")).replace("0130 00", "0130 08"))
    e = ab(a_pdf=pdf(" "), b_pdf=rechnung("RE-107"))
    u = urteile(e)
    assert u["Brutto"] == "abweichend" and u["USt-IdNr."] == "gleich" and u["Rechnungsdatum"] == "gleich"
    assert u["Rechnungsnummer"] == "nicht eindeutig" and u["IBAN"] == "nicht eindeutig" and any("a.pdf" in h for h in e["hinweise"])


# ---------------------------------------------------------------- was gelesen wird und was nicht
@pytest.mark.parametrize("text,netto,steuer,brutto", [
    ("Netto 1.000,00 € MwSt 190,00 € Brutto 1.190,00 €", "1000.00", "190.00", "1190.00"),
    ("1.000,00 € netto + 190,00 € MwSt = 1.190,00 € brutto", "1000.00", "190.00", "1190.00"),
    ("Gesamtbetrag inkl. 19 % MwSt. 1.190,00 €", None, None, "1190.00"),
    ("Gesamtbetrag 1.190,00 € inkl. 19 % MwSt.", None, None, "1190.00"),
    ("Gesamtbetrag 1.190,00 € inkl. 19 % MwSt. 190,00 €", None, "190.00", "1190.00"),
    ("Gesamtbetrag 1.000,00 € zzgl. 19 % MwSt.", "1000.00", None, None),
    ("Gesamtbetrag netto 1.000,00 €", "1000.00", None, None),
    ("Angebotssumme 1.000,00 € netto, 1.190,00 € brutto", "1000.00", None, "1190.00"),
    ("Netto:\nUSt 19 %:\nBrutto:\n1.000,00 €\n190,00 €\n1.190,00 €", "1000.00", "190.00", "1190.00"),
    ("Nettobetrag\n1.000,00 €\nBruttobetrag\n1.190,00 €", "1000.00", None, "1190.00"),
    ("Netto  USt  Brutto\n1.000,00  190,00  1.190,00 EUR", "1000.00", "190.00", "1190.00"),
    ("Zwischensumme 1.100,00 €\nRabatt -100,00 €\nNetto 1.000,00 €\n19 % MwSt. auf 1.000,00 190,00 €\nZu zahlen 1.190,00 €", "1000.00", "190.00", "1190.00"),
    ("Total CHF 1'081.00\nSubtotal netto CHF 1'000.00\n8,1 % MwSt. CHF 81.00", "1000.00", "81.00", "1081.00"),
    ("Netto € 1.000,–\nUSt. 20 % € 200,–\nGesamtbetrag € 1.200,–", "1000", "200", "1200"),
    ("Gutschriftsbetrag\nNetto -100,00 €\nMwSt. 19 % -19,00 €\nBrutto -119,00 €", "-100.00", "-19.00", "-119.00"),
    ("Brutto 119,00- EUR", None, None, "-119.00"),
    ("MwSt-Satz Netto MwSt Brutto\n19 % 510,00 € 96,90 € 606,90 €\nRechnungsbetrag 606,90 €", "510.00", "96.90", "606.90"),
    ("Satz | Netto | MwSt | Brutto\n7 % | 100,00 € | 7,00 € | 107,00 €\n19 % | 200,00 € | 38,00 € | 238,00 €\nRechnungsbetrag 345,00 €", "300.00", "45.00", "345.00"),
    ("Nettopreis pro Stück 12,50 €\nGesamtpreis netto 125,00 €\nGesamtpreis brutto 148,75 €", "125.00", None, "148.75"),
    ("Summe netto 10.000,00 €\nUmsatzsteuer 19 % 1.900,00 €\nGesamtbetrag 11.900,00 €\nabzgl. Abschlag -5.950,00 €\nZahlbetrag 5.950,00 €", "10000.00", "1900.00", "11900.00"),
    ("Nettogewicht 12,50 kg\nBruttogewicht 14,00 kg\nGewicht netto 12,50 kg", None, None, None),
    ("Brutto am 05.12.2026 fällig in 30 Tagen, 2 % Skonto", None, None, None),
])
def test_betraege_im_text(text, netto, steuer, brutto):
    f = A.betraege(text, False)
    for angabe, soll in (("Netto", netto), ("Umsatzsteuer", steuer), ("Brutto", brutto)):
        ist = f.get(angabe)
        assert (ist.wert[0] if ist and ist.wert else None) == (Decimal(soll) if soll else None), (angabe, ist)
        assert ist is None or ist.wert is None or isinstance(ist.wert[0], Decimal)


@pytest.mark.parametrize("text", ["Gesamt zzgl. 19 % MwSt. 1.000,00 €", "Netto 1.000,00 € MwSt\n", "Brutto:\n1.000,00 €\n190,00 €", "Netto 1.190,00 €\nBrutto 1.000,00 €", "USt 19 % 1.190,00 €\nBrutto 1.190,00 €", "Brutto 1.000,00 € 1.190,00 €"])
def test_mehrdeutige_zeilen_ergeben_keinen_wert(text):
    assert all(f.wert is None for f in A.betraege(text, False).values()), A.betraege(text, False)


@pytest.mark.parametrize("text,angabe,soll", [
    ("Rechnungsnummer: RE-7  Kundennummer: 10023", "Rechnungsnummer", "RE-7"),
    ("Rechnungsnummer: RE-7  Kundennummer: 10023", "Kundennummer", "10023"),
    ("Rechnung Nr. 4711 vom 05.12.2026", "Rechnungsnummer", "4711"),
    ("Rechnung Nr. 4711 vom 05.12.2026", "Rechnungsdatum", "05.12.2026"),
    ("Rechnung RE-2026-017", "Rechnungsnummer", "RE-2026-017"),
    ("Rechnung Nr. 2026-311", "Rechnungsnummer", "2026-311"),
    ("Schlussrechnung Nr. SR-2026/88", "Rechnungsnummer", "SR-2026/88"),
    ("Rechnungsnummer Kundennummer Datum\nRE-7 10023 05.12.2026", "Kundennummer", "10023"),
    ("Rechnung\nRechnungsnummer | Kundennummer | Datum\nRE-7 | 10023 | 05.12.2026", "Rechnungsdatum", "05.12.2026"),
    ("Gutschrift GS-3 zu Rechnung RE-17 vom 01.12.2026", "Gutschriftsnummer", "GS-3"),
    ("Gutschrift GS-3 zu Rechnung RE-17 vom 01.12.2026", "Rechnungsdatum", "01.12.2026"),
    ("Rechnungsnummer\nRE-7\nRechnungsdatum\n5. Dezember 2026", "Rechnungsdatum", "05.12.2026"),
    ("Ihre Bestellung Nr. B/118 vom 2026-11-20", "Bestellnummer", "B/118"),
    ("Ihre Bestellung Nr. B/118 vom 2026-11-20", "Bestelldatum", "20.11.2026"),
    ("Lieferschein-Nr. LS-9, geliefert am 30.11.2026", "Lieferscheinnummer", "LS-9"),
    ("Kd.-Nr. 10023", "Kundennummer", "10023"),
    ("zahlbar bis zum 19.12.2026", "Fällig am", "19.12.2026"),
])
def test_nummern_und_daten_im_text(text, angabe, soll):
    f = A._nummern_und_daten(text, False)
    assert f[angabe].wert is not None and f[angabe].zeige == soll, f


@pytest.mark.parametrize("text,angabe", [
    ("Rechnungsnummer: 47 11", "Rechnungsnummer"),
    ("Rechnungsnummer: RE-7\nStorno zu Rechnung Nr. RE-6", "Rechnungsnummer"),
    ("Rechnungsdatum: 31.02.2026", "Rechnungsdatum"),
    ("Lieferdatum: 01.11.2026 bis 30.11.2026", "Liefer- oder Leistungsdatum"),
    ("Zahlbar bis 20.12.2026 abzüglich 2 % Skonto", "Fällig am"),
])
def test_unklare_nummern_und_daten_bleiben_offen(text, angabe):
    f = A._nummern_und_daten(text, False)
    assert f[angabe].wert is None and f[angabe].zeige and f[angabe].grund, f


def test_ein_erwaehnter_beleg_leiht_sein_datum_nicht_aus_und_ein_jahr_ist_keine_nummer():
    assert "Gutschriftsdatum" not in A._nummern_und_daten("Gutschrift GS-3 zu Rechnung RE-17 vom 01.12.2026", False)
    assert A._nummern_und_daten("Angebot 2026 für Ihr Büro", False) == {}
    assert A.aus_text("Zahlungserinnerung\nRechnung RE-17 vom 01.11.2026 über 1.190,00 €", False)[1] == "Mahnung"


def test_getrennte_spalten_ordnen_keine_fremde_nummer_zu():
    f = A._nummern_und_daten("Rechnungsnummer:\nKundennummer:\nRE-7\n10023\nRechnungsadresse Musterweg 5", False)
    assert f == {}, f


def test_eine_iban_mit_angehaengtem_wort_wird_richtig_abgegrenzt():
    f = A._kennungen("IBAN AT61 1904 3002 3457 3201 BIC OPSKATWW, IBAN DE89370400440532013000 COBADEFF, UID ATU13585627", False)[0]
    assert f["IBAN"].wert == {"AT611904300234573201", "DE89370400440532013000"} and f["USt-IdNr."].wert == {"ATU13585627"}


def test_langer_sinnloser_text_haelt_den_abgleich_nicht_auf():
    t0 = time.monotonic()
    for muster in ("1 234 567 890 ", "Netto ", "Rechnung Nr. ", "DE12 ", "- - - ", "A" * 50, "1.234,5"):
        text = muster * (30_000 // len(muster))
        A.aus_text(text, False)
        A.aus_text(text.replace(" ", "\n"), False)
    assert time.monotonic() - t0 < 15


# ---------------------------------------------------------------- Inhalte und Fehler
def test_html_in_einem_feldwert_kommt_als_text_unveraendert_zurueck(ab):
    boese = '<img src=x onerror="alert(1)">'
    e = ab(a_xlsx=tabelle((boese, 1, 10), ("Fliesen", 1, 1000)), b_xml=xml())
    assert zeile(e, f"Position „{boese}“")["urteil"] == "nur in einer Datei gefunden"
    seite = SEITE.read_text(encoding="utf-8")
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|DOMParser|createContextualFragment", seite)


@pytest.mark.parametrize("name,inhalt", [("kaputt.pdf", b"%PDF-1.4 kaputt"), ("kaputt.docx", b"PK\x03\x04kaputt"), ("kaputt.xlsx", b"nichts"), ("kein.xml", b"<a><b/></a>"), ("gefahr.xml", b'<!DOCTYPE x [<!ENTITY a "b">]><x/>'),
                                         ("alt.xml", b'<Invoice xmlns="http://www.ebinterface.at/schema/3p02/"/>'), ("nurhuelle.xml", b'<Invoice xmlns="http://www.ebinterface.at/schema/4p3/"/>'), ("text.txt", b"Brutto 1,00"), ("leer.pdf", None), ("weg.pdf", "fehlt")])
def test_eine_unlesbare_datei_ist_ein_satz_mit_ihrem_namen(tmp_path, monkeypatch, name, inhalt):
    monkeypatch.setattr(B, "ocr_verfuegbar", lambda: False)
    gut, p = tmp_path / "gut.pdf", tmp_path / name
    gut.write_bytes(pdf(*rechnung()))
    if inhalt != "fehlt":
        p.write_bytes(pdf(" ") if inhalt is None else inhalt)
    with pytest.raises(ValueError) as e:
        A.vergleiche([gut, p])
    satz = str(e.value)
    assert type(e.value) is ValueError and name in satz and satz.endswith(".") and str(tmp_path) not in satz and not re.search(r"(?i)traceback|error|refused|not |xml version", satz), satz


def test_die_zahl_der_dateien_ist_begrenzt(tmp_path):
    pfade = []
    for i in range(6):
        p = tmp_path / f"{i}.pdf"
        p.write_bytes(pdf(*rechnung()))
        pfade.append(p)
    for falsch, wort in (([], "zwei"), (pfade[:1], "zwei"), (pfade, "fünf"), ([pfade[0], pfade[0]], "verschiedene")):
        with pytest.raises(ValueError, match=wort):
            A.vergleiche(falsch)
    assert len(A.vergleiche(pfade[:5])["dateien"]) == 5


def test_ohne_gemeinsame_angaben_wird_nichts_behauptet(ab):
    e = ab(a_pdf=("Liebe Kolleginnen und Kollegen,", "am Montag um 10 Uhr treffen wir uns im großen Saal."), b_pdf=("Protokoll der Sitzung", "Es waren 25 Personen anwesend."))
    assert e["zeilen"] == [] and "keine" in e["zusammenfassung"].lower() and "Keine Abweichung" not in e["zusammenfassung"] + e["kurztext"]


# ---------------------------------------------------------------- Oberfläche (statisch)
def test_die_seite_bietet_den_abgleich_und_das_kopieren_auch_ohne_zwischenablage_schnittstelle():
    seite = SEITE.read_text(encoding="utf-8")
    assert "/v1/abgleich" in seite and "Belege abgleichen" in seite and 'type = "checkbox"' in seite
    assert "navigator.clipboard" in seite and 'execCommand("copy")' in seite and "Kopieren" in seite and "kurztext" in seite
    assert 'scope' in seite and "max-width: 40rem" in seite, "Tabelle mit Kopfzellen, schmal gestapelt"
    for wort in A.URTEILE:
        assert f'"{wort}"' in seite, wort
