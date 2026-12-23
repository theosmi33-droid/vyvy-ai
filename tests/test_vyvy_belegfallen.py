"""Lesefehler, die andere Projekte schon behoben haben, an unseren Lesern nachgestellt: Schweizer Tausenderzeichen, Vorzeichen, Word-Textfelder und Inhaltssteuerelemente, Preis je 100 Stück, Gutschrift, Stempel auf Scans.

Ein falscher Betrag ist schlimmer als keiner: Jeder Fall verlangt den richtigen Wert oder gar keinen. Vorbilder: invoice2data 810 und 816, Mustang 1303, KoSIT 58, python-docx 1018, docling 1538, 3843 und 4382,
Paperless 13859. Nachweisstand: selbst erzeugte Dateien; Texterkennung als Attrappe."""

import datetime as dt
import io
import re
import zipfile
from decimal import Decimal

import docx
import pytest
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

from tests.test_vyvy_faktenkarte import felder, lege, pdf
from vyvy_core import belegabgleich as BA
from vyvy_core import buerodatei as B
from vyvy_core import bueroweg as BW
from vyvy_core import faktenkarte as F


def karte_aus_text(tmp_path, monkeypatch, *zeilen: str) -> dict:
    """Die Karte einer PDF mit genau diesem Text; die Schrift der Testdatei kennt nicht jedes Zeichen."""
    monkeypatch.setattr(B, "_text_der_seiten", lambda r: ["\n".join(zeilen)])
    return F.karte(lege(tmp_path, "r.pdf", pdf("Platzhalter mit genug Text für eine Textschicht")))


# ---------------------------------------------------------------- Beträge
@pytest.mark.parametrize("zeichen", ["’", "‘", "´", "`", "′", "\u202f", "\u2009", "'"])
def test_ein_schweizer_tausenderzeichen_macht_aus_tausend_nie_null(tmp_path, monkeypatch, zeichen):
    k = karte_aus_text(tmp_path, monkeypatch, "Rechnung", "Rechnungsnummer: RE-1", f"Netto CHF 1{zeichen}000.00", "MwSt 8.1 % CHF 81.00", f"Gesamtbetrag brutto CHF 1{zeichen}081.00")
    f = felder(k)
    assert (f["Netto"].split(" ")[0], f["Umsatzsteuer"].split(" ")[0], f["Brutto"].split(" ")[0]) == ("1.000,00", "81,00", "1.081,00")


def test_ein_unlesbares_zeichen_im_betrag_ergibt_keinen_betrag(tmp_path, monkeypatch):
    k = karte_aus_text(tmp_path, monkeypatch, "Rechnung", "Rechnungsnummer: RE-1", "Netto CHF 1\ufffd000.00", "MwSt 8.1 % CHF 81.00", "Gesamtbetrag brutto CHF 1\ufffd081.00")
    f = felder(k)
    assert f.get("Netto", "") == "" and f.get("Brutto", "") == "" and not any("ergeben Brutto" in p["text"] for p in k["pruefungen"] if p["ok"])


@pytest.mark.parametrize("schreibe", [lambda x: f"{x} -", lambda x: f"– {x}", lambda x: f"({x})", lambda x: f"- {x}"])
def test_ein_unklares_vorzeichen_wird_nie_als_forderung_gelesen(tmp_path, monkeypatch, schreibe):
    k = karte_aus_text(tmp_path, monkeypatch, "Rechnungskorrektur", "Rechnungsnummer: RE-1", f"Netto {schreibe('1.000,00')}", f"Umsatzsteuer 19 % {schreibe('190,00')}", f"Gesamtbetrag {schreibe('1.190,00')}")
    for name in ("Netto", "Umsatzsteuer", "Brutto"):
        assert felder(k).get(name, "-").startswith("-"), (name, felder(k))
    assert not any(p["ok"] and "ergeben" in p["text"] for p in k["pruefungen"]) or felder(k)["Brutto"].startswith("-")


