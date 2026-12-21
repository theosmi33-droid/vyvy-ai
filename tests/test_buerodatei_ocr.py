"""Texterkennung (OCR) für PDF-Seiten ohne Textschicht, vollständig offline: nur Seiten ohne Text, feste Grenzen, ein Hinweis „Prüfung empfohlen“, kein Netzzugriff.

Die Logik wird mit Attrappen für Bild und Erkennung geprüft (läuft überall); der Gesamtweg mit einem selbst gebauten Bild-PDF läuft nur, wo Pillow, pypdfium2, pytesseract und das Programm tesseract
mit dem Sprachpaket deu vorhanden sind. Keine echten Dateien: das Bild-PDF entsteht im Test."""

import socket
import sys
from pathlib import Path

import pytest
from pypdf import PdfWriter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import buerodatei as B  # noqa: E402


def _pdf_ohne_text(pfad: Path, seiten: int) -> Path:
    w = PdfWriter()
    for _ in range(seiten):
        w.add_blank_page(width=595, height=842)
    with open(pfad, "wb") as f:
        w.write(f)
    return pfad


def _attrappen(monkeypatch, text="Rechnung Nr. 4711 über 1.190,00 Euro", verfuegbar=True):
    gerendert = []
    monkeypatch.setattr(B, "ocr_verfuegbar", lambda: verfuegbar)
    monkeypatch.setattr(B, "_seite_als_bild", lambda pfad, nr, max_pixel: gerendert.append(nr) or object())
    monkeypatch.setattr(B, "_erkenne_text", lambda bild: text)
    return gerendert


def test_eine_pdf_seite_ohne_textschicht_wird_per_ocr_gelesen_und_gekennzeichnet(tmp_path, monkeypatch):
    gerendert = _attrappen(monkeypatch)
    d = B.lies_pdf(_pdf_ohne_text(tmp_path / "scan.pdf", 1))
    assert d["seiten"] == ["Rechnung Nr. 4711 über 1.190,00 Euro"] and gerendert == [0]
    assert d["ocr_seiten"] == [1] and any("per OCR gelesen (Prüfung empfohlen)" in h for h in d["hinweise"])


def test_ohne_ocr_aufruf_wenn_alle_seiten_text_haben(tmp_path, monkeypatch):
    gerendert = _attrappen(monkeypatch)
    w = PdfWriter()
    w.add_blank_page(width=595, height=842)
    pfad = tmp_path / "t.pdf"
    w.write(pfad)
    monkeypatch.setattr(B, "_text_der_seiten", lambda r: ["Dies ist eine Seite mit genügend Text für die Prüfung."])
    d = B.lies_pdf(pfad)
    assert gerendert == [] and d["ocr_seiten"] == [] and d["hinweise"] == [] and d["seiten"] == ["Dies ist eine Seite mit genügend Text für die Prüfung."]


def test_das_seitenlimit_schuetzt_vor_einem_langen_scan(tmp_path, monkeypatch):
    gerendert = _attrappen(monkeypatch)
    d = B.lies_pdf(_pdf_ohne_text(tmp_path / "lang.pdf", B.OCR_MAX_SEITEN + 7))
    assert len(gerendert) == B.OCR_MAX_SEITEN and d["ocr_seiten"] == list(range(1, B.OCR_MAX_SEITEN + 1))
    assert any(f"nur die ersten {B.OCR_MAX_SEITEN} Seiten" in h for h in d["hinweise"])
    assert d["seiten"][B.OCR_MAX_SEITEN] == ""  # was nicht gelesen wurde, bleibt leer und wird nicht erfunden


def test_ohne_ocr_programm_bleibt_die_seite_leer_und_der_hinweis_sagt_warum(tmp_path, monkeypatch):
    gerendert = _attrappen(monkeypatch, verfuegbar=False)
    d = B.lies_pdf(_pdf_ohne_text(tmp_path / "scan.pdf", 2))
    assert gerendert == [] and d["seiten"] == ["", ""] and d["ocr_seiten"] == []
    assert any("Texterkennung ist nicht eingerichtet" in h for h in d["hinweise"])


