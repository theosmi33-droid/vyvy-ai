"""What the figures of a request mean – one place for number words, rates, months and weekdays, dates (also without a year), clock times and durations.

Every check and every tool of the core reads them here. Before (17.12.2026) the same statement was read in several ways at several places: a date without a year was the current year
in the time and date tools and the nearest occurrence in the weekday check; "3 Wochen" was a duration for the time tool and none for the check of durations; months stood in three lists.
Nothing here decides what is asked – it only says what a written statement is.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import datetime as dt
import re
from contextvars import ContextVar
from decimal import Decimal

MONATE = ("januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember")
MONAT_NR = {"januar": 1, "jänner": 1, "feber": 2, "februar": 2, "märz": 3, "april": 4, "mai": 5, "juni": 6, "juli": 7, "august": 8, "september": 9, "oktober": 10, "november": 11, "dezember": 12,
            "maerz": 3, "jaenner": 1,  # Austrian names (Jänner, Feber) and the forms without umlauts (Swiss and other keyboards)
            "jan.": 1, "feb.": 2, "mär.": 3, "mrz.": 3, "apr.": 4, "jun.": 6, "jul.": 7, "aug.": 8, "sep.": 9, "sept.": 9, "okt.": 10, "nov.": 11, "dez.": 12}  # abbreviations only WITH the point: "Jan" is a first name
MONAT_WORT_RX = "|".join(sorted((k for k in MONAT_NR if not k.endswith(".")), key=len, reverse=True))  # the month names (for patterns that end at a word boundary)
MONAT_RX = "(?:" + "|".join(re.escape(k) for k in sorted(MONAT_NR, key=len, reverse=True)) + ")"  # names and abbreviations
WOCHENTAGE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")  # in the order of date.weekday()
WOCHENTAG_RX = "|".join(WOCHENTAGE)

ZAHLWORT = {"ein": 1, "eine": 1, "einen": 1, "einem": 1, "einer": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "fuenf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9, "zehn": 10,
            "elf": 11, "zwölf": 12, "zwoelf": 12, "vierzehn": 14, "zwanzig": 20, "dreißig": 30, "dreissig": 30, "vierzig": 40, "fünfzig": 50, "hundert": 100}
_ARTIKEL = ("ein", "eine", "einen", "einem", "einer")  # mostly the article, never read as a figure of the request
ZAHL_RX = r"\d+(?:[.,]\d+)?|" + "|".join(sorted((w for w in ZAHLWORT if w not in _ARTIKEL), key=len, reverse=True))

PROZENTSATZ = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:%|prozent)", re.I)


def monat_nr(name: str) -> int:
    return MONAT_NR[name.lower()]


def zahl(wort: str) -> Decimal:
    """A figure written in digits ("1,5") or as a word ("drei")."""
    w = wort.strip().lower()
    return Decimal(ZAHLWORT[w]) if w in ZAHLWORT else Decimal(w.replace(",", "."))


def zahlwoerter(text: str) -> str:
    """The numbers a text writes as words, as figures ("zwei = 2; drei = 3"); the article forms are left out."""
    worte = [w for w in ZAHLWORT if w not in _ARTIKEL]
    gefunden = dict.fromkeys(w.lower() for w in re.findall(r"(?i)\b(" + "|".join(sorted(worte, key=len, reverse=True)) + r")\b", text))
    return "; ".join(f"{w} = {ZAHLWORT[w]}" for w in gefunden)


def saetze(text: str) -> set[Decimal]:
    """The rates a text names ("19 Prozent", "2,5 %")."""
    return {Decimal(m.replace(",", ".")) for m in PROZENTSATZ.findall(text)}


def datum(tag: int, monat: int, jahr: int | None, heute: str) -> dt.date:
    """A day; without a year the occurrence nearest to today: on 17.12.2026 "15. Januar" is 15.01.2027, "3. Oktober" 03.10.2026. Raises ValueError for a day that does not exist."""
    if jahr is not None:
        return dt.date(jahr, monat, tag)
    h = dt.date.fromisoformat(heute)
    kandidaten = []
    for j in (h.year - 1, h.year, h.year + 1):
        try:
            kandidaten.append(dt.date(j, monat, tag))
        except ValueError:
            continue
    if not kandidaten:
        raise ValueError("kein Datum")
    return min(kandidaten, key=lambda d: abs((d - h).days))


_EINHEIT_MIN = (("woche", 7 * 1440), ("tag", 1440), ("stunde", 60), ("std", 60), ("h", 60), ("minute", 1), ("min", 1))
DAUER = re.compile(rf"(?i)\b({ZAHL_RX})\s*(wochen?|tage?n?|tg|stunden?|std\.?|h|minuten|min\.?)\b(?:\s*(?:und\s+)?(\d+)\s*(?:minuten|min\.?)\b)?")


def _minuten_von(zahl_text: str, einheit: str) -> Decimal:
    e = einheit.lower()
    return zahl(zahl_text) * next(f for k, f in _EINHEIT_MIN if e.startswith(k))


def dauern(text: str) -> list[Decimal]:
    """The durations a text names, in minutes: "3 Stunden 20 Minuten" is 200, "30 Minuten" 30, "drei Wochen" 30.240."""
    return [_minuten_von(m.group(1), m.group(2)) + Decimal(m.group(3) or 0) for m in DAUER.finditer(text)]


def dauer_minuten(t: str) -> float:
    """One duration as a tool argument, in minutes: "95", "-200", "3 Stunden 20 Minuten", "3:20", "1,5 Stunden", "3 Wochen + 6 Wochen", "vor 30 Minuten"/"früher" negative."""
    t = t.strip().lower()
    vorzeichen = -1 if t.startswith("-") or re.search(r"\b(?:vor|früher|frueher|zurück|zurueck|eher)\b", t) else 1
    t = t.lstrip("-+ ")
    if (m := re.fullmatch(r"(\d+):(\d{2})", t)):
        return vorzeichen * (int(m.group(1)) * 60 + int(m.group(2)))
    if (teile := dauern(t)):
        return vorzeichen * float(sum(teile))
    m = re.search(r"\d+(?:[.,]\d+)?", t)
    if not m:  # only the point in time was given (suite 49913864312: 8 answers crashed with AttributeError here)
        raise ValueError("Dauer fehlt: zeit(Zeitpunkt, Minuten)")
    return vorzeichen * float(m.group(0).replace(",", "."))


UMSATZSTEUER = {  # the rates of turnover tax as the laws state them (checked 17.12.2026); the reduced ones apply only to what the law names (food, books …), never to wages
    "DE": ("Deutschland", "19", ("7",), "§ 12 UStG"),
    "AT": ("Österreich", "20", ("10", "13"), "§ 10 UStG 1994"),
    "CH": ("Schweiz", "8,1", ("2,6", "3,8"), "Art. 25 MWSTG, seit 01.01.2024"),
}


# Working time of employees per day, as the laws state it (read 18.12.2026 in the official texts: gesetze-im-internet.de, RIS, Fedlex consolidation of 01.09.2023). Breaks: (more than so many minutes
# of work, at least so many minutes of break). Daily maximum in minutes, or None where the law limits the week only. Special rules (youth, collective agreements, exceptions) are not covered.
ARBEITSZEIT = {
    "DE": {"pausen": ((360, 30), (540, 45)), "pause_gesetz": "§ 4 ArbZG", "tag_max": 600, "tag_gesetz": "§ 3 ArbZG: höchstens 10 Stunden je Werktag; länger nur mit Tarifvertrag nach § 7 ArbZG"},
    "AT": {"pausen": ((360, 30),), "pause_gesetz": "§ 11 Abs. 1 AZG", "tag_max": 720, "tag_gesetz": "§ 9 Abs. 1 AZG: Tagesarbeitszeit höchstens 12 Stunden"},
    "CH": {"pausen": ((330, 15), (420, 30), (540, 60)), "pause_gesetz": "Art. 15 Abs. 1 ArG", "tag_max": None, "tag_gesetz": "Art. 9 ArG begrenzt die Woche (45 bzw. 50 Stunden), keinen Tag"},
}


def mindestpause(land: str, arbeit_min: int) -> int:
    """The shortest break the law of a country requires for so many minutes of work in a day (0 below the first threshold)."""
    return max((pause for grenze, pause in ARBEITSZEIT[land]["pausen"] if arbeit_min > grenze), default=0)


RECHTSBESTAND = Path(__file__).resolve().parent.parent / "core" / "rechtsbestand.json"
_LAND_NAME = {"DE": "Deutschland", "AT": "Österreich", "CH": "Schweiz"}


_EIGENER_ORT = re.compile(r"(?i)\b(?:ich\s+(?:bin|arbeite|wohne)|bin|wir\s+(?:sind|sitzen|arbeiten)|(?:unser|mein)\w*\s+(?:büro|firma|kanzlei|betrieb|sitz))\b[^.?!\n]{0,60}\bin\b(?!\s+(?:\w+\s+)?(?:urlaub|ferien))")  # „Ich bin Angestellte in Wien“: Das gilt für jede Rechtsfrage danach, „Ich fahre nach Wien“ nicht


@lru_cache(maxsize=1)
def _personengruppen() -> list[tuple[str, re.Pattern]]:
    import json

    d = json.loads((RECHTSBESTAND.parent / "rechtsthemen.json").read_text(encoding="utf-8"))
    return [(g["name"], re.compile(r"(?i)(?<!\w)(?:" + "|".join(g["woerter"]) + ")")) for g in d["personengruppen"]]


def ungedeckte_gruppe(anfrage: str, text: str) -> str:
    """Der Name der Personengruppe mit eigenen Vorschriften, die in der Anfrage steht und in der Quelle nicht: Das Arbeitszeitgesetz sagt nichts über Jugendliche (live am 24.12.2026: „12 Stunden“ für Lehrlinge unter 18, mit
    echter Quelle)."""
    return next((name for name, rx in _personengruppen() if rx.search(anfrage) and not rx.search(text)), "")


#: die Frage dieses Zuges ohne das, was davor gesagt wurde; vom Dienst gesetzt, leer heißt unbekannt
AKTUELLE_FRAGE: ContextVar[str] = ContextVar("aktuelle_frage", default="")


def rechtseintraege(anfrage: str, land: str = "", alle_gruppen: bool = False) -> list[dict]:
    """The checked statements of law a request touches (core/rechtsbestand.json): an entry counts when the request holds a word of each of its groups. With a country (named or the region)
    only that country's entries and the European ones; without one the only country named in a message about the SAME matter (`anfrage` can hold the messages before: „bin in Wien angestellt und will kündigen“, then „und wenn der Chef
    kündigt?“; „Schreib dem Kunden in Zürich“ before a question about notice periods names no law), else every matching entry, each with its country named – the answer can give each rule, nothing is assumed."""
    import json

    from . import suche

    low, zeilen = anfrage.lower(), anfrage.split("\n")
    out = []
    for e in json.loads(RECHTSBESTAND.read_text(encoding="utf-8"))["eintraege"]:
        if not all(any(re.search(r"(?<!\w)(?:" + w + ")", low) for w in gruppe) for gruppe in e["wenn"]):  # at the start of a word (18.12.2026: „erstelle“ hit „stelle“, „Jobcenter“ hit „job“)
            continue
        gleiche_sache = [z for z in zeilen if all(any(re.search(r"(?<!\w)(?:" + w + ")", z.lower()) for w in gruppe) for gruppe in e["wenn"]) or _EIGENER_ORT.search(z)]
        gemeint = land or suche.rechtsraum("\n".join(gleiche_sache))
        if gemeint and e["land"] and e["land"] != gemeint:
            continue
        if not alle_gruppen and ungedeckte_gruppe(anfrage, e["text"]):
            continue
        out.append(e)
    return out


def rechtsquellen(anfrage: str, land: str = "") -> list[str]:
    """The entries of `rechtseintraege` as source lines for the run. `anfrage` may carry the messages before; with the current question known, an entry it does not touch at all stays out (26.12.2026: "Muss da noch
    was gemacht werden?" about a work report got the working time law of the question before and answered about breaks)."""
    jetzt = (AKTUELLE_FRAGE.get() or "").lower()
    return [f"Geprüfte Rechtsquelle ({e['quelle']}): {e['text']}" for e in rechtseintraege(anfrage, land) if not jetzt or any(re.search(r"(?<!\w)(?:" + w + ")", jetzt) for gruppe in e["wenn"] for w in gruppe)]


def rechtsquellen_nach_id(ids: list[str]) -> list[str]:
    """Entries of the checked law by id, in the form of `rechtsquellen` (the diagnostic run hands over the right source; the product selects by the words of the request)."""
    import json

    return [f"Geprüfte Rechtsquelle ({e['quelle']}): {e['text']}" for e in json.loads(RECHTSBESTAND.read_text(encoding="utf-8"))["eintraege"] if e["id"] in ids]


def umsatzsteuer(land: str) -> str:
    """The turnover tax of a market as a source line: normal rate, reduced rates, the law."""
    name, normal, ermaessigt, gesetz = UMSATZSTEUER[land]
    return f"Umsatzsteuer auf Waren und Leistungen in {name} ({gesetz}): Normalsatz {normal} %, ermäßigt {' % und '.join(ermaessigt)} %"
