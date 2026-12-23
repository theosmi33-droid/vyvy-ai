"""Checks of the person's documents that the program does, not the model (owner's order 18.12.2026: the office tasks a small model cannot do in its head): counters that must run on from row
to row (mileage log, meter readings), votes against the people present (minutes), and the dates a contract's terms give (end of the term, last day to give notice).

Each check reads only what the documents and the request say; it returns sentences that go into the run as a source, like the statutory VAT rate (kern.loese). It finds nothing it cannot show
from the text, and it never decides what is legally right: a gap in a mileage log is a gap in the figures, not a verdict on the log. Nothing is stored.
"""

from __future__ import annotations

import datetime as dt
import re
from decimal import ROUND_DOWN, Decimal, InvalidOperation

from dateutil.relativedelta import relativedelta

from . import angaben as A
from . import termine as T

PRUEF_FRAGE = re.compile(r"(?i)\b(?:prüf\w*|pruef\w*|plausib\w*|stimmt\w*|stimmig\w*|schlüssig\w*|schluessig\w*|konsistent\w*|nachvollziehbar\w*|richtig\w*|zulässig\w*|zulaessig\w*|erlaubt|eingehalten|rechtmäßig\w*|fehler\w*|fehlt|fehlen\w*|gleichzeitig|überschneid\w*|ueberschneid\w*|überlapp\w*|auffällig\w*|auffaellig\w*|unstimmig\w*|widerspr\w*|korrekt\w*|lücke\w*|luecke\w*|vollständig\w*|kontrollier\w*)\b")
_VERTRAGSFRAGE = re.compile(r"(?i)\b(?:kündig\w*|kuendig\w*|laufzeit\w*|vertragsende|vertragsablauf|verläng\w*|verlaeng\w*|frist\w*|wann\s+endet|läuft\s+\w*\s*aus)\b")
RATEN_FRAGE = re.compile(r"(?i)\b(?:(?:monats|wochen|quartals|jahres|teil)?raten?|ratenplan\w*|ratenzahlung\w*|teilzahlung\w*|teilbeträge\w*|terminreihe\w*|(?:monatlich|vierteljährlich|halbjährlich|jährlich|wöchentlich)\w*|alle\s+(?:zwei|drei|2|3|14)\s+(?:wochen|tage|monate))\b")
_TAG_FRAGE = r"\b(?:wann|fällig\w*|faellig\w*|überfällig\w*|ueberfaellig\w*|termine?n?|\w+termine|sitzung\w*|insgesamt\s+\w+\s?-?mal)\b"
FRIST_FRAGE = re.compile(f"{_VERTRAGSFRAGE.pattern}|{RATEN_FRAGE.pattern.removeprefix('(?i)')}|{_TAG_FRAGE}")  # danach fragt der Kern, ob das Programm ohne Unterlagen etwas zu rechnen hat
TERMIN_FRAGE = re.compile(r"(?i)\b(?:bis\s+wann|bis\s+zu\s+welchem|wann\s+(?:muss|müssen|muessen|sollte|spätestens|spaetestens)|spätestens|spaetestens|letzte[rn]?\s+tag|deadline)\b")  # a question about a date that names no contract word itself (kontrast pair 04B, 18.12.2026: „Bis wann muss sie eingehen?“ about the notice in the clause)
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


def tabelle(text: str, min_zellen: int = 3) -> tuple[list[str], list[list[str]]] | None:
    """The main table of a text: the lines (cells separated by ";" or a tab) with the most frequent number of cells, at least three cells, a header and two rows. Lines before it with fewer cells
    (name, period of a time sheet) and a sum line with other cells are not rows."""
    from collections import Counter

    zeilen = [z for z in text.splitlines() if z.strip()]
    for trenner in (";", "\t"):
        zellen = [[c.strip().lstrip("\ufeff") for c in z.split(trenner)] for z in zeilen if trenner in z]
        haeufig = Counter(len(z) for z in zellen if len(z) >= min_zellen).most_common(1)
        if haeufig and haeufig[0][1] >= 3:
            reihe = [z for z in zellen if len(z) == haeufig[0][0]]
            return reihe[0], reihe[1:]
    return None


_KORREKTUR_SATZ = re.compile(r"(?i)\b(?:zeile|position|pos\.?|nr\.?)\s*(\d{1,4})\b")


def korrigiere_tabelle(text: str, aenderung: str) -> tuple[str, list[str]]:
    """A table with the corrections the person told ("Korrektur: Zeile 4 gehört zu Fahrzeug B", "Der Start in Zeile 3 ist 1100"): the changed table and what was changed. A correction names a row ("Zeile 4": the value
    in its first column, else its line number) and a column of the table by its header; the new value follows the column name. Nothing that the table does not hold is invented: a correction that finds no row or no
    column is not applied and is not reported (kontrast pair 07B, 18.12.2026: the check ran on the old table and the answer repeated the old gap)."""
    t = tabelle(text)
    if not t or not _KORREKTUR_SATZ.search(aenderung):
        return text, []
    kopf, reihen = t
    hinweise: list[str] = []
    for satz in re.split(r"(?<=[.!?])\s+|\n+", aenderung):
        m = _KORREKTUR_SATZ.search(satz)
        if not m:
            continue
        nr = m.group(1)
        zeile = next((r for i, r in enumerate(reihen, 2) if r[0].strip() == nr or (not r[0].strip().isdigit() and str(i) == nr)), None)
        if zeile is None:
            continue
        for ci, name in enumerate(kopf):
            if len(name) < 2 or ci == 0 and zeile[0].strip() == nr:
                continue
            w = re.search(r"(?i)\b" + re.escape(name) + r"\b[^.!?;]{0,20}?\b(?:zeile|position|pos\.?|nr\.?)\s*" + nr + r"\b\s*(?:ist|lautet|beträgt|wird|=|:|auf)\s*[„\"']?([^\s,.;„\"“']+)", satz)  # "Der Start in Zeile 4 ist 1050"
            w = w or re.search(r"(?i)\b" + re.escape(name) + r"\b\s*(?:ist|lautet|beträgt|wird|=|:|auf|zu|gehört\s+zu)?\s*[„\"']?([^\s,.;„\"“']+)", satz)  # "Zeile 4 gehört zu Fahrzeug B"
            if w and w.group(1).lower() not in ("in", "bei", "von", "für", "ändert", "und", "zeile", "ist", "mit"):
                alt, neu = zeile[ci], w.group(1)
                if alt != neu:
                    zeile[ci] = neu
                    hinweise.append(f"Zeile {nr}: {name} {alt} → {neu}")
    if not hinweise:
        return text, []
    zeilen = [z for z in text.splitlines() if z.strip()]
    kopfzeile = next(z for z in zeilen if ";" in z and [c.strip().lstrip("﻿") for c in z.split(";")] == kopf) if any(";" in z for z in zeilen) else None
    if kopfzeile is None:
        return text, []
    vorher = zeilen[:zeilen.index(kopfzeile)]
    return "\n".join([*vorher, "; ".join(kopf), *("; ".join(r) for r in reihen)]), hinweise


def _spalte(kopf: list[str], muster: str, ohne: str = r"(?!x)x") -> int | None:
    return next((i for i, h in enumerate(kopf) if re.search(muster, h, re.I) and not re.search(ohne, h, re.I)), None)


def _ja(wert: str) -> bool:
    return wert.strip().lower() in ("ja", "x", "true", "1", "wahr", "yes", "storniert")


_STORNO_WERT = {"storniert", "storno", "annulliert", "gelöscht", "ungültig"}


def _zahlenspalte(reihen: list[list[str]], i: int) -> bool:
    """Mostly figures (counter readings), no clock times."""
    werte = [r[i].strip() for r in reihen if r[i].strip()]
    return bool(werte) and not any(":" in w for w in werte) and sum(_zahl(w) is not None for w in werte) >= 0.8 * len(werte)


