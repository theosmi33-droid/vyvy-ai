"""Feste Kennformate mit Prüfziffer als schmale Ergänzung zum Modell (DE, AT, CH): IBAN, deutsche Steuer-ID und Rentenversicherungsnummer, österreichische Sozialversicherungsnummer, Schweizer AHV-Nummer.

Gemeldet wird nur, was die Prüfziffer besteht. Das Muster sucht die Stelle, die Rechnung entscheidet. Zufällige Ziffernfolgen gleicher Länge bestehen sie etwa jedes zehnte Mal."""

from __future__ import annotations

import re

IBAN_LAENGE = {"DE": 22, "AT": 20, "CH": 21, "LI": 21}
_IBAN_ANFANG = re.compile(r"(?<![A-Za-z0-9])(?:DE|AT|CH|LI)(?=\d\d)")
_AHV = re.compile(r"(?<![\d.])756[. ]?\d{4}[. ]?\d{4}[. ]?\d{2}(?![\d])")
_SVNR_AT = re.compile(r"(?<![\d])[1-9]\d{3} ?\d{6}(?![\d])")
_STEUER_DE = re.compile(r"(?<![\d])[1-9]\d ?\d{3} ?\d{3} ?\d{3}(?![\d])")
_RV_DE = re.compile(r"(?<![\dA-Za-z])\d{2} ?\d{6} ?[A-Z] ?\d{2} ?\d(?![\d])")


def _ziffern(s: str) -> list[int]:
    return [int(c) for c in s if c.isdigit()]


def iban_gilt(s: str) -> bool:
    s = s.replace(" ", "")
    return len(s) == IBAN_LAENGE.get(s[:2]) and s.isalnum() and int("".join(str(int(c, 36)) for c in s[4:] + s[:4])) % 97 == 1


def ahv_pruefziffer(zwoelf: list[int]) -> int:
    return -sum(d * (3 if i % 2 else 1) for i, d in enumerate(zwoelf)) % 10


def svnr_at_pruefziffer(zehn: list[int]) -> int:
    """Gewichte über alle zehn Stellen, die Prüfziffer (vierte Stelle) selbst zählt nicht; 10 heißt: Diese Nummer gibt es nicht."""
    return sum(d * g for d, g in zip(zehn, (3, 7, 9, 0, 5, 8, 4, 2, 1, 6))) % 11


def steuer_id_pruefziffer(zehn: list[int]) -> int:
    """ISO 7064, MOD 11,10."""
    p = 10
    for d in zehn:
        p = ((d + p) % 10 or 10) * 2 % 11
    return (11 - p) % 10


def rv_de_pruefziffer(bereich_geburt: str, buchstabe: str, serie: str) -> int:
    z = _ziffern(bereich_geburt + f"{ord(buchstabe) - 64:02d}" + serie)
    return sum(sum(divmod(d * g, 10)) for d, g in zip(z, (2, 1, 2, 5, 7, 1, 2, 1, 2, 1, 2, 1))) % 10


def _iban(zeile: str):
    for m in _IBAN_ANFANG.finditer(zeile):
        laenge, i, s = IBAN_LAENGE[m[0]], m.start(), ""
        while i < len(zeile) and len(s) < laenge:
            if zeile[i].isalnum():
                s += zeile[i]
            elif zeile[i] != " " or zeile[i - 1] == " ":
                break
            i += 1
        if len(s) == laenge and not (i < len(zeile) and zeile[i].isalnum()) and iban_gilt(s):
            yield m.start(), i, "konto"


def finde(zeile: str) -> list[tuple[int, int, str]]:
    """(Anfang, Ende, Art) je geprüfter Kennung; Art „konto“ (IBAN) oder „kennnummer“."""
    aus = list(_iban(zeile))
    for m in _AHV.finditer(zeile):
        z = _ziffern(m[0])
        if ahv_pruefziffer(z[:12]) == z[12]:
            aus.append((m.start(), m.end(), "kennnummer"))
    for m in _SVNR_AT.finditer(zeile):
        z = _ziffern(m[0])
        if 1 <= z[4] * 10 + z[5] <= 31 and 1 <= z[6] * 10 + z[7] <= 15 and svnr_at_pruefziffer(z) == z[3]:
            aus.append((m.start(), m.end(), "kennnummer"))
    for m in _STEUER_DE.finditer(zeile):
        z = _ziffern(m[0])
        if steuer_id_pruefziffer(z[:10]) == z[10]:
            aus.append((m.start(), m.end(), "kennnummer"))
    for m in _RV_DE.finditer(zeile):
        s = m[0].replace(" ", "")
        if 1 <= int(s[2:4]) <= 99 and rv_de_pruefziffer(s[:8], s[8], s[9:11]) == int(s[11]):
            aus.append((m.start(), m.end(), "kennnummer"))
    return sorted(set(aus))
