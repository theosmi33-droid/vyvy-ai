"""Field rules over OCR text of printed German-language invoices (DE, AT; CH apostrophe amounts are read too): number, date, net, VAT, gross.

The OCR engine delivers text; this module reads fields from it by rule and says how sure it is. Nothing is guessed: a field that is not found stays None, a gross amount is
`verified` only if it is arithmetically consistent with net and VAT (or the invoice names no VAT at all) and appears in the exact written form; everything else is
`needs_confirmation`, which sends the document to the deep path or to the person. A wrong value that passes as verified is the critical case this module is built to avoid.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

AMOUNT = r"(\d{1,3}(?:[.'’ ]\d{3})*,\d{2}|\d+,\d{2}|\d{1,3}(?:[,'’ ]\d{3})*\.\d{2}|\d+\.\d{2})"
MONTHS = {"januar": 1, "jänner": 1, "jaenner": 1, "februar": 2, "märz": 3, "maerz": 3, "april": 4, "mai": 5, "juni": 6, "juli": 7, "august": 8, "september": 9, "oktober": 10, "november": 11, "dezember": 12}
GROSS_LABELS = r"(?:gesamtbetrag|gesamtsumme|rechnungsbetrag|endbetrag|zahlbetrag|zu\s+zahlen(?:der\s+betrag)?|gesamt\s+brutto|summe\s+brutto|brutto(?:betrag|summe)?|total|summe|betrag)"
NET_LABELS = r"(?:nettobetrag|netto(?:summe)?|zwischensumme|summe\s+netto|gesamt\s+netto|warenwert)"
VAT_LABELS = r"(?:umsatzsteuer|mehrwertsteuer|mwst\.?|ust\.?|vat)"


@dataclass
class InvoiceReading:
    number: str | None = None
    date: str | None = None  # ISO
    net: float | None = None
    vat: float | None = None
    gross: float | None = None
    status: str = "needs_confirmation"  # verified | needs_confirmation
    notes: list[str] = field(default_factory=list)


def to_float(s: str) -> float | None:
    t = s.replace("’", "'").replace(" ", "")
    if re.fullmatch(r"\d{1,3}(?:[.']\d{3})*,\d{2}|\d+,\d{2}", t):
        return float(t.replace(".", "").replace("'", "").replace(",", "."))
    if re.fullmatch(r"\d{1,3}(?:[,']\d{3})*\.\d{2}|\d+\.\d{2}", t):
        return float(t.replace(",", "").replace("'", ""))
    return None


def _after(text: str, label: str, tail: str, window: int = 60) -> list[str]:
    out = []
    for m in re.finditer(label, text, re.I):
        seg = text[m.end(): m.end() + window]
        t = re.search(tail, seg)
        if t:
            out.append(t.group(1))
    return out


def read_date(text: str) -> str | None:
    cands = []
    for lab in (r"rechnungs-?datum", r"datum der rechnung", r"rechnung\s+vom", r"\bdatum\b", r"ausgestellt am"):
        cands += _after(text, lab, r"[:\s]*(\d{1,2}\.\d{1,2}\.\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}\.\s*[A-Za-zäöü]+\s+\d{4})")
        if cands:
            break
    for c in cands:
        m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", c)
        if m:
            d, mo, y = map(int, m.groups())
            return f"{y:04d}-{mo:02d}-{d:02d}" if 1 <= mo <= 12 and 1 <= d <= 31 else None
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", c)
        if m:
            return c
        m = re.fullmatch(r"(\d{1,2})\.\s*([A-Za-zäöü]+)\s+(\d{4})", c)
        if m and m.group(2).lower() in MONTHS:
            return f"{int(m.group(3)):04d}-{MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
    return None


def read_number(text: str) -> str | None:
    for lab in (r"rechnungs-?(?:nummer|nr\.?)", r"rechnung\s*(?:nr\.?|nummer|no\.?)", r"beleg-?(?:nummer|nr\.?)", r"rechnung\s+"):
        got = _after(text, lab, r"[:\s#]*([A-Z0-9][A-Z0-9/_.-]{3,}[A-Z0-9])", 40)
        got = [g for g in got if re.search(r"\d", g) and not re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{4}", g)]
        if got:
            return got[0]
    return None


def _labelled_amounts(text: str, label: str) -> list[float]:
    vals = []
    for line in text.splitlines():
        if re.search(label, line, re.I):
            for a in re.findall(AMOUNT, line):
                v = to_float(a)
                if v is not None:
                    vals.append(v)
    return vals


def read_invoice(text: str) -> InvoiceReading:
    r = InvoiceReading(number=read_number(text), date=read_date(text))
    nets = _labelled_amounts(text, NET_LABELS)
    vats = [v for v in _labelled_amounts(text, VAT_LABELS) if v > 0]
    gross_c = _labelled_amounts(text, GROSS_LABELS)
    pick = None
    for g in sorted(set(gross_c), reverse=True):  # prefer a gross that net + VAT explains
        for n in nets:
            for v in vats:
                if abs(n + v - g) < 0.015:
                    pick = (n, v, g)
    if pick:
        r.net, r.vat, r.gross = pick
        r.status = "verified"
    else:
        r.gross = max(gross_c) if gross_c else None
        r.net = nets[0] if nets else None
        r.vat = vats[0] if vats else None
        if r.gross is not None and not vats and not nets and re.search(r"(umsatzsteuer|mwst|ust)[^\n]{0,60}(nicht|befreit|§\s*19|steuerschuld)|kleinunternehmer|reverse", text, re.I):
            r.status = "verified"
            r.notes.append("keine Umsatzsteuer ausgewiesen (Hinweis im Text)")
        else:
            r.notes.append("Brutto nicht durch Netto und Umsatzsteuer erklärt" if r.gross is not None else "Gesamtbetrag nicht gefunden")
    if r.number is None or r.date is None:
        r.status = "needs_confirmation"
        r.notes.append("Nummer oder Datum fehlt")
    return r