def zaehlerstaende(titel: str, text: str) -> list[str]:
    """A table with a start and an end reading per row (mileage, meter): the end below the start, a stated distance that is not end minus start, and from one valid row to the next of the same
    vehicle or meter a gap (the next row starts above the last end: not recorded) or an overlap (it starts below). Cancelled rows (a cancellation column, or a status \"storniert\") are named and
    take no part in the chain and the total; a row marked as the correction of the row before replaces it. The kilometres of the valid rows are summed per vehicle."""
    t = tabelle(text)
    if not t:
        return []
    kopf, reihen = t
    a = _spalte(kopf, r"^(?:start|anfang|beginn|abfahrt)[\s_-]*(?:km|kilometer|stand|zähler)|^(?:km|kilometer|zähler)[\s_-]*stand[\s_-]*(?:start|anfang|beginn|alt)|^alter\s+(?:km|zähler)?stand")
    e = _spalte(kopf, r"^(?:end|ende|ziel|ankunft)[\s_-]*(?:km|kilometer|stand|zähler)|^(?:km|kilometer|zähler)[\s_-]*stand[\s_-]*(?:ende|ziel|neu)|^neuer\s+(?:km|zähler)?stand")
    if a is None or e is None:  # "Start" and "Ende" alone are readings only when their cells are figures (in a log book "Start" is often the place, "Startzeit" the time)
        a = next((i for i, h in enumerate(kopf) if re.fullmatch(r"(?i)\s*(?:start|anfang|beginn|von)\s*", h) and _zahlenspalte(reihen, i)), None)
        e = next((i for i, h in enumerate(kopf) if re.fullmatch(r"(?i)\s*(?:ende|end|ziel|bis)\s*", h) and _zahlenspalte(reihen, i)), None)
    if a is None or e is None:
        return []
    d = _spalte(kopf, r"strecke|gefahren|differenz|verbrauch|^km$|entfernung", ohne=r"umweg")
    s = _spalte(kopf, r"^storn", ohne=r"grund")
    sg = _spalte(kopf, r"storn\w*[\s-]*grund")
    k = _spalte(kopf, r"^korrigiert$|^korrektur$")
    g = _spalte(kopf, r"kennzeichen|fahrzeug|zähler(?:nummer|nr)|maschine|gerät")
    nrs = _spalte(kopf, r"^(?:zeile|nr\.?|lfd\.?\s*nr\.?)$")
    einheit = "km" if re.search(r"km|kilometer", kopf[a] + kopf[e], re.I) or (g is not None and re.search(r"(?i)fahrzeug|kennzeichen", kopf[g])) else ""
    out: list[str] = []
    markiert: list[str] = []
    letzte: dict[str, tuple[str, Decimal]] = {}
    summe: dict[str, Decimal] = {}
    for pos, r in enumerate(reihen, 2):  # row 1 is the header
        nr = r[nrs].strip() if nrs is not None and r[nrs].strip() else str(pos)
        start, ende = _zahl(r[a]), _zahl(r[e])
        if start is None or ende is None:
            continue
        gruppe = r[g].strip() if g is not None else ""
        if (s is not None and _ja(r[s])) or any(c.strip().lower() in _STORNO_WERT for c in r):
            markiert.append(f"Zeile {nr} ist storniert" + (f" ({r[sg]})" if sg is not None and r[sg].strip() else "") + f", Stand {_de(start)} bis {_de(ende)} {einheit}".rstrip() + ", nicht mitgezählt")
            continue
        if ende < start:
            out.append(f"Zeile {nr}: Endstand {_de(ende)} liegt unter dem Anfangsstand {_de(start)}")
        if d is not None and (strecke := _zahl(r[d])) is not None and abs(strecke - (ende - start)) > Decimal("0.05"):
            out.append(f"Zeile {nr}: angegeben {_de(strecke)} {einheit}, aus den Ständen {_de(ende - start)} {einheit}".replace("  ", " "))
        if gruppe in letzte:
            vorher_nr, vorher_ende = letzte[gruppe]
            if k is not None and _ja(r[k]) and start < vorher_ende:
                markiert.append(f"Zeile {nr} ist als Korrektur markiert und ersetzt die Fahrt davor")
                summe[gruppe] = summe.get(gruppe, Decimal(0)) - (vorher_ende - start)  # the replaced trip is not counted twice
            elif start > vorher_ende:
                out.append(f"Lücke von {_de(start - vorher_ende)} {einheit} zwischen Zeile {vorher_nr} (Ende {_de(vorher_ende)}) und Zeile {nr} (Anfang {_de(start)}): nicht erfasst".replace("  ", " "))
            elif start < vorher_ende:
                out.append(f"Überschneidung: Zeile {nr} beginnt bei {_de(start)}, Zeile {vorher_nr} endete bei {_de(vorher_ende)}")
        letzte[gruppe] = (nr, ende)
        summe[gruppe] = summe.get(gruppe, Decimal(0)) + max(ende - start, Decimal(0))
    belegt = "; ".join(f"{(gr + ': ') if gr else ''}{_de(x)} {einheit}".rstrip() for gr, x in summe.items())
    kopfzeile = f"Prüfung der Stände in {titel} ({kopf[a]} und {kopf[e]}, {len(reihen)} Zeilen, vom Programm gerechnet; belegt ohne Stornos: {belegt or '0'})"
    alle = out + markiert  # the faults first, then what is only marked (live 18.12.2026: the model tied the gap to the cancellation)
    return [kopfzeile + ": " + (" ".join(f"({i}) {x}." for i, x in enumerate(alle, 1)) if alle else "fortlaufend, keine Lücke, keine Überschneidung, Strecken stimmen.")]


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
        teile = ", ".join(f"{n} {dict(ja='Ja-Stimmen', nein='Nein-Stimmen', enthaltung='Enthaltungen')[k]}" for k, n in werte.items())
        if summe > anwesend:  # the parts first, the total named as a total (live 18.12.2026: "8 Stimmen für Ja" was read out of "5 Ja / 1 Nein / 2 Enthaltungen: 8 Stimmen")
            out.append(f"Abstimmung mit {teile} – zusammen {summe} abgegebene Stimmen, laut Protokoll aber nur {anwesend} {'Person' if anwesend == 1 else 'Personen'} anwesend; das kann nicht stimmen")
        else:
            out.append(f"Abstimmung mit {teile} – zusammen {summe} abgegebene Stimmen bei {anwesend} Anwesenden, möglich")
    return [f"Prüfung der Abstimmungen in {titel} (vom Programm gezählt): " + "; ".join(out) + "."] if out else []


def _minuten(uhr: str) -> int | None:
    m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*(?:uhr)?\s*", uhr, re.I)
    return int(m.group(1)) * 60 + int(m.group(2)) if m and int(m.group(1)) <= 24 and int(m.group(2)) < 60 else None


def _h(minuten: int) -> str:
    return f"{minuten / 60:.2f}".replace(".", ",").rstrip("0").rstrip(",") + " h"