def test_ein_fehler_der_erkennung_kostet_nie_die_datei(tmp_path, monkeypatch):
    _attrappen(monkeypatch)

    def kaputt(bild):
        raise RuntimeError("Zeitgrenze")

    monkeypatch.setattr(B, "_erkenne_text", kaputt)
    d = B.lies_pdf(_pdf_ohne_text(tmp_path / "scan.pdf", 1))
    assert d["seiten"] == [""] and d["ocr_seiten"] == [] and any("konnte nicht gelesen werden" in h for h in d["hinweise"])


def test_eine_seite_mit_kaum_text_gilt_als_bildseite_eine_mit_text_nicht():
    assert B._ohne_textschicht("") and B._ohne_textschicht(" \n 7 ") and not B._ohne_textschicht("Rechnung Nr. 4711 vom 05.12.2026, zahlbar binnen 14 Tagen.")


def test_ocr_ruft_nur_das_lokale_programm_und_nie_das_netz(tmp_path, monkeypatch):
    """Offline-Nachweis auf Python-Ebene: jede Netzverbindung würde hier scheitern; die Erkennung läuft über ein Unterprogramm, nicht über einen Socket."""
    _attrappen(monkeypatch)

    def verboten(*a, **k):
        raise AssertionError("Netzzugriff")

    monkeypatch.setattr(socket, "socket", verboten)
    monkeypatch.setattr(socket, "create_connection", verboten)
    assert B.lies_pdf(_pdf_ohne_text(tmp_path / "scan.pdf", 1))["ocr_seiten"] == [1]


def _echtes_ocr_da() -> bool:
    try:
        return B.ocr_verfuegbar()
    except Exception:  # noqa: BLE001
        return False


@pytest.mark.skipif(not _echtes_ocr_da(), reason="Pillow, pypdfium2, pytesseract und tesseract mit deu fehlen auf diesem Rechner")
def test_ein_selbst_gebautes_bild_pdf_wird_erkannt(tmp_path, monkeypatch):
    """Vorher (ohne OCR) 0 Zeichen, nachher der Text; das PDF besteht nur aus einem Bild, ohne Textschicht."""
    from PIL import Image, ImageDraw, ImageFont

    schrift = Path(__import__("reportlab").__file__).parent / "fonts" / "Vera.ttf"
    bild = Image.new("L", (1700, 700), 255)
    zeichner = ImageDraw.Draw(bild)
    font = ImageFont.truetype(str(schrift), 70)
    zeichner.text((60, 80), "Angebot Nr. 4711", fill=0, font=font)
    zeichner.text((60, 250), "Gesamtbetrag 1.190,00 Euro", fill=0, font=font)
    zeichner.text((60, 420), "Gültig bis 31.01.2027", fill=0, font=font)
    pfad = tmp_path / "bild.pdf"
    bild.save(pfad, "PDF", resolution=200.0)
    from pypdf import PdfReader

    assert "".join(s.extract_text() or "" for s in PdfReader(str(pfad)).pages).strip() == ""  # ohne Textschicht
    d = B.lies_pdf(pfad)
    text = d["seiten"][0]
    assert "4711" in text and "1.190,00" in text and "31.01.2027" in text and d["ocr_seiten"] == [1], text
    assert any("Prüfung empfohlen" in h for h in d["hinweise"])
    monkeypatch.setattr(B, "ocr_verfuegbar", lambda: False)
    assert B.lies_pdf(pfad)["seiten"] == [""]  # ohne OCR: 0 Zeichen, der Zustand vor der Änderung


def test_der_buerowegzeigt_den_ocr_hinweis_im_pdf_text(tmp_path, monkeypatch):
    from vyvy_core import bueroweg as BW

    _attrappen(monkeypatch)
    _pdf_ohne_text(tmp_path / "scan.pdf", 1)
    e = BW.fuehre_aus_dict({"aktion": "pdf_lesen", "datei": "scan.pdf"}, tmp_path)
    assert "Rechnung Nr. 4711" in e.text and "per OCR gelesen (Prüfung empfohlen)" in e.text and "Hinweis zur Prüfung" in e.text


def test_ein_rest_textschicht_bleibt_vor_dem_erkannten_text_stehen(tmp_path, monkeypatch):
    _attrappen(monkeypatch)
    monkeypatch.setattr(B, "_text_der_seiten", lambda r: ["Seite 7"])
    d = B.lies_pdf(_pdf_ohne_text(tmp_path / "s.pdf", 1))
    assert d["seiten"] == ["Seite 7\nRechnung Nr. 4711 über 1.190,00 Euro"]
