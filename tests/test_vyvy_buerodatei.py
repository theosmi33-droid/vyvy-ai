"""Büro-Dateien mit Round-Trip (vyvy_core/buerodatei.py): lesen, gezielt ändern, schreiben, erneut lesen; unberührtes bleibt. Fälle aus DE, AT und CH in EUR und CHF; Summen als geschützte Werte."""

import io
from datetime import date
from decimal import Decimal as D

import pytest

from vyvy_core import buerodatei as B
from vyvy_core import einvoice
from vyvy_core import geschuetzt as G

DE = B.Partei("Muster Bau GmbH", "Hauptstraße 1", "10115", "Berlin", "DE", "DE136695976")
AT = B.Partei("Alpen Handel GmbH", "Ring 2", "1010", "Wien", "AT", "ATU13585627")
CH = B.Partei("Seeblick AG", "Bahnhofstrasse 5", "8001", "Zürich", "CH", "CHE-116.281.710 MWST")


# ---------------------------------------------------------------- Summen
@pytest.mark.parametrize("positionen,waehrung,netto,steuer,brutto", [
    ([B.Position("Fliesen", D(6), D("85.00"), D(19)), B.Position("Material", D(1), D("120.50"), D(19))], "EUR", "630.50", "119.80", "750.30"),  # 119,795 rundet auf 119,80
    ([B.Position("Beratung", D(3), D("110.00"), D(20))], "EUR", "330.00", "66.00", "396.00"),
    ([B.Position("Offerte", D(4), D("240.00"), D("8.1"))], "CHF", "960.00", "77.76", "1037.76"),
    ([B.Position("Lieferung", D(2), D("19.99"), D(7)), B.Position("Gerät", D(1), D("99.00"), D(19))], "EUR", "138.98", "21.61", "160.59"),  # zwei Sätze: 2,7986 → 2,80 und 18,81, Steuer je Satz gerundet
])
def test_summen_sind_geschuetzte_werte_mit_kaufmaennischer_rundung_je_steuersatz(positionen, waehrung, netto, steuer, brutto):
    s = B.summen(positionen, waehrung)
    assert (s["gesamt_netto"].betrag, s["steuer"].betrag, s["gesamt_brutto"].betrag) == (D(netto), D(steuer), D(brutto))
    assert isinstance(s["gesamt_brutto"], G.Wert) and s["gesamt_brutto"].waehrung == waehrung and s["gesamt_brutto"].bedeutung == "brutto"


# ---------------------------------------------------------------- Word
def _docx(pfad):
    from docx import Document
    from docx.shared import Pt

    d = Document()
    d.add_heading("Angebot 2026-017", 1)
    p = d.add_paragraph()
    p.add_run("Wir bieten ")
    fett = p.add_run("sechs Positionen")  # zwei Läufe: der Ersatz geht über die Laufgrenze
    fett.bold = True
    fett.font.size = Pt(13)
    p.add_run(" zu je 85 Euro netto an.")
    d.add_paragraph("Zahlbar innerhalb von 14 Tagen.")
    t = d.add_table(rows=2, cols=3)
    for i, w in enumerate(("Position", "Menge", "Preis")):
        t.rows[0].cells[i].text = w
    for i, w in enumerate(("Fliesen", "6", "85,00")):
        t.rows[1].cells[i].text = w
    d.sections[0].footer.paragraphs[0].text = "Seite 1 – Angebot 2026-017"
    d.save(str(pfad))


def test_word_ersetzt_ueber_laufgrenzen_in_tabelle_und_fusszeile_und_laesst_den_rest_unberuehrt(tmp_path):
    q, z = tmp_path / "angebot.docx", tmp_path / "angebot-neu.docx"
    _docx(q)
    vorher = B.lies_docx(q)
    n = B.aendere_docx(q, z, {"sechs Positionen": "acht Positionen", "2026-017": "2026-018", "6": "8"})
    nachher = B.lies_docx(z)
    assert n["sechs Positionen"] == 1 and n["2026-017"] >= 2 and nachher["absaetze"][1] == "Wir bieten acht Positionen zu je 85 Euro netto an."
    assert nachher["absaetze"][2] == vorher["absaetze"][2] == "Zahlbar innerhalb von 14 Tagen."  # unberührter Absatz
    assert nachher["tabellen"][0][1] == ["Fliesen", "8", "85,00"] and nachher["tabellen"][0][0] == vorher["tabellen"][0][0]
    from docx import Document

    neu = Document(str(z))
    laeufe = neu.paragraphs[1].runs
    assert any(r.bold and r.font.size.pt == 13 for r in laeufe)  # die Formatierung des ersten betroffenen Laufs bleibt
    assert "2026-018" in neu.sections[0].footer.paragraphs[0].text
    assert B.lies_docx(q) == vorher  # die Quelle ist unverändert