def arbeitszeiten(titel: str, text: str, land: str = "") -> list[str]:
    """A time sheet (per row a start and an end time, a break or hours): the working time from the times (minus the break, over midnight when the next day is marked or the end lies before the
    start), against the hours the sheet states, and per country the break the law requires and the daily maximum (angaben.ARBEITSZEIT). An empty break field is \"not stated\", never 0 minutes;
    a row without times and without hours is a day without work. Without a country the rules of DE, AT and CH are given each."""
    from . import angaben as AN

    t = tabelle(text)
    if not t:
        return []
    kopf, reihen = t
    von = _spalte(kopf, r"^(?:von|beginn|start|kommen|arbeitsbeginn|startzeit)\b")
    bis = _spalte(kopf, r"^(?:bis|ende|gehen|arbeitsende|endzeit)\b")
    pause = _spalte(kopf, r"pause")
    std = _spalte(kopf, r"^(?:stunden|std|arbeitszeit|dauer|ist)\b", ohne=r"soll")
    if von is None or bis is None or (pause is None and std is None):
        return []
    datum = _spalte(kopf, r"^(?:datum|tag)\b")
    folge = _spalte(kopf, r"folgetag|über\s*nacht|nachtschicht")
    laender = [land] if land in AN.ARBEITSZEIT else list(AN.ARBEITSZEIT)
    out: list[str] = []
    summe = 0
    for nr, r in enumerate(reihen, 2):
        name = r[datum].strip() if datum is not None and r[datum].strip() else f"Zeile {nr}"  # the day names the row for the person
        a, e = _minuten(r[von]), _minuten(r[bis])
        stunden = _zahl(r[std]) if std is not None and r[std].strip() else None
        if a is None or e is None:
            if stunden:
                out.append(f"{name}: {_de(stunden)} Stunden ohne Beginn und Ende, nicht prüfbar")
            continue
        dauer = e - a + (1440 if e < a or (folge is not None and _ja(r[folge])) else 0)
        p = int(_zahl(r[pause])) if pause is not None and r[pause].strip() and _zahl(r[pause]) is not None else None
        arbeit = dauer - (p or 0)
        summe += arbeit
        if stunden is not None and abs(stunden * 60 - arbeit) > 1:
            out.append(f"{name}: eingetragen {_de(stunden)} Stunden, aus {r[von].strip()} bis {r[bis].strip()}" + (f" minus {p} Min. Pause" if p else "") + f" sind es {_h(arbeit)}")
        if p is None:
            out.append(f"{name}: {_h(arbeit)} ohne Pausenangabe (Feld leer, nicht 0 Minuten): Pausenpflicht nicht prüfbar")
            continue
        for x in laender:
            regel = AN.ARBEITSZEIT[x]
            if p < (noetig := AN.mindestpause(x, arbeit)):
                out.append(f"{name}{' ' + x if len(laender) > 1 else ''}: {_h(arbeit)} Arbeit mit {p} Min. Pause, nötig mindestens {noetig} Min. ({regel['pause_gesetz']})")
            if regel["tag_max"] and arbeit > regel["tag_max"]:
                out.append(f"{name}{' ' + x if len(laender) > 1 else ''}: {_h(arbeit)} über der Tageshöchstarbeitszeit von {_h(regel['tag_max'])} ({regel['tag_gesetz']})")
    if (m := re.search(r"(?i)(?:summe\s+stunden|tatsächliche\s+arbeitszeit[^;\n]*|gesamtstunden|stunden\s+gesamt)\W{1,6}(\d+(?:[.,]\d+)?)", text)) and abs(float(_zahl(m.group(1)) or 0) * 60 - summe) > 1:
        out.append(f"die Summe im Nachweis ({m.group(1)} Stunden) weicht von den gerechneten {_h(summe)} ab")
    gebiet = "" if len(laender) > 1 else f" nach dem Recht in {dict(DE='Deutschland', AT='Österreich', CH='der Schweiz')[laender[0]]}"
    kopfzeile = f"Prüfung der Arbeitszeiten in {titel}{gebiet} (vom Programm gerechnet, Arbeitszeit gesamt {_h(summe)})"  # a long reservation made the answer hedge (live 18.12.2026)
    return [kopfzeile + ": " + (" ".join(f"({i}) {x}." for i, x in enumerate(out, 1)) if out else "keine Auffälligkeit.")]


def rechnung(titel: str, text: str) -> list[str]:
    """An invoice as a table (positions with an amount, then lines for net, tax with its rate and gross): the sum of the positions against the net, the tax against rate × net, the gross against
    net + tax; per position quantity × unit price against its amount where the columns are there. Only what the figures show. Two columns (position, amount) are enough."""
    t = tabelle(text, 2)
    if not t:
        return []
    kopf, reihen = t
    b = _spalte(kopf, r"^(?:betrag|gesamt|summe|preis\s*gesamt|gesamtpreis|wert)\b")
    if b is None:
        return []
    menge, ep = _spalte(kopf, r"^(?:menge|anzahl|stück)"), _spalte(kopf, r"einzel|stückpreis|preis\s*je")
    netto = ust = brutto = None
    satz = None
    pos, out = [], []
    for nr, r in enumerate(reihen, 2):
        name, wert = r[0].strip(), _zahl(r[b])
        if wert is None:
            continue
        if re.match(r"(?i)netto|zwischensumme", name):
            netto = wert
        elif (m := re.match(r"(?i)(?:ust|mwst|umsatzsteuer|mehrwertsteuer)\D*(\d+(?:[,.]\d+)?)\s*%", name)):
            ust, satz = wert, _zahl(m.group(1))
        elif re.match(r"(?i)brutto|gesamtbetrag|endbetrag|rechnungsbetrag|zu zahlen", name):
            brutto = wert
        else:
            pos.append(wert)
            if menge is not None and ep is not None and (mg := _zahl(r[menge])) is not None and (e := _zahl(r[ep])) is not None and abs(mg * e - wert) > Decimal("0.005"):
                out.append(f"Position „{name}“: {_de2(mg)} × {_de2(e)} = {_de2(mg * e)}, angegeben {_de2(wert)}")
    if netto is None and ust is None and brutto is None:
        return []
    summe = sum(pos, Decimal(0))
    if netto is not None and pos and abs(summe - netto) > Decimal("0.005"):
        out.append(f"Summe der Positionen {_de2(summe)}, angegeben als Netto {_de2(netto)}")
    if netto is not None and ust is not None and satz is not None and abs((netto * satz / 100).quantize(Decimal("0.01")) - ust) > Decimal("0.01"):
        out.append(f"Umsatzsteuer {_de2(satz)} % von {_de2(netto)} = {_de2((netto * satz / 100).quantize(Decimal('0.01')))}, angegeben {_de2(ust)}")
    if netto is not None and ust is not None and brutto is not None and abs(netto + ust - brutto) > Decimal("0.005"):
        out.append(f"Netto {_de2(netto)} + Umsatzsteuer {_de2(ust)} = {_de2(netto + ust)}, angegeben als Brutto {_de2(brutto)} (Abweichung {_de2(brutto - netto - ust)})")
    return [f"Prüfung der Rechnung in {titel} (vom Programm gerechnet): " + (" ".join(f"({i}) {x}." for i, x in enumerate(out, 1)) if out else "Positionen, Netto, Umsatzsteuer und Brutto stimmen.")]


def _de2(x: Decimal) -> str:
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def zeitraeume(titel: str, text: str) -> list[str]:
    """A table of periods (a name, from, until as dates, e.g. leave or absence): every pair of entries whose periods overlap, with the shared days."""
    t = tabelle(text)
    if not t:
        return []
    kopf, reihen = t
    v, b = _spalte(kopf, r"^(?:von|ab|beginn|start)\b"), _spalte(kopf, r"^(?:bis|ende)\b")
    if v is None or b is None:
        return []
    n = next((i for i in range(len(kopf)) if i not in (v, b)), None)

    def datum(s: str) -> dt.date | None:
        m = re.fullmatch(r"\s*(\d{1,2})\.(\d{1,2})\.(\d{4})\s*", s)
        return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None

    eintraege = [(r[n].strip() if n is not None else f"Zeile {i}", a, e) for i, r in enumerate(reihen, 2) if (a := datum(r[v])) and (e := datum(r[b]))]
    if len(eintraege) < 2:
        return []
    out = []
    for i, (n1, a1, e1) in enumerate(eintraege):
        for n2, a2, e2 in eintraege[i + 1:]:
            if (von := max(a1, a2)) <= (bis := min(e1, e2)):
                out.append(f"{n1} und {n2} gleichzeitig vom {von.strftime('%d.%m.%Y')} bis {bis.strftime('%d.%m.%Y')}")
    return [f"Prüfung der Zeiträume in {titel} (vom Programm verglichen): " + ("; ".join(out) if out else "keine Überschneidung") + "."]


AUFGABEN_FRAGE = re.compile(r"(?i)\b(?:aufgabe\w*|verantwortlich\w*|zuständig\w*|to-?dos?|wer\s+(?:macht|übernimmt|erledigt|kümmert))\b")
_NAME = r"[A-ZÄÖÜ][\wäöüß.-]+(?:\s+[A-ZÄÖÜ][\wäöüß-]+)?"  # first and last name: in text on one line the next capitalised noun would join a longer name
_DATUM = r"\d{1,2}\.\d{1,2}\.\d{4}"


