"""Checks of the person's documents that the program does, not the model (owner's order 18.12.2026: the office tasks a small model cannot do in its head): counters that must run on from row
to row (mileage log, meter readings), votes against the people present (minutes), and the dates a contract's terms give (end of the term, last day to give notice).

Each check reads only what the documents and the request say; it returns sentences that go into the run as a source, like the statutory VAT rate (kern.loese). It finds nothing it cannot show
from the text, and it never decides what is legally right: a gap in a mileage log is a gap in the figures, not a verdict on the log. Nothing is stored.
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
from decimal import Decimal, InvalidOperation

from . import angaben as A

PRUEF_FRAGE = re.compile(r"(?i)\b(?:prüf\w*|pruef\w*|plausib\w*|stimmt\w*|stimmig\w*|schlüssig\w*|schluessig\w*|konsistent\w*|nachvollziehbar\w*|richtig\w*|fehler\w*|auffällig\w*|auffaellig\w*|unstimmig\w*|widerspr\w*|korrekt\w*|lücke\w*|luecke\w*|vollständig\w*|kontrollier\w*)\b")
FRIST_FRAGE = re.compile(r"(?i)\b(?:kündig\w*|kuendig\w*|laufzeit\w*|vertragsende|vertragsablauf|verläng\w*|verlaeng\w*|frist\w*|wann\s+endet|läuft\s+\w*\s*aus)\b")
_ZAHL_WORT = A.ZAHLWORT | {"elf": 11, "zwölf": 12, "zwoelf": 12, "achtzehn": 18, "vierundzwanzig": 24, "sechsunddreißig": 36}


def _zahl(text: str) -> Decimal | None:
    t = text.strip().replace(" ", "").replace(" ", "")
    if not re.fullmatch(r"-?\d{1,3}(?:\.\d{3})*(?:,\d+)?|-?\d+(?:[.,]\d+)?", t):
        return None
    if re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+(?:,\d+)?", t) or "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def _anzahl(wort: str) -> int | None:
    return int(wort) if wort.isdigit() else _ZAHL_WORT.get(wort.lower())


def _de(x: Decimal) -> str:
    s = f"{x:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return s[:-2] if s.endswith(",0") else s


def dokumente(pool: str) -> list[tuple[str, str]]:
    """The documents of the pool ("[Titel]" then its text) as (title, text); a text without titles is one document."""
    teile = re.split(r"(?m)^\[([^\]\n]{1,120})\]\s*$", pool)
    if len(teile) < 3:
        return [("Unterlage", pool)] if pool.strip() else []
    return [(teile[i].strip(), teile[i + 1]) for i in range(1, len(teile) - 1, 2)]


def tabelle(text: str) -> tuple[list[str], list[list[str]]] | None:
    """The first table of a text whose lines hold the same number of cells (separated by ";" or a tab), at least a header and two rows."""
    zeilen = [z for z in text.splitlines() if z.strip()]
    for trenner in (";", "\t"):
        zellen = [[c.strip().lstrip("﻿") for c in z.split(trenner)] for z in zeilen if trenner in z]
        if len(zellen) >= 3:
            n = len(zellen[0])
            reihe = [z for z in zellen if len(z) == n]
            if n >= 3 and len(reihe) >= 3:
                return reihe[0], reihe[1:]
    return None


def _spalte(kopf: list[str], muster: str, ohne: str = r"(?!x)x") -> int | None:
    return next((i for i, h in enumerate(kopf) if re.search(muster, h, re.I) and not re.search(ohne, h, re.I)), None)


def _ja(wert: str) -> bool:
    return wert.strip().lower() in ("ja", "x", "true", "1", "wahr", "yes", "storniert")


def zaehlerstaende(titel: str, text: str) -> list[str]:
    """A table with a start and an end reading per row (mileage, meter): the end below the start, a stated distance that is not end minus start, and from one row to the next a gap (the next row
    starts above the last end: not recorded) or an overlap (it starts below). Rows marked as cancelled are named; a row marked as the correction of the row before replaces it."""
    t = tabelle(text)
    if not t:
        return []
    kopf, reihen = t
    a = _spalte(kopf, r"^(?:start|anfang|beginn|abfahrt)[\s_-]*(?:km|kilometer|stand|zähler)|^(?:km|kilometer|zähler)[\s_-]*stand[\s_-]*(?:start|anfang|beginn|alt)|^alter\s+(?:km|zähler)?stand")
    e = _spalte(kopf, r"^(?:end|ende|ziel|ankunft)[\s_-]*(?:km|kilometer|stand|zähler)|^(?:km|kilometer|zähler)[\s_-]*stand[\s_-]*(?:ende|ziel|neu)|^neuer\s+(?:km|zähler)?stand")
    if a is None or e is None:
        return []
    d = _spalte(kopf, r"strecke|gefahren|differenz|verbrauch|^km$|entfernung", ohne=r"umweg")
    s = _spalte(kopf, r"^storn", ohne=r"grund")
    sg = _spalte(kopf, r"storn\w*[\s-]*grund")
    k = _spalte(kopf, r"^korrigiert$|^korrektur$")
    g = _spalte(kopf, r"kennzeichen|fahrzeug|zähler(?:nummer|nr)")
    einheit = "km" if re.search(r"km|kilometer", kopf[a] + kopf[e], re.I) else ""
    out: list[str] = []
    letzte: dict[str, tuple[int, Decimal]] = {}
    for nr, r in enumerate(reihen, 2):  # row 1 is the header
        start, ende = _zahl(r[a]), _zahl(r[e])
        if start is None or ende is None:
            continue
        if s is not None and _ja(r[s]):
            out.append(f"Zeile {nr} ist storniert" + (f" ({r[sg]})" if sg is not None and r[sg].strip() else "") + f", Stand {_de(start)} bis {_de(ende)} {einheit}".rstrip())
        if ende < start:
            out.append(f"Zeile {nr}: Endstand {_de(ende)} liegt unter dem Anfangsstand {_de(start)}")
        if d is not None and (strecke := _zahl(r[d])) is not None and abs(strecke - (ende - start)) > Decimal("0.05"):
            out.append(f"Zeile {nr}: angegeben {_de(strecke)} {einheit}, aus den Ständen {_de(ende - start)} {einheit}".replace("  ", " "))
        gruppe = r[g].strip() if g is not None else ""
        if gruppe in letzte:
            vorher_nr, vorher_ende = letzte[gruppe]
            if k is not None and _ja(r[k]) and start < vorher_ende:
                out.append(f"Zeile {nr} ist als Korrektur markiert und ersetzt die Fahrt davor")
            elif start > vorher_ende:
                out.append(f"Lücke von {_de(start - vorher_ende)} {einheit} zwischen Zeile {vorher_nr} (Ende {_de(vorher_ende)}) und Zeile {nr} (Anfang {_de(start)}): nicht erfasst".replace("  ", " "))
            elif start < vorher_ende:
                out.append(f"Überschneidung: Zeile {nr} beginnt bei {_de(start)}, Zeile {vorher_nr} endete bei {_de(vorher_ende)}")
        letzte[gruppe] = (nr, ende)
    kopfzeile = f"Prüfung der Stände in {titel} ({kopf[a]} und {kopf[e]}, {len(reihen)} Zeilen, vom Programm gerechnet)"
    out = [x for x in out if "storniert" not in x] + [x for x in out if "storniert" in x]  # the faults first, then what is only marked (live 18.12.2026: the model tied the gap to the cancellation)
    return [kopfzeile + ": " + (" ".join(f"({i}) {x}." for i, x in enumerate(out, 1)) if out else "fortlaufend, keine Lücke, keine Überschneidung, Strecken stimmen.")]


_ANWESEND = re.compile(r"(?i)\b(?:anwesend\w*|teilnehmer\w*|teilnehmende|stimmberechtigt\w*)\b\s*(?:\(\s*(\d+)\s*\)|:\s*(\d+)\b|\s(\d+)\s+(?:personen|mitglieder|teilnehmer\w*)\b)")
_STIMMEN = re.compile(r"(?i)(\d+)\s*(?:ja-stimmen|ja|dafür|zustimmungen?)\b(?:\W{0,6}(\d+)\s*(?:nein-stimmen|nein|dagegen|gegenstimmen?)\b)?(?:\W{0,6}(\d+)\s*enthaltung\w*)?")


def abstimmungen(titel: str, text: str) -> list[str]:
    """Minutes: each vote (yes, no, abstentions; at least two of them) against the number of people present the document gives; more votes than people present cannot be right. The text of a
    document may stand on one line (pages of extracted text): votes are found in it, not per line."""
    m = _ANWESEND.search(text)
    if not m:
        return []
    anwesend = int(next(x for x in m.groups() if x))
    out, gesehen = [], set()
    for v in _STIMMEN.finditer(text):
        werte = {k: int(x) for k, x in zip(("ja", "nein", "enthaltung"), v.groups()) if x is not None}
        if len(werte) < 2:
            continue
        schluessel = tuple(sorted(werte.items()))
        if schluessel in gesehen:
            continue
        gesehen.add(schluessel)
        summe = sum(werte.values())
        teile = " / ".join(f"{n} {k.capitalize() if k != 'enthaltung' else 'Enthaltungen'}" for k, n in werte.items())
        if summe > anwesend:
            out.append(f"Abstimmung {teile}: {summe} Stimmen, aber nur {anwesend} {'Person' if anwesend == 1 else 'Personen'} anwesend – das kann nicht stimmen")
        else:
            out.append(f"Abstimmung {teile}: {summe} Stimmen bei {anwesend} Anwesenden, möglich")
    return [f"Prüfung der Abstimmungen in {titel} (vom Programm gezählt): " + "; ".join(out) + "."] if out else []


def _plus_monate(d: dt.date, n: int) -> dt.date:
    m = d.month - 1 + n
    j, mo = d.year + m // 12, m % 12 + 1
    return dt.date(j, mo, min(d.day, calendar.monthrange(j, mo)[1]))


def _dauer(text: str, worte: str) -> tuple[int, str] | None:
    m = re.search(r"(?i)(?:" + worte + r")[^.;]{0,80}?\b(\d{1,3}|" + "|".join(_ZAHL_WORT) + r")\s+(tag|woche|monat|jahr)\w*", text)
    if not m or (n := _anzahl(m.group(1))) is None:
        return None
    return n, m.group(2).lower()


def _vorher(ende: dt.date, n: int, einheit: str) -> dt.date:
    if einheit == "tag":
        return ende - dt.timedelta(days=n)
    if einheit == "woche":
        return ende - dt.timedelta(days=7 * n)
    return _plus_monate(ende + dt.timedelta(days=1), -n * (12 if einheit == "jahr" else 1)) - dt.timedelta(days=1)  # the period ends with the term; notice must arrive the day before it begins


_EINHEIT = {"tag": ("Tag", "Tage"), "woche": ("Woche", "Wochen"), "monat": ("Monat", "Monate"), "jahr": ("Jahr", "Jahre")}


def vertragsfristen(text: str, heute: str) -> list[str]:
    """A contract's dates from its terms: start (a date next to "Beginn", "Lieferbeginn", "ab"), minimum term, notice period, renewal. The end of the term is the day before the same date N months
    later; notice "zum Ende" must arrive the notice period before that end. Without a start only the rule is given; nothing is guessed."""
    laufzeit = _dauer(text, r"mindest\w*laufzeit|vertragslaufzeit|laufzeit|endet")
    frist = _dauer(text, r"kündigungsfrist|frist\s+von|mit\s+einer\s+frist")
    if not laufzeit or not frist:
        return []
    from .tools import WEEKDAYS

    def tag(d: dt.date) -> str:
        return f"{WEEKDAYS[d.weekday()]}, {d.strftime('%d.%m.%Y')}"

    n, ein = laufzeit
    fn, fein = frist
    wort = lambda k, e: f"{k} {_EINHEIT[e][0 if k == 1 else 1]}"  # noqa: E731
    verl = re.search(r"(?i)verlänger\w*[^.]{0,60}?(?:um\s+(?:jeweils\s+)?(\d{1,3}|" + "|".join(_ZAHL_WORT) + r")\s+(monat|jahr)\w*|auf\s+unbestimmte\s+zeit)", text)
    m = re.search(r"(?i)(?:lieferbeginn|vertragsbeginn|beginn\w*|beginnt|startet|ab\s+dem|ab)\D{0,25}?(\d{1,2})\.(\d{1,2})\.(\d{4})", text)
    regel = f"Mindestlaufzeit {wort(n, ein)}, Kündigungsfrist {wort(fn, fein)} zum Ende der Laufzeit"
    if not m:
        return [f"Vertragsfristen (vom Programm gerechnet): {regel}; ohne Beginn kein Datum – das Ende ist der Tag vor demselben Datum {wort(n, ein)} nach dem Beginn."]
    beginn = dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    ende = _plus_monate(beginn, n * (12 if ein == "jahr" else 1)) - dt.timedelta(days=1) if ein in ("monat", "jahr") else beginn + dt.timedelta(days=(7 if ein == "woche" else 1) * n) - dt.timedelta(days=1)
    spaetestens = _vorher(ende, fn, fein)
    satz = f"Vertragsfristen (vom Programm gerechnet): Beginn {tag(beginn)}; {regel}; die Mindestlaufzeit endet am {tag(ende)}; die Kündigung muss spätestens am {tag(spaetestens)} zugehen"
    if verl and verl.group(1):
        vn = _anzahl(verl.group(1)) or 0
        naechstes = _plus_monate(ende + dt.timedelta(days=1), vn * (12 if verl.group(2).lower() == "jahr" else 1)) - dt.timedelta(days=1)
        satz += f"; ohne Kündigung verlängert er sich um {wort(vn, verl.group(2).lower())} bis {tag(naechstes)} (Kündigung dann spätestens am {tag(_vorher(naechstes, fn, fein))})"
    elif verl:
        satz += f"; ohne Kündigung läuft er auf unbestimmte Zeit weiter und ist dann jederzeit mit {wort(fn, fein)} kündbar"
    if dt.date.fromisoformat(heute) > spaetestens:
        satz += f"; heute ({dt.date.fromisoformat(heute).strftime('%d.%m.%Y')}) ist dieser Tag schon vorbei"
    return [satz + "."]


def befunde(anfrage: str, pool: str, heute: str) -> list[str]:
    """What the program checks for this request: the counters and votes of the documents when the person asks for a check, the contract dates when the person asks about terms or notice."""
    out: list[str] = []
    if PRUEF_FRAGE.search(anfrage):
        for titel, text in dokumente(pool):
            out += zaehlerstaende(titel, text) + abstimmungen(titel, text)
    if FRIST_FRAGE.search(anfrage):
        out += vertragsfristen(anfrage + "\n" + pool, heute)
    return out