def test_word_ein_ersatz_ohne_treffer_ist_ein_fehler_und_schreibt_nichts(tmp_path):
    q, z = tmp_path / "a.docx", tmp_path / "b.docx"
    _docx(q)
    with pytest.raises(LookupError, match="Nicht gefunden"):
        B.aendere_docx(q, z, {"sechs Positionen": "acht Positionen", "gibt es nicht": "x"})
    assert not z.exists()
    with pytest.raises(ValueError):
        B.aendere_docx(q, q, {"Angebot": "Offerte"})


# ---------------------------------------------------------------- Excel
def _xlsx(pfad, satz="0.19"):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Angebot"
    ws.append(["Position", "Menge", "Einzelpreis", "Gesamt"])
    ws.append(["Fliesen", 6, 85, "=B2*C2"])
    ws.append(["Material", 1, 120.5, "=B3*C3"])
    ws["D5"] = "=SUM(D2:D3)"
    ws["D6"] = f"=ROUND(D5*{satz},2)"
    ws["D7"] = "=D5+D6"
    ws["C2"].number_format = '#,##0.00 "€"'
    ws.column_dimensions["A"].width = 30
    wb.save(str(pfad))


def test_excel_aendert_nur_die_genannte_zelle_formeln_und_formate_bleiben_und_das_programm_rechnet_die_summen(tmp_path):
    q, z = tmp_path / "angebot.xlsx", tmp_path / "angebot-neu.xlsx"
    _xlsx(q)
    assert B.berechne_xlsx(q) == {("Angebot", "D2"): D("510"), ("Angebot", "D3"): D("120.5"), ("Angebot", "D5"): D("630.5"), ("Angebot", "D6"): D("119.80"), ("Angebot", "D7"): D("750.30")}
    B.aendere_xlsx(q, z, {("Angebot", "B2"): 8})
    vorher, nachher = B.lies_xlsx(q)["Angebot"], B.lies_xlsx(z)["Angebot"]
    assert nachher["B2"] == 8 and {k: v for k, v in nachher.items() if k != "B2"} == {k: v for k, v in vorher.items() if k != "B2"}  # nichts sonst hat sich geändert, auch keine Formel
    erg = B.berechne_xlsx(z)
    s = B.summen([B.Position("Fliesen", D(8), D(85), D(19)), B.Position("Material", D(1), D("120.5"), D(19))])
    assert (erg[("Angebot", "D5")], erg[("Angebot", "D6")], erg[("Angebot", "D7")]) == (s["gesamt_netto"].betrag, s["steuer"].betrag, s["gesamt_brutto"].betrag) == (D("800.5"), D("152.10"), D("952.60"))
    from openpyxl import load_workbook

    wb = load_workbook(str(z))
    assert wb["Angebot"]["C2"].number_format == '#,##0.00 "€"' and wb["Angebot"].column_dimensions["A"].width == 30 and wb.calculation.fullCalcOnLoad is True
    assert B.lies_xlsx(q)["Angebot"] == vorher


def test_excel_schweiz_chf_mit_81_prozent_und_unbekannte_funktionen_werden_nicht_geraten(tmp_path):
    q = tmp_path / "offerte.xlsx"
    _xlsx(q, "0.081")
    assert B.berechne_xlsx(q)[("Angebot", "D6")] == D("51.07")  # 630,50 × 8,1 % = 51,07
    from openpyxl import load_workbook

    wb = load_workbook(str(q))
    wb["Angebot"]["D8"] = "=VLOOKUP(B2,A1:B3,2,0)"
    wb.save(str(q))
    with pytest.raises(ValueError, match="D8"):
        B.berechne_xlsx(q)
    with pytest.raises(LookupError):
        B.aendere_xlsx(q, tmp_path / "x.xlsx", {("Gibtsnicht", "A1"): 1})


# ---------------------------------------------------------------- PDF
def _pdf(pfad):
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(pfad))
    c.drawString(72, 780, "Anmeldung – Seite eins")
    c.acroForm.textfield(name="firma", x=72, y=700, width=250, height=20, value="")
    c.acroForm.textfield(name="ort", x=72, y=660, width=250, height=20, value="")
    c.showPage()
    c.drawString(72, 780, "Hinweise – Seite zwei")
    c.showPage()
    c.drawString(72, 780, "Anhang – Seite drei")
    c.showPage()
    c.save()


