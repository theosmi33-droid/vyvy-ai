"""Tabellen-Sperre des 8-GB-Fundstellen-Pfads (Eigentümer 27.12.2026): Was spaltig steht, wird weder dem Modell gegeben noch gezeigt, damit nie eine Nachbarspalte mitkommt (Gehalt neben Name).

Drei Sicherungen, im Zweifel wird gesperrt:
1. Lage auf der Seite (PDF-Textschicht und Texterkennung): Wörter einer sichtbaren Zeile mit einer Lücke wie zwischen Spalten oder mit einer gezeichneten Linie dazwischen.
2. Weitere Zeilen derselben Tabelle: innerhalb der Höhe ihrer Linien, an derselben Spaltenkante (eng gesetzt), zwischen zwei gesperrten Zeilen oder als kurze Zeile direkt daran (umbrochene Zelle).
3. Der Text allein: Trennzeichen („|“, Tabulator, mehrere „;“), mehrere Beträge ohne Satz, untereinander stehende Zeilen, die auf einen Betrag enden.
Excel, Word-Tabellen und Rechnungspositionen sperrt schon der Leser (vyvy_core/mikro_lesen.py) nach dem Aufbau der Datei. Für PDF und Scans ist es eine Erkennung aus der Anordnung, kein Beweis: Eine Tabelle, deren Spalten nur
ein gewöhnliches Leerzeichen trennt, ohne Linien und ohne Beträge, sieht aus wie ein Satz."""

from __future__ import annotations

import re
import statistics
from typing import NamedTuple


class Wort(NamedTuple):
    x0: float
    oben: float  # nach unten wachsend
    x1: float
    unten: float
    text: str


class Linie(NamedTuple):
    """Ein senkrechter Strich: eine Tabellenkante."""

    x: float
    oben: float
    unten: float


LUECKE_PDF = 0.7  # in Zeilenhöhen: ein Wortabstand ist um 0,25, eine Spalte deutlich mehr
LUECKE_OCR = 1.2  # die Kästen der Texterkennung umschließen nur die Buchstaben und sind niedriger
NACHBAR = 1.5  # so viele Zeilenhöhen (PDF) darf die nächste Zeile derselben Tabelle entfernt sein
SPALTE_ENG = 0.4  # so weit (in Zeilenhöhen) steht ein Wort mindestens ab, wenn es in einer eng gesetzten Zeile eine Spalte beginnt

_BETRAG = (r"(?<![\d.,])(?:(?:€|EUR|CHF|Fr\.)\s?[-–+]?\d{1,3}(?:[.'’]?\d{3})*(?:[.,](?:\d{2}|[-–]{1,2}))?|[-–+]?\d{1,3}(?:[.'’]?\d{3})*(?:[.,](?:\d{2}|[-–]{1,2}))?\s?(?:€|EUR\b|CHF\b|Fr\.|Euro\b|Franken\b|%)"
           r"|[-–+]?\d{1,3}(?:[.'’]?\d{3})*,\d{2}|\d{1,3}(?:[.'’]\d{3})+)(?![\d])")
_BETRAEGE = re.compile(_BETRAG)
_ENDET_BETRAG = re.compile(_BETRAG + r"\s*$")
_AUFZAEHLUNG = re.compile(r"^\s*(?:\d+(?:\.\d+)*[.)]?|[-•–*·]|§\s*\d+\w?|[a-z]\))[ \t]+")
_TRENNER = re.compile(r"\||\t|\S {3,}\S|;[^;]*;|\.{4,}|\s\.{2,}(?:\s|$)|(?:[·.] ){3,}")  # auch eine Punktführung trennt Spalten
_FUELLWORT = re.compile(r"(?i)\b(?:der|die|das|den|dem|ein|eine|einen|und|oder|ist|sind|wird|werden|von|zu|zum|zur|auf|für|mit|bis|ab|bei|je|pro|wir|sie|ich|nicht|beträgt|kostet)\b")
_ZAHLWORT = re.compile(r"[-–+]?[\d.,'’:]*\d[.,'’:\d]*(?:€|%)?|€|EUR|CHF")


def reihen(woerter: list[Wort]) -> list[list[Wort]]:
    """Die sichtbaren Zeilen von oben nach unten, je nach Lage und nicht nach der Reihenfolge in der Datei: Zellen einer Tabellenzeile stehen dann nebeneinander."""
    aus: list[list] = []  # [oben, unten, Wörter]
    for w in sorted(woerter, key=lambda w: ((w.oben + w.unten) / 2, w.x0)):
        if aus:
            oben, unten, da = aus[-1]
            gemeinsam = min(unten, w.unten) - max(oben, w.oben)
            if gemeinsam >= 0.5 * min(unten - oben, w.unten - w.oben):
                da.append(w)
                if w.unten - w.oben > unten - oben:  # das höchste Wort gibt die Zeile vor, nicht ein Punkt oder Strich
                    aus[-1][:2] = w.oben, w.unten
                continue
        aus.append([w.oben, w.unten, [w]])
    return [sorted(r[2], key=lambda w: w.x0) for r in aus]


def _hoehe(reihe: list[Wort]) -> float:
    return statistics.median(w.unten - w.oben for w in reihe)