def aufgaben(titel: str, text: str) -> list[str]:
    """Minutes: the tasks with who is responsible and until when, as the document writes them ("Verantwortlich: Anna Schmidt, Frist: 20.09.2026", "— Anna Schmidt — bis 20.09.2026"), each once; a
    responsible person without a deadline and a deadline without a person are named as points to check."""
    gefunden: dict[tuple[str, str], None] = {}
    for m in re.finditer(rf"(?i:verantwortlich|zuständig)\s*:\s*({_NAME})(?:\s*[,;]\s*(?i:frist|bis|termin|fällig)\s*:?\s*({_DATUM}))?", text):
        gefunden[(m.group(1).strip(), m.group(2) or "")] = None
    titel_von: dict[tuple[str, str], str] = {}
    for m in re.finditer(rf"(?:^|[•\n*]|\s-\s)\s*(?:TOP\s*\d+\s*:\s*)?([^—–•\n]{{3,80}}?)\s*[—–]\s*({_NAME})\s*[—–]\s*(?i:bis|frist:?)\s*({_DATUM})", text):
        gefunden[(m.group(2).strip(), m.group(3))] = None
        titel_von[(m.group(2).strip(), m.group(3))] = m.group(1).strip(" :")
    for (name, frist) in [k for k in gefunden if not k[1]]:  # the same person with a deadline elsewhere: the deadline holds
        if any(n == name and f for n, f in gefunden):
            del gefunden[(name, frist)]
    if not gefunden:
        return []
    teile = [(f"„{titel_von[(n, f)]}“: " if (n, f) in titel_von else "") + (f"{n} bis {f}" if f else f"{n} (Prüfhinweis: keine Frist genannt)") for n, f in gefunden]
    return [f"Aufgaben in {titel} (aus dem Text gelesen): " + "; ".join(teile) + "."]


def _plus_monate(d: dt.date, n: int) -> dt.date:
    return d + relativedelta(months=n)  # an Monatsende wird der Tag gekürzt (31.01. + 1 Monat = 28.02.)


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


_MONATSNAMEN = {m: i for i, m in enumerate(("januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember"), 1)} | {"jänner": 1, "maerz": 3, "feber": 2}
_DATUM_WORT = re.compile(r"(?i)\b(\d{1,2})\.\s*(" + "|".join(_MONATSNAMEN) + r")\s+(\d{4})\b")


def _daten_in_ziffern(text: str) -> str:
    return _DATUM_WORT.sub(lambda m: f"{int(m.group(1)):02d}.{_MONATSNAMEN[m.group(2).lower()]:02d}.{m.group(3)}", text)


_RHYTHMUS = ((r"vierteljähr|vierteljaehr|quartalsrate", ("monat", 3)), (r"halbjähr|halbjaehr", ("monat", 6)), (r"\bjährlich|\bjaehrlich|jahresrate|im\s+jahr", ("monat", 12)), (r"alle\s+(?:zwei|2)\s+monate", ("monat", 2)), (r"alle\s+(?:drei|3)\s+monate", ("monat", 3)),
             (r"alle\s+(?:zwei|2)\s+wochen|alle\s+14\s+tage|vierzehntäg|zweiwöch", ("tag", 14)), (r"wöchentlich|woechentlich|wochenrate|jede\s+woche", ("tag", 7)), (r"\bmonatlich|monatsrate|jeden\s+monat|im\s+monat|monatsende|monatsletzt|pro\s+monat", ("monat", 1)))
_ANDERER_RHYTHMUS = re.compile(r"(?i)quartal|vierteljahr|halbjahr|jedes\s+jahr|pro\s+jahr|zweit|zweimonat|abstand|tägig|taegig|jede\w*\s+(?:woche|tag)|pro\s+woche|(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)s?\b[^.?!]*\b(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)s?\b")
_N = r"(\d{1,2}|" + "|".join(sorted(_ZAHL_WORT, key=len, reverse=True)) + r")"
_ANZAHL_RATEN = re.compile(rf"(?i)\b{_N}\s+(?:gleich\w*\s+|monatlich\w*\s+|jährlich\w*\s+|wöchentlich\w*\s+|vierteljährlich\w*\s+|halbjährlich\w*\s+){{0,2}}((?:monats|wochen|quartals|jahres|teil)?(?:raten|zahlungen|beträgen?)|termine\w*)\b")
_BETRAG_R = r"(?<!\D\d\s)(?<!\D\d\d\s)(?<!\D\d\d\d\s)(?<!^\d\s)(?<!^\d\d\s)(?<!^\d\d\d\s)(\d{1,3}(?:[.'’]\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)\s*(€|euro?\b|chf\b|franken\b)"
_GESAMTBETRAG = re.compile(rf"(?i)(?<![\d.,'’]){_BETRAG_R}(?:(?!\bje\b|\bjeweils\b|\bpro\b|\bmonatlich\b)[^.;?!]){{0,60}}?\bin\s+{_N}\s+(?:\w+\s+){{0,2}}?\w*(?:raten|zahlungen|beträgen)\b")
_BETRAG_JE_RATE = re.compile(rf"(?i)(?:\braten\s+(?:zu|von|à|mit)\s+(?:je\s+|jeweils\s+)?|\bjeweils\s+|\bje\s+|\brate\s+(?:beträgt|von|ist|zu)\s+|\bmonatlich\s+){_BETRAG_R}|(?<![\d.,'’]){_BETRAG_R}\s+(?:je|pro)\s+(?:rate|monat|woche)\b|(?<![\d.,'’]){_BETRAG_R}\s+monatlich\b")
_KEIN_EINFACHER_PLAN = re.compile(rf"(?i)%|prozent|\b{_N}\s*(?:bis|oder|-|–)\s*{_N}\s+(?:\w+\s+)?\w*(?:raten|zahlungen|termine)|zuzüglich|zzgl|\bplus\b|umsatzsteuer|mwst|doppelt|halb\s+so|außer\b|ausser\b|entfällt|ausfällt|\bnichts?\b|\bpause|rückstand|frühestens|\b(?:zwei|drei|vier|2|3)\s?-?mal|halbe\s+jahr|(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)s?\b[^.?!]*\b(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)|anzahl|zins|\bletzte\w*|\bübrig\w*|\bverzug|\brest\b|\boffen\w*|\bbereits\b|\bschon\b|\b{_N}\s+(?:von|der)\s+(?:\w+\s+)?{_N}\b|\bder\s+{_N}\s+\w*raten\b|\btage\s+(?:nach|vor)\b|\bwochen\s+(?:nach|vor)\b|kündig|kuendig|\b(?:monatlich|wöchentlich|jährlich|halbjährlich|vierteljährlich)\s+{_N}\s+termine")


_MITGESCHICKT = re.compile(r"(?s)^(.*?)\n\n„(.*)“\s*$")
_WOCHENENDE = re.compile(r"(?i)[,;(]?\s*(?:und\s+)?(?:wenn|falls|fällt|faellt)\b[^.?!;]*\b(?:wochenende|samstag|sonntag)\b[^.?!;]*?\bmontag\b(?:\s+(?:drauf|danach|darauf|nach\w*))?\)?")
_AB_MONAT = re.compile(rf"(?i)\bab\s+({'|'.join(_MONATSNAMEN)})\b(?:\s+(\d{{4}}))?\s*,?\s*(?:und\s+(?:zwar\s+)?)?(?:immer|jeweils|jeden\s+monat)\s+(?:am|zum)\s+(\d{{1,2}})\.(?!\s?\d)")
_WOCHENTAGE = ("montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag")
_MAL = re.compile(rf"(?i)\binsgesamt\s+{_N}\s?-?mal\b|\b{_N}\s?-?mal\s+insgesamt\b")


def _mitgeschickt(anfrage: str) -> tuple[str, str]:
    """Die Worte der Person und die Nachricht, die sie markiert mitgeschickt hat."""
    m = _MITGESCHICKT.match(anfrage)
    return (m[1], m[2]) if m else (anfrage, "")