def test_pdf_fuellt_felder_entfernt_seiten_und_stempelt_der_rest_bleibt_lesbar_gleich(tmp_path):
    q, z = tmp_path / "formular.pdf", tmp_path / "formular-neu.pdf"
    _pdf(q)
    vorher = B.lies_pdf(q)
    B.aendere_pdf(q, z, felder={"firma": "Muster Bau GmbH", "ort": "Zürich"}, entferne_seiten=(2,), stempel="Entwurf 19.12.2026")
    nachher = B.lies_pdf(z)
    assert len(vorher["seiten"]) == 3 and len(nachher["seiten"]) == 2
    assert nachher["felder"]["firma"] == "Muster Bau GmbH" and nachher["felder"]["ort"] == "Zürich"
    assert "Anmeldung – Seite eins" in nachher["seiten"][0] and "Anhang – Seite drei" in nachher["seiten"][1] and "Hinweise" not in "".join(nachher["seiten"])
    assert all("Entwurf 19.12.2026" in s for s in nachher["seiten"])
    assert B.lies_pdf(q) == vorher


def test_pdf_ein_unbekanntes_feld_oder_eine_fehlende_seite_ist_ein_fehler(tmp_path):
    q = tmp_path / "f.pdf"
    _pdf(q)
    with pytest.raises(LookupError, match="Formularfeld"):
        B.aendere_pdf(q, tmp_path / "x.pdf", felder={"gibtsnicht": "x"})
    with pytest.raises(LookupError, match="Seite 9"):
        B.aendere_pdf(q, tmp_path / "x.pdf", entferne_seiten=(9,))
    assert not (tmp_path / "x.pdf").exists()


# ---------------------------------------------------------------- E-Rechnung
@pytest.mark.parametrize("verk,kauf,waehrung,satz,iban", [
    (DE, AT, "EUR", D(19), "DE89370400440532013000"),
    (AT, DE, "EUR", D(20), "AT611904300234573201"),
    (CH, DE, "CHF", D("8.1"), "CH9300762011623852957"),
])
def test_e_rechnung_baut_liest_aendert_und_die_summen_stimmen_mit_den_zeilen_und_dem_parser_ueberein(verk, kauf, waehrung, satz, iban):
    r = B.Rechnung("RE-2026-001", date(2026, 12, 19), waehrung, verk, kauf, [B.Position("Fliesen verlegen", D(6), D("85.00"), satz), B.Position("Material", D(1), D("120.50"), satz)], iban)
    xml = B.baue_rechnung(r)
    inv = einvoice.parse(xml)
    s = r.summen()
    assert (inv.net, inv.tax, inv.gross, inv.currency, inv.problems) == (s["gesamt_netto"].betrag, s["steuer"].betrag, s["gesamt_brutto"].betrag, waehrung, [])
    assert B.lies_rechnung(xml) == r
    neu = B.aendere_rechnung(xml, 1, menge=D(8))
    r2 = B.lies_rechnung(neu)
    assert r2.positionen[0].menge == D(8) and r2.positionen[1:] == r.positionen[1:] and (r2.nummer, r2.datum, r2.verkaeufer, r2.kaeufer, r2.iban) == (r.nummer, r.datum, verk, kauf, iban)
    inv2, s2 = einvoice.parse(neu), r2.summen()
    assert (inv2.net, inv2.tax, inv2.gross) == (s2["gesamt_netto"].betrag, s2["steuer"].betrag, s2["gesamt_brutto"].betrag) and inv2.gross > inv.gross and inv2.problems == []
    assert B.lies_rechnung(xml) == r  # die Quelle ist unverändert


def test_e_rechnung_unbekannte_position_und_gefaehrliches_xml_werden_abgelehnt():
    r = B.Rechnung("RE-1", date(2026, 12, 19), "EUR", DE, AT, [B.Position("Beratung", D(3), D("110.00"), D(20))])
    xml = B.baue_rechnung(r)
    with pytest.raises(LookupError):
        B.aendere_rechnung(xml, 2, menge=D(1))
    with pytest.raises(einvoice.EInvoiceError):
        B.lies_rechnung(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x/>')
    with pytest.raises(ValueError):
        B.baue_rechnung(B.Rechnung("RE-2", date(2026, 12, 19), "EUR", DE, AT, []))
    assert io.BytesIO(xml).read(5) == b"<?xml"