def _spalten(reihe: list[Wort], h: float, linien: list[Linie], luecke: float) -> list[int]:
    """Die Stellen in der Zeile, an denen eine neue Spalte beginnt."""
    aus = []
    for i in range(1, len(reihe)):
        a, b = reihe[i - 1], reihe[i]
        mitte = (b.oben + b.unten) / 2
        if b.x0 - a.x1 > luecke * h or any(a.x1 - 1 <= s.x <= b.x0 + 1 and s.oben <= mitte <= s.unten for s in linien):
            aus.append(i)
    return aus


def _abstand(a: list[Wort], b: list[Wort]) -> float:
    return max(min(w.oben for w in b) - max(w.unten for w in a), min(w.oben for w in a) - max(w.unten for w in b))


def _in_linien(zeilen: list[list[Wort]], linien: list[Linie]) -> set[int]:
    """Alle Zeilen auf der Höhe eines Strichs, der Wörter links von Wörtern rechts trennt: auch die umbrochene Zelle, die allein in ihrer Zeile steht."""
    aus: set[int] = set()
    mitten = [statistics.fmean((w.oben + w.unten) / 2 for w in r) for r in zeilen]
    for s in linien:
        da = [i for i, m in enumerate(mitten) if s.oben <= m <= s.unten]
        if any(w.x1 <= s.x + 1 for i in da for w in zeilen[i]) and any(w.x0 >= s.x - 1 for i in da for w in zeilen[i]):
            aus.update(da)
    return aus


def nach_lage(zeilen: list[list[Wort]], linien: list[Linie] | None = None, luecke: float = LUECKE_PDF, schon: set[int] = frozenset()) -> set[int]:
    """Nummern (ab 0) der Zeilen, die nach ihrer Lage zu einer Tabelle oder einem spaltigen Block gehören. `schon`: am Wortlaut erkannte Zeilen, von denen aus ebenso weitergesucht wird."""
    if not zeilen:
        return set()
    linien = linien or []
    mass = luecke / LUECKE_PDF  # die Buchstabenkästen der Texterkennung sind niedriger, die Abstände in Zeilenhöhen also größer
    weit, eng = NACHBAR * mass, SPALTE_ENG * mass
    seite = statistics.median(_hoehe(r) for r in zeilen)
    hoehen = [max(_hoehe(r), seite) for r in zeilen]
    rand = min(r[0].x0 for r in zeilen)
    gesperrt: dict[int, tuple[list[float], list[float]]] = {}  # Zeile → Spaltenanfänge, rechte Kanten von Zahlen
    for i, r in enumerate(zeilen):
        if stellen := _spalten(r, hoehen[i], linien, luecke):
            kanten = [r[k - 1].x1 for k in stellen if _ZAHLWORT.fullmatch(r[k - 1].text)] + ([r[-1].x1] if _ZAHLWORT.fullmatch(r[-1].text) else [])
            gesperrt[i] = ([r[k].x0 for k in stellen], kanten)
    for i in _in_linien(zeilen, linien) | set(schon):
        gesperrt.setdefault(i, ([], []))
    offen = list(gesperrt)
    while offen:
        i = offen.pop()
        anfaenge, kanten = gesperrt[i]
        h = hoehen[i]
        for j in (i - 1, i + 1):
            if j in gesperrt or not 0 <= j < len(zeilen) or _abstand(zeilen[i], zeilen[j]) > weit * h:
                continue
            r = zeilen[j]
            steht = any(w.x0 > rand + h and (k == 0 or w.x0 - r[k - 1].x1 >= eng * h) and any(abs(w.x0 - a) <= 0.35 * h for a in anfaenge) for k, w in enumerate(r))
            rechts = any(_ZAHLWORT.fullmatch(w.text) and any(abs(w.x1 - k) <= 0.35 * h for k in kanten) for w in r)
            umbruch = (_abstand(zeilen[i], r) <= 0.75 * weit * h and  # umbrochene Zelle darunter, oder darüber oder darunter eine Zeile, deren Rest die Texterkennung verschluckt hat
                        abs(r[0].x0 - zeilen[i][0].x0) <= 0.35 * h and len(r) <= 3 and not r[-1].text.endswith((".", "!", "?", ":", ",")))
            if steht or rechts or umbruch:
                gesperrt[j] = (anfaenge, kanten)
                offen.append(j)
    nummern = sorted(gesperrt)
    for a, b in zip(nummern, nummern[1:]):  # eine oder zwei Zeilen mitten in einer Tabelle gehören zu ihr
        if 1 < b - a <= 3 and all(_abstand(zeilen[k], zeilen[k + 1]) <= weit * hoehen[k] for k in range(a, b)):
            gesperrt.update({k: gesperrt[a] for k in range(a + 1, b)})
    return set(gesperrt)


def nach_text(zeilen: list[str]) -> set[int]:
    """Nummern (ab 0) der Zeilen, die schon am Wortlaut als Liste oder Tabelle zu erkennen sind."""
    aus, lauf = set(), []

    def beende() -> None:
        ohne_wort = sum(":" not in zeilen[i] for i in lauf)
        if len(lauf) >= 3 or (len(lauf) >= 2 and ohne_wort >= 2):
            aus.update(lauf)
        lauf.clear()

    for i, z in enumerate(zeilen):
        kern = _AUFZAEHLUNG.sub("", z, count=1)
        if _TRENNER.search(kern) or (len(_BETRAEGE.findall(kern)) >= 2 and not _FUELLWORT.search(kern)):
            aus.add(i)
        if _ENDET_BETRAG.search(kern):
            lauf.append(i)
        else:
            beende()
    beende()
    return aus
