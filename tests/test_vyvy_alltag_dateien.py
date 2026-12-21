"""Alltag mit Dateien, Ende zu Ende gegen den echten Dienst auf einem echten Socket (Modell als Attrappe, Texterkennung als Attrappe, damit der Test überall läuft): mehrere Dateien in einer
Sitzung (Word, Excel, PDF, Scan-PDF, E-Rechnung), der Hinweis zur Texterkennung schon beim Hochladen, klare Sätze für kaputte und kennwortgeschützte Dateien, und beim Ende der Sitzung bleibt nichts liegen.
Nachweisstand: HTTP-Schicht und Dateien echt, Modell und Texterkennung Attrappe; die Oberfläche selbst ist nur statisch geprüft (kein Browserlauf)."""

import io
import urllib.parse
from pathlib import Path

import pytest

from tests.test_vyvy_bueroweg import docx_bytes, pdf_bytes, rechnung_doc, xlsx_bytes
from tests.test_vyvy_dienst import Modell, rufe, sitzung, starte
from vyvy_core import buerodatei as B
from vyvy_core import dienst as DI

ROOT = Path(__file__).resolve().parent.parent
KOPF = DI.SITZUNG_KOPF


def scan_pdf_bytes() -> bytes:
    from PIL import Image

    b = io.BytesIO()
    Image.new("L", (400, 200), 255).save(b, "PDF", resolution=100.0)
    return b.getvalue()