def _tage_mit_jahr(text: str, heute: str) -> str:
    """„ab 12.1.“ und „ab Jänner, immer am 20.“ mit dem Jahr, das gemeint ist: der nächste solche Tag. Leer, wenn einer nicht eindeutig ist („ab 15.11. zahlt sie“ im Dezember)."""
    h = dt.date.fromisoformat(heute)
    if (m := _AB_MONAT.search(text)) and not (_MONATSNAMEN[m[1].lower()] == h.month and not m[2]):
        monat = _MONATSNAMEN[m[1].lower()]
        text = f"{text[:m.start()]}ab {int(m[3]):02d}.{monat:02d}.{m[2] or h.year + (monat < h.month)} monatlich{text[m.end():]}"
    if (tage := T.kommende_tage(text, heute)) is None:
        return ""
    for d, von, bis in reversed(tage):
        text = text[:von] + d.strftime("%d.%m.%Y") + (" " if bis < len(text) and text[bis].isalnum() else "") + text[bis:]
    return text


_GELDANGABE = re.compile(r"(?i)(?:(?:€|\beuro?\b|\bchf\b|\bfranken\b|\bfr\.)\s*)?(?<![\d.,'’])\d{1,3}(?:[.'’ \u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?(?!\d)(?:\s*(?:€|euro?\b|chf\b|franken\b))?|(?:€|\beuro?\b|\bchf\b|\bfranken\b|\bfr\.)\s*\d+(?:[.,]\d{1,2})?|(?<![\d.,'’])\d+(?:[.,]\d{1,2})?\s*(?:€|euro?\b|chf\b|franken\b)|(?<![\d.,'’])\d+,\d{2}(?!\d)")
_SCHON_ETWAS_GEZAHLT = re.compile(r"(?i)%|prozent|zzgl|zuzüglich|\brest\w*|anzahl|bereits|\bschon\b|skonto|zins|gutschrift|umsatzsteuer|mwst|\bhalb(?!e[sn]?\s+jahr)|hälfte|\büberwiesen|\bge?zahlt\b|\bbezahlt\b|\bbeglichen|\bteil(?:betrag|zahlung)|spesen|gebühr|versand|porto|mahn|\bzahle\s+nur\b|\bnur\s+\d")


def _betrag_der_nachricht(person: str, nachricht: str) -> str:
    """„X Euro in N Raten“ aus der mitgeschickten Nachricht, wenn sie genau einen Betrag nennt, der eine Rechnung oder Forderung ist, und die Person gleiche Raten will. Sonst leer."""
    if len(betraege := list(_GELDANGABE.finditer(nachricht))) != 1 or not re.search(r"(?i)\bgleich\w*", person) or _GELDANGABE.search(person) or _SCHON_ETWAS_GEZAHLT.search(nachricht):
        return ""
    m = betraege[0]
    if re.search(r"\d{2}", T._DATUM.sub(" ", nachricht[:m.start()] + " " + nachricht[m.end():])):  # „Ich ziehe 100 ab“, „richtig wären 1100“: eine Zahl ohne Währung, die niemand erklärt
        return ""
    davor, danach = nachricht[max(0, m.start() - 80):m.start()], nachricht[m.end():m.end() + 25]
    if not re.fullmatch(_BETRAG_R, m[0], re.I) or not re.search(r"(?i)rechnung|forderung|betrag|summe|kaufpreis|honorar", davor) or re.search(r"(?i)\b(?:je|pro|jeweils|höchstens|maximal|monatlich|rate\w*)\s*(?:von\s*)?$", davor) or re.search(r"(?i)^\s*(?:je|pro|im|monatlich|netto)\b", danach):
        return ""
    return m[0]


def _klarer_beginn(text: str, beginn: dt.date) -> bool:
    """Gehört der genannte Tag wirklich zu den Raten oder Terminen? Er steht im selben Satz, ist der einzige Tag, und nichts sagt etwas anderes: kein zweiter Tag („jeweils zum 15.“), kein Monat ohne Tag, keine Ausnahme."""
    satz = [x for x in T._saetze(text) if beginn.strftime("%d.%m.%Y") in x and (_ANZAHL_RATEN.search(x) or re.search(r"(?i)\brate", x))]
    ohne = text.replace(beginn.strftime("%d.%m.%Y"), " ")
    andere = {int(t) for t in re.findall(r"(?i)\b(?:zum|am|des|jeden)\s+(\d{1,2})\.(?!\s?\d)", ohne)}
    letzter = beginn == beginn + relativedelta(day=31)
    if satz and not re.search(rf"(?i)(?:rate\w*|zahlung\w*|termin\w*|beträge\w*)\b[^.?!]{{0,60}}?{re.escape(beginn.strftime('%d.%m.%Y'))}|{re.escape(beginn.strftime('%d.%m.%Y'))}\s*,?\s*(?:{_GELDANGABE.pattern.removeprefix('(?i)')}|\d+\s|in\s|je\s|jeweils\s|alle\s|jeden\s|monatlich|wöchentlich|vierteljährlich|halbjährlich|jährlich|immer\s|zahl\w*\s)", satz[0]):
        return False  # „Ab 1.2. arbeitet er wieder und zahlt 900 Euro in 3 Raten“: Der Tag gehört zu etwas anderem
    unerklaert = _ANZAHL_RATEN.sub(" ", _GELDANGABE.sub(" ", re.sub(r"(?i)\bum\s+\d{1,2}(?:[:.]\d{2})?(?:\s*uhr)?|\b(?:am|zum)\s+\d{1,2}\.", " ", ohne)))
    if re.search(r"\d", re.sub(r"(?i)\balle\s+\d+\s+\w+|\bin\s+\d+\s+raten", " ", unerklaert)):  # „zu je 250“, „hat 300 davon überwiesen“
        return False
    return bool(satz) and not T._DATUM.search(ohne) and andere <= {beginn.day} and not re.search(rf"(?i)\b(?:{'|'.join(_MONATSNAMEN)})\b|\bmitte\b|monatsmitte|\bfällt\b|\bferien|\w+ferien\b|\bstatt\b|\blieber\b|\bhälfte|\b(?:überwiesen|bezahlt|gezahlt|beglichen)\b(?!\s+werden)|\bspäter\b|\bfrüher\b|\bverschieb|\bverschob|\b(?:der|die|den)\s+(?:zweite|dritte|vierte|fünfte|sechste|letzte)|\bausgenommen|\bnicht\s+am\b|\bausnahme", ohne) \
        and (letzter or not re.search(r"(?i)monatsende|monatsletzt|ultimo|ende\s+(?:des|jedes)\s+monats", ohne))