def test_eindeutige_vorzeichen_und_klammern_mit_text_bleiben_wie_bisher(tmp_path, monkeypatch):
    for minus in ("-1.190,00", "1.190,00-", "–1.190,00"):
        assert BA.betraege(f"Gesamtbetrag {minus} Euro", False)["Brutto"].wert[0] == Decimal("-1190.00"), minus
    assert BA.betraege("Gesamtbetrag 1.190,00 Euro (inkl. 190,00 Euro MwSt.)", False)["Brutto"].wert[0] == Decimal("1190.00")


@pytest.mark.parametrize("roh, soll", [("0.500", "0.500"), ("0.125", "0.125"), ("-0.250", "-0.250"), (".750", "0.750"), ("0,500", "0.500"), ("1.500", "1500"), ("0.5", "0.5"), ("12.450,00", "12450.00")])
def test_ein_punkt_nach_einer_null_ist_ein_komma(roh, soll):
    assert B.lies_zahl(roh) == Decimal(soll)


def test_eine_halbe_stueckzahl_ergibt_die_haelfte(tmp_path):
    partei = {"name": "A", "strasse": "W 1", "plz": "10115", "ort": "Berlin", "land": "DE"}
    text = BW.fuehre_aus_dict({"aktion": "erechnung_bauen", "nummer": "R1", "datum": "2026-12-01", "waehrung": "EUR", "verkaeufer": partei, "kaeufer": partei,
                               "positionen": [{"bezeichnung": "Honig", "menge": "0.500", "einzelpreis": "100,00", "satz": "19"}], "ziel": "r.xml"}, tmp_path).text
    assert "Netto 50,00 EUR" in text


# ---------------------------------------------------------------- E-Rechnung
def erechnung(menge="1", preis="100.00") -> str:
    p = B.Partei("Muster GmbH", "Weg 1", "10115", "Berlin", "DE")
    xml = B.baue_rechnung(B.Rechnung("RE-1", dt.date(2026, 12, 2), "EUR", p, p, [B.Position("Schrauben", Decimal(menge), Decimal(preis), Decimal(19))]))
    return xml.decode() if isinstance(xml, bytes) else xml


def je_hundert() -> bytes:
    """200 Stück, 12,50 je 100: Zeilensumme 25,00."""
    x = erechnung("200", "0.125").replace("<ram:ChargeAmount>0.125</ram:ChargeAmount>", "<ram:ChargeAmount>12.50</ram:ChargeAmount>")
    x, n = re.subn(r'(<ram:NetPriceProductTradePrice>.*?<ram:BasisQuantity[^>]*>)1\.0000(<)', r"\g<1>100\2", x, flags=re.S)
    assert n == 1 and "12.50" in x
    return x.encode()


def test_ein_preis_je_hundert_stueck_wird_durch_hundert_geteilt(tmp_path):
    lege(tmp_path, "r.xml", je_hundert())
    text = BW.fuehre_aus_dict({"aktion": "erechnung_lesen", "datei": "r.xml"}, tmp_path).text
    assert "12,50 EUR je 100 = 25,00 EUR netto" in text and "2.500,00" not in text and "Hinweis zur Prüfung" not in text


@pytest.mark.parametrize("aendern, wort", [
    (lambda x: x.replace("<ram:TypeCode>380</ram:TypeCode>", "<ram:TypeCode>381</ram:TypeCode>", 1), "Gutschrift"),
    (lambda x: x.replace("<ram:DuePayableAmount>", "<ram:TotalPrepaidAmount>50.00</ram:TotalPrepaidAmount><ram:DuePayableAmount>", 1), "Anzahlung"),
    (lambda x: je_hundert().decode(), "Preis je mehrere")])
def test_was_beim_aendern_verloren_ginge_wird_abgelehnt(tmp_path, aendern, wort):
    lege(tmp_path, "r.xml", aendern(erechnung()).encode())
    with pytest.raises(ValueError, match=wort):
        BW.fuehre_aus_dict({"aktion": "erechnung_aendern", "datei": "r.xml", "position": 1, "menge": "2", "ziel": "neu.xml"}, tmp_path)
    assert not (tmp_path / "neu.xml").exists()


def test_eine_einfache_rechnung_laesst_sich_weiter_aendern(tmp_path):
    lege(tmp_path, "r.xml", erechnung().encode())
    assert "Netto 200,00 EUR" in BW.fuehre_aus_dict({"aktion": "erechnung_aendern", "datei": "r.xml", "position": 1, "menge": "2", "ziel": "neu.xml"}, tmp_path).text


