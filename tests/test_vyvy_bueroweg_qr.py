"""Schweizer QR-Rechnung im Büro-Weg (vyvy_core/bueroweg.py, _qr_hinweise): Beim Lesen eines PDFs mit Zahlteil werden IBAN und QR-Referenz auf ihre Prüfziffern geprüft – die Zahl im Text wird nur geprüft,
nie ergänzt. Eine IBAN in einem Brief oder Vertrag wird nicht beurteilt. Nachweisstand: selbst gebaute PDFs mit dem Text des Zahlteils; der QR-Code selbst wird nicht gelesen, die Angaben im Code werden
nicht gegen den Text verglichen."""

import io
from pathlib import Path

import pytest

from vyvy_core import bueroweg as BW

QR_IBAN = "CH44 3199 9123 0008 8901 2"
QR_IBAN_FALSCH = "CH44 3199 9123 0008 8901 3"
NORMALE_IBAN = "CH93 0076 2011 6238 5295 7"
REF = "21 00000 00003 13947 14300 09017"
REF_FALSCH = "21 00000 00003 13947 14300 09018"


def pdf(zeilen: list[str]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4)
    y = 780
    for z in zeilen:
        c.drawString(72, y, z)
        y -= 18
    c.save()
    return b.getvalue()


def lies(tmp_path: Path, zeilen: list[str]) -> str:
    (tmp_path / "q.pdf").write_bytes(pdf(zeilen))
    return BW.fuehre_aus_dict({"aktion": "pdf_lesen", "datei": "q.pdf"}, tmp_path).text


def zahlteil(iban: str, referenz: str | None) -> list[str]:
    return ["Rechnung 2026-117", "Empfangsschein", "Konto / Zahlbar an", iban, "Muster Bau AG", *(["Referenz", referenz] if referenz else []), "Währung CHF Betrag 1 949.75", "Zahlteil"]


def test_ein_zahlteil_mit_gueltiger_qr_iban_und_gueltiger_referenz_ergibt_keinen_hinweis(tmp_path):
    assert "Hinweis zur Prüfung" not in lies(tmp_path, zahlteil(QR_IBAN, REF))


def test_eine_qr_referenz_mit_falscher_pruefziffer_wird_genannt(tmp_path):
    t = lies(tmp_path, zahlteil(QR_IBAN, REF_FALSCH))
    assert f"Hinweis zur Prüfung (QR-Rechnung): QR-Referenz {REF_FALSCH} im Zahlteil hat keine gültige Prüfziffer" in t
    assert "Zum Zahlteil mit QR-IBAN gehört eine QR-Referenz" in t


def test_eine_iban_mit_falscher_pruefziffer_wird_genannt(tmp_path):
    t = lies(tmp_path, zahlteil(QR_IBAN_FALSCH, REF))
    assert "IBAN CH4431999123000889013 im Zahlteil hat keine gültige Prüfziffer oder Länge" in t


def test_eine_qr_iban_ohne_qr_referenz_wird_genannt(tmp_path):
    t = lies(tmp_path, zahlteil(QR_IBAN, None))
    assert "Zum Zahlteil mit QR-IBAN gehört eine QR-Referenz; im Text steht keine gültige" in t


def test_eine_normale_iban_ohne_referenz_ist_in_ordnung(tmp_path):
    assert "Hinweis zur Prüfung" not in lies(tmp_path, zahlteil(NORMALE_IBAN, None))


def test_eine_iban_in_einem_brief_ohne_zahlteil_wird_nicht_beurteilt(tmp_path):
    assert "Hinweis zur Prüfung" not in lies(tmp_path, ["Sehr geehrte Damen und Herren,", "bitte überweisen Sie auf", QR_IBAN_FALSCH, "Referenz", REF_FALSCH])


@pytest.mark.parametrize("kopf", ["Section de paiement", "Sezione di pagamento", "Payment part"])
def test_auch_der_franzoesische_italienische_und_englische_kopf_gilt_als_zahlteil(tmp_path, kopf):
    t = lies(tmp_path, [kopf, QR_IBAN, "Reference", REF_FALSCH])
    assert "QR-Referenz" in t and "keine gültige Prüfziffer" in t
