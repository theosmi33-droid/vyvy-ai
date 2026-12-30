"""Härtung des Büro-Weges (vyvy_core/bueroweg.py, vyvy_core/buerodatei.py): Round-Trip mit unberührten Teilen, beschädigte und falsche Dateien, leere Angaben, Größen- und Rechteprüfung, Formeln.
Jede Ablehnung ist ein Satz für die Person (ValueError oder LookupError), nie ein Absturz und nie der Text einer Bibliothek mit Inhalt."""

import io
import os
import zipfile
from decimal import Decimal as D
from pathlib import Path

import pytest

from tests.ersatzprogramm import lesesperre
from tests.test_vyvy_bueroweg import docx_bytes, pdf_bytes, rechnung_doc, xlsx_bytes
from vyvy_core import buerodatei as B
from vyvy_core import bueroweg as BW


def lauf(doc: dict, ordner: Path):
    return BW.fuehre_aus_dict(doc, ordner)


# ---------------------------------------------------------------- Round-Trip: Unberührtes bleibt
def reiches_docx() -> bytes:
    from docx import Document
    from docx.shared import Pt

    d = Document()
    d.add_heading("Angebot 2026-017", 1)
    p = d.add_paragraph()
    r = p.add_run("Preis: ")
    r.bold = True
    p.add_run("630,50 Euro netto").font.size = Pt(14)
    d.add_paragraph("Dieser Absatz bleibt unverändert.")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Position", "Betrag"
    t.cell(1, 0).text, t.cell(1, 1).text = "Fliesen", "630,50"
    d.sections[0].header.paragraphs[0].text = "Muster Bau GmbH, Berlin"
    d.sections[0].footer.paragraphs[0].text = "Seite 1 – Angebot 2026-017"
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def test_word_unberuehrte_absaetze_tabellenzellen_formate_kopf_und_fusszeile_bleiben(tmp_path):
    from docx import Document

    (tmp_path / "a.docx").write_bytes(reiches_docx())
    r = lauf({"aktion": "docx_ersetzen", "datei": "a.docx", "ersetzungen": {"630,50": "700,00"}, "ziel": "b.docx"}, tmp_path)
    assert "„630,50“ 2-mal" in r.text  # Absatz und Tabellenzelle
    alt, neu = Document(str(tmp_path / "a.docx")), Document(str(tmp_path / "b.docx"))
    assert [p.text for p in neu.paragraphs] == [p.text.replace("630,50", "700,00") for p in alt.paragraphs]
    assert neu.paragraphs[2].text == "Dieser Absatz bleibt unverändert." and neu.paragraphs[1].runs[0].bold is True and neu.paragraphs[1].runs[1].font.size == alt.paragraphs[1].runs[1].font.size
    assert neu.tables[0].cell(1, 0).text == "Fliesen" and neu.tables[0].cell(1, 1).text == "700,00" and neu.tables[0].cell(0, 1).text == "Betrag"
    assert neu.sections[0].header.paragraphs[0].text == "Muster Bau GmbH, Berlin" and neu.sections[0].footer.paragraphs[0].text == alt.sections[0].footer.paragraphs[0].text


def test_excel_andere_blaetter_zahlenformate_und_formeln_bleiben_und_die_summe_rechnet_das_programm(tmp_path):
    from openpyxl import Workbook, load_workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Rechnung"
    ws["A1"], ws["B1"] = "Fliesen", 510
    ws["A2"], ws["B2"] = "Material", D("120.50")
    ws["B3"] = "=SUM(B1:B2)"
    ws["B1"].number_format = '#,##0.00 "€"'
    n = wb.create_sheet("Notizen")
    n["A1"] = "unberührt"
    n["B1"] = "=ROUND(Rechnung!B3,0)" if False else "=1+1"
    b = io.BytesIO()
    wb.save(b)
    (tmp_path / "t.xlsx").write_bytes(b.getvalue())
    lauf({"aktion": "xlsx_aendern", "datei": "t.xlsx", "aenderungen": [{"blatt": "Rechnung", "zelle": "B2", "wert": "200"}], "ziel": "t2.xlsx"}, tmp_path)
    neu = load_workbook(str(tmp_path / "t2.xlsx"))
    assert neu["Rechnung"]["B3"].value == "=SUM(B1:B2)" and neu["Rechnung"]["B1"].number_format == '#,##0.00 "€"' and neu["Notizen"]["A1"].value == "unberührt" and neu["Notizen"]["B1"].value == "=1+1"
    assert "Rechnung!B3 = 710,00" in lauf({"aktion": "xlsx_berechnen", "datei": "t2.xlsx"}, tmp_path).text


