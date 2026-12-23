"""Tabellen einer PDF nach ihrer Lage auf der Seite.

Viele Programme schreiben jede Zelle einer Tabelle für sich in die PDF. Beim gewöhnlichen Auslesen steht dann „Dachziegel erneuern“, „38“, „Stk“, „6,80 €“, „258,40 €“ untereinander, jede Zelle in einer eigenen Zeile: Weder das Programm
noch das Sprachmodell erkennt, was zusammengehört (Alltagsprobe 23.12.2026: 25 von 45 Belegfehlern blieben deshalb unbemerkt). Hier wird die Seite mit ihrer Anordnung gelesen und die Tabelle in derselben Form ausgegeben wie eine
Tabelle aus Word: Zellen durch „ | “ getrennt, eine Zeile je Zeile. Eine Seite, deren Zeilen schon zusammenstehen, bleibt, wie sie ist."""

from __future__ import annotations

import re

_LUECKE = re.compile(r"\s{2,}")
_ZAHLZELLE = re.compile(r"(?:(?:€|EUR|CHF|Fr\.)\s*)?[-–+]?\d[\d.,'’:]*(?:\s*(?:€|EUR|CHF|%|Fr\.))?")
MAX_ZEICHEN = 60_000  # eine längere Seite ist keine Tabelle, die jemand ansieht


def _zellen(zeile: str) -> list[tuple[int, int, str]]:
    """Die Zellen einer Zeile mit Anfang und Ende."""
    aus, stelle = [], 0
    for teil in re.finditer(r"\S(?:.*?\S)??(?=\s{2,}|\s*$)", zeile):
        aus.append((teil.start(), teil.end(), teil[0]))
        stelle = teil.end()
    return aus if stelle or not zeile.strip() else [(0, len(zeile), zeile.strip())]


def zerlegt(text: str) -> bool:
    """Steht in diesem Text auffällig oft eine Zahl allein in ihrer Zeile? Nur dann lohnt der zweite Blick auf die Seite."""
    zeilen = [z.strip() for z in text.splitlines() if z.strip()]
    allein = sum(bool(_ZAHLZELLE.fullmatch(z)) for z in zeilen)
    return allein >= 3 and allein * 10 >= len(zeilen)


def _kopf(z: list[tuple[int, int, str]], danach: list[list[tuple[int, int, str]]]) -> bool:
    if len(z) < 2 or any(_ZAHLZELLE.fullmatch(t) for _, _, t in z) or any(len(t) > 40 for _, _, t in z):
        return False
    folgende = [x for x in danach if x][:3]
    return sum(len(x) >= 2 and any(_ZAHLZELLE.fullmatch(t) for _, _, t in x) for x in folgende) >= 1 and (len(z) >= 3 or all(len(x) == 2 for x in folgende[:2]))


def _spalte(a: int, b: int, spalten: list[tuple[int, int]]) -> int:
    """Die Spalte, mit der sich die Zelle am meisten überdeckt, sonst die nächste."""
    return max(range(len(spalten)), key=lambda i: (min(b, spalten[i][1]) - max(a, spalten[i][0]), -abs((a + b) - sum(spalten[i]))))


def _zeile(z: list[tuple[int, int, str]], spalten: list[tuple[int, int]]) -> list[str] | None:
    aus = [""] * len(spalten)
    zuletzt = -1
    for a, b, t in z:
        i = _spalte(a, b, spalten)
        if i <= zuletzt:  # zwei Zellen in derselben Spalte: Dann passt die Zeile nicht zu dieser Tabelle
            i = zuletzt + 1
        if i >= len(spalten):
            return None
        aus[i], zuletzt = t, i
    return aus


def lies(anordnung: str) -> str:
    """Der Text der Seite, Tabellen mit „ | “. Erwartet die Ausgabe von pypdf mit `extraction_mode="layout"`."""
    zeilen = anordnung[:MAX_ZEICHEN].splitlines()
    zellen = [_zellen(z) for z in zeilen]
    aus: list[str] = []
    i = 0
    while i < len(zeilen):
        z = zellen[i]
        if not z:
            i += 1
            continue
        if not _kopf(z, zellen[i + 1:]):
            aus.append(" ".join(t for _, _, t in z))
            i += 1
            continue
        spalten = [(a, b) for a, b, _ in z]
        tabelle, k, leer = [[t for _, _, t in z]], i + 1, 0
        while k < len(zeilen):
            d = zellen[k]
            if not d:
                leer += 1
                k += 1
                continue
            hat_zahl = any(_ZAHLZELLE.fullmatch(t) for _, _, t in d)
            if len(d) == 1 or not hat_zahl:
                text = d[0][2]
                if not leer and len(d) == 1 and len(tabelle) > 1 and len(text) < 60 and not re.search(r"[:.]$", text) and (s := _spalte(d[0][0], d[0][1], spalten)) < len(tabelle[-1]) and abs(d[0][0] - spalten[s][0]) <= 2 and not _ZAHLZELLE.fullmatch(tabelle[-1][s] or "0"):
                    tabelle[-1][s] = f"{tabelle[-1][s]} {text}"  # eine Bezeichnung über zwei Zeilen
                    k += 1
                    continue
                if len(d) >= 2 and len(d) >= len(spalten) - 1 and not _kopf(d, zellen[k + 1:]) and (reihe := _zeile(d, spalten)):  # „Mo | frei | – | –“
                    tabelle.append(reihe)
                    k, leer = k + 1, 0
                    continue
                break
            if _kopf(d, zellen[k + 1:]):
                break
            summe = len(d) == 2 and len(spalten) > 2 and not _ZAHLZELLE.fullmatch(d[0][2])
            reihe = [t for _, _, t in d] if summe else _zeile(d, spalten)
            if reihe is None:
                break
            tabelle.append(reihe)
            k, leer = k + 1, 0
        aus += [" | ".join(r) for r in tabelle]
        i = k
    return "\n".join(aus)


def seite(gewoehnlich: str, seitenobjekt) -> str:
    """Der Text einer Seite: wie bisher, außer ihre Tabelle ist in einzelne Zellen zerfallen und nach der Lage lässt sie sich zusammensetzen."""
    if not zerlegt(gewoehnlich) or len(gewoehnlich) > MAX_ZEICHEN:
        return gewoehnlich
    try:
        neu = lies(seitenobjekt.extract_text(extraction_mode="layout") or "")
    except Exception:  # noqa: BLE001  eine Seite, die sich so nicht lesen lässt, wird gelesen wie bisher
        return gewoehnlich
    worte = lambda t: sorted(re.findall(r"\w+", t))  # noqa: E731
    reihen = [z.replace(" | ", " ") for z in neu.splitlines() if " | " in z]
    schon_da = {" ".join(z.split()) for z in gewoehnlich.splitlines()}
    if len(reihen) < 3 or sum(" ".join(r.split()) in schon_da for r in reihen) * 2 > len(reihen) or worte(neu) != worte(gewoehnlich):  # die Zeilen standen schon zusammen, oder es ginge etwas verloren
        return gewoehnlich
    return neu
