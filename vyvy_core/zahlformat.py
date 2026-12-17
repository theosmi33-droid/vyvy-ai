"""Numbers as people write them in Germany, Austria and Switzerland, read from free text.

Reuse before build (decision 17.12.2026): the separators come from the CLDR data that Babel ships (de_DE, de_AT, de_CH) – German and Austrian "1.250,50" (typography also uses a no-break space: "1 250,50"),
Swiss "1'250.50" (also written with the typographic apostrophe). Babel is used when it is installed (the host, the test image); without it the same three locales are taken from the constants below, so that the package stays importable
as plain Python. A test compares the constants with Babel, so they cannot drift.

Measured before the change (own parser): "CHF 1'250.50" was read as 1 and 250, "1 250,50 €" as 1 and 250,50 – a wrong figure in the check against the sources.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

# group and decimal symbol per locale as Babel 2.19 reports them (the guard test compares); the Swiss typographic apostrophe and the no-break spaces are read as well
_CLDR = {"de_DE": (".", ","), "de_AT": (".", ","), "de_CH": ("'", ".")}


def symbole(locale: str) -> tuple[str, str]:
    """(group symbol, decimal symbol) of a locale, from Babel when available."""
    try:
        from babel.numbers import get_decimal_symbol, get_group_symbol

        return get_group_symbol(locale), get_decimal_symbol(locale)
    except Exception:  # noqa: BLE001 – Babel missing or locale unknown: the table above
        return _CLDR[locale]


_GRUPPE = "’'\u00a0\u202f"  # Swiss typographic and typewriter apostrophe, no-break and narrow no-break space (Austria, typography)
ZAHL = re.compile(
    rf"""(?<![\w.,{_GRUPPE}])(?:
        \d{{1,3}}(?:[{_GRUPPE}]\d{{3}})+(?:[.,]\d+)?            # 1’250.50  1'250,5  1 250,50 (no-break space)
      | \d{{1,3}}(?:\.\d{{3}})+(?:,\d+)?                        # 1.250,50
      | \d{{1,3}}(?:\ \d{{3}})+,\d{{1,2}}(?!\d)                 # 1 250,50 typed with a plain space: only with a comma decimal
      | (?:(?<=CHF\ )|(?<=CHF)|(?<=Fr\.\ )|(?<=Fr\.))\d+\.\d{{1,2}}(?!\d)   # CHF 250.50, Fr. 12.80
      | \d+(?:,\d+)?                                            # 250  250,5
    )""",
    re.X,
)


def parse(token: str) -> Decimal | None:
    """One matched token as a number, or None."""
    t = token.strip()
    try:
        if any(c in t for c in _GRUPPE) or re.search(r"\d \d{3}", t):
            t = re.sub(rf"[{_GRUPPE} ]", "", t)  # group symbols go; what is left may use "." or "," as the decimal sign
            return Decimal(t.replace(",", "."))
        if "." in t and "," in t:  # 1.250,50
            return Decimal(t.replace(".", "").replace(",", "."))
        if "." in t and re.fullmatch(r"\d{1,3}(?:\.\d{3})+", t):  # 1.250 and 1.250.000: German groups
            return Decimal(t.replace(".", ""))
        return Decimal(t.replace(",", "."))
    except InvalidOperation:
        return None


def zahlen(text: str) -> list[Decimal]:
    """All numbers of a text in the order they stand."""
    out = []
    for m in ZAHL.finditer(text):
        v = parse(m.group(0))
        if v is not None:
            out.append(v)
    return out