def test_pdf_nicht_genannte_seiten_und_ihr_text_bleiben(tmp_path):
    (tmp_path / "m.pdf").write_bytes(pdf_bytes())
    lauf({"aktion": "pdf_aendern", "datei": "m.pdf", "stempel": "Entwurf", "ziel": "m2.pdf"}, tmp_path)
    text = lauf({"aktion": "pdf_lesen", "datei": "m2.pdf"}, tmp_path).text
    assert "[Seite 1] " in text and "Mahnung Nummer 7" in text and "[Seite 2]" in text and "Zweite Seite" in text and "Entwurf" in text


@pytest.mark.parametrize("land,waehrung,satz", [("DE", "EUR", 19), ("AT", "EUR", 20), ("CH", "CHF", "8,1"), ("CH", "CHF", "2,6"), ("DE", "EUR", 7), ("AT", "EUR", 10)])
def test_e_rechnung_aendern_laesst_andere_positionen_parteien_nummer_und_datum_und_die_summen_stimmen(tmp_path, land, waehrung, satz):
    lauf(rechnung_doc(land, waehrung, satz), tmp_path)
    vorher = B.lies_rechnung((tmp_path / "re.xml").read_bytes())
    lauf({"aktion": "erechnung_aendern", "datei": "re.xml", "position": 1, "einzelpreis": "99,99", "ziel": "re2.xml"}, tmp_path)
    nachher = B.lies_rechnung((tmp_path / "re2.xml").read_bytes())
    assert (nachher.nummer, nachher.datum, nachher.waehrung, nachher.verkaeufer, nachher.kaeufer, nachher.iban) == (vorher.nummer, vorher.datum, vorher.waehrung, vorher.verkaeufer, vorher.kaeufer, vorher.iban)
    assert nachher.positionen[1] == vorher.positionen[1] and nachher.positionen[0].einzelpreis == D("99.99") and nachher.positionen[0].menge == vorher.positionen[0].menge
    s = nachher.summen()
    assert s["gesamt_netto"].betrag == B.cent(D("99.99") * 6) + D("120.50") and s["gesamt_brutto"].betrag == s["gesamt_netto"].betrag + s["steuer"].betrag and s["gesamt_brutto"].waehrung == waehrung


# ---------------------------------------------------------------- beschädigt, falsches Format, leer
@pytest.mark.parametrize("name,inhalt,auftrag", [
    ("k.docx", b"PK\x03\x04das ist kein zip", {"aktion": "docx_lesen", "datei": "k.docx"}),
    ("k.xlsx", b"PK\x03\x04das ist kein zip", {"aktion": "xlsx_lesen", "datei": "k.xlsx"}),
    ("k.xlsx", b"PK\x03\x04das ist kein zip", {"aktion": "xlsx_berechnen", "datei": "k.xlsx"}),
    ("k.pdf", b"%PDF-1.4\nkaputt", {"aktion": "pdf_lesen", "datei": "k.pdf"}),
    ("k.xml", b"<nicht><zu", {"aktion": "erechnung_lesen", "datei": "k.xml"}),
    ("k.xml", b"<a>kein CII</a>", {"aktion": "erechnung_lesen", "datei": "k.xml"}),
])
def test_eine_beschaedigte_oder_falsche_datei_ist_ein_satz_kein_absturz_und_zeigt_keinen_inhalt(tmp_path, name, inhalt, auftrag):
    (tmp_path / name).write_bytes(inhalt)
    with pytest.raises(ValueError) as e:
        lauf(auftrag, tmp_path)
    assert name in str(e.value) and "Traceback" not in str(e.value) and "kaputt" not in str(e.value)