def text_pdf_bytes() -> bytes:
    """Eine Seite mit genug Text (die Prüfung gilt ab 20 Buchstaben und Ziffern als Textschicht)."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4)
    c.drawString(72, 780, "Rechnung Nr. 4711 vom 05.12.2026, zahlbar binnen 14 Tagen netto.")
    c.save()
    return b.getvalue()


def kennwort_pdf_bytes() -> bytes:
    from pypdf import PdfReader, PdfWriter

    w = PdfWriter()
    for s in PdfReader(io.BytesIO(pdf_bytes())).pages:
        w.add_page(s)
    w.encrypt("geheim")
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


@pytest.fixture()
def dienst(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "ocr_verfuegbar", lambda: True)
    monkeypatch.setattr(B, "_seite_als_bild", lambda pfad, nr, max_pixel: object())
    monkeypatch.setattr(B, "_erkenne_text", lambda bild: "Rechnung Nr. 4711 über 1.190,00 Euro")
    m = Modell()
    d, httpd, url = starte(m, tmp_path)
    try:
        yield d, url, tmp_path
    finally:
        httpd.shutdown()
        m.schliessen()


def hoch(url, s, name, inhalt):
    return rufe(url, "/v1/hochladen", "POST", kopf={KOPF: s, "X-Vyvy-Dateiname": urllib.parse.quote(name), "Content-Type": "application/octet-stream"}, roh=inhalt)


def buero(url, s, doc):
    return rufe(url, "/v1/buero", "POST", doc, {KOPF: s})


def test_fuenf_dateien_in_einer_sitzung_werden_angenommen_und_aufgelistet(dienst):
    d, url, _ = dienst
    s = sitzung(url)
    xml = None
    code, erg, _ = buero(url, s, rechnung_doc("DE", "EUR", 19))
    assert code == 200
    xml = rufe(url, "/v1/datei/re.xml", "GET", kopf={KOPF: s})[1]
    dateien = {"bericht.docx": docx_bytes(), "zahlen.xlsx": xlsx_bytes(), "mahnung.pdf": pdf_bytes(), "scan.pdf": scan_pdf_bytes(), "rechnung-neu.xml": xml}
    for name, inhalt in dateien.items():
        assert hoch(url, s, name, inhalt)[0] == 200, name
    liste = rufe(url, "/v1/dateien", "GET", kopf={KOPF: s})[1]["dateien"]
    assert {f["name"] for f in liste} >= set(dateien)


def test_ein_scan_pdf_traegt_schon_beim_hochladen_den_hinweis_zur_texterkennung_ein_text_pdf_nicht(dienst):
    _, url, _ = dienst
    s = sitzung(url)
    code, antwort, _ = hoch(url, s, "scan.pdf", scan_pdf_bytes())
    assert code == 200
    text = " ".join(antwort.get("hinweise", []))
    assert "ohne Textschicht" in text and "Texterkennung" in text and "prüfen" in text.lower()
    code, antwort, _ = hoch(url, s, "rechnung.pdf", text_pdf_bytes())
    assert code == 200 and antwort.get("hinweise", []) == []


def test_ohne_eingerichtete_texterkennung_sagt_der_hinweis_dass_die_seiten_ungelesen_bleiben(dienst, monkeypatch):
    _, url, _ = dienst
    monkeypatch.setattr(B, "ocr_verfuegbar", lambda: False)
    s = sitzung(url)
    antwort = hoch(url, s, "scan.pdf", scan_pdf_bytes())[1]
    text = " ".join(antwort.get("hinweise", []))
    assert "nicht eingerichtet" in text and "ungelesen" in text


def test_das_lesen_des_scans_traegt_den_vermerk_per_ocr_gelesen(dienst):
    _, url, _ = dienst
    s = sitzung(url)
    hoch(url, s, "scan.pdf", scan_pdf_bytes())
    code, erg, _ = buero(url, s, {"aktion": "pdf_lesen", "datei": "scan.pdf"})
    assert code == 200 and "Rechnung Nr. 4711" in erg["text"] and "per OCR gelesen (Prüfung empfohlen)" in erg["text"]


@pytest.mark.parametrize("name, inhalt, muss", [
    ("kennwort.pdf", None, "Kennwort"),
    ("kaputt.docx", b"PK\x03\x04 das ist kein Word", "beschädigt"),
    ("kaputt.xlsx", b"PK\x03\x04 das ist kein Excel", "beschädigt"),
    ("kaputt.pdf", b"%PDF-1.7\nnichts Lesbares", "beschädigt"),
])
def test_kaputte_und_kennwortgeschuetzte_dateien_werden_mit_einem_klaren_satz_abgelehnt(dienst, name, inhalt, muss):
    d, url, _ = dienst
    s = sitzung(url)
    code, antwort, _ = hoch(url, s, name, inhalt if inhalt is not None else kennwort_pdf_bytes())
    assert code == 422, (code, antwort)
    assert muss in antwort["fehler"] and name not in antwort["fehler"] or muss in antwort["fehler"]
    assert rufe(url, "/v1/dateien", "GET", kopf={KOPF: s})[1]["dateien"] == [], "abgelehnt heißt: nichts abgelegt"


def test_beim_ende_der_sitzung_bleibt_nichts_liegen(dienst):
    d, url, tmp = dienst
    s = sitzung(url)
    hoch(url, s, "bericht.docx", docx_bytes())
    hoch(url, s, "scan.pdf", scan_pdf_bytes())
    buero(url, s, {"aktion": "docx_ersetzen", "datei": "bericht.docx", "ersetzungen": {"Frau Meier": "Herrn Huber"}, "ziel": "neu.docx"})
    ordner = tmp / "daten" / "dateien" / s
    assert ordner.is_dir() and len(list(ordner.iterdir())) == 3
    code, antwort, _ = rufe(url, "/v1/sitzung", "DELETE", kopf={KOPF: s})
    assert code == 200
    assert not ordner.exists()
    assert rufe(url, "/v1/dateien", "GET", kopf={KOPF: s})[0] == 404
    assert [p for p in (tmp / "daten").rglob("*") if p.is_file()] == [], "nirgends unter den Daten bleibt eine Datei"


def test_die_oberflaeche_nimmt_mehrere_dateien_und_zeigt_die_hinweise_der_texterkennung():
    html = (ROOT / "vyvy_core" / "web" / "index.html").read_text(encoding="utf-8")
    assert 'id="datei"' in html and "multiple" in html.split('id="datei"', 1)[1].split(">", 1)[0]
    assert "for (const f of ev.target.files)" in html or "Array.from(ev.target.files)" in html
    assert "hinweise" in html, "die Oberfläche zeigt die Hinweise der Antwort auf das Hochladen"


def test_die_oberflaeche_zeigt_bei_abgebrochener_verbindung_einen_satz_und_keinen_technischen_text():
    """Browserlauf 21.12.2026 (Codespace, Port-Weiterleitung): eine Antwort nach 212 s kam leer an, die Seite zeigte „Failed to execute 'json' on 'Response': Unexpected end of JSON input“."""
    html = (ROOT / "vyvy_core" / "web" / "index.html").read_text(encoding="utf-8")
    assert "e.message" not in html, "technischer Fehlertext der Laufzeit darf nie bei der Person ankommen"
    assert "await r.json().catch(() => null)" in html and "Die Antwort ist nicht angekommen" in html and "Keine Verbindung zum Dienst" in html


def test_eine_abgelaufene_sitzung_beim_hochladen_beginnt_eine_neue_statt_fuenf_fehler_zu_zeigen():
    """Browserlauf 21.12.2026: nach dem Neustart des Dienstes kannte die Seite ihre Sitzung noch, jede der fünf Dateien kam mit „Diese Sitzung ist abgelaufen“ zurück; beim Fragen gab es die Wiederholung schon."""
    html = (ROOT / "vyvy_core" / "web" / "index.html").read_text(encoding="utf-8")
    block = html.split('addEventListener("change"', 1)[1].split("ev.target.value", 1)[0]
    assert "r.status === 404" in block and "await neueSitzung()" in block


def test_eine_mit_kennwort_verschluesselte_office_datei_wird_als_solche_erkannt(dienst):
    _, url, _ = dienst
    s = sitzung(url)
    code, antwort, _ = hoch(url, s, "gehalt.xlsx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64)
    assert code == 422 and "Kennwort" in antwort["fehler"] and ".xlsx" in antwort["fehler"]


def test_die_einundzwanzigste_datei_und_zu_viele_megabyte_bekommen_je_einen_klaren_satz(dienst):
    d, url, _ = dienst
    s = sitzung(url)
    inhalt = text_pdf_bytes()
    codes = [hoch(url, s, f"d{i}.pdf", inhalt) for i in range(22)]
    angenommen = [c for c in codes if c[0] == 200]
    abgelehnt = [c for c in codes if c[0] != 200]
    assert len(angenommen) == 20 and abgelehnt
    assert all(c[0] in (422, 507) and c[1]["fehler"].strip().endswith((".", "!")) and "Traceback" not in c[1]["fehler"] for c in abgelehnt)
    assert "20" in abgelehnt[0][1]["fehler"] or "Dateien" in abgelehnt[0][1]["fehler"]
