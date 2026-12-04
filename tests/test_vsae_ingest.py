"""vsae.documents.ingest: files become valid documents with source references; hostile or unsupported files are refused with a reason."""

import sys
import zipfile
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vsae.documents import ingest as ing  # noqa: E402
from vsae.documents import schema as sc  # noqa: E402
from vsae.tables import calc  # noqa: E402

NS_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
NS_S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def zipped(path: Path, parts: dict) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in parts.items():
            z.writestr(name, content)
    return path


def make_docx(path: Path, body: str = None, doctype: str = "") -> Path:
    body = body or ('<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Angebot 2026</w:t></w:r></w:p>'
                    '<w:p><w:r><w:t>Sehr geehrte </w:t></w:r><w:r><w:t>Frau Brunner,</w:t></w:r></w:p>'
                    '<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/></w:numPr></w:pPr><w:r><w:t>Position 1</w:t></w:r></w:p>'
                    '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Artikel</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Preis</w:t></w:r></w:p></w:tc></w:tr>'
                    '<w:tr><w:tc><w:p><w:r><w:t>A</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>10,50</w:t></w:r></w:p></w:tc></w:tr></w:tbl>')
    return zipped(path, {"word/document.xml": f'<?xml version="1.0"?>{doctype}<w:document {NS_W}><w:body>{body}</w:body></w:document>'})


def make_xlsx(path: Path) -> Path:
    return zipped(path, {
        "xl/workbook.xml": f'<workbook {NS_S}><sheets><sheet name="Preise" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/sharedStrings.xml": f'<sst {NS_S}><si><t>Artikel</t></si><si><t>Preis</t></si><si><t>Schraube</t></si></sst>',
        "xl/worksheets/sheet1.xml": f'<worksheet {NS_S}><sheetData>'
                                    '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
                                    '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>1234.56</v></c></row>'
                                    '<row r="3"><c r="A3" t="inlineStr"><is><t>Mutter</t></is></c><c r="B3"><f>B2*2</f><v>2469.12</v></c></row>'
                                    '</sheetData></worksheet>'})


def test_text_and_markdown(tmp_path):
    p = tmp_path / "n.md"
    p.write_text("# Protokoll\n\nWir haben beschlossen.\n\n- Aufgabe eins\n", encoding="utf-8")
    d = ing.ingest(p)
    assert sc.validate(d) == [] and [b["kind"] for b in d["blocks"]] == ["heading", "paragraph", "list_item"]
    assert d["blocks"][0]["text"] == "Protokoll" and d["blocks"][1]["source"]["paragraph"] == 2 and d["sha256"]
    t = tmp_path / "a.txt"
    t.write_bytes("Größe: 5 m²".encode("cp1252"))
    assert ing.ingest(t)["blocks"][0]["text"] == "Größe: 5 m²"


def test_csv_with_german_decimals_keeps_cells_and_feeds_the_calculation(tmp_path):
    p = tmp_path / "p.csv"
    p.write_text("Artikel;Preis\nA;10,50\nB;1.234,00\n", encoding="utf-8")
    d = ing.ingest(p)
    b = d["blocks"][0]
    assert sc.validate(d) == [] and b["source"]["cell"] == "A1:B3"
    assert calc.aggregate(calc.Table(b["rows"], "de-DE"), "Preis", "sum")["value"] == "1244.50"


def test_docx_headings_lists_tables_and_the_formatting_free_text(tmp_path):
    d = ing.ingest(make_docx(tmp_path / "a.docx"))
    assert sc.validate(d) == []
    assert [b["kind"] for b in d["blocks"]] == ["heading", "paragraph", "list_item", "table"]
    assert d["blocks"][1]["text"] == "Sehr geehrte Frau Brunner," and d["blocks"][3]["rows"] == [["Artikel", "Preis"], ["A", "10,50"]]


def test_xlsx_cells_are_typed_formulas_are_marked_not_evaluated(tmp_path):
    d = ing.ingest(make_xlsx(tmp_path / "p.xlsx"))
    b = d["blocks"][0]
    assert sc.validate(d) == [] and b["source"] == {"document": "p", "sheet": "Preise", "cell": "A1:B3"}
    assert b["rows"][1] == ["Schraube", "1234.56"]
    cells = {c["ref"]: c for c in b["cells"]}
    assert cells["B2"]["type"] == "number" and cells["B2"]["formula"] is False
    assert cells["B3"]["formula"] is True and cells["B3"]["value"] == "2469.12"  # cached value, never computed here
    assert cells["A3"]["value"] == "Mutter"
    typed = {c["ref"]: Decimal(c["value"]) for c in b["cells"] if c["type"] == "number"}
    assert calc.aggregate(calc.Table(b["rows"], "de-DE", typed), "Preis", "sum")["value"] == "3703.68"


def test_hostile_xml_is_refused(tmp_path):
    bomb = '<!DOCTYPE lol [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]>'
    with pytest.raises(ing.Unsupported, match="DOCTYPE"):
        ing.ingest(make_docx(tmp_path / "x.docx", doctype=bomb))


def test_archive_bombs_traversal_macros_and_garbage_are_refused(tmp_path):
    big = zipped(tmp_path / "bomb.docx", {"word/document.xml": "<a/>", "word/pad.bin": b"\0" * (8 * 1024 * 1024)})
    with pytest.raises(ing.Unsupported, match="bomb"):
        ing.ingest(big)
    with pytest.raises(ing.Unsupported, match="leaves the archive"):
        ing.ingest(zipped(tmp_path / "t.docx", {"../evil.xml": "x", "word/document.xml": "<a/>"}))
    with pytest.raises(ing.Unsupported, match="macros"):
        ing.ingest(zipped(tmp_path / "m.xlsx", {"xl/vbaProject.bin": b"x", "xl/workbook.xml": "<a/>"}))
    m = tmp_path / "m.xlsm"
    m.write_bytes(b"x")
    with pytest.raises(ing.Unsupported, match="macros"):
        ing.ingest(m)
    junk = tmp_path / "j.docx"
    junk.write_bytes(b"not a zip")
    with pytest.raises(ing.Unsupported, match="not a valid"):
        ing.ingest(junk)


def test_unsupported_formats_say_why_and_big_files_are_refused(tmp_path, monkeypatch):
    for name, word in (("a.pdf", "PDF"), ("b.exe", "not supported"), ("c", "not supported")):
        p = tmp_path / name
        p.write_bytes(b"x")
        with pytest.raises(ing.Unsupported, match=word):
            ing.ingest(p)
    p = tmp_path / "big.txt"
    p.write_text("x" * 100)
    monkeypatch.setattr(ing, "MAX_FILE", 50)
    with pytest.raises(ing.Unsupported, match="larger"):
        ing.ingest(p)