def test_eine_xlsx_die_als_docx_benannt_ist_wird_als_falsches_format_erkannt(tmp_path):
    (tmp_path / "falsch.docx").write_bytes(xlsx_bytes())
    with pytest.raises(ValueError, match="keine Word-Datei"):
        lauf({"aktion": "docx_lesen", "datei": "falsch.docx"}, tmp_path)
    (tmp_path / "falsch.xlsx").write_bytes(docx_bytes())
    with pytest.raises(ValueError, match="keine Excel-Datei"):
        lauf({"aktion": "xlsx_lesen", "datei": "falsch.xlsx"}, tmp_path)


def test_eine_leere_datei_und_ein_leeres_dokument(tmp_path):
    (tmp_path / "leer.docx").write_bytes(b"")
    with pytest.raises(ValueError):
        lauf({"aktion": "docx_lesen", "datei": "leer.docx"}, tmp_path)
    from docx import Document

    b = io.BytesIO()
    Document().save(b)
    (tmp_path / "nichts.docx").write_bytes(b.getvalue())
    assert lauf({"aktion": "docx_lesen", "datei": "nichts.docx"}, tmp_path).text == ""
    with pytest.raises(LookupError):
        lauf({"aktion": "docx_ersetzen", "datei": "nichts.docx", "ersetzungen": {"x": "y"}, "ziel": "n.docx"}, tmp_path)
    assert not (tmp_path / "n.docx").exists()


def test_ein_verschluesseltes_pdf_wird_nicht_geoeffnet(tmp_path):
    from pypdf import PdfReader, PdfWriter

    w = PdfWriter()
    for s in PdfReader(io.BytesIO(pdf_bytes())).pages:
        w.add_page(s)
    w.encrypt("geheim")
    with open(tmp_path / "v.pdf", "wb") as f:
        w.write(f)
    with pytest.raises(ValueError, match="verschlüsselt"):
        lauf({"aktion": "pdf_lesen", "datei": "v.pdf"}, tmp_path)


def test_ein_zip_das_entpackt_zu_gross_wird_wird_vor_dem_oeffnen_abgelehnt(tmp_path, monkeypatch):
    monkeypatch.setattr(BW, "MAX_ENTPACKT", 1024 * 1024)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"0" * (3 * 1024 * 1024))
    (tmp_path / "bombe.docx").write_bytes(b.getvalue())
    with pytest.raises(ValueError, match="entpackt zu groß"):
        lauf({"aktion": "docx_lesen", "datei": "bombe.docx"}, tmp_path)


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="als Root ist jede Datei lesbar")
def test_eine_nicht_lesbare_datei_ist_nicht_da_fuer_den_auftrag(tmp_path):
    (tmp_path / "gesperrt.docx").write_bytes(docx_bytes())
    lesesperre(tmp_path / "gesperrt.docx", True)
    try:
        with pytest.raises(LookupError):
            lauf({"aktion": "docx_lesen", "datei": "gesperrt.docx"}, tmp_path)
    finally:
        lesesperre(tmp_path / "gesperrt.docx", False)


def test_ein_ziel_in_einem_nicht_beschreibbaren_ordner_ist_ein_satz(tmp_path):
    (tmp_path / "a.docx").write_bytes(docx_bytes())
    os.chmod(tmp_path, 0o500)
    try:
        if os.access(tmp_path, os.W_OK):
            pytest.skip("Ordner bleibt beschreibbar (Root)")
        with pytest.raises((ValueError, OSError)):
            lauf({"aktion": "docx_ersetzen", "datei": "a.docx", "ersetzungen": {"Meier": "Huber"}, "ziel": "b.docx"}, tmp_path)
    finally:
        os.chmod(tmp_path, 0o700)


