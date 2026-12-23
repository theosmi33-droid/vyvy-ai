"""Tabellen einer PDF nach ihrer Lage auf der Seite.

Viele Programme schreiben jede Zelle einer Tabelle für sich in die PDF. Beim gewöhnlichen Auslesen steht dann „Dachziegel erneuern“, „38“, „Stk“, „6,80 €“, „258,40 €“ untereinander, jede Zelle in einer eigenen Zeile: Weder das Programm
noch das Sprachmodell erkennt, was zusammengehört (Alltagsprobe 23.12.2026: 25 von 45 Belegfehlern blieben deshalb unbemerkt). Hier wird die Seite mit ihrer Anordnung gelesen und die Tabelle in derselben Form ausgegeben wie eine
Tabelle aus Word: Zellen durch „ | “ getrennt, eine Zeile je Zeile. Eine Seite, deren Zeilen schon zusammenstehen, bleibt, wie sie ist."""

from __future__ import annotations

import re

_LUECKE = re.compile(r"\s{2,}")
_ZAHLZELLE = re.compile(r"(?:(?:€|EUR|CHF|Fr\.)\s*)?[-–+]?\d[\d.,'’:]*(?:\s*(?:€|EUR|CHF|%|Fr\.))?")
_MIT_ZAHL = re.compile(_ZAHLZELLE.pattern + r"|\d[\d.,]*\s?[A-Za-zÄÖÜäöüß²³.]{1,10}")  # auch „120 m“ und „75 Stk“
_Z = tuple[int, int, str]  # Anfang, Ende, Text einer Zelle
MAX_SEITEN = 12
MAX_ZEICHEN = 60_000  # eine längere Seite ist keine Tabelle, die jemand ansieht


def _zellen(zeile: str) -> list[_Z]:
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


def _kopf(z: list[_Z], danach: list[list[_Z]]) -> bool:
    if len(z) < 2 or any(_ZAHLZELLE.fullmatch(t) for _, _, t in z) or any(len(t) > 40 or re.search(r":\s*\S", t) for _, _, t in z):  # „Kunde: Apotheke“ ist keine Überschrift
        return False
    folgende = [x for x in danach if x][:3]
    return sum(len(x) >= 2 and any(_MIT_ZAHL.fullmatch(t) for _, _, t in x) for x in folgende) >= 1 and (len(z) >= 3 or all(len(x) == 2 for x in folgende[:2]))


def _spalte(a: int, b: int, spalten: list[tuple[int, int]]) -> int:
    """Die Spalte, mit der sich die Zelle am meisten überdeckt, sonst die nächste."""
    return max(range(len(spalten)), key=lambda i: (min(b, spalten[i][1]) - max(a, spalten[i][0]), -abs((a + b) - sum(spalten[i]))))


def _zeile(z: list[_Z], spalten: list[tuple[int, int]]) -> list[str] | None:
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


def _gehoert_dazu(d: list[_Z], spalten: list[tuple[int, int]]) -> bool:
    """Eine Zeile derselben Tabelle auf der nächsten Seite: so viele Zellen wie Spalten (höchstens eine fehlt), jede ungefähr an ihrem Platz, die letzte eine Zahl."""
    if len(d) < max(3, len(spalten) - 1) or not _ZAHLZELLE.fullmatch(d[-1][2]):
        return False
    wohin = [_spalte(a, b, spalten) for a, b, _ in d]
    return len(set(wohin)) == len(wohin) and wohin == sorted(wohin) and wohin[-1] == len(spalten) - 1


