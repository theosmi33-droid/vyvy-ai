"""tools/echtdateien_pruefen.py: das Messwerkzeug für echte Büro-Dateien (Stufe B). Es zählt Klassen und fehlende Excel-Funktionen, zeigt ohne Schalter keinen Inhalt und keine Namen und lässt die Quellen unverändert.
Nachweisstand: geprüft an selbst gebauten Dateien; was es an echten Dateien findet, ist erst nach einem Lauf des Menschen bekannt."""

import hashlib
import io
import sys
from pathlib import Path

from openpyxl import Workbook
from pypdf import PdfWriter

from tests.test_vyvy_bueroweg import docx_bytes, pdf_bytes
from tests.test_vyvy_bueroweg_erechnung import ebinterface
from tests.test_vyvy_inputs import UBL

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import echtdateien_pruefen as E  # noqa: E402


def xlsx_mit_formeln() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Geheimes Blatt"
    ws["A1"], ws["A2"] = 5, 7
    ws["B1"], ws["B2"], ws["B3"], ws["B4"] = "=SUM(A1:A2)", '=IF(A1>3,"ja","nein")', "=VLOOKUP(5,A1:A2,1,0)", '=IF(A2>3,"x","y")'
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def leeres_pdf() -> bytes:
    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


def ordner(tmp_path: Path) -> Path:
    o = tmp_path / "echt"
    o.mkdir()
    (o / "Vertrag Müller.docx").write_bytes(docx_bytes())
    (o / "Kalkulation.xlsx").write_bytes(xlsx_mit_formeln())
    (o / "Mahnung.pdf").write_bytes(pdf_bytes())
    (o / "Scan.pdf").write_bytes(leeres_pdf())
    (o / "ubl.xml").write_bytes(UBL)
    (o / "eb4.xml").write_bytes(ebinterface("4p3"))
    (o / "kaputt.docx").write_bytes(b"PK\x03\x04das ist kein zip")
    (o / "~$Vertrag Müller.docx").write_bytes(b"Sperrdatei")
    (o / "notizen.txt").write_text("keine Bürodatei")
    return o


def hashes(o: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(o.iterdir())}


def test_klassen_fehlende_funktionen_und_unveraenderte_quellen(tmp_path, capsys):
    o = ordner(tmp_path)
    vorher = hashes(o)
    assert E.main([str(o)]) == 0
    aus = capsys.readouterr().out
    assert "7 Dateien geprüft" in aus  # Sperrdatei und .txt zählen nicht
    assert "docx" in aus and "nicht gelesen: beschädigt oder falsches Format" in aus
    assert "ohne Text (vermutlich Scan)" in aus and "nicht gelesen: ältere ebInterface-Fassung" in aus
    assert "IF×2" in aus and "VLOOKUP×1" in aus and "SUM" not in aus.split("nicht rechnet")[1]
    assert "nicht gerechnet: Excel-Funktion nicht gerechnet" in aus
    assert hashes(o) == vorher  # die Quellen bleiben unverändert


def test_ohne_schalter_stehen_weder_namen_noch_inhalt_in_der_ausgabe(tmp_path, capsys):
    o = ordner(tmp_path)
    E.main([str(o)])
    aus = capsys.readouterr().out
    for geheim in ("Müller", "Kalkulation", "Mahnung", "Geheimes Blatt", "Mahnung Nummer 7", "X-77"):
        assert geheim not in aus


def test_mit_namen_und_text_steht_beides_dabei(tmp_path, capsys):
    o = ordner(tmp_path)
    E.main([str(o), "--namen", "--text", "40"])
    aus = capsys.readouterr().out
    assert "Mahnung.pdf" in aus and "Mahnung Nummer 7" in aus


def test_ein_ordner_ohne_bueroDateien_und_ein_fehlender_ordner_sind_exit_2(tmp_path, capsys):
    leer = tmp_path / "leer"
    leer.mkdir()
    (leer / "a.txt").write_text("x")
    assert E.main([str(leer)]) == 2
    assert E.main([str(tmp_path / "gibt_es_nicht")]) == 2
