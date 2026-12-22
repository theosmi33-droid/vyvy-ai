"""Schweizer QR-Rechnung für die Faktenkarte: die Angaben, die im Zahlteil als Text stehen, und Widersprüche zum übrigen Rechnungstext.

Der QR-Code selbst wird nicht gelesen: Keine der vorhandenen Bibliotheken dekodiert ihn; die Karte sagt das. Eine Angabe zählt nur, wenn sie im Zahlteil und im Empfangsschein dieselbe ist. Die Prüfziffern und
die Regel „QR-IBAN gehört zur QR-Referenz“ prüft vyvy_core/bueroweg.py (_qr_hinweise); hier kommen die RF-Referenz (ISO 11649) und der Vergleich mit Betrag, Währung und IBAN der Rechnung dazu.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from . import bueroweg as BW
from . import dach_ids
from . import geschuetzt as G
from . import tools as T

_SCOR = re.compile(r"\bRF\d{2}(?:[ ]?[0-9A-Z]{4}){1,5}(?:[ ]?[0-9A-Z]{1,3})?\b")
_KOPF = re.compile(rf"^[ \t]*(?:(?:{BW._QR_KOPF.pattern}|Section paiement|Sezione pagamento)[ \t/]*)+$", re.I | re.M)  # nur als eigene Zeile: das Wort steht auch in Sätzen
_BETRAG = re.compile(r"(?:Währung|Monnaie|Valuta|Currency)\s*(?:(CHF|EUR)\s*)?(?:Betrag|Montant|Importo|Amount)\s*(?:(CHF|EUR)\s*)?(\d{1,3}(?:[ '’\u00a0]\d{3})*\.\d{2})(?!\d)", re.I)
_BESCHRIFTUNG = re.compile(r"(?i)^(?:referenz|référence|riferimento|reference|zusätzliche|informations|informazioni|additional|zahlbar|payable|pagabile|konto|compte|conto|account|währung|monnaie|valuta|currency|betrag|"
                           r"montant|importo|amount|annahmestelle|point de|punto di|acceptance|zahlteil|empfangsschein|section|sezione|récépissé|ricevuta|payment|receipt|CHF|EUR)\b")
_TEILBETRAG = re.compile(r"(?i)\b(?:anzahlung|akonto|à\s?conto|rate[n]?|teilzahlung|teilrechnung|teilbetrag|schlussrechnung|abzüglich|bereits\s+(?:be|ge)zahlt|gutschrift|restbetrag|skonto|offen\w*)\b|acompte|solde|acconto|saldo")
_FUENF_RAPPEN = Decimal("0.05")

HINWEIS = "Zahlteil: nur der gedruckte Text, der QR-Code selbst wurde nicht gelesen"


@dataclass
class Zahlteil:
    iban: str = ""
    referenz: str = ""
    betrag: Decimal | None = None
    waehrung: str = ""
    empfaenger: str = ""
    seiten: list[str] = field(default_factory=list)  # der Text der Seiten mit Zahlteil
    uebriger_text: str = ""  # alles vor dem Zahlteil: der Text der Rechnung


def _eines(werte) -> str:
    """Der Wert, wenn überall derselbe steht (ohne Leerzeichen verglichen), in der Schreibweise des ersten Fundes; sonst leer."""
    gefunden = {re.sub(r"\s", "", w): w for w in reversed(list(werte))}
    return " ".join(next(iter(gefunden.values())).split()) if len(gefunden) == 1 else ""


def _empfaenger(text: str) -> list[str]:
    """Die Zeile nach der IBAN: dort steht im Zahlteil der Name. Eine Beschriftung oder eine Zahl an dieser Stelle ist kein Name."""
    namen = []
    for m in BW._CH_IBAN.finditer(text):
        rest = text[m.end():].split("\n")
        name = next((z.strip() for z in rest[1:2] if z.strip()), "") if not rest[0].strip() else ""
        if name and not _BESCHRIFTUNG.match(name) and re.match(r"[^\W\d_]", name):
            namen.append(name)
    return namen


def lies(seiten: list[str]) -> Zahlteil | None:
    """Der Zahlteil einer PDF oder None. Vor dem ersten Kopf „Empfangsschein“ oder „Zahlteil“ einer Seite steht der Text der Rechnung, danach der Zahlteil."""
    z = Zahlteil()
    teile, davor = [], []
    for text in seiten:
        m = _KOPF.search(text)
        if m and BW._CH_IBAN.search(text, m.start()):
            z.seiten.append(text)
            teile.append(text[m.start():])
            davor.append(text[:m.start()])
        else:
            davor.append(text)
    if not teile:
        return None
    text = "\n".join(teile)
    z.uebriger_text = "\n".join(davor)
    z.iban = _eines(m.group(0) for m in BW._CH_IBAN.finditer(text))
    z.referenz = _eines([m.group(0) for m in BW._QR_REFERENZ.finditer(text)] + [m.group(0) for m in _SCOR.finditer(text)])
    z.empfaenger = _eines(_empfaenger(text))
    betraege = {(T.parse_amount(m.group(3).replace("\u00a0", " ")), (m.group(1) or m.group(2) or "").upper()) for m in _BETRAG.finditer(text)}
    if len(betraege) == 1:
        z.betrag, z.waehrung = betraege.pop()
    return z


def _rf_gueltig(ref: str) -> bool:
    s = re.sub(r"\s", "", ref)
    return int("".join(str(int(c, 36)) for c in s[4:] + s[:4])) % 97 == 1


def felder(z: Zahlteil) -> list[tuple[str, str]]:
    aus = []
    if z.iban:
        aus.append((f"Konto im Zahlteil ({'QR-IBAN' if dach_ids.is_qr_iban(z.iban) else 'IBAN'})", z.iban))
    aus += [(name, wert) for name, wert in (("Referenz", z.referenz), ("Betrag im Zahlteil", f"{G.zeige(z.betrag)} {z.waehrung}".strip() if z.betrag is not None else ""), ("Zahlungsempfänger", z.empfaenger)) if wert]
    return aus


def pruefungen(z: Zahlteil, rechnungsbetrag: Decimal | None) -> list[dict]:
    """`rechnungsbetrag`: das Brutto der Rechnung, nur wenn es gesichert ist; ohne ihn bleibt der Vergleich weg. Ein Teilbetrag (Anzahlung, Rate, Skonto im Text) ist kein Widerspruch."""
    aus = [{"ok": False, "text": h} for h in BW._qr_hinweise(z.seiten)]
    ref = re.sub(r"\s", "", z.referenz)
    if ref.startswith("RF"):
        gut = _rf_gueltig(ref)
        aus.append({"ok": gut, "text": f"Referenz {z.referenz}: Prüfziffer {'stimmt' if gut else 'stimmt nicht (falsch geschrieben oder falsch gelesen)'}"})
    elif ref and dach_ids.qr_reference_valid(ref):
        aus.append({"ok": True, "text": f"QR-Referenz {z.referenz}: Prüfziffer stimmt"})
        if z.iban and dach_ids.iban_valid(z.iban) and not dach_ids.is_qr_iban(z.iban):
            aus.append({"ok": False, "text": "Im Zahlteil steht eine QR-Referenz bei einer gewöhnlichen IBAN; sie gehört zu einer QR-IBAN"})
    if z.betrag is not None and rechnungsbetrag is not None:
        unterschied = abs(z.betrag - rechnungsbetrag)
        if unterschied == 0:
            aus.append({"ok": True, "text": "Betrag im Zahlteil gleich Rechnungsbetrag"})
        elif unterschied < _FUENF_RAPPEN and z.waehrung == "CHF":
            aus.append({"ok": True, "text": "Betrag im Zahlteil gleich Rechnungsbetrag, auf fünf Rappen gerundet"})
        elif not _TEILBETRAG.search(z.uebriger_text):
            aus.append({"ok": False, "text": f"Der Zahlteil nennt {G.zeige(z.betrag)} {z.waehrung}, die Rechnung {G.zeige(rechnungsbetrag)} (Unterschied {G.zeige(unterschied)})"})
    if z.iban and dach_ids.iban_valid(z.iban):
        im_text = {i for m in BW._CH_IBAN.finditer(z.uebriger_text) if dach_ids.iban_valid(i := re.sub(r"\s", "", m.group(0)))}
        eigene = re.sub(r"\s", "", z.iban)
        andere = im_text - {eigene}
        if len(im_text) == 1 and andere and dach_ids.is_qr_iban(next(iter(andere))) == dach_ids.is_qr_iban(eigene):  # QR-IBAN und gewöhnliche IBAN desselben Kontos sind verschiedene Nummern
            aus.append({"ok": False, "text": f"Im Rechnungstext steht eine andere IBAN ({next(iter(andere))}) als im Zahlteil ({eigene})"})
    waehrungen = set(re.findall(r"\b(CHF|EUR)\b", z.uebriger_text))
    if z.waehrung and len(waehrungen) == 1 and z.waehrung not in waehrungen:
        aus.append({"ok": False, "text": f"Der Zahlteil nennt {z.waehrung}, der Rechnungstext {waehrungen.pop()}"})
    return aus