def ratenplan(anfrage: str, heute: str = "") -> list[str]:
    """Alle Termine einer gleichmäßigen Reihe mit ihren Beträgen. Gerechnet wird nur, was eindeutig dasteht: eine Anzahl, ein erster Tag („ab“, „erste am“, „Beginn“) und bei Raten entweder „X Euro in N Raten“ oder ein Betrag je
    Rate. Anzahlung, Zinsen, Prozente, schon bezahlte oder letzte Raten, ein zweiter Betrag, ein zweiter Rhythmus: Dann rechnet das Programm nichts, denn ein falscher Plan „vom Programm gerechnet“ ist schlimmer als keiner."""
    person, nachricht = _mitgeschickt(anfrage)
    auf_montag = bool(_WOCHENENDE.search(person))
    text = _MAL.sub(lambda m: f"{m[1] or m[2]} Termine", _WOCHENENDE.sub("", person))
    text = _daten_in_ziffern(_tage_mit_jahr(text, heute) if heute else text)
    person_text = text
    if not RATEN_FRAGE.search(text) or _KEIN_EINFACHER_PLAN.search(text) or re.search(r"(?i)wochenende|feiertag|werktag", text):
        return []
    treffer = list(_ANZAHL_RATEN.finditer(text))
    anzahlen, worte = {_anzahl(m.group(1)) for m in treffer} - {None}, {m.group(2).lower() for m in treffer}
    erste = re.findall(r"(?:\b[Ee]rste\w*\s+(?:\w*[Rr]ate|\w*[Zz]ahlung|Termin|am|ist|fällig)|\b[Bb]eginnend|\bBeginn|\bStart|(?<!Lieferung )\b[Aa]b(?:\s+dem)?)\b[^.;?!\d]{0,30}?\b(\d{1,2})\.(\d{1,2})\.(\d{4})", text)
    if len(anzahlen) != 1 or len(set(erste)) != 1 or not 2 <= (n := anzahlen.pop()) <= 60:
        return []
    try:
        beginn = dt.date(int(erste[0][2]), int(erste[0][1]), int(erste[0][0]))
    except ValueError:
        return []
    if not _klarer_beginn(person_text, beginn):
        return []
    raten = not any(w.startswith("termin") for w in worte)
    rhythmen = {r for rx, r in _RHYTHMUS if re.search(rx, text, re.I)}
    if len(rhythmen) > 1 or (_ANDERER_RHYTHMUS.search(text) and rhythmen <= {("monat", 1)}) or (not rhythmen and (not raten or re.search(r"(?i)\balle\s+\w+\s+(?:tage|wochen|monate|jahre)\b", text))):
        return []
    einheit, schritt = rhythmen.pop() if rhythmen else ("monat", 1)
    ultimo = einheit == "monat" and re.search(r"(?i)monatsende|monatsletzt|ultimo|ende\s+(?:des|jedes)\s+monats", text) and beginn == beginn + relativedelta(day=31)
    termine = [(_plus_monate(beginn, schritt * i) + relativedelta(day=31) if ultimo else _plus_monate(beginn, schritt * i)) if einheit == "monat" else beginn + dt.timedelta(days=schritt * i) for i in range(n)]
    wochentage = {w for w in _WOCHENTAGE if re.search(rf"(?i)\b{w}s?\b", text)}
    if wochentage and (einheit != "tag" or _WOCHENTAGE[beginn.weekday()] not in wochentage):  # „ab 12.1. alle zwei Wochen am Dienstag“: Der erste Tag muss ein Dienstag sein
        return []
    if auf_montag:
        termine = [d + dt.timedelta(days=7 - d.weekday()) if d.weekday() > 4 else d for d in termine]
    zusatz = " Tage am Wochenende sind auf den Montag danach verschoben." if auf_montag else ""
    if not raten:
        return [f"Terminreihe (vom Programm gerechnet): {n} Termine: " + "; ".join(d.strftime("%d.%m.%Y") for d in termine) + "." + zusatz]
    if nachricht and (gesamt := _betrag_der_nachricht(text, nachricht)):
        text = f"{gesamt} in {n} Raten.\n{text}"
    betraege = {m.group(0) for m in re.finditer(rf"(?i)(?<![\d.,'’]){_BETRAG_R}", text)}
    gesamt_m, je_m = _GESAMTBETRAG.search(text), _BETRAG_JE_RATE.search(text)
    if len(betraege) != 1 or bool(gesamt_m) == bool(je_m):
        return []
    zahl, waehrung = [g for g in (gesamt_m or je_m).groups() if g][:2]
    if (betrag := _zahl(re.sub(r"['’]", ".", zahl))) is None:
        return []
    name = "Franken" if waehrung.lower() in ("chf", "franken") else "Euro"
    rate = betrag if je_m else (betrag / n).quantize(Decimal("0.01"), ROUND_DOWN)
    letzte = betrag if je_m else betrag - rate * (n - 1)
    zeilen = "; ".join(f"{d.strftime('%d.%m.%Y')}: {_de2(rate if i < n - 1 else letzte)} {name}" for i, d in enumerate(termine))
    return [f"Ratenplan (vom Programm gerechnet): {n} Raten, zusammen {_de2(rate * (n - 1) + letzte)} {name}: {zeilen}." + ("" if rate == letzte else " Die letzte Rate gleicht die Rundung aus.") + zusatz]


_VON_BIS = re.compile(r"(?i)\b(?:vom?|ab|seit)\s+(?:dem\s+)?\d{1,2}\.\d{1,2}\.\d{4}\s+(?=bis\b)")
_ENDE_EINES_VERTRAGS = re.compile(r"(?i)\b(?:läuft|laeuft|gilt|befristet|laufzeit|mietzeit|mietdauer|vertragsdauer|verlängert)\b[^.;\n]{0,40}?\bbis\b\D{0,12}(\d{1,2}\.\d{1,2}\.\d{4})|\b(?:laufzeitende|vertragsende|endet(?:\s+mit\s+ablauf)?|ablauf)\D{0,14}(\d{1,2}\.\d{1,2}\.\d{4})")
_ANDERE_SACHE = re.compile(r"(?i)probezeit|garantie|gewährleistung|widerruf|aktion|angebot|preis|kaution|bindefrist|zahlungs|lieferfrist|abgeschlossen\s+am|unterzeichnet|unterschrieben|geschlossen\s+am")
_KUENDIGUNGSFRIST = re.compile(rf"(?i)\b(?:frist\w*|kündig\w*|kuendig\w*|vor\s+(?:dem\s+)?ablauf)\b[^.;\n]{{0,60}}?\b(\d{{1,3}}|{'|'.join(sorted(_ZAHL_WORT, key=len, reverse=True))})\s+(tag|woche|monat|jahr)|\b(\d{{1,3}}|{'|'.join(sorted(_ZAHL_WORT, key=len, reverse=True))})\s+(tag|woche|monat|jahr)\w*\s+(?:vor\b|kündigungsfrist|zum\b)")


def fristen_einer_datei(text: str, heute: str) -> list[str]:
    """`vertragsfristen` für den Text einer hochgeladenen Datei, strenger als im Gespräch: Sätze über Probezeit, Garantie, Preis, Angebot und Ähnliches zählen nicht. Nennt der Rest mehrere Vertragsenden oder mehrere
    Kündigungsfristen, eine Kündigung zum Quartal oder Monatsende, ein ungültiges oder schon vergangenes Ende, rechnet das Programm nichts. Ein falscher Tag mit dem Vermerk „vom Programm gerechnet“ wäre schlimmer als keiner."""
    glatt = _VON_BIS.sub("", _daten_in_ziffern(text))
    glatt = "\n".join(x for x in re.split(r"(?<=[.;])(?<!\d\.)\s+|\n+", glatt) if not _ANDERE_SACHE.search(x))
    enden = {a or b for a, b in _ENDE_EINES_VERTRAGS.findall(glatt)}
    fristen = {(_anzahl(a or c), (b or d).lower()) for a, b, c, d in _KUENDIGUNGSFRIST.findall(glatt) if not re.fullmatch(r"(?i)jahr", b or d)}
    if len(enden) > 1 or len(fristen) > 1 or re.search(r"(?i)\bzum\s+(?:ende\s+(?:des|eines|jedes)\s+)?(?:\w+\s+)?(?:quartal|monatsende|kalendermonat|halbjahr|jahresende|quartalsende)", glatt):
        return []
    try:
        if enden and dt.datetime.strptime(next(iter(enden)), "%d.%m.%Y").date() < dt.date.fromisoformat(heute):
            return []
        zeilen = vertragsfristen(glatt, heute)
    except ValueError:  # einen 31. November gibt es nicht
        return []
    return [z for z in zeilen if "steht nicht in den Angaben" not in z and "schon vorbei" not in z]


