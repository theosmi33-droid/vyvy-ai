"""Fields of a German-language invoice from the lines of a PDF document (schema 1), each with the page and paragraph it was read from.

A rule-based reader: it understands the usual labels (Rechnungsnummer, Rechnungsdatum, Bestellnummer, Nettobetrag, Umsatzsteuer/USt/MWST, Gesamtbetrag,
IBAN) and item lines of the form `Pos Bezeichnung Menge Einzelpreis Gesamt`. It reads what is there and says what is missing; it never fills a field by guessing.
Invoices that look different are the job of the language model with the same output format, scored against the same truth (see bench.py).
"""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal

from vsae.tables.calc import NumberError, parse_number

NUM = r"-?\d[\d.'’]*[.,]\d{2}"  # no space inside: "2027 20 8,50 170,00" must not read "20 8,50" as one amount
PATTERNS = {
    "number": re.compile(r"(?i)\brechnungs?(?:nummer|nr\.?|-nr\.?)\s*[:.]?\s*([A-Z0-9][A-Z0-9/_.-]{2,30})"),
    "date": re.compile(r"(?i)\brechnungsdatum\s*[:.]?\s*(\d{1,2}\.\d{1,2}\.\d{4})"),
    "order_no": re.compile(r"(?i)\bbestell(?:nummer|nr\.?)\s*[:.]?\s*([A-Z0-9][A-Z0-9/_.-]{1,30})"),
    "net": re.compile(rf"(?i)\b(?:netto(?:betrag|summe)?|zwischensumme)\s*:?\s*({NUM})"),
    "gross": re.compile(rf"(?i)\b(?:gesamtbetrag|bruttobetrag|rechnungsbetrag|endbetrag)\s*:?\s*({NUM})"),
    "iban": re.compile(r"\b([A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,4})?)\b"),
}
VAT_LINE = re.compile(rf"(?i)\b(?:umsatzsteuer|ust\.?|mwst\.?|mehrwertsteuer)\s*(\d+(?:[.,]\d+)?)\s*%\s*:?\s*({NUM})")
ITEM_LINE = re.compile(rf"^\s*(\d{{1,3}})\s+(.+?)\s+(\d+(?:[.,]\d+)?)\s+({NUM})\s+({NUM})\s*$")


def iban_valid(iban: str) -> bool:
    """ISO 13616 check: move the first four characters to the end, letters become numbers, the remainder modulo 97 must be 1."""
    s = re.sub(r"\s", "", iban).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", s):
        return False
    return int("".join(str(int(c, 36)) for c in s[4:] + s[:4])) % 97 == 1


def _lines(doc: dict):
    for block in doc.get("blocks", []):
        if block.get("kind") != "paragraph":
            continue
        src = block["source"]
        for text in block.get("lines") or [block.get("text", "")]:
            yield text, {"page": src.get("page"), "paragraph": src.get("paragraph"), "line": text}


def extract(doc: dict, locale: str) -> dict:
    """{fields: {name: {value, source}}, vat: {rate, amount, source}, items: [...], missing: [...], problems: [...]}"""
    out: dict = {"fields": {}, "vat": None, "items": [], "missing": [], "problems": []}
    for text, source in _lines(doc):
        for name, pattern in PATTERNS.items():
            if name in out["fields"]:
                continue
            m = pattern.search(text)
            if not m:
                continue
            raw = m.group(1).strip()
            if name in ("net", "gross"):
                try:
                    value: object = parse_number(raw, locale)
                except NumberError as exc:
                    out["problems"].append({"field": name, "text": raw, "reason": str(exc), "source": source})
                    continue
            elif name == "date":
                try:
                    value = datetime.strptime(raw, "%d.%m.%Y").date().isoformat()
                except ValueError:
                    out["problems"].append({"field": name, "text": raw, "reason": "not a date", "source": source})
                    continue
            else:
                value = raw
            out["fields"][name] = {"value": value, "source": source}
        m = VAT_LINE.search(text)
        if m and out["vat"] is None:
            try:
                out["vat"] = {"rate": Decimal(m.group(1).replace(",", ".")), "amount": parse_number(m.group(2), locale), "source": source}
            except NumberError as exc:
                out["problems"].append({"field": "vat", "text": m.group(2), "reason": str(exc), "source": source})
            continue
        m = ITEM_LINE.match(text)
        if m:
            try:
                out["items"].append({"pos": int(m.group(1)), "name": m.group(2).strip(), "qty": Decimal(m.group(3).replace(",", ".")),
                                     "unit": parse_number(m.group(4), locale), "total": parse_number(m.group(5), locale), "source": source})
            except NumberError as exc:
                out["problems"].append({"field": f"item {m.group(1)}", "text": text, "reason": str(exc), "source": source})
    for name in ("number", "date", "net", "gross"):
        if name not in out["fields"]:
            out["missing"].append(name)
    if out["vat"] is None:
        out["missing"].append("vat")
    if not out["items"]:
        out["missing"].append("items")
    return out