# ---------------------------------------------------------------- leere und gefährliche Angaben
@pytest.mark.parametrize("doc", [
    {"aktion": "docx_ersetzen", "datei": "a.docx", "ersetzungen": {"": "x"}, "ziel": "b.docx"},
    {"aktion": "docx_ersetzen", "datei": "a.docx", "ersetzungen": {"   ": "x"}, "ziel": "b.docx"},
    {"aktion": "docx_ersetzen", "datei": "a.docx", "ersetzungen": {"a" * 501: "x"}, "ziel": "b.docx"},
    {"aktion": "docx_ersetzen", "datei": "a.docx", "ersetzungen": {"a": "x" * 5001}, "ziel": "b.docx"},
    {"aktion": "xlsx_aendern", "datei": "a.xlsx", "aenderungen": [{"blatt": "B", "zelle": "A1", "wert": "=cmd|' /C calc'!A0"}], "ziel": "b.xlsx"},
    {"aktion": "xlsx_aendern", "datei": "a.xlsx", "aenderungen": [{"blatt": "B", "zelle": "A1", "wert": "=HYPERLINK(\"http://x\",\"y\")"}], "ziel": "b.xlsx"},
    {"aktion": "xlsx_aendern", "datei": "a.xlsx", "aenderungen": [{"blatt": "B", "zelle": "A1", "wert": "=[Buch.xlsx]Blatt1!A1"}], "ziel": "b.xlsx"},
    {"aktion": "xlsx_aendern", "datei": "a.xlsx", "aenderungen": [{"blatt": "B", "zelle": "A1", "wert": "@SUMME(A2)"}], "ziel": "b.xlsx"},
    {"aktion": "xlsx_aendern", "datei": "a.xlsx", "aenderungen": [{"blatt": "B", "zelle": "A1", "wert": "x" * 5001}], "ziel": "b.xlsx"},
    {"aktion": "xlsx_aendern", "datei": "a.xlsx", "aenderungen": [], "ziel": "b.xlsx"},
    {"aktion": "pdf_aendern", "datei": "a.pdf", "stempel": "x" * 81, "ziel": "b.pdf"},
    {"aktion": "erechnung_bauen", **{k: v for k, v in rechnung_doc("DE", "EUR", 19).items() if k != "aktion"}, "nummer": ""},
    {**rechnung_doc("DE", "EUR", 19), "positionen": [{"bezeichnung": "", "menge": 1, "einzelpreis": 1, "satz": 19}]},
    {**rechnung_doc("DE", "EUR", 19), "positionen": [{"bezeichnung": "x", "menge": 0, "einzelpreis": 1, "satz": 19}]},
    {**rechnung_doc("DE", "EUR", 19), "positionen": [{"bezeichnung": "x", "menge": -2, "einzelpreis": 1, "satz": 19}]},
    {**rechnung_doc("DE", "EUR", 19), "positionen": [{"bezeichnung": "x", "menge": 1, "einzelpreis": "abc", "satz": 19}]},
    {**rechnung_doc("DE", "EUR", 19), "datum": "morgen"},
])
def test_leere_oder_gefaehrliche_angaben_scheitern_am_schema(doc):
    with pytest.raises(BW.ValidationError):
        BW.pruefe(doc)


def test_ein_zahlentext_wird_als_zahl_gespeichert_ein_code_mit_fuehrender_null_bleibt_text(tmp_path):
    from openpyxl import load_workbook

    (tmp_path / "t.xlsx").write_bytes(xlsx_bytes())
    lauf({"aktion": "xlsx_aendern", "datei": "t.xlsx", "aenderungen": [{"blatt": "Rechnung", "zelle": "B2", "wert": "1.234,50"}, {"blatt": "Rechnung", "zelle": "B3", "wert": "200"}, {"blatt": "Rechnung", "zelle": "C1", "wert": "007"},
                                                                       {"blatt": "Rechnung", "zelle": "C2", "wert": "Nr. 12"}], "ziel": "t2.xlsx"}, tmp_path)
    ws = load_workbook(str(tmp_path / "t2.xlsx"))["Rechnung"]
    assert (ws["B2"].value, ws["B3"].value, ws["C1"].value, ws["C2"].value) == (1234.5, 200, "007", "Nr. 12")
    assert "Rechnung!B4 = 1.434,50" in lauf({"aktion": "xlsx_berechnen", "datei": "t2.xlsx"}, tmp_path).text


