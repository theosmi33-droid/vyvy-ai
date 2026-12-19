"""Gesetzliche Feiertage der drei Länder, aus der Bibliothek `holidays` (MIT) statt aus einer eigenen Tabelle. Nur landesweite Feiertage: die Länder- und Kantonsfeiertage hängen vom
Bundesland oder Kanton ab, den der Kern nicht kennt; ein Datum ohne Treffer ist deshalb NIE „kein Feiertag“, sondern nur „kein landesweiter Feiertag“."""

from __future__ import annotations

import datetime as dt
from functools import lru_cache

import holidays

_LAENDER = {"DE": ("Deutschland", holidays.Germany), "AT": ("Österreich", holidays.Austria), "CH": ("Schweiz", holidays.Switzerland)}


@lru_cache(maxsize=16)
def _kalender(land: str, jahr: int):
    return _LAENDER[land][1](years=jahr, language="de")


def feiertag(tag: dt.date, land: str) -> str:
    """Name des landesweiten gesetzlichen Feiertags an diesem Tag, sonst leer (auch bei unbekanntem Land: es wird nichts geraten)."""
    return _kalender(land, tag.year).get(tag, "") if land in _LAENDER else ""


def hinweis(tag: dt.date, land: str) -> str:
    """Der Satz für das Ergebnis des Datumwerkzeugs, nur wenn der Tag ein landesweiter Feiertag ist."""
    name = feiertag(tag, land)
    return f"; gesetzlicher Feiertag in {_LAENDER[land][0]} (landesweit): {name}; Feiertage einzelner Länder oder Kantone sind nicht geprüft" if name else ""