def _weiter(zellen: list[list[_Z]], k: int, spalten: list[tuple[int, int]], tabelle: list[list[str]]) -> int:
    """Hängt die Zeilen ab k an die Tabelle; Rückgabe ist die erste Zeile, die nicht mehr dazugehört."""
    leer = 0
    while k < len(zellen):
        d = zellen[k]
        if not d:
            leer += 1
            k += 1
            continue
        if len(d) == 1 or not any(_MIT_ZAHL.fullmatch(t) for _, _, t in d):
            text = d[0][2]
            if not leer and len(d) == 1 and len(tabelle) > 1 and len(text) < 60 and not re.search(r"[:.]$", text) and (s := _spalte(d[0][0], d[0][1], spalten)) < len(tabelle[-1]) and abs(d[0][0] - spalten[s][0]) <= 2 and not _MIT_ZAHL.fullmatch(tabelle[-1][s] or "0"):
                tabelle[-1][s] = f"{tabelle[-1][s]} {text}"  # eine Bezeichnung über zwei Zeilen
                k += 1
                continue
            if len(d) >= 2 and len(d) >= len(spalten) - 1 and not _kopf(d, zellen[k + 1:]) and (reihe := _zeile(d, spalten)):  # „Mo | frei | – | –“
                tabelle.append(reihe)
                k, leer = k + 1, 0
                continue
            return k
        if _kopf(d, zellen[k + 1:]):
            return k
        summe = len(d) == 2 and len(spalten) > 2 and not _MIT_ZAHL.fullmatch(d[0][2])
        reihe = [t for _, _, t in d] if summe else _zeile(d, spalten)
        if reihe is None:
            return k
        tabelle.append(reihe)
        k, leer = k + 1, 0
    return k


def _naechste_seite(zellen: list[list[_Z]], k: int, spalten: list[tuple[int, int]], kopf: list[str]) -> int | None:
    """Geht die Tabelle nach Fußzeile und Briefkopf weiter? Die Stelle, ab der wieder ihre Zeilen stehen: nach derselben Überschrift, bei „Übertrag“ oder bei Zeilen, die in dieselben Spalten passen."""
    for n in range(k, min(k + 45, len(zellen))):
        d = zellen[n]
        gleich = [t for _, _, t in d] == kopf
        uebertrag = len(d) == 2 and re.match(r"(?i)übertrag|uebertrag|vortrag", d[0][2]) and _ZAHLZELLE.fullmatch(d[1][2])
        if gleich or uebertrag or _gehoert_dazu(d, spalten):
            return n + gleich if any(_gehoert_dazu(x, spalten) for x in zellen[n:n + 4]) else None
        if d and _kopf(d, zellen[n + 1:]):
            return None
    return None


def lies(anordnung: str, verbinden: bool = False) -> str:
    """Der Text der Seite, Tabellen mit „ | “. Erwartet die Ausgabe von pypdf mit `extraction_mode="layout"`. Mit `verbinden` geht eine Tabelle über den Seitenwechsel weiter; was dazwischen steht (Fußzeile, Briefkopf), kommt davor."""
    zellen = [_zellen(z) for z in anordnung[:MAX_ZEICHEN].splitlines()]
    aus: list[str] = []
    i = 0
    while i < len(zellen):
        z = zellen[i]
        if not z:
            i += 1
            continue
        if not _kopf(z, zellen[i + 1:]):
            aus.append(" ".join(t for _, _, t in z))
            i += 1
            continue
        spalten, kopf = [(a, b) for a, b, _ in z], [t for _, _, t in z]
        tabelle = [kopf]
        i = _weiter(zellen, i + 1, spalten, tabelle)
        while verbinden and (n := _naechste_seite(zellen, i, spalten, kopf)) is not None:
            aus += [" ".join(t for _, _, t in x) for x in zellen[i:n] if x and [t for _, _, t in x] != kopf]
            i = _weiter(zellen, n, spalten, tabelle)
        aus += [" | ".join(r) for r in tabelle]
    return "\n".join(aus)


def ganz(seitenobjekte) -> str:
    """Alle Seiten nach ihrer Lage gelesen, Tabellen über den Seitenwechsel verbunden: die Form, in der das Programm nachrechnet."""
    try:
        return lies("\n\n".join(s.extract_text(extraction_mode="layout") or "" for s in seitenobjekte), verbinden=True)
    except Exception:  # noqa: BLE001  dann rechnet das Programm mit dem gewöhnlichen Text
        return ""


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