def test_erlaubte_formeln_und_zahlen_in_der_schreibweise_des_buero_gehen_durch():
    for wert in ("=SUM(B1:B2)", "=B1*1,19", "=ROUND(B3/3;2)", "=(B1+B2)/2", "-12,50", "-1.234,56", "Bemerkung", 17, 1.5):
        assert BW.pruefe({"aktion": "xlsx_aendern", "datei": "a.xlsx", "aenderungen": [{"blatt": "B", "zelle": "a1", "wert": wert}], "ziel": "b.xlsx"})


def test_eine_formel_mit_division_durch_null_oder_zirkelbezug_ist_ein_satz(tmp_path):
    from openpyxl import Workbook

    for formel, teil in (("=1/0", "Division durch null"), ("=A1+1", "Zirkelbezug")):
        wb = Workbook()
        wb.active["A1"] = formel
        b = io.BytesIO()
        wb.save(b)
        (tmp_path / "f.xlsx").write_bytes(b.getvalue())
        with pytest.raises(ValueError, match=teil):
            lauf({"aktion": "xlsx_berechnen", "datei": "f.xlsx"}, tmp_path)
        (tmp_path / "f.xlsx").unlink()


def test_eine_formel_mit_unbekannter_funktion_wird_genannt_nicht_geraten(tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    wb.active["A1"] = "=VLOOKUP(1,B1:C2,2)"
    b = io.BytesIO()
    wb.save(b)
    (tmp_path / "f.xlsx").write_bytes(b.getvalue())
    with pytest.raises(ValueError, match="VLOOKUP"):
        lauf({"aktion": "xlsx_berechnen", "datei": "f.xlsx"}, tmp_path)


def test_ein_textwert_in_einer_summe_und_eine_unbekannte_position_sind_saetze(tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws["A1"], ws["A2"] = "Text", 5
    ws["A3"] = "=A1+A2"
    b = io.BytesIO()
    wb.save(b)
    (tmp_path / "t.xlsx").write_bytes(b.getvalue())
    with pytest.raises(ValueError, match="kein Zahlenwert"):
        lauf({"aktion": "xlsx_berechnen", "datei": "t.xlsx"}, tmp_path)
    lauf(rechnung_doc("DE", "EUR", 19), tmp_path)
    with pytest.raises(LookupError, match="Position 9"):
        lauf({"aktion": "erechnung_aendern", "datei": "re.xml", "position": 9, "menge": 1, "ziel": "x.xml"}, tmp_path)
    assert not (tmp_path / "x.xml").exists()


def test_eine_e_rechnung_mit_doctype_wird_abgelehnt_und_nichts_geschrieben(tmp_path):
    (tmp_path / "x.xml").write_bytes(b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY e SYSTEM "file:///etc/passwd">]><a>&e;</a>')
    with pytest.raises(ValueError):
        lauf({"aktion": "erechnung_aendern", "datei": "x.xml", "position": 1, "menge": 1, "ziel": "y.xml"}, tmp_path)
    assert not (tmp_path / "y.xml").exists()


def test_hochgeladene_dateien_nur_mit_zulaessiger_endung_und_passendem_kopf(tmp_path):
    for name, inhalt in (("a.docx", b"%PDF-1.4"), ("a.pdf", b"PK\x03\x04"), ("a.xml", b"MZ"), ("a.docm", b"PK"), ("a.xlsm", b"PK"), (".docx", b"PK"), ("a b.DOCX", b"%PDF")):
        with pytest.raises(ValueError):
            BW.speichere(tmp_path, name, inhalt)
    assert BW.speichere(tmp_path, "Gut Name (1).DOCX", docx_bytes()) == "Gut Name (1).DOCX"