# ---------------------------------------------------------------- Word
W = nsdecls("w")


def word(tmp_path, bau) -> dict:
    d = docx.Document()
    bau(d)
    d.save(tmp_path / "w.docx")
    return B.lies_docx(tmp_path / "w.docx")


def alles(x: dict) -> str:
    return "\n".join([*x["absaetze"], *(c for t in x["tabellen"] for z in t for c in z), *x["kopfzeilen"], *x["fusszeilen"]])


def test_ein_geschuetzter_bindestrich_bleibt_ein_minus(tmp_path):
    x = word(tmp_path, lambda d: d.element.body.insert(0, parse_xml(f'<w:p {W}><w:r><w:t xml:space="preserve">Gesamtbetrag </w:t><w:noBreakHyphen/><w:t>1.190,00 EUR, Nr. GS</w:t><w:noBreakHyphen/><w:t>17</w:t></w:r></w:p>')))
    assert "Gesamtbetrag -1.190,00 EUR, Nr. GS-17" in alles(x)


def test_absaetze_eines_textfelds_kleben_nicht_zusammen(tmp_path):
    feld = (f'<w:p {W} xmlns:v="urn:schemas-microsoft-com:vml"><w:r><w:t>Rechnung</w:t></w:r><w:r><w:pict><v:shape><v:textbox><w:txbxContent><w:p><w:r><w:t>Menge 2</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>500,00 EUR brutto</w:t></w:r></w:p></w:txbxContent></v:textbox></v:shape></w:pict></w:r><w:r><w:t>3 Seiten</w:t></w:r></w:p>')
    x = word(tmp_path, lambda d: d.element.body.insert(0, parse_xml(feld)))
    assert "2500,00" not in alles(x) and "brutto3" not in alles(x) and {"Rechnung", "Menge 2", "500,00 EUR brutto", "3 Seiten"} <= set(alles(x).splitlines())


def test_inhaltssteuerelemente_verschachtelte_tabellen_und_erste_kopfzeile_werden_gelesen(tmp_path):
    def bau(d):
        d.element.body.insert(0, parse_xml(f'<w:sdt {W}><w:sdtContent><w:p><w:r><w:t>Rechnungsbetrag 714,00 EUR</w:t></w:r></w:p></w:sdtContent></w:sdt>'))
        t = d.add_table(rows=1, cols=2)
        t.cell(0, 0).text, t.cell(0, 1).text = "Leistung", "Betrag"
        t._tbl.append(parse_xml(f'<w:sdt {W}><w:sdtContent><w:tr><w:tc><w:p><w:r><w:t>Montage</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>600,00 EUR</w:t></w:r></w:p></w:tc></w:tr></w:sdtContent></w:sdt>'))
        innen = t.cell(0, 1).add_table(rows=1, cols=1)
        innen.cell(0, 0).text = "in Euro"
        s = d.sections[0]
        s.different_first_page_header_footer = True
        s.first_page_header.paragraphs[0].text = "Kundennummer 4711"
        s.first_page_header.add_table(1, 1, docx.shared.Cm(5)).cell(0, 0).text = "Beleg 88"

    text = alles(word(tmp_path, bau))
    for soll in ("Rechnungsbetrag 714,00 EUR", "Montage", "600,00 EUR", "in Euro", "Kundennummer 4711", "Beleg 88"):
        assert soll in text, soll


def test_verschobener_text_steht_einmal_da(tmp_path):
    def bau(d):
        d.element.body.insert(0, parse_xml(f'<w:p {W}><w:moveFrom w:id="1" w:author="x"><w:r><w:t>Netto 5.000,00 EUR</w:t></w:r></w:moveFrom></w:p>'))
        d.element.body.insert(1, parse_xml(f'<w:p {W}><w:moveTo w:id="2" w:author="x"><w:r><w:t>Netto 5.000,00 EUR</w:t></w:r></w:moveTo></w:p>'))

    assert alles(word(tmp_path, bau)).count("5.000,00") == 1