def vertragsfristen(text: str, heute: str) -> list[str]:
    """A contract's dates from its terms: start (a date next to "Beginn", "Lieferbeginn", "ab"), minimum term, notice period, renewal. The end of the term is the day before the same date N months
    later; notice "zum Ende" must arrive the notice period before that end. Without a start only the rule is given; nothing is guessed."""
    text = _daten_in_ziffern(text)
    laufzeit = _dauer(text, r"mindest\w*laufzeit|vertragslaufzeit|laufzeit|endet")
    frist = _dauer(re.sub(r"(?i)\b(?:zahlungs|liefer|widerrufs|einspruchs|rüge|melde)frist\w*[^.;\n]*|\bzahl(?:bar|ung\w*)[^.;\n]*", " ", text), r"kündigungsfrist|frist\s+von|mit\s+einer\s+frist")  # „Zahlungsfrist von 14 Tagen“ ist keine Kündigungsfrist
    vor = re.search(r"(?i)\b(\d{1,3}|" + "|".join(_ZAHL_WORT) + r")\s+(tag|woche|monat)\w*\s+vor\s+(?:dem\s+)?(?:ablauf|ende|laufzeitende|vertragsende)", text)
    vorn = re.search(r"(?i)\b(\d{1,3}|" + "|".join(_ZAHL_WORT) + r")\s+(tag|woche|monat)\w*\s+(?:kündigungsfrist|frist)", text)  # "vier Wochen Kündigungsfrist"
    frist = frist or next(((_anzahl(m.group(1)), m.group(2).lower()) for m in (vor, vorn) if m and _anzahl(m.group(1))), None)
    ende_m = re.search(r"(?i)(?:endet|laufzeitende|ablauf|(?:läuft|laeuft|befristet)\s+(?:(?:vom?|ab)\s+\d{1,2}\.\d{1,2}\.\d{4}\s+)?(?:\w+\s+){0,3}?bis|(?:laufzeit|vertragsdauer|mietzeit|mietdauer)\W+(?:\w+\s+){0,3}?bis|(?:vertrag|vereinbarung|abo|versicherung|mietvertrag)\w*\s+(?:gilt|ist)\s+(?:(?:vom?|ab)\s+\d{1,2}\.\d{1,2}\.\d{4}\s+)?(?:\w+\s+){0,3}?bis|vertragsende)\D{0,25}?(\d{1,2})\.(\d{1,2})\.(\d{4})", text)
    if frist and ende_m and not (laufzeit and re.search(r"(?i)(?:lieferbeginn|vertragsbeginn|beginn\w*|beginnt)\D{0,25}?\d{1,2}\.\d{1,2}\.\d{4}", text)):  # the end is given ("Laufzeitende 31.01.2028"): the last day counts back from it (kontrast pair 04)
        from .tools import WEEKDAYS

        ende = dt.date(int(ende_m.group(3)), int(ende_m.group(2)), int(ende_m.group(1)))
        fn, fein = frist
        letzt = _vorher(ende, fn, fein)
        annahme = " (unter der genannten Annahme)" if re.search(r"(?i)\b(?:beispiel|angenommen|annahme|nimm|falls)\b|\bwenn\b(?!\s+(?:\w+\s+){1,3}?nicht\b)", text) else ""
        return [f"Vertragsfristen (vom Programm gerechnet{annahme}): Ende der Laufzeit {WEEKDAYS[ende.weekday()]}, {ende.strftime('%d.%m.%Y')}; Frist {fn} {_EINHEIT[fein][0 if fn == 1 else 1]} vor dem Ende; "
                f"die Kündigung muss spätestens am {WEEKDAYS[letzt.weekday()]}, {letzt.strftime('%d.%m.%Y')} beim Anbieter zugehen (Zugang zählt, nicht das Absendedatum)."]
    if ende_m and not frist and re.search(r"(?i)vertrag|laufzeit|abo\b|mitgliedschaft|lizenz|miete|versicherung|kündig|kuendig", text):  # the end is known, the notice period is not (kontrast pair 12A, 18.12.2026: the answer calculated "kündigungsfrist = 31")
        from .tools import WEEKDAYS

        ende = dt.date(int(ende_m.group(3)), int(ende_m.group(2)), int(ende_m.group(1)))
        beispiele = "; ".join(f"bei {k} {_EINHEIT[e][0 if k == 1 else 1]} {(_vorher(ende, k, e)).strftime('%d.%m.%Y')}" for k, e in ((4, "woche"), (1, "monat"), (3, "monat")))
        return [f"Vertragsfristen (vom Programm gerechnet): Ende der Laufzeit {WEEKDAYS[ende.weekday()]}, {ende.strftime('%d.%m.%Y')}. Die Kündigungsfrist steht nicht in den Angaben: der letzte Tag, an dem die Kündigung zugehen muss, ist ohne sie nicht bestimmbar; frage nach der Frist "
                f"(Vertrag, Kündigungsbedingungen) und erfinde keine. Zur Orientierung, nicht als Angabe des Vertrags: letzter Zugangstag {beispiele}."]
    if not laufzeit or not frist:
        return []
    from .tools import WEEKDAYS

    def tag(d: dt.date) -> str:
        return f"{WEEKDAYS[d.weekday()]}, {d.strftime('%d.%m.%Y')}"

    n, ein = laufzeit
    fn, fein = frist
    wort = lambda k, e: f"{k} {_EINHEIT[e][0 if k == 1 else 1]}"  # noqa: E731
    verl = re.search(r"(?i)verlänger\w*[^.]{0,60}?(?:um\s+(?:jeweils\s+)?(\d{1,3}|" + "|".join(_ZAHL_WORT) + r")\s+(monat|jahr)\w*|auf\s+unbestimmte\s+zeit)", text)
    m = re.search(r"(?i)\b(?:lieferbeginn|vertragsbeginn|beginn\w*|beginnt|startet|ab\s+dem|ab)\b\D{0,25}?(\d{1,2})\.(\d{1,2})\.(\d{4})", text)
    regel = f"Mindestlaufzeit {wort(n, ein)}, Kündigungsfrist {wort(fn, fein)} zum Ende der Laufzeit"
    if not m:
        return [f"Vertragsfristen (vom Programm gerechnet): {regel}; ohne Beginn kein Datum – das Ende ist der Tag vor demselben Datum {wort(n, ein)} nach dem Beginn."]
    beginn = dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    ende = _plus_monate(beginn, n * (12 if ein == "jahr" else 1)) - dt.timedelta(days=1) if ein in ("monat", "jahr") else beginn + dt.timedelta(days=(7 if ein == "woche" else 1) * n) - dt.timedelta(days=1)
    spaetestens = _vorher(ende, fn, fein)
    satz = (f"Vertragsfristen (vom Programm gerechnet): Beginn {tag(beginn)}; {regel}; die Mindestlaufzeit endet am {tag(ende)}; die Kündigung muss spätestens am {tag(spaetestens)} beim Anbieter "
            f"zugehen (Zugang zählt, nicht das Absendedatum)")
    if verl and verl.group(1):
        vn = _anzahl(verl.group(1)) or 0
        naechstes = _plus_monate(ende + dt.timedelta(days=1), vn * (12 if verl.group(2).lower() == "jahr" else 1)) - dt.timedelta(days=1)
        satz += f"; ohne Kündigung verlängert er sich um {wort(vn, verl.group(2).lower())} bis {tag(naechstes)} (Kündigung dann spätestens am {tag(_vorher(naechstes, fn, fein))})"
    elif verl:
        satz += f"; ohne Kündigung läuft er auf unbestimmte Zeit weiter und ist dann jederzeit mit {wort(fn, fein)} kündbar"
    if dt.date.fromisoformat(heute) > spaetestens:
        satz += f"; heute ({dt.date.fromisoformat(heute).strftime('%d.%m.%Y')}) ist dieser Tag schon vorbei"
    return [satz + "."]


ARBEITSTAG_FRAGE = re.compile(r"(?i)\b(?:pause\w*|arbeitszeit\w*|arbeitstag\w*|gearbeitet|überstund\w*|ueberstund\w*|ruhezeit\w*|höchstarbeitszeit\w*)\b")
_UHRZEIT = r"\d{1,2}[:.]\d{2}|\d{1,2}\s*Uhr"
_BEREICH = re.compile(r"(?i)\b(" + _UHRZEIT + r")(?:\s*Uhr)?\s*(?:bis|–|-)\s*(" + _UHRZEIT + r")(?:\s*Uhr)?")
_PAUSE_MIN = re.compile(r"(?i)(\d{1,3})\s*(?:min\w*)\s*(?:pause|unterbrechung)|(?:pause|unterbrechung)\w*\W{0,20}?(?:(?:war|ist|waren|hat|hatte|betrug|beträgt|dauerte|lag\s+bei|nur|etwa|genau)\W{0,5}){0,2}(\d{1,3})\s*min")
_KEINE_PAUSE = re.compile(r"(?i)\b(?:keine|ohne|nie|nicht)\b\W+(?:\w+\W+){0,2}?pause|\bpause\w*\s+(?:gab\s+es\s+)?(?:nicht|keine|ausgefallen|entfiel)\b|\bhatte\s+keine\s+pause")


