"""Deterministic table calculation with Decimal, locale-aware number reading and the cells every result rests on.

The language model may ask for a calculation; it never produces the figure. Each result returns `cells`: the A1 references it used, so
a statement can cite them (vsae.documents.schema). No formulas are evaluated from files, no macros, no external links: a cell that starts with
'=' is kept as text and reported as `formula` in `unreadable`.
"""

from __future__ import annotations

import csv
import io
import re
from decimal import Decimal, InvalidOperation
from typing import Iterable

VAT = {  # standard and reduced rate in percent, as of the law the code was written against; a check, not tax advice (look the rate up)
    "de-DE": (Decimal("19"), Decimal("7")),
    "de-AT": (Decimal("20"), Decimal("10")),
    "de-CH": (Decimal("8.1"), Decimal("2.6")),
}
_SEP = {"de-DE": (".", ","), "de-AT": (".", ","), "de-CH": ("'", ".")}  # (thousands, decimal)


class NumberError(ValueError):
    pass


def parse_number(text: str, locale: str) -> Decimal:
    """'1.234,56' (de-DE, de-AT) and "1'234.56" (de-CH) to Decimal. Currency signs and spaces around are ignored; anything unclear is an error."""
    if locale not in _SEP:
        raise NumberError(f"locale {locale!r} is not one of {tuple(_SEP)}")
    thousands, decimal = _SEP[locale]
    t = text.strip().replace(" ", " ").replace("’", "'")
    t = re.sub(r"(EUR|CHF|€|Fr\.)", "", t).strip().replace(" ", "")
    sign = -1 if t.startswith("-") or (t.startswith("(") and t.endswith(")")) else 1
    t = t.strip("-+()")
    if not t or not re.match(r"^[0-9.,']+$", t):
        raise NumberError(f"{text!r} is not a number")
    if t.count(decimal) > 1:
        raise NumberError(f"{text!r}: more than one decimal separator for {locale}")
    whole, _, frac = t.partition(decimal)
    if thousands in frac:
        raise NumberError(f"{text!r}: a thousands separator after the decimal separator")
    groups = whole.split(thousands)
    if len(groups) > 1 and (not 1 <= len(groups[0]) <= 3 or any(len(g) != 3 for g in groups[1:])):
        raise NumberError(f"{text!r}: thousands groups are not of three digits")
    digits = "".join(groups)
    if not digits.isdigit() or (frac and not frac.isdigit()):
        raise NumberError(f"{text!r} is not a number for {locale}")
    try:
        return sign * Decimal(f"{digits}.{frac}" if frac else digits)
    except InvalidOperation as exc:  # pragma: no cover
        raise NumberError(str(exc)) from exc


def col_letters(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def ref(row: int, col: int) -> str:
    return f"{col_letters(col)}{row + 1}"


class Table:
    def __init__(self, rows: list[list[str]], locale: str, typed: dict[str, Decimal] | None = None) -> None:
        """`typed` holds cells whose number is already known exactly (Excel stores numbers independent of the locale); they are not parsed from text."""
        self.rows, self.locale, self.typed = rows, locale, typed or {}

    @classmethod
    def from_csv(cls, text: str, locale: str, delimiter: str | None = None) -> "Table":
        if delimiter is None:
            # decided by the header line only: in de-DE files ',' is the decimal sign inside the data, so data lines say nothing
            head = text.split("\n", 1)[0]
            delimiter = ";" if ";" in head else "\t" if "\t" in head else "," if "," in head else ";"
        return cls([list(r) for r in csv.reader(io.StringIO(text), delimiter=delimiter)], locale)

    def header(self) -> list[str]:
        return self.rows[0] if self.rows else []

    def column(self, name: str) -> int:
        h = [c.strip().lower() for c in self.header()]
        if name.strip().lower() not in h:
            raise KeyError(f"no column {name!r} (have {self.header()})")
        return h.index(name.strip().lower())

    def numbers(self, name: str) -> tuple[list[tuple[str, Decimal]], list[dict]]:
        """(cell, value) for every readable number of the column below the header, and what could not be read, with the reason."""
        c = self.column(name)
        good, bad = [], []
        for r in range(1, len(self.rows)):
            raw = self.rows[r][c] if c < len(self.rows[r]) else ""
            if not raw.strip():
                continue
            if ref(r, c) in self.typed:
                good.append((ref(r, c), self.typed[ref(r, c)]))
                continue
            if raw.lstrip().startswith("="):
                bad.append({"cell": ref(r, c), "text": raw, "reason": "formula"})
                continue
            try:
                good.append((ref(r, c), parse_number(raw, self.locale)))
            except NumberError as exc:
                bad.append({"cell": ref(r, c), "text": raw, "reason": str(exc)})
        return good, bad


def aggregate(table: Table, column: str, how: str) -> dict:
    vals, bad = table.numbers(column)
    if not vals:
        raise ValueError(f"column {column!r} has no readable number")
    xs = [v for _, v in vals]
    result = {"sum": sum(xs), "min": min(xs), "max": max(xs), "count": Decimal(len(xs)), "mean": sum(xs) / len(xs)}[how]
    return {"op": how, "column": column, "value": str(result), "cells": [c for c, _ in vals], "unreadable": bad}


def compare(left: Table, right: Table, key: str, column: str) -> dict:
    """Rows with the same key in both tables whose value differs, rows only in one of them. Keys match as written (trimmed, case-insensitive)."""
    def index(t: Table) -> tuple[dict[str, tuple[str, Decimal]], list[dict]]:
        kc, vals, bad, out = t.column(key), t.numbers(column), None, {}
        good, bad = vals
        cells = dict(good)
        vc = t.column(column)
        for r in range(1, len(t.rows)):
            cell = ref(r, vc)
            if cell in cells and kc < len(t.rows[r]):
                out[t.rows[r][kc].strip().lower()] = (cell, cells[cell])
        return out, bad
    a, bad_a = index(left)
    b, bad_b = index(right)
    different = [{"key": k, "left": {"cell": a[k][0], "value": str(a[k][1])}, "right": {"cell": b[k][0], "value": str(b[k][1])},
                  "difference": str(b[k][1] - a[k][1])} for k in sorted(a.keys() & b.keys()) if a[k][1] != b[k][1]]
    return {"different": different, "only_left": sorted(a.keys() - b.keys()), "only_right": sorted(b.keys() - a.keys()), "unreadable": bad_a + bad_b}


def vat_check(net: Decimal, gross: Decimal, locale: str, tolerance: Decimal = Decimal("0.01")) -> dict:
    """Does gross = net + VAT hold for the standard or the reduced rate of the country, within a cent? The rate is reported, never assumed."""
    out = {"net": str(net), "gross": str(gross), "matches": None, "rate_percent": None, "checked": []}
    for rate in VAT[locale]:
        expected = (net * (Decimal(100) + rate) / Decimal(100)).quantize(Decimal("0.01"))
        out["checked"].append({"rate_percent": str(rate), "expected_gross": str(expected)})
        if abs(expected - gross) <= tolerance and out["matches"] is None:
            out["matches"], out["rate_percent"] = True, str(rate)
    if out["matches"] is None:
        out["matches"] = False
    return out


def line_items_match_total(items: Iterable[Decimal], total: Decimal, tolerance: Decimal = Decimal("0.01")) -> dict:
    s = sum(items, Decimal(0))
    return {"sum_of_items": str(s), "total": str(total), "matches": abs(s - total) <= tolerance, "difference": str(total - s)}