# ---------------------------------------------------------------- Hochladen
def test_eine_datei_die_entpackt_riesig_ist_wird_schon_beim_hochladen_abgelehnt(monkeypatch):
    monkeypatch.setattr(BW, "MAX_ENTPACKT", 100_000)
    d, b = docx.Document(), io.BytesIO()
    d.save(b)
    with zipfile.ZipFile(b, "a", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/media/leer.bin", b"\0" * 200_000)
    with pytest.raises(ValueError, match="entpackt zu groß"):
        BW.untersuche("x.docx", b.getvalue())


def test_ein_scan_mit_eingangsstempel_wird_trotzdem_erkannt(tmp_path, monkeypatch):
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=(595, 842))
    c.drawImage(ImageReader(Image.new("L", (1654, 2339), 230)), 0, 0, 595, 842)
    c.drawString(60, 800, "Eingegangen am 05.12.2026, Buchhaltung")
    c.save()
    monkeypatch.setattr(B, "ocr_verfuegbar", lambda: True)
    monkeypatch.setattr(B, "_erkenne_text", lambda bild: "Rechnung\nRechnungsnummer: RE-9\nGesamtbetrag 119,00 Euro")
    assert any("Texterkennung" in h for h in BW.untersuche("s.pdf", b.getvalue()))
    assert felder(F.karte(lege(tmp_path, "s.pdf", b.getvalue())))["Brutto"].startswith("119,00")


def test_ein_logo_macht_aus_einer_textseite_keinen_scan(monkeypatch):
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=(595, 842))
    c.drawImage(ImageReader(Image.new("L", (1654, 2339), 230)), 400, 750, 100, 60)
    for i in range(12):
        c.drawString(60, 700 - 20 * i, f"Position {i}: Wartung der Anlage im Gebäude, 100,00 Euro")
    c.save()
    monkeypatch.setattr(B, "ocr_verfuegbar", lambda: True)
    assert BW.untersuche("t.pdf", b.getvalue()) == []


def test_die_pdf_bibliothek_ist_auf_einem_gepflegten_stand():
    """Ältere Fassungen beenden das Lesen mancher beschädigten Datei nicht (Sicherheitsmeldungen des Projekts, behoben bis 6.14.1)."""
    from tests.test_vyvy_dienst import D

    stand = re.search(r"^pypdf==(\d+)\.(\d+)", (D.LIZENZ.parent / "requirements.txt").read_text(encoding="utf-8"), re.M)
    assert tuple(map(int, stand.groups())) >= (6, 14)


# ---------------------------------------------------------------- Excel für das Modell
def test_eine_tabelle_kommt_mit_ergebnissen_und_in_deutscher_schreibweise_an(tmp_path):
    """Lauf 51180907907: Aus „E2==MAX(C2-B2,0)“ und „B2=7.9“ in einer einzigen Zeile las das 9B eine falsche Bestellliste und einen falschen Preisvergleich."""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Bestand"
    for z in (["Artikel", "Bestand", "Preis", "Satz", "Geprüft am", "Wert"], ["Schrauben | lang", 14, 7.9, 0.19, dt.datetime(2026, 12, 1), "=B2*C2"], ["Dübel", 5, 1.045, 0.07, None, "=B3*C3"]):
        ws.append(z)
    ws["D2"].number_format = ws["D3"].number_format = "0%"
    wb.save(tmp_path / "b.xlsx")
    text = BW.fuehre_aus_dict({"aktion": "xlsx_lesen", "datei": "b.xlsx"}, tmp_path).text
    assert "| 2 | Schrauben / lang | 14 | 7,90 | 19 % | 01.12.2026 | 110,60 |" in text and "| 3 | Dübel | 5 | 1,045 | 7 % |  | 5,225 |" in text
    assert text.endswith("Formeln: F2 =B2*C2; F3 =B3*C3")


def test_eine_nicht_rechenbare_formel_bleibt_als_formel_stehen(tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.append(["a", '=WENNFEHLER(A1,"x")'])
    wb.save(tmp_path / "b.xlsx")
    assert '=WENNFEHLER(A1,"x")' in BW.fuehre_aus_dict({"aktion": "xlsx_lesen", "datei": "b.xlsx"}, tmp_path).text
