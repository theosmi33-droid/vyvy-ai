"""Amount questions about an invoice document: the question names a field of the invoice (net, VAT, gross), the code reads the field and checks it.

The model understands what the person wants and names the document and a search word; this module maps that word to a field of the invoice (the amounts of EN 16931: net BT-109, VAT BT-110,
gross BT-112) and answers from the arithmetic of the document itself. An amount is stated only if net + VAT = gross holds in the document (`InvoiceReading.amounts_ok`); otherwise the
caller falls back to the passage search and the person sees the quoted passage, never a number the code could not check.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from .invoice_fields import InvoiceReading, read_invoice

_VOCAB = {
    "net": ("netto", "nettobetrag", "nettosumme", "nettopreis"),
    "vat": ("umsatzsteuer", "mehrwertsteuer", "mwst", "ust", "steuer", "steuerbetrag"),
    "gross": ("brutto", "bruttobetrag", "bruttosumme", "gesamtbetrag", "gesamtsumme", "gesamt", "insgesamt", "endbetrag", "endsumme", "rechnungsbetrag", "rechnungssumme", "zahlbetrag",
              "total", "summe", "betrag", "kostet", "kosten", "preis", "gesamtpreis", "zahlen", "schulden"),
}
_NO_TAX = re.compile(r"(?i)\bohne\s+(?:die\s+)?(?:steuer|mwst|ust|umsatzsteuer|mehrwertsteuer)")
_OTHER_FIELD = re.compile(r"faellig|zahlungsziel|zahlbar|frist|datum|iban|bank|adresse|anschrift|ansprechpartner|kunde|\bwann\b|zeitpunkt|\btermin")  # a question about another field of the invoice stays a passage search
_ORDER = ("net", "vat", "gross")  # "Nettobetrag" is a net question although it ends in "betrag"


def _fold(s: str) -> str:
    return s.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")


def field_of(query: str) -> str | None:
    """The invoice field a search phrase asks for (`net`, `vat`, `gross`) or None. A word that is spelled with an error still counts (similarity), a word that only contains a field word as a
    part of a longer compound does not ("Zahlungsbedingungen" is no amount)."""
    q = _fold(query or "")
    if _NO_TAX.search(q):
        return "net"
    words = re.findall(r"[a-z]{3,}", q)
    for kind in _ORDER:
        for w in words:
            for v in _VOCAB[kind]:
                if w == v or (len(w) >= 6 and len(v) >= 6 and difflib.SequenceMatcher(None, w, v).ratio() >= 0.84) or (v in ("netto", "brutto") and v in w):
                    return kind
    return None


@dataclass
class InvoiceAnswer:
    kind: str
    text: str
    facts: list[str]
    page: int
    reading: InvoiceReading


def _money(v: float) -> str:
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " €"


_EMBEDDED = re.compile(r"(?m)^Rechnung \S+ vom \S+: netto [\d.]+, Steuer [\d.]+, brutto ([\d.]+) \w+$")


def _conflict(pages: list[str]) -> bool:
    """A PDF with embedded invoice data (ZUGFeRD, Factur-X): the visible gross amount and the embedded one must be the same. Two different totals in one document are not stated as an answer."""
    text = "\n".join(pages)
    emb = _EMBEDDED.findall(text)
    if not emb:
        return False
    visible = read_invoice(_EMBEDDED.sub("", text))
    return visible.gross is not None and any(abs(visible.gross - float(g)) > 0.015 for g in emb)


def is_invoice(text: str) -> bool:
    """A title or label that says invoice, also with a typing or reading error in the first lines ("RECNHUNG Nr.")."""
    if re.search(r"(?im)^[ \t]*(?:rechnung|gutschrift)\b|rechnungs-?(?:nr|nummer)|\binvoice\b", text):
        return True
    head = " ".join(text.splitlines()[:10])
    return any(difflib.SequenceMatcher(None, _fold(w), t).ratio() >= 0.8 for w in re.findall(r"[A-Za-zÄÖÜäöüß]{6,}", head) for t in ("rechnung", "gutschrift"))


def answer(pages: list[str], query: str, asked: str = "") -> InvoiceAnswer | None:
    """None when the question is no amount question, the document is no invoice or the amounts of the document do not add up."""
    kind = field_of(query)
    if kind is None and not _OTHER_FIELD.search(_fold(query or "")) and not _OTHER_FIELD.search(_fold(asked or "")):  # the model named the document but no amount word ("Rechnung RE-2026-0002"): the words of the request itself say what is asked
        kind = field_of(asked)
    text = "\n".join(pages)
    if not kind or not is_invoice(text):
        return None
    r = read_invoice(text)
    if not r.amounts_ok or r.gross is None or r.net is None or r.vat is None:
        return None
    if _conflict(pages):
        return None
    who = f"der Rechnung {r.number}" if r.number else "dieser Rechnung"
    if kind == "gross":
        lead, val = f"Der Gesamtbetrag {who} beträgt {_money(r.gross)} brutto", r.gross
    elif kind == "net":
        lead, val = f"Der Nettobetrag {who} beträgt {_money(r.net)}", r.net
    else:
        lead, val = f"Die Umsatzsteuer {who} beträgt {_money(r.vat)}", r.vat
    rest = {"gross": f" (netto {_money(r.net)} zuzüglich Umsatzsteuer {_money(r.vat)})", "net": f", brutto {_money(r.gross)} bei {_money(r.vat)} Umsatzsteuer", "vat": f" auf netto {_money(r.net)}, brutto {_money(r.gross)}"}[kind]
    page = next((n for n, p in enumerate(pages, 1) if any(f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") in p or f"{x:.2f}" in p for x in (val,))), 1)
    return InvoiceAnswer(kind, lead + rest + ".", [lead + rest + "."], page, r)


def identity(pages: list[str]) -> tuple | None:
    """What makes two documents the same invoice: number and the three amounts, read and checked from the document itself. A PDF and the XML of the same invoice have different text and one identity."""
    text = "\n".join(pages)
    if not is_invoice(text):
        return None
    r = read_invoice(text)
    if not r.amounts_ok or not r.number or r.gross is None:
        return None
    return ("invoice", r.number, round(r.net * 100), round(r.vat * 100), round(r.gross * 100))