def _uhr(t: str) -> int | None:
    t = t.strip().lower().replace("uhr", "").strip()
    return _minuten(t if re.search(r"[:.]", t) else t + ":00")


def arbeitstag(text: str, land: str = "") -> list[str]:
    """One working day told in words ("habe gestern von 08:00 bis 18:30 gearbeitet", then "Die feste Pause war von 12:00 bis 12:45" or "Es gab keine Pause"): the working time, the break the law requires
    and the daily maximum, worked out by the program like a time sheet (kontrast pairs 02A and 02B, 18.12.2026: the answer named the rule but did not calculate 10,5 hours against the 10 hours). A pause stated
    as a time range or in minutes, or stated as missing, counts; no word on the break: not testable, the person is asked. Only a range near a word of work counts as the working time."""
    from . import angaben as AN

    arbeit, pause = None, None
    offen: list[int] = []  # Bereiche ohne Arbeits- oder Pausenwort im Satz („Ich war heute von 07:45 bis 15:30 im Büro, mit 40 Minuten Pause. Wie viele Minuten habe ich gearbeitet?“)
    for m in _BEREICH.finditer(text):
        a, e = _uhr(m.group(1)), _uhr(m.group(2))
        if a is None or e is None:
            continue
        anfang = max(text.rfind(".", 0, m.start()), text.rfind("\n", 0, m.start()), text.rfind("!", 0, m.start()), text.rfind("?", 0, m.start())) + 1
        satz = text[anfang:m.end()] + re.split(r"[.!?\n]", text[m.end():], 1)[0]  # the sentence of the range
        satz = _PAUSE_MIN.sub(lambda x: " " * len(x.group(0)), satz)  # „mit 40 Minuten Pause“ nennt die Pause in Minuten: das Wort macht den Zeitbereich nicht zur Pause
        von, bis = m.start() - anfang, m.end() - anfang

        def abstand(muster: str) -> int | None:  # distance of the nearest word to the range: "von 08:15 bis 16:45 gearbeitet, mit 30 Minuten Pause" is working time, the break is only stated in minutes
            return min((max(w.start() - bis, von - w.end(), 0) for w in re.finditer(muster, satz, re.I)), default=None)

        d_pause, d_arbeit = abstand(r"pause|unterbrechung"), abstand(r"arbeit|dienst|schicht")
        if d_pause is not None and (d_arbeit is None or d_pause < d_arbeit):
            pause = e - a + (1440 if e < a else 0)
        elif d_arbeit is not None:
            arbeit = e - a + (1440 if e < a else 0)
        else:
            offen.append(e - a + (1440 if e < a else 0))
    if arbeit is None and len(offen) == 1 and (_PAUSE_MIN.search(text) or _KEINE_PAUSE.search(text)) and ARBEITSTAG_FRAGE.search(text):  # genau ein Zeitbereich und eine genannte Pause: die Anwesenheit des Tages
        arbeit = offen[0]
    if arbeit is None:
        return []
    if pause is None:
        if (treffer := list(_PAUSE_MIN.finditer(text))):
            pause = int(treffer[-1].group(1) or treffer[-1].group(2))  # the last statement counts: "Korrektur: die Pause war 45 Minuten"
        elif _KEINE_PAUSE.search(text):
            pause = 0
    laender = [land] if land in AN.ARBEITSZEIT else ([x for x, n in (("DE", "deutschland"), ("AT", "österreich"), ("CH", "schweiz")) if n in text.lower()] or list(AN.ARBEITSZEIT))
    netto = arbeit - (pause or 0)
    teile = [f"Prüfung eines Arbeitstags aus den Angaben (vom Programm gerechnet): Anwesenheit {_h(arbeit)}"
             + (f", Pause {pause} Min., Arbeitszeit ohne Pause {_h(netto)} = {netto} Minuten" if pause is not None else ", Pause nicht genannt (nicht prüfbar, nachfragen; ohne Pause wären es " + _h(arbeit) + ")")]
    for x in laender:
        regel = AN.ARBEITSZEIT[x]
        ort = f"{x}: " if len(laender) > 1 else ""
        noetig = AN.mindestpause(x, netto)
        if pause is not None:
            teile.append(f"{ort}nötige Pause bei {_h(netto)} Arbeit mindestens {noetig} Min. ({regel['pause_gesetz']}), vorhanden {pause} Min.: " + ("reicht" if pause >= noetig else "reicht nicht"))
        if regel["tag_max"]:
            if netto > regel["tag_max"]:
                teile.append(f"{ort}über der Tageshöchstarbeitszeit von {_h(regel['tag_max'])} ({regel['tag_gesetz']}); was darüber liegt, gleicht kein anderer, kürzerer Tag aus")
            elif x == "DE" and netto > 480:
                teile.append(f"{ort}über 8 Stunden ist nur zulässig, wenn im Durchschnitt von sechs Kalendermonaten oder 24 Wochen 8 Stunden werktäglich nicht überschritten werden (Ausgleich, § 3 ArbZG)")
    return [" ".join(teile) + "."]


def fristfrage(anfrage: str, unterlagen: str) -> bool:
    """Fragt die Person nach Laufzeit oder Kündigung, oder nach einem Termin zu einem Vertrag?"""
    return bool(_VERTRAGSFRAGE.search(anfrage) or (TERMIN_FRAGE.search(anfrage) and _VERTRAGSFRAGE.search(unterlagen)))


def befunde(anfrage: str, pool: str, heute: str, land: str = "", gespraech: str = "") -> list[str]:
    """What the program checks for this request: the counters, working times and votes of the documents when the person asks for a check, the contract dates when the person asks about terms or
    notice. `land` is the legal space of the request or the person (DE, AT, CH), else the working time rules of all three are given."""
    out: list[str] = []
    if PRUEF_FRAGE.search(anfrage):
        for titel, text in dokumente(pool):
            text, geaendert = korrigiere_tabelle(text, gespraech + "\n" + anfrage)  # what the person corrected (Zeile 4 belongs to vehicle B) counts in the check
            if geaendert:
                out.append(f"Korrektur der Person berücksichtigt in {titel}: {'; '.join(geaendert)}.")
            out += zaehlerstaende(titel, text) + arbeitszeiten(titel, text, land) + rechnung(titel, text) + zeitraeume(titel, text) + abstimmungen(titel, text) + aufgaben(titel, text)
    elif AUFGABEN_FRAGE.search(anfrage):
        for titel, text in dokumente(pool):
            out += aufgaben(titel, text)
    if ARBEITSTAG_FRAGE.search(gespraech + "\n" + anfrage) and (tag := arbeitstag(gespraech + "\n" + anfrage, land)):  # a follow-up about the same day ("Schreib der Personalabteilung ...") belongs to it
        out += tag
    out += ratenplan(anfrage, heute)
    person, nachricht = _mitgeschickt(anfrage)
    if [e["id"] for e in A.rechtseintraege(anfrage, land)] == ["at-kuendigung-arbeit"]:
        out += T.ende_nach_oesterreichischem_recht(person, heute)
    if nachricht:  # „Bis wann müssen wir zahlen?“ zu einer mitgeschickten Rechnung oder Nachricht
        out += T.zeilen(person, nachricht, heute)
    if _VERTRAGSFRAGE.search(anfrage) or (TERMIN_FRAGE.search(anfrage) and _VERTRAGSFRAGE.search(gespraech + "\n" + pool)):  # a date question about a contract the material or the conversation names
        try:
            frueher = gespraech
            if _ENDE_EINES_VERTRAGS.search(_VON_BIS.sub("", _daten_in_ziffern(anfrage))):  # „Ich habe mich vertan, er läuft bis zum …“: Das neue Ende gilt, das alte aus dem Gespräch nicht mehr
                frueher = _ENDE_EINES_VERTRAGS.sub(" ", _VON_BIS.sub("", _daten_in_ziffern(gespraech)))
            out += vertragsfristen(frueher + "\n" + anfrage + "\n" + pool, heute)
        except ValueError:  # ein Datum, das es nicht gibt (31. November): Dann rechnet das Programm nichts
            pass  # an end date the person named before counts (kontrast pair 12B)
    return out
