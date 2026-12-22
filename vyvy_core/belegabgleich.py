"""Belegabgleich: zwei bis fünf Dateien (PDF, E-Rechnung, Word, Excel) Angabe für Angabe nebeneinander, ohne Sprachmodell. Der Dienst reicht das Ergebnis unverändert an die Seite weiter.

Ein Urteil ist eines von vier: gleich, abweichend, nur in einer Datei gefunden, nicht eindeutig. Grundsätze:
  - Was nicht eindeutig gelesen wurde, bleibt offen und ist nie „gleich“ oder „abweichend“: mehrere Beträge zur selben Bezeichnung, Netto, Steuer und Brutto, die nicht aufgehen, eine fehlende Währung.
  - Aus einem Scan gelesene Werte gelten erst als abweichend, wenn eine Rechenprobe oder Prüfziffer sie bestätigt; ein Lesefehler soll nie als Unterschied der Belege erscheinen.
  - Jede Art von Nummer und Datum ist eine eigene Angabe: eine Angebotsnummer wird nie gegen eine Rechnungsnummer gehalten.
  - Beträge sind Decimal, ohne Toleranz; verschiedene Währungen werden nie verrechnet. Es wird festgestellt, nicht bewertet.
  - Die Faktenkarte derselben Datei steht im Gespräch direkt daneben. Nennt sie etwas anderes, bleibt die Angabe offen: das Programm widerspricht sich nicht.
Die Bezeichnungen der Beträge kommen aus invoice_fields, die E-Rechnung aus einvoice und rechnungsdetails, Text und Texterkennung aus buerodatei. Anders als doc_compare (tools.py), das Sätze zweier Fassungen vergleicht, geht es hier um Felder.
Gespeichert wird nichts.
"""

from __future__ import annotations

import datetime as dt
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from itertools import combinations
from pathlib import Path

from . import buerodatei as B
from . import bueroweg, dach_ids, einvoice, faktenkarte
from . import geschuetzt as G
from . import invoice_fields as I
from . import rechnungsdetails as RD
from . import tools as T

URTEILE = GLEICH, ABWEICHEND, NUR_EINE, OFFEN = ("gleich", "abweichend", "nur in einer Datei gefunden", "nicht eindeutig")
MIN_DATEIEN, MAX_DATEIEN = 2, 5
MAX_POSITIONSZEILEN = 50
_GELD = ("Netto", "Umsatzsteuer", "Brutto")
_MENGEN = ("IBAN", "USt-IdNr.")  # eine Datei darf mehrere nennen (zwei Konten, Verkäufer und Käufer)


@dataclass(frozen=True)
class Fund:
    """Was eine Datei zu einer Angabe nennt."""

    zeige: str
    wert: object = None  # vergleichbar; None: nicht eindeutig gelesen, `grund` sagt warum
    grund: str = ""
    bestaetigt: bool = True  # False: aus einem Scan gelesen, ohne Rechenprobe oder Prüfziffer


@dataclass(frozen=True)
class Position:
    name: str
    menge: Decimal
    preis: Decimal
    gesamt: Decimal | None
    waehrung: str | None


@dataclass
class Beleg:
    name: str
    art: str
    sorte: str = ""  # Rechnung, Angebot, …; leer, wenn der Text es nicht klar sagt
    angaben: dict[str, Fund] = field(default_factory=dict)
    positionen: list[Position] | None = None
    hinweise: list[str] = field(default_factory=list)


def _mehrere(werte: list[str]) -> str:
    werte = list(dict.fromkeys(werte))
    return " / ".join(werte[:3]) + (" / …" if len(werte) > 3 else "")


def _geld(betrag: Decimal, waehrung: str | None) -> str:
    return G.zeige(betrag) + (f" {waehrung}" if waehrung else "")


def _zahl(x: Decimal, stellen: int = 0) -> str:
    """Deutsche Schreibweise mit mindestens `stellen` Nachkommastellen, ohne zu runden."""
    ganz, _, rest = f"{x.normalize():f}".partition(".")
    rest = rest.ljust(stellen, "0")
    return f"{int(ganz):,}".replace(",", ".") + (f",{rest}" if rest else "")


def _tag(d: dt.date) -> str:
    return f"{d:%d.%m.%Y}"


# ---------------------------------------------------------------- Beträge im Text
_L, _R = r"(?<![A-Za-zÄÖÜäöüß])", r"(?![A-Za-zÄÖÜäöüß])"
_W = rf"(?:€|\$|£|{_L}(?:EUR|Euro|CHF|Franken|USD|GBP|SFr\.){_R}|{_L}Fr\.(?=\s?\d[\d' ]*\.(?:\d\d|[–-])(?![\d.]))|(?<=\d )Fr\.)"
_KUERZEL = {"€": "EUR", "EURO": "EUR", "FRANKEN": "CHF", "SFR.": "CHF", "FR.": "CHF", "$": "USD", "£": "GBP"}
_WAEHRUNG, _W_VOR, _W_NACH = re.compile(_W, re.I), re.compile(rf"({_W})\s?-?$", re.I), re.compile(rf"-?\s?({_W})", re.I)
_ZAHL = re.compile(r"(?<![\d.,'])(?:(?:\d{1,3}(?:[.' ]\d{3}){1,4}|\d{1,12}),(?:\d\d|[–—-]{1,2})|(?:\d{1,3}(?:[,' ]\d{3}){1,4}|\d{1,12})\.(?:\d\d|[–—-]{1,2})|\d{1,3}(?:[.' ]\d{3}){1,4}|\d{1,12})(?!\d|[.,']\d)")
_KEIN_GELD = re.compile(r"\s?(?:%|(?:kg|g|t|m|m²|m³|qm|cm|mm|km|l|h|Std|Stk|Stck|Stück|St|Tagen?|Monaten?|Jahren?|Uhr)\b)", re.I)
_PROZENT = r"(\d{1,2}(?:[.,]\d{1,2})?)\s?%"
_UST = rf"(?:{I.VAT_LABELS}|m\.\s?w\.\s?st\.?)"
_ZUSATZ = (r"(?:(?P<mit>(?:inkl|incl|einschl|enth)[a-zäöü]*)|(?P<dazu>zzgl|zuzügl[a-zäöü]*|plus|\+)|(?P<ohne>exkl[a-z]*|excl[a-z]*|ohne))\.?\s?(?:(?:der|die)\s)?(?:gesetzl[a-z]*\.?\s|ges\.\s?)?"
           rf"(?:\d{{1,2}}(?:[.,]\d{{1,2}})?\s?%\s?)?{_UST}")
_MARKE = re.compile(rf"{_L}(?:(?P<zusatz>{_ZUSATZ})|(?P<Netto>{I.NET_LABELS}|(?:gesamt|rechnungs)?netto(?:gesamt|rechnungs|waren)?(?:betrag|summe|wert|preis)?)|"
                    rf"(?P<Umsatzsteuer>(?:{_UST}|steuer(?:betrag)?|(?:umsatz|mehrwert)steuerbetrag)(?!\.?\s?-?\s?(?:id|nr|nummer|satz)))|"
                    rf"(?P<Brutto>{I.GROSS_LABELS}|(?:gesamt|rechnungs|end)?brutto(?:gesamt|rechnungs|end)?(?:betrag|summe|preis|wert)?|rechnungsgesamtbetrag)|"
                    rf"(?P<Summe>(?:angebots|auftrags|bestell)(?:summe|wert|preis)|gesamt(?:preis)?|subtotal)){_R}", re.I)
_SATZWORT = re.compile(rf"(?i)(?:{_UST}|(?:umsatz|mehrwert)?steuer)?-?\s?satz{_R}")
_SCHWACH = re.compile(r"(?i)total|summe|betrag|gesamt\W*(?:eur|€)")
_NETTO_IM_TEXT = re.compile(r"(?i)zzgl|zuzügl|exkl|\bnetto(?!-?gewicht)")
_LANGE_ZEILE = re.compile(r"(.{2000}\S{0,200})\s?")


_FREMD = r"[^\w\s.,:;()/%×*x+=<>|\[\]\"€$£–—-]"
_BRUCHSTUECK_VOR, _BRUCHSTUECK_NACH = re.compile(rf"\d{_FREMD}$"), re.compile(rf"{_FREMD}\d")  # Teile einer Zahl, deren Tausenderzeichen unlesbar ist: „1�000,00“ ist weder 1 noch null


@dataclass(frozen=True)
class _Kandidat:
    betrag: Decimal
    waehrung: str | None
    fest: bool  # Bezeichnung und Schreibweise lassen nur diese Lesart zu; sonst zählt der Betrag erst mit der Rechenprobe
    rechenbar: bool = True  # False: das Vorzeichen ist unklar
    satz: Decimal | None = None
    genau: bool = False  # „brutto“, „netto“ oder „inkl. MwSt.“ steht dabei, nicht nur „Gesamtbetrag“


@dataclass
class _Marke:
    start: int
    ende: int
    art: str  # Netto, Umsatzsteuer, Brutto oder mit, dazu, ohne („inkl. 19 % MwSt.“)
    fest: bool
    allgemein: bool  # „Gesamtbetrag“, „Summe“: kann neben „netto“ oder „MwSt.“ auch diese Bedeutung haben


def _iso(kuerzel: str) -> str:
    return _KUERZEL.get(kuerzel.upper(), kuerzel.upper())


def _marken(zeile: str) -> list[_Marke]:
    aus: list[_Marke] = []
    for m in _MARKE.finditer(zeile):
        if m.group("zusatz"):
            aus.append(_Marke(m.start(), m.end(), next(a for a in ("mit", "dazu", "ohne") if m.group(a)), True, False))
            continue
        wort = m.group().lower()
        art = next(a for a in (*_GELD, "Summe") if m.group(a))
        allgemein = art == "Summe" or (art == "Brutto" and "brutto" not in wort)
        fest = "preis" not in wort and (art == "Umsatzsteuer" or "netto" in wort or (art == "Brutto" and not _SCHWACH.fullmatch(wort)))  # „Nettopreis“ ist oft der Preis je Stück
        neu = _Marke(m.start(), m.end(), "Brutto" if art == "Summe" else art, fest, allgemein)
        alt = aus[-1] if aus else None
        if alt and alt.art in _GELD and (alt.allgemein or neu.allgemein) and re.fullmatch(r"\.?\s?-?\s?", zeile[alt.ende:neu.start]):  # „Gesamtbetrag netto“, „MwSt.-Betrag“: das genauere Wort bestimmt die Art
            genau = neu if alt.allgemein and not neu.allgemein else alt
            aus[-1] = _Marke(alt.start, neu.ende, genau.art, alt.fest or neu.fest, alt.allgemein and neu.allgemein)
        else:
            aus.append(neu)
    return aus


def _betraege_der_zeile(zeile: str, ganze: str | None) -> list[tuple[int, int, _Kandidat]]:
    """Alle Geldbeträge der Zeile mit Stelle; `ganze` ist die Währung des Dokuments, wenn es nur eine nennt."""
    zahlen = list(_ZAHL.finditer(zeile))
    if not zahlen:
        return []
    zeichen = list(_WAEHRUNG.finditer(zeile))
    genannt = {_iso(z.group()) for z in zeichen}
    vorn = bool(zeichen) and zeichen[0].start() < zahlen[0].start()
    aus = []
    for m in zahlen:
        vor, nach = zeile[max(0, m.start() - 16):m.start()], zeile[m.end():m.end() + 16]
        wv, wn = _W_VOR.search(vor), _W_NACH.match(nach)
        if _KEIN_GELD.match(nach) or not (wv or wn or re.search(r"[.,](?:\d\d|[–—-]{1,2})$", m.group())):
            continue
        betrag = T.parse_amount(m.group())
        if betrag is None or re.match(r"0\d", m.group()) or _BRUCHSTUECK_VOR.search(vor) or _BRUCHSTUECK_NACH.match(nach):
            continue
        direkt = wv if wv and (vorn or not wn) else wn
        waehrung = _iso(direkt.group(1)) if direkt else next(iter(genannt)) if len(genannt) == 1 else ganze if not genannt else None
        minus = re.search(r"(?<!\w)[-–—](\s?)$", vor[:wv.start()] if wv else vor)
        rest = nach[wn.end():] if wn else nach
        unklar = bool(minus and minus.group(1)) or re.match(r"\s[-–—](?=\s*$|\s+[€A-Z])", rest) is not None or (vor[: wv.start()] if wv else vor).rstrip().endswith("(") and re.match(r"\s?\)", rest) is not None  # „Brutto – 1.190,00“, „1.190,00 -“, „(1.190,00)“: Gedankenstrich, Minus oder Klammer der Buchhaltung
        if not unklar and (minus or re.match(r"-(?![\w-])", nach)):
            betrag = -betrag
        aus.append((m.start(), m.end() + (wn.end() if wn else 0), _Kandidat(betrag, waehrung, " " not in m.group() and not unklar, not unklar)))
    return aus


def _aus_zeile(zeile: str, ganze: str | None) -> list[tuple[str, _Kandidat]]:
    """Die Beträge einer Zeile mit ihrer Bedeutung. Ein Betrag gehört zur Bezeichnung davor; steht am Zeilenende eine Bezeichnung hinter dem letzten Betrag („1.000,00 € netto“), zur Bezeichnung dahinter."""
    zahlen = _betraege_der_zeile(zeile, ganze)
    marken = _marken(zeile) if zahlen else []
    if not marken:
        return []
    saetze = [T.parse_amount(x) for x in re.findall(_PROZENT, zeile)]
    satz = saetze[0] if len(saetze) == 1 else None

    def dahinter(ende: int) -> int | None:
        k = next((k for k, m in enumerate(marken) if m.start >= ende), None)
        return k if k is not None and re.fullmatch(r"[\s(]*", zeile[ende:marken[k].start]) else None

    aus: list[tuple[str, _Kandidat]] = []

    def nimm(art: str, k: _Kandidat, fest: bool, genau: bool = True) -> None:
        aus.append((art, replace(k, fest=k.fest and fest, satz=satz, genau=genau)))

    letzte = dahinter(zahlen[-1][1])
    hinten = letzte is not None and marken[letzte].art in _GELD and not marken[letzte].allgemein
    verbraucht: set[int] = set()
    gruppen: dict[int, list[_Kandidat]] = {}
    for start, ende, k in zahlen:
        davor = next((i for i in range(len(marken) - 1, -1, -1) if marken[i].ende <= start and i not in verbraucht), None)
        n = dahinter(ende)
        folgt = None if n is None else {"mit": "Brutto", "dazu": "Netto", "ohne": "Netto"}.get(marken[n].art) or (marken[n].art if hinten and not marken[n].allgemein else None)
        if folgt is None:
            if davor is not None:
                gruppen.setdefault(davor, []).append(k)
            continue
        if marken[n].art in _GELD:
            verbraucht.add(n)
        vorige = marken[davor] if davor is not None else None
        if vorige is None or vorige.allgemein or vorige.art in (folgt, "mit", "dazu", "ohne"):
            nimm(folgt, k, True)
        else:  # „Netto 1.000,00 € MwSt“: beide Bezeichnungen kommen in Frage
            nimm(folgt, k, False)
            nimm(vorige.art, k, False)
    for i, ks in gruppen.items():
        m = marken[i]
        if m.art in _GELD:
            if m.art == "Umsatzsteuer" and len(ks) == 2:  # „19 % MwSt. auf 1.000,00  190,00“: Bemessungsgrundlage und Steuer
                nimm(m.art, ks[1], satz is not None and B.cent(ks[0].betrag * satz / 100) == ks[1].betrag)
                continue
            for k in ks:
                nimm(m.art, k, m.fest and len({(x.betrag, x.waehrung) for x in ks}) == 1, not m.allgemein)
            continue
        vor = marken[i - 1] if i else None
        frei = vor is not None and not any(vor.ende <= s < m.start for s, _, _ in zahlen)  # „Gesamtbetrag inkl. 19 % MwSt. 1.190,00“: der Betrag gehört noch zum Wort davor
        for k in ks:
            if frei and m.art == "mit" and vor.art == "Brutto":
                nimm("Brutto", k, len(ks) == 1)
            elif frei or m.art == "ohne":
                nimm("Netto", k, False)
                nimm("Brutto" if frei and vor.art == "Brutto" else "Netto", k, False)
            elif m.art == "dazu" or any(s < m.start for s, _, _ in zahlen):
                nimm("Umsatzsteuer", k, len(ks) == 1)
            else:
                nimm("Umsatzsteuer", k, False)
                nimm("Brutto", k, False)
    return aus


def _nur_bezeichnungen(zeile: str) -> list[_Marke]:
    """Die Bezeichnungen einer Zeile, die nichts anderes enthält („Netto  USt 19 %  Brutto“), sonst nichts."""
    marken = _marken(zeile)
    if not marken or any(m.art not in _GELD for m in marken):
        return []
    rest = zeile
    for m in reversed(marken):
        rest = rest[:m.start] + rest[m.ende:]
    return marken if re.fullmatch(r"[\s:|().,-]*(?:in)?[\s:|().,-]*", _WAEHRUNG.sub("", re.sub(_PROZENT, "", _SATZWORT.sub("", rest)))) else []


def _nur_betraege(zeile: str, ganze: str | None) -> list[_Kandidat]:
    """Die Beträge einer Zeile, in der sonst höchstens ein Steuersatz steht („19 %  510,00  96,90  606,90“), sonst nichts."""
    zahlen = _betraege_der_zeile(zeile, ganze)
    rest = zeile
    for start, ende, _ in reversed(zahlen):
        rest = rest[:start] + rest[ende:]
    saetze = re.findall(_PROZENT, rest)
    satz = T.parse_amount(saetze[0]) if len(saetze) == 1 else None
    return [replace(k, satz=satz) for _, _, k in zahlen] if re.fullmatch(r"[\s|:-]*", _WAEHRUNG.sub("", re.sub(_PROZENT, "", rest))) else []


def _kandidaten(text: str) -> dict[str, list[_Kandidat]]:
    aus: dict[str, list[_Kandidat]] = {a: [] for a in _GELD}
    genannt = {_iso(m.group()) for m in _WAEHRUNG.finditer(text)}
    ganze = next(iter(genannt)) if len(genannt) == 1 else None
    zeilen = [z for z in text.splitlines() if z.strip()]
    i = 0
    while i < len(zeilen):
        marken: list[_Marke] = []
        j = i
        while j < len(zeilen) and (neu := _nur_bezeichnungen(zeilen[j])):
            marken += neu
            j += 1
        if not marken:
            for art, k in _aus_zeile(zeilen[i], ganze):
                aus[art].append(k)
            i += 1
            continue
        reihen: list[list[_Kandidat]] = []
        kopfzeilen, i = j - i, j
        while i < len(zeilen) and (neu := _nur_betraege(zeilen[i], ganze)):
            reihen.append(neu)
            i += 1
        if len(marken) == sum(map(len, reihen)):  # erst alle Bezeichnungen, dann ebenso viele Beträge: die Reihenfolge ordnet zu
            reihen = [[k for reihe in reihen for k in reihe]]
        elif kopfzeilen > 1 or len(marken) == 1 or any(len(reihe) != len(marken) for reihe in reihen):  # keine Tabelle mit einer Zeile je Steuersatz
            reihen = []
        for reihe in reihen:
            for m, k in zip(marken, reihe):  # mehr als ein Paar gilt nur mit der Rechenprobe
                aus[m.art].append(replace(k, fest=k.fest and m.fest and len(marken) == 1, genau=not m.allgemein))
    return aus


def _mit_summe_je_satz(ks: list[_Kandidat]) -> set[tuple[Decimal, str | None]]:
    """Die einzelnen Beträge und, wenn je Steuersatz genau einer dasteht, ihre Summe."""
    aus = {(k.betrag, k.waehrung) for k in ks if k.rechenbar}
    for w in {k.waehrung for k in ks}:
        je_satz: dict[Decimal, set[Decimal]] = {}
        for k in ks:
            if k.rechenbar and k.waehrung == w and k.satz is not None:
                je_satz.setdefault(k.satz, set()).add(k.betrag)
        if len(je_satz) > 1 and all(len(x) == 1 for x in je_satz.values()):
            aus.add((sum((min(x) for x in je_satz.values()), Decimal(0)), w))
    return aus


def _rechenproben(k: dict[str, list[_Kandidat]], nur_feste: bool) -> set[tuple[Decimal, Decimal, Decimal, str | None]]:
    """Alle Dreiergruppen, bei denen Netto und Steuer genau Brutto ergeben."""
    k = {a: [x for x in ks if x.fest] for a, ks in k.items()} if nur_feste else k
    netto = _mit_summe_je_satz(k["Netto"]) | {(x.betrag, x.waehrung) for x in k["Brutto"] if x.rechenbar and not x.fest}  # „Summe 1.000,00“ über der Steuerzeile ist das Netto
    steuer, brutto = _mit_summe_je_satz(k["Umsatzsteuer"]), {(x.betrag, x.waehrung) for x in k["Brutto"] if x.rechenbar}
    if max(map(len, (netto, steuer, brutto))) > 60:  # ein Kontoauszug oder eine Liste, kein Beleg
        return set()
    return {(n, s, n + s, w) for n, w in netto for s, ws in steuer if ws == w and (n + s, w) in brutto}


VORZEICHEN_UNKLAR = "das Vorzeichen ist nicht eindeutig: Forderung oder Gutschrift"


def betraege(text: str, scan: bool) -> dict[str, Fund]:
    """Netto, Umsatzsteuer und Brutto. Geht genau eine Dreiergruppe auf, gilt sie; sonst zählt nur, was für sich allein eindeutig ist."""
    kandidaten = _kandidaten(B.einheitlich(text))
    proben = _rechenproben(kandidaten, False)
    if len(proben) > 1:  # je Steuersatz eine Dreiergruppe und darunter ihre Summe: dann gilt die Summe
        gesamt = {p for p in proben if all(p[i] == sum(q[i] for q in proben if q != p) for i in range(3)) and len({q[3] for q in proben}) == 1}
        proben = gesamt or _rechenproben(kandidaten, True) or proben
    if len(proben) == 1:
        netto, steuer, brutto, w = next(iter(proben))
        return {a: Fund(_geld(b, w), (b, w)) for a, b in zip(_GELD, (netto, steuer, brutto))}
    aus: dict[str, Fund] = {}
    for art, ks in kandidaten.items():
        if not ks:
            continue
        fest = {(k.betrag, k.waehrung) for k in ks if k.fest}
        if len(fest) == 1 and not proben:
            b, w = next(iter(fest))
            aus[art] = Fund(_geld(b, w), (b, w), bestaetigt=not scan)
        else:
            grund = VORZEICHEN_UNKLAR if not all(k.rechenbar for k in ks) else "mehrere Beträge kommen in Frage" if len({(k.betrag, k.waehrung) for k in ks}) > 1 else "Bezeichnung oder Schreibweise des Betrags ist mehrdeutig"
            aus[art] = Fund(_mehrere([_geld(k.betrag, k.waehrung) for k in ks if k.fest or not fest]), grund=grund)

    def offen(grund: str, *arten: str) -> None:
        aus.update({a: Fund(aus[a].zeige, grund=grund) for a in arten})

    klar = {a: f.wert[0] for a, f in aus.items() if f.wert}
    n, s, b = (klar.get(a) for a in _GELD)
    if None not in (n, s, b):
        offen("Netto, Umsatzsteuer und Brutto gehen nicht auf", *_GELD)
    elif None not in (n, b) and abs(n) > abs(b):
        offen("Netto ist größer als Brutto", "Netto", "Brutto")
    elif s is not None and s and any(abs(s) >= abs(x) for x in (n, b) if x is not None):
        offen("die Beträge passen nicht zusammen", *klar)
    elif b is not None and "Netto" not in aus and _NETTO_IM_TEXT.search(text) and not any(k.fest and k.genau for k in kandidaten["Brutto"]):
        offen("aus dem Text geht nicht hervor, ob der Betrag netto oder brutto ist", "Brutto")
    return aus


_SAETZE = (re.compile(rf"(?<![\d.,]){_PROZENT}\s?(?:ige\w*\s)?(?:gesetzl\w*\.?\s|ges\.\s?)?{_UST}{_R}", re.I), re.compile(rf"{_L}(?:{_UST}|(?:umsatz|mehrwert)?steuer)(?:-?\s?satz)?[\s:|(.-]{{0,6}}{_PROZENT}", re.I))


def _saetze(text: str, gelesen: dict[str, Fund], scan: bool) -> dict[str, Fund]:
    """Die Steuersätze, die der Text neben der Steuer nennt. Ein einzelner Satz muss zu Netto und Steuer passen (bis 5 Cent, wegen der Rundung je Zeile), sonst fehlt vermutlich ein zweiter."""
    werte = {T.parse_amount(x) for muster in _SAETZE for x in muster.findall(text)}
    if not werte:
        return {}
    zeige = _zeige_saetze(werte)
    n, s = (gelesen[a].wert if a in gelesen else None for a in ("Netto", "Umsatzsteuer"))
    if n and s and len(werte) == 1:
        if abs(B.cent(n[0] * min(werte) / 100) - s[0]) > Decimal("0.05"):
            return {"Steuersatz": Fund(zeige, grund="Steuersatz und Steuerbetrag passen nicht zusammen")}
        scan = False
    return {"Steuersatz": Fund(zeige, frozenset(werte), bestaetigt=not scan)}


def _zeige_saetze(werte) -> str:
    return ", ".join(f"{_zahl(x)} %" for x in sorted(werte))


# ---------------------------------------------------------------- Nummern und Daten im Text
_ARTEN = {  # Angabe -> (Wort in der zusammengesetzten Bezeichnung, Wort des Belegs, Angabe des Datums)
    "Rechnungsnummer": (r"(?:schluss|abschlags|teil|anzahlungs|honorar)?rechnungs?|re\.?|honorarnoten?", r"(?:schluss|abschlags|teil|anzahlungs|honorar)?rechnung|honorarnote", "Rechnungsdatum"),
    "Gutschriftsnummer": (r"gutschrifts?", "gutschrift", "Gutschriftsdatum"),
    "Angebotsnummer": (r"angebots?", "angebot", "Angebotsdatum"),
    "Auftragsnummer": (r"auftrags?(?:bestätigungs?)?", "auftrag|auftragsbestätigung", "Auftragsdatum"),
    "Bestellnummer": (r"bestell(?:ungs?)?", "bestellung", "Bestelldatum"),
    "Lieferscheinnummer": (r"lieferscheins?", "lieferschein", "Lieferscheindatum"),
    "Kundennummer": (r"kunden|kd\.?", "", ""),
}
_LIEFERTAG = "Liefer- oder Leistungsdatum"
_DATEN = {"Rechnungsdatum": r"rechnungs-?\s?datum|ausstellungs-?datum|datum der rechnung", "Gutschriftsdatum": r"gutschrifts-?\s?datum", "Angebotsdatum": r"angebots-?\s?datum", "Auftragsdatum": r"auftrags-?\s?datum",
          "Bestelldatum": r"bestell-?\s?datum", "Lieferscheindatum": r"lieferschein-?\s?datum", _LIEFERTAG: r"(?:liefer|leistungs)-?\s?datum|liefer- (?:und|oder) leistungsdatum|geliefert|lieferung\s+am",
          "Fällig am": r"fällig(?:keit|keitsdatum)?|zahlbar|zahlungsziel|zahlung\s+bis", "Gültig bis": r"gültig\s+bis"}
_SORTEN = {"Rechnung": (r"(?:schluss|abschlags|teil|anzahlungs|honorar)?rechnung|honorarnote", "Rechnungsnummer"), "Gutschrift": ("gutschrift", "Gutschriftsnummer"), "Angebot": ("angebot|kostenvoranschlag|offerte", "Angebotsnummer"),
           "Mahnung": (r"(?:\d\.\s)?mahnung|zahlungserinnerung", ""), "Auftragsbestätigung": ("auftragsbestätigung", "Auftragsnummer"), "Bestellung": ("bestellung", "Bestellnummer"), "Lieferschein": ("lieferschein", "Lieferscheinnummer")}
_NR = r"[\s.-]{0,3}(?:nummer|nr|no)\b\.?"
_TRENNER = r"[\s:|.]{0,8}"
_TOKEN = r"((?:[A-Z]{1,5} (?=\d))?[A-Za-z0-9][A-Za-z0-9/_.-]{0,38})"
_KENNFORM = r"([A-Z]{1,6}[-/]\d[A-Za-z0-9/_.-]{0,30}|\d{4}[-/]\d{1,10}(?![\w/-]|\.\d)|(?!(?:19|20)\d\d\b)[A-Z]{0,6}\d{4,14}(?![\w/-]|\.\d))"  # ohne „Nr.“ davor nur, was wie eine Belegnummer aussieht
_DATUM = rf"(\d{{1,2}}\.\s?\d{{1,2}}\.(?:\s?\d{{4}}|\d\d)(?!\d)|\d{{4}}-\d\d-\d\d(?!\d)|\d{{1,2}}\.\s?(?:{'|'.join(I.MONTHS)})\s\d{{4}})"
_M_NUMMER = {a: [re.compile(rf"(?i:{_L}(?:{wort}){_NR}){_TRENNER}{_TOKEN}"), *([re.compile(rf"(?i:{_L}(?:{beleg})\s(?:nr\.?\s)?){_KENNFORM}")] if beleg else [])] for a, (wort, beleg, _) in _ARTEN.items()}
_M_DATUM = {a: [re.compile(rf"(?i){_L}(?:{wort}){_TRENNER}(?:(?:am|bis|zum|spätestens|den)\s){{0,3}}{_DATUM}")] for a, wort in _DATEN.items()}
for _wort, _beleg, _angabe in _ARTEN.values():
    if _angabe:
        _M_DATUM[_angabe].append(re.compile(rf"(?i){_L}(?:{_beleg})(?:{_NR})?{_TRENNER}(?:(?=\S{{0,38}}\d)[A-Z0-9][A-Z0-9/_.-]{{0,38}}\s)?vom\s{_DATUM}"))
_M_NUR_DATUM = re.compile(rf"(?i)(?<![A-Za-zÄÖÜäöüß-])(?:beleg-?)?datum{_TRENNER}{_DATUM}")
_M_BELEGNUMMER = re.compile(rf"(?i:{_L}beleg{_NR}){_TRENNER}{_TOKEN}")
_BEZEICHNER = re.compile(rf"(?i){_L}(?:(?:{'|'.join(w for w, _, _ in _ARTEN.values())}){_NR}|{'|'.join(_DATEN.values())}|datum){_R}\s*:?\s*")


def _tag_aus(roh: str) -> dt.date | None:
    if m := re.fullmatch(r"(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{2,4})", roh):
        t, mo, j = map(int, m.groups())
    elif m := re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", roh):
        j, mo, t = map(int, m.groups())
    else:
        m = re.fullmatch(r"(\d{1,2})\.\s?(\S+)\s(\d{4})", roh)
        t, mo, j = int(m.group(1)), I.MONTHS[m.group(2).lower()], int(m.group(3))
    try:
        return dt.date(j + 2000 if j < 100 else j, mo, t)
    except ValueError:
        return None


def _verbunden(text: str) -> list[str]:
    """Die Zeilen; steht eine Bezeichnung allein und ihr Wert in der nächsten, sind beide eine Zeile, ebenso eine Kopfzeile mit mehreren Bezeichnungen und genauso vielen Werten darunter. Mehrere
    Bezeichnungen untereinander (getrennt ausgelesene Spalten) werden nicht zugeordnet."""
    zeilen = [z.strip() for z in text.splitlines() if z.strip()]

    def allein(z: str) -> bool:
        return bool(_BEZEICHNER.fullmatch(z)) or (z.endswith(":") and not re.search(r"\d", z))

    aus, i = [], 0
    while i < len(zeilen):
        z = zeilen[i]
        kopf = _BEZEICHNER.findall(z)
        werte = [w for w in zeilen[i + 1].split() if w != "|"] if len(kopf) > 1 and i + 1 < len(zeilen) and re.fullmatch(r"[\s|]*", _BEZEICHNER.sub("", z)) else []
        if werte and len(werte) == len(kopf) and all(re.search(r"\d", w) for w in werte):
            aus += [f"{k.strip()} {w}" for k, w in zip(kopf, werte)]
            i += 2
        elif allein(z) and i + 1 < len(zeilen) and re.search(r"\d", zeilen[i + 1]) and ":" not in zeilen[i + 1] and not (i and allein(zeilen[i - 1])):
            aus.append(z + " " + zeilen[i + 1])
            i += 2
        else:
            aus.append(z)
            i += 1
    return aus


def _sorte(zeilen: list[str]) -> str:
    """Rechnung, Angebot, …: das Wort, mit dem eine der ersten Zeilen beginnt; bei mehreren zählt nur eine Zeile, die sonst höchstens die Nummer trägt."""
    anfang = {s: [z for z in zeilen[:30] if re.match(rf"(?i)\W*(?:{wort}){_R}", z)] for s, (wort, _) in _SORTEN.items()}
    treffer = [s for s, zs in anfang.items() if zs]
    if len(treffer) > 1:
        treffer = [s for s in treffer if any(re.fullmatch(rf"(?i)\W*(?:{_SORTEN[s][0]})(?:\s?(?:nr\.?|nummer)?[\s:]*[A-Z0-9/_.-]*\d[A-Z0-9/_.-]*)?", z) for z in anfang[s])]
    return treffer[0] if len(treffer) == 1 else ""


def _nummern_und_daten(text: str, scan: bool) -> dict[str, Fund]:
    zeilen = _verbunden(text)
    aus: dict[str, Fund] = {}
    sorte = _sorte(zeilen)
    nummer = _SORTEN[sorte][1] if sorte else ""
    for angabe, muster in _M_NUMMER.items():
        if angabe == nummer and not any(p.search(z) for p in muster for z in zeilen):  # „Beleg-Nr.“ und „Datum“ meinen den Beleg selbst
            muster = [_M_BELEGNUMMER]
        werte, offen = [], []
        for z in zeilen:
            for m in (m for p in muster for m in p.finditer(z)):
                nr = m.group(1).rstrip("./_-")
                if not re.search(r"\d", nr) or re.fullmatch(r"\d{1,2}\.\d{1,2}(?:\.\d{2,4})?", nr):
                    continue
                if rest := re.match(r" \d{2,4}\b(?![.,/-]?\d)", z[m.end(1):]):  # „47 11“: ein zerteilter Wert wird nicht zusammengesetzt
                    offen.append(nr + rest.group())
                else:
                    werte.append(nr)
        if offen:
            aus[angabe] = Fund(_mehrere(werte + offen), grund="die Nummer ist nicht zusammenhängend lesbar")
        elif werte:
            eine = len({_nummernform(w) for w in werte}) == 1
            aus[angabe] = Fund(_mehrere(werte), _nummernform(werte[0]) if eine else None, "" if eine else "mehrere Nummern gefunden", not scan)
    fuer_sorte = _ARTEN[nummer][2] if nummer else ""
    for angabe, muster in _M_DATUM.items():
        treffer = [(m, z) for p in muster for z in zeilen for m in p.finditer(z)]
        if not treffer and angabe == fuer_sorte:
            treffer = [(m, z) for z in zeilen for m in _M_NUR_DATUM.finditer(z)]
        if not treffer:
            continue
        tage, offen = set(), []
        for m, z in treffer:
            tag = _tag_aus(m.group(1))
            if angabe == "Fällig am" and "skonto" in z.lower():  # die Frist für den Abzug ist nicht die Fälligkeit
                offen.append(m.group(1))
            elif bis := re.match(r"\s?(?:-|–|bis(?: zum)?)\s?\d[\d.]*", z[m.end(1):]):
                offen.append(m.group(1) + bis.group())
            elif tag is None:
                offen.append(m.group(1))
            else:
                tage.add(tag)
        zeige = _mehrere([_tag(t) for t in sorted(tage)] + offen)
        aus[angabe] = Fund(zeige, next(iter(tage)), bestaetigt=not scan) if len(tage) == 1 and not offen else Fund(zeige, grund="mehrere Daten gefunden" if not offen else "kein eindeutiger einzelner Tag")
    return aus


def _nummernform(nr: str) -> str:
    return re.sub(r"\s", "", nr).upper()


# ---------------------------------------------------------------- IBAN und Umsatzsteuer-Nummern im Text
_M_IBAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d\d(?: ?[0-9A-Z]){10,36}")
_M_UST_ID = re.compile(r"(?<![A-Za-z0-9])(?:DE ?(?:\d{9}(?!\d)|\d{3} \d{3} \d{3}(?! ?\d))|ATU ?\d{8}(?!\d)|CHE[- ]?\d{3}[. ]?\d{3}[. ]?\d{3}(?!\d))")


def _iban_form(iban: str) -> str:
    return re.sub(r"(.{4})(?=.)", r"\1 ", iban)


def _kennungen(text: str, scan: bool) -> tuple[dict[str, Fund], list[str]]:
    ibans: dict[str, bool] = {}
    for m in _M_IBAN.finditer(text):
        s = ""
        teile = m.group().split(" ")
        for teil in teile:  # dahinter kann ohne Trennung ein weiteres Wort stehen („… 3201 BIC …“)
            s += teil
            if dach_ids.iban_valid(s):
                ibans[s] = True
                break
        else:
            laenge = dach_ids.IBAN_LENGTH.get(s[:2])
            if laenge and len(s) >= laenge and not _M_UST_ID.fullmatch(teile[0]) and re.fullmatch(r"\d+", s[2:laenge] if s[:2] in ("DE", "AT") else "0"):
                ibans.setdefault(s[:laenge], False)
    uids = {u: bool(dach_ids.vat_id_valid(u)) for u in (re.sub(r"[^A-Z0-9]", "", m.group()) for m in _M_UST_ID.finditer(text))}
    funde, hinweise = {}, []
    for angabe, gefunden, form in (("IBAN", ibans, _iban_form), ("USt-IdNr.", uids, str)):
        if not gefunden:
            continue
        zeige, schlecht = ", ".join(map(form, gefunden)), [form(x) for x, gut in gefunden.items() if not gut]
        if schlecht and scan:
            funde[angabe] = Fund(zeige, grund="die Prüfziffer stimmt nicht, vermutlich im Scan falsch erkannt")
            continue
        funde[angabe] = Fund(zeige, frozenset(gefunden))
        hinweise += [f"Die Prüfziffer der {angabe} {x} stimmt nicht." for x in schlecht]
    return funde, hinweise


def aus_text(text: str, scan: bool) -> tuple[dict[str, Fund], str, list[str]]:
    """Alle Angaben, die sich aus Fließtext lesen lassen, dazu die Sorte des Belegs und Hinweise."""
    text = _LANGE_ZEILE.sub(r"\1\n", text.translate({0xA0: " ", 0x202F: " ", 0x2009: " ", 0x2019: "'", 0x2212: "-"}))
    gelesen = betraege(text, scan)
    kennungen, hinweise = _kennungen(text, scan)
    return {**_nummern_und_daten(text, scan), **gelesen, **_saetze(text, gelesen, scan), **kennungen}, _sorte(_verbunden(text)), hinweise


# ---------------------------------------------------------------- E-Rechnung
_HANDEL, _ZEILE = "ApplicableHeaderTrade", "IncludedSupplyChainTradeLineItem"
_XML = {  # was einvoice und rechnungsdetails nicht lesen: der erste Name steht irgendwo im Dokument, die übrigen direkt darunter
    "CII": {"iban": ["PayeePartyCreditorFinancialAccount/IBANID"], "ust": ["SpecifiedTaxRegistration/ID"], "Kundennummer": ["BuyerTradeParty/ID"],
            "Bestellnummer": [f"{_HANDEL}Agreement/BuyerOrderReferencedDocument/IssuerAssignedID"], "Auftragsnummer": [f"{_HANDEL}Agreement/SellerOrderReferencedDocument/IssuerAssignedID"],
            "Lieferscheinnummer": [f"{_HANDEL}Delivery/DespatchAdviceReferencedDocument/IssuerAssignedID", f"{_HANDEL}Delivery/DeliveryNoteReferencedDocument/IssuerAssignedID"],
            "zeile": [_ZEILE], "name": "SpecifiedTradeProduct/Name", "menge": "SpecifiedLineTradeDelivery/BilledQuantity", "preis": "SpecifiedLineTradeAgreement/NetPriceProductTradePrice/ChargeAmount",
            "je": "SpecifiedLineTradeAgreement/NetPriceProductTradePrice/BasisQuantity", "gesamt": "SpecifiedLineTradeSettlement/SpecifiedTradeSettlementLineMonetarySummation/LineTotalAmount"},
    "UBL": {"iban": ["PayeeFinancialAccount/ID"], "ust": ["PartyTaxScheme/CompanyID"], "Kundennummer": ["AccountingCustomerParty/Party/PartyIdentification/ID"], "Bestellnummer": ["OrderReference/ID"],
            "Auftragsnummer": ["OrderReference/SalesOrderID"], "Lieferscheinnummer": ["DespatchDocumentReference/ID"],
            "zeile": ["InvoiceLine", "CreditNoteLine"], "name": "Item/Name", "menge": "InvoicedQuantity|CreditedQuantity", "preis": "Price/PriceAmount", "je": "Price/BaseQuantity", "gesamt": "LineExtensionAmount"},
    "ebInterface": {"iban": ["BeneficiaryAccount/IBAN"], "ust": ["VATIdentificationNumber"], "Kundennummer": ["InvoiceRecipient/BillersInvoiceRecipientID"], "Bestellnummer": ["InvoiceRecipient/OrderReference/OrderID"],
                    "zeile": ["ListLineItem"], "name": "Description", "menge": "Quantity", "preis": "UnitPrice", "je": "", "gesamt": "LineItemAmount"},
}


def _darunter(e: ET.Element, pfad: str) -> list[ET.Element]:
    es = [e]
    for name in filter(None, pfad.split("/")):
        es = [c for x in es for c in x if c.tag.rsplit("}", 1)[-1] == name]
    return es if pfad else []


def _finde(wurzel: ET.Element, pfade: list[str]) -> list[ET.Element]:
    aus = []
    for erster, _, rest in (p.partition("/") for p in pfade):
        for e in wurzel.iter():
            if e.tag.rsplit("}", 1)[-1] == erster:
                aus += _darunter(e, rest) if rest else [e]
    return [e for e in aus if e.text and e.text.strip() or len(e)]


def _dezimal(e: ET.Element | None) -> Decimal | None:
    try:
        return Decimal((e.text or "").strip()) if e is not None else None
    except InvalidOperation:
        return None


def _positionen_xml(inv: einvoice.Invoice) -> list[Position] | None:
    p, aus = _XML[inv.syntax], []
    for z in _finde(inv.wurzel, p["zeile"]):
        erste = {k: next((e for pfad in p[k].split("|") for e in _darunter(z, pfad)), None) for k in ("name", "menge", "preis", "je", "gesamt")}
        menge, preis, je = _dezimal(erste["menge"]), _dezimal(erste["preis"]), _dezimal(erste["je"]) or Decimal(1)
        if erste["name"] is None or not erste["name"].text or menge is None or preis is None:
            return None
        aus.append(Position(erste["name"].text.strip(), menge, preis / je, _dezimal(erste["gesamt"]), inv.currency))
    return aus or None


def _eindeutig(werte: list[str]) -> Fund | None:
    werte = list(dict.fromkeys(werte))
    return None if not werte else Fund(werte[0], _nummernform(werte[0])) if len(werte) == 1 else Fund(_mehrere(werte), grund="mehrere Angaben gefunden")


def _tagesfund(tage: list[dt.date], grund: str) -> Fund | None:
    return None if not tage else Fund(_tag(tage[0]), tage[0]) if len(tage) == 1 else Fund(_mehrere([_tag(t) for t in tage]), grund=grund)


def _rechnungsdaten(name: str, inv: einvoice.Invoice, eingebettet: bool) -> Beleg:
    """Eine E-Rechnung als Beleg, aus der XML-Datei oder aus den Daten in einer PDF."""
    p, d = _XML[inv.syntax], RD.lies(inv, eingebettet)
    b = Beleg(name, "PDF" if eingebettet else "E-Rechnung", "Gutschrift" if d.art == "381" else "Rechnung", positionen=_positionen_xml(inv))
    tag = _tag_aus(inv.issue_date) if inv.issue_date else None
    aus: dict[str, Fund | None] = {f"{b.sorte}snummer": _eindeutig([inv.number] if inv.number else []), f"{b.sorte}sdatum": _tagesfund([tag] if tag else [], "")}
    for angabe, betrag in zip(_GELD, (inv.net, d.steuer, inv.gross)):
        aus[angabe] = Fund(_geld(betrag, inv.currency), (betrag, inv.currency)) if betrag is not None else None
    if saetze := {z.satz for z in d.zeilen if z.satz is not None}:
        aus["Steuersatz"] = Fund(_zeige_saetze(saetze), frozenset(saetze))
    aus[_LIEFERTAG], aus["Fällig am"] = _tagesfund(d.leistung, "ein Zeitraum, kein einzelner Tag"), _tagesfund(d.faellig, "mehrere Tage genannt")
    for angabe in _ARTEN:
        if angabe in p:
            aus[angabe] = _eindeutig([e.text.strip() for e in _finde(inv.wurzel, p[angabe]) if e.text and not e.get("schemeID")])
    ibans = list(dict.fromkeys(re.sub(r"\s", "", e.text).upper() for e in _finde(inv.wurzel, p["iban"]) if e.text))
    uids = list(dict.fromkeys(re.sub(r"[^A-Z0-9]|MWST|TVA|IVA", "", e.text.upper()) for e in _finde(inv.wurzel, p["ust"]) if e.text and re.match(r"\s*[A-Za-z]{2}", e.text)))  # „12/345/67890“ ist eine Steuernummer
    aus["IBAN"], aus["USt-IdNr."] = Fund(", ".join(map(_iban_form, ibans)), frozenset(ibans)) if ibans else None, Fund(", ".join(uids), frozenset(uids)) if uids else None
    b.angaben = {a: f for a, f in aus.items() if f is not None}
    if None not in (inv.net, d.steuer, inv.gross) and inv.net + d.steuer != inv.gross and not d.weitere_steuer:
        b.hinweise.append("Netto und Umsatzsteuer ergeben nicht den angegebenen Bruttobetrag.")
    return b


# ---------------------------------------------------------------- die vier Formate
def _lies_xml(pfad: Path) -> Beleg:
    b = _rechnungsdaten(pfad.name, einvoice.parse(pfad.read_bytes(), erweitert=True), False)  # parse lehnt DOCTYPE, ENTITY und Fremdes ab
    if not b.angaben:
        raise _Unlesbar(f"Die Datei „{pfad.name}“ enthält keine lesbaren Rechnungsdaten.")
    return b


def _neben_der_karte(angaben: dict[str, Fund], karte: dict[str, str]) -> dict[str, Fund]:
    """Wo die Faktenkarte derselben Datei etwas anderes nennt, bleibt die Angabe offen. Nummer und Datum dürfen hier genauer heißen als dort (Gutschriftsnummer statt Rechnungsnummer)."""
    aus = dict(angaben)
    for a in ("Rechnungsnummer", "Rechnungsdatum", *_GELD):
        f, dort = angaben.get(a), karte.get(a)
        if dort is None or (f is not None and (f.wert is None or dort in (f.zeige, f.zeige.split(" ")[0]))):
            continue
        if f is None and a not in _GELD and any(x.zeige == dort for x in angaben.values()):
            continue
        aus[a] = Fund(f"{f.zeige} / {dort}" if f else dort, grund="die Faktenkarte dieser Datei nennt einen anderen Wert" if f else "nur die Faktenkarte dieser Datei nennt ihn so")
    return aus


def _aus_beiden(text: dict[str, Fund], daten: dict[str, Fund]) -> dict[str, Fund]:
    """Eine PDF mit eingebetteten Rechnungsdaten: es gelten die Daten, aber wo der sichtbare Text eindeutig etwas anderes sagt, bleibt die Angabe offen."""
    aus = {**text, **daten}
    for a in text.keys() & daten.keys():
        t, d = text[a], daten[a]
        if t.wert is None or d.wert is None or not t.bestaetigt:
            continue
        if a in _MENGEN and t.wert & d.wert:
            aus[a] = t if t.wert >= d.wert else d
        elif _paar(a, t, d) != GLEICH:
            aus[a] = Fund(f"{t.zeige} / {d.zeige}", grund="der sichtbare Text und die eingebetteten Rechnungsdaten nennen Verschiedenes")
    return aus


def _lies_pdf(pfad: Path) -> Beleg:
    d = B.lies_pdf(pfad)
    text = "\n".join([*d["seiten"], *(f"{k}: {v}" for k, v in d["felder"].items() if isinstance(v, str))])
    inv = B.eingebettete_rechnung(pfad)
    if inv is None and not re.search(r"\w{2}", text):
        raise _Unlesbar(f"In der Datei „{pfad.name}“ ist kein Text lesbar; vermutlich ist sie ein Scan, der sich nicht erkennen ließ.")
    angaben, sorte, hinweise = aus_text(text, bool(d["ocr_seiten"]))
    if inv is not None:
        b = _rechnungsdaten(pfad.name, inv, True)
        b.angaben = _aus_beiden(angaben, b.angaben)
        b.hinweise = [*d["hinweise"], *hinweise, "Die Datei enthält eingebettete Rechnungsdaten; sie gehen dem sichtbaren Text vor.", *b.hinweise]
        return b
    try:
        karte = {f["bezeichnung"]: f["wert"] for f in faktenkarte.karte(pfad)["felder"]}
    except Exception:  # noqa: BLE001 - dann zeigt auch das Gespräch keine Karte
        karte = {}
    return Beleg(pfad.name, "PDF", sorte, _neben_der_karte(angaben, karte), None, [*d["hinweise"], *hinweise])


def _lies_docx(pfad: Path) -> Beleg:
    d = B.lies_docx(pfad)
    zeilen = [*d["kopfzeilen"], *d["absaetze"], *(" | ".join(dict.fromkeys(c.replace("\n", " ") for c in z)) for t in d["tabellen"] for z in t), *d["fusszeilen"], *d["fussnoten"]]
    if not any(re.search(r"\w", z) for z in zeilen):
        raise _Unlesbar(f"Die Datei „{pfad.name}“ enthält keinen Text.")
    angaben, sorte, hinweise = aus_text("\n".join(zeilen), False)
    if d["aenderungen"]:
        hinweise.append("Die Datei enthält nachverfolgte Änderungen; verglichen wurde der Text mit den eingefügten und ohne die gelöschten Stellen.")
    return Beleg(pfad.name, "Word", sorte, angaben, None, hinweise)


_SPALTEN = (("name", r"(?:artikel)?bezeichnung.*|artikel|leistung|beschreibung|produkt"), ("menge", r"menge|anzahl|stück(?:zahl)?"), ("preis", r"(?:einzel|stück|netto-?einzel)-?\s?preis\b.*|e-preis|preis\s*(?:je|pro)\b.*"),
            ("gesamt", r"gesamt(?:-?\s?preis|betrag)?\b.*|zeilensumme|betrag.*"))


def _zellen(pfad: Path) -> tuple[list[tuple[str, list[list[tuple[object, str]]]]], bool]:
    """Je Blatt die Zeilen mit (Wert, Zahlenformat); Formeln sind gerechnet, sonst der in der Datei gespeicherte Wert. Der zweite Teil sagt, ob eine Formel ohne Wert blieb."""
    from openpyxl import load_workbook

    wb = load_workbook(str(pfad))
    formeln = any(isinstance(c.value, str) and c.value.startswith("=") for ws in wb.worksheets for z in ws.iter_rows() for c in z)
    werte: dict[tuple[str, str], object] = {}
    if formeln:
        try:
            werte = dict(B.berechne_xlsx(pfad))
        except (ValueError, ArithmeticError, RecursionError):  # eine Formel, die das Programm nicht rechnet: dann gilt, was Excel zuletzt gespeichert hat
            gespeichert = load_workbook(str(pfad), data_only=True)
            werte = {(ws.title, c.coordinate): c.value for ws in gespeichert.worksheets for z in ws.iter_rows() for c in z}
    aus, fehlt = [], False
    for ws in wb.worksheets:
        zeilen = []
        for z in ws.iter_rows():
            zeile = []
            for c in z:
                v = c.value
                if isinstance(v, str) and v.startswith("="):
                    v = werte.get((ws.title, c.coordinate))
                    fehlt = fehlt or v is None
                zeile.append((v, str(c.number_format or "")))
            zeilen.append(zeile)
        aus.append((ws.title, zeilen))
    return aus, fehlt


def _ist_zahl(v: object) -> bool:
    return isinstance(v, (int, float, Decimal)) and not isinstance(v, bool)


def _format_waehrung(fmt: str) -> str | None:
    gefunden = {_iso(x) for x in re.findall(r"€|EUR|CHF|USD|GBP|£", fmt)}
    return next(iter(gefunden)) if len(gefunden) == 1 else None


def _zelltext(v: object, fmt: str, betragszeile: bool) -> str:
    if v is None or isinstance(v, bool):
        return ""
    if isinstance(v, dt.datetime):
        v = v.date()
    if isinstance(v, dt.date):
        return _tag(v)
    if not _ist_zahl(v):
        return str(v).strip().replace("\n", " ")
    x = Decimal(str(v))
    if "%" in fmt:
        return f"{_zahl(x * 100)} %"
    w = _format_waehrung(fmt)
    if w or betragszeile or "0.00" in fmt or x != x.to_integral_value():
        return _geld(x, w)
    return f"{x.normalize():f}"


def _positionen_xlsx(blaetter: list, waehrung: str | None) -> list[Position] | None:
    """Positionen aus der einen Tabelle mit Spalten für Bezeichnung, Menge und Einzelpreis; jede Unklarheit (zwei solche Tabellen, eine Zeile ohne Menge oder Preis) ergibt None."""
    koepfe = []
    for _, zeilen in blaetter:
        for i, zeile in enumerate(zeilen):
            namen = [str(v).strip().lower() if isinstance(v, str) else "" for v, _ in zeile]
            spalten = {art: [k for k, n in enumerate(namen) if re.fullmatch(muster, n)] for art, muster in _SPALTEN}
            if all(len(spalten[a]) == 1 for a in ("name", "menge", "preis")):
                koepfe.append((zeilen[i + 1:], {a: k[0] for a, k in spalten.items() if len(k) == 1}, " ".join(namen)))
    if len(koepfe) != 1 or "brutto" in koepfe[0][2]:
        return None
    zeilen, spalte, kopftext = koepfe[0]
    im_kopf = {_iso(m.group()) for m in _WAEHRUNG.finditer(kopftext)}
    aus: list[Position] = []
    for zeile in zeilen:
        name, menge, preis = (zeile[spalte[a]][0] for a in ("name", "menge", "preis"))
        if menge is None and preis is None:
            if aus and (name is None or _MARKE.search(" ".join(str(v) for v, _ in zeile if v is not None))):
                break
            continue
        menge, preis = (Decimal(str(x)) if _ist_zahl(x) else B.lies_zahl(x) if isinstance(x, str) else None for x in (menge, preis))
        if not isinstance(name, str) or not name.strip() or menge is None or preis is None:
            return None
        g = zeile[spalte["gesamt"]][0] if "gesamt" in spalte else None
        w = _format_waehrung(zeile[spalte["preis"]][1]) or (next(iter(im_kopf)) if len(im_kopf) == 1 else waehrung)
        aus.append(Position(" ".join(name.split()), menge, preis, B.cent(Decimal(str(g))) if _ist_zahl(g) else None, w))
    return aus or None


def _lies_xlsx(pfad: Path) -> Beleg:
    blaetter, fehlt = _zellen(pfad)
    zeilen = []
    for _, reihen in blaetter:
        for reihe in reihen:
            betragszeile = bool(_MARKE.search(" | ".join(str(v) for v, _ in reihe if isinstance(v, str))))
            zeilen.append(" | ".join(t for v, f in reihe if (t := _zelltext(v, f, betragszeile))))
    text = "\n".join(zeilen)
    if not re.search(r"\w", text):
        raise _Unlesbar(f"Die Datei „{pfad.name}“ enthält keine Werte.")
    angaben, sorte, hinweise = aus_text(text, False)
    genannt = {_iso(m.group()) for m in _WAEHRUNG.finditer(text)}
    if fehlt:
        hinweise.append("Nicht jede Formel ließ sich rechnen; ihre Werte fehlen im Vergleich.")
    return Beleg(pfad.name, "Excel", sorte, angaben, _positionen_xlsx(blaetter, next(iter(genannt)) if len(genannt) == 1 else None), hinweise)


class _Unlesbar(ValueError):
    """Trägt schon den fertigen Satz für die Person."""


_LESER = {".xml": _lies_xml, ".pdf": _lies_pdf, ".xlsx": _lies_xlsx, ".docx": _lies_docx}


def _lies(pfad: Path) -> Beleg:
    lies = _LESER.get(pfad.suffix.lower())
    if lies is None:
        raise ValueError(f"Die Datei „{pfad.name}“ lässt sich nicht abgleichen. Möglich sind PDF, Word (.docx), Excel (.xlsx) und E-Rechnung (.xml).")
    kaputt = f"Die Datei „{pfad.name}“ ist beschädigt oder hat ein anderes Format, als ihr Name sagt." if lies is not _lies_xml else f"Die Datei „{pfad.name}“ ist beschädigt oder keine lesbare E-Rechnung."
    try:
        bueroweg._pruefe_datei(pfad, pfad.suffix.lower()[1:])
        return lies(pfad)
    except _Unlesbar as e:
        satz = str(e)
    except einvoice.EbInterfaceError:
        satz = f"Die Datei „{pfad.name}“ ist eine ältere österreichische E-Rechnung (ebInterface vor Fassung 4.0); diese Fassung lässt sich nicht lesen."
    except (LookupError, ValueError) as e:  # die Sätze von _pruefe_datei nennen die Datei; alles andere ist der Text einer Bibliothek
        satz = str(e.args[0]).rstrip(".") + "." if e.args and f"„{pfad.name}“" in str(e.args[0]) else kaputt
    except Exception:  # noqa: BLE001 - was eine Bibliothek an einer kaputten Datei wirft, wird ein Satz; ihr Text kann Inhalte nennen
        satz = kaputt
    raise ValueError(satz)


# ---------------------------------------------------------------- Urteil
def _paar(angabe: str, a: Fund, b: Fund) -> str:
    """Zwei eindeutig gelesene Werte: gleich, abweichend oder nicht entscheidbar."""
    x, y = a.wert, b.wert
    if angabe in _GELD:
        if (x[1] is None) != (y[1] is None):
            return OFFEN
    elif angabe in _MENGEN and x != y and x & y:
        return OFFEN
    elif angabe == "Steuersatz" and x ^ y == {Decimal(0)}:  # eine E-Rechnung nennt steuerfreie Teile mit 0 %, ein Text meist nur in Worten
        return OFFEN
    elif angabe in _ARTEN and x != y and re.sub(r"[^A-Z0-9]", "", x) == re.sub(r"[^A-Z0-9]", "", y):
        return OFFEN
    return GLEICH if x == y else ABWEICHEND


def _und(teile: list[str]) -> str:
    return teile[0] if len(teile) == 1 else ", ".join(teile[:-1]) + " und " + teile[-1]


def _zitat(namen: list[str]) -> str:
    return _und([f"„{n}“" for n in namen])


def _differenz(funde: list[tuple[str, Fund]]) -> str:
    """Der Abstand zwischen kleinstem und größtem Betrag, nur innerhalb einer Währung."""
    if len({f.wert[1] for _, f in funde}) > 1:
        return "Unterschiedliche Währungen, darum keine Differenz."
    if len({abs(f.wert[0]) for _, f in funde}) == 1:
        return "Nur das Vorzeichen ist verschieden."
    klein, gross = min(funde, key=lambda x: x[1].wert[0]), max(funde, key=lambda x: x[1].wert[0])
    return f"Differenz {_geld(gross[1].wert[0] - klein[1].wert[0], gross[1].wert[1])}: in „{gross[0]}“ höher als in „{klein[0]}“."


def _zeile(angabe: str, belege: list[Beleg]) -> dict | None:
    funde = [(b.name, b.angaben.get(angabe)) for b in belege]
    da = [(n, f) for n, f in funde if f is not None]
    if not da:
        return None
    klar, offen = [x for x in da if x[1].wert is not None], [x for x in da if x[1].wert is None]
    paare = [(_paar(angabe, a, b), a.bestaetigt and b.bestaetigt) for (_, a), (_, b) in combinations(klar, 2)]
    hinweise = []
    if (ABWEICHEND, True) in paare:
        urteil = ABWEICHEND
        if angabe in _GELD:
            hinweise.append(_differenz([x for x in klar if x[1].bestaetigt]))
    elif offen or any(p != GLEICH for p, _ in paare):
        urteil = OFFEN
        if any(p == ABWEICHEND for p, _ in paare):
            hinweise.append(f"In {_zitat([n for n, f in klar if not f.bestaetigt])} aus einem Scan gelesen; bitte am Original vergleichen.")
        elif any(p == OFFEN for p, _ in paare):
            if angabe in _GELD:
                hinweise.append(f"In {_zitat([n for n, f in klar if f.wert[1] is None])} steht keine Währung.")
            else:
                hinweise.append("Die Dateien nennen nur zum Teil dieselben." if angabe in _MENGEN else "Nur ein Teil der Dateien nennt auch 0 %." if angabe == "Steuersatz" else "Die Nummern unterscheiden sich nur in Trennzeichen.")
    elif len(klar) > 1:
        urteil = GLEICH
    else:
        urteil = NUR_EINE
    hinweise += [f"„{n}“: {f.grund}." for n, f in offen]
    if 1 < len(da) < len(funde):
        hinweise.append("Nicht in allen Dateien gefunden.")
    if angabe in _GELD and len(klar) > 1 and all(f.wert[1] is None for _, f in klar):
        hinweise.append("Die Dateien nennen keine Währung.")
    return {"angabe": angabe, "werte": [f.zeige if f else None for _, f in funde], "urteil": urteil, "hinweis": " ".join(hinweise)}


def _zeige_position(p: Position) -> str:
    w = f" {p.waehrung}" if p.waehrung else ""
    return f"{_zahl(p.menge)} × {_zahl(p.preis, 2)}{w}" + (f" = {_geld(p.gesamt, p.waehrung)}" if p.gesamt is not None else "")


def _positionszeilen(belege: list[Beleg]) -> tuple[list[dict], str]:
    """Die Zeilen zu den Positionen oder ein Satz, warum es keine gibt. Zugeordnet wird nur über dieselbe Bezeichnung."""
    if any(b.positionen is None for b in belege):
        return [], "Einzelne Positionen wurden nicht verglichen: das geht nur, wenn jede Datei sie eindeutig liefert (E-Rechnung oder Excel-Tabelle mit Spalten für Bezeichnung, Menge und Einzelpreis)."
    je = [{" ".join(p.name.split()).casefold(): p for p in b.positionen} for b in belege]
    if any(len(d) != len(b.positionen) for d, b in zip(je, belege)):
        return [], "Einzelne Positionen wurden nicht verglichen: eine Bezeichnung kommt in derselben Datei mehrfach vor."
    schluessel = list(dict.fromkeys(k for d in je for k in d))
    if not any(sum(k in d for d in je) > 1 for k in schluessel):
        return [], "Einzelne Positionen wurden nicht verglichen: ihre Bezeichnungen sind in jeder Datei andere."
    zeilen, gleiche, weggelassen = [], 0, 0
    for k in schluessel:
        da = [d.get(k) for d in je]
        ps = [p for p in da if p is not None]
        name = ps[0].name if len(ps[0].name) <= 120 else ps[0].name[:119] + "…"
        verschieden = [wort for wort, werte in (("Menge", {p.menge for p in ps}), ("Einzelpreis", {p.preis for p in ps}), ("Gesamtpreis", {p.gesamt for p in ps} if all(p.gesamt is not None for p in ps) else {0}),
                                                ("Währung", {p.waehrung for p in ps})) if len(werte) > 1]
        fehlt = len(ps) < len(da)
        hinweis = f"Verschieden: {_und(verschieden)}." if verschieden else ""
        if len(ps) == 1:
            urteil = NUR_EINE
        elif verschieden:
            urteil = OFFEN if verschieden == ["Währung"] and None in {p.waehrung for p in ps} else ABWEICHEND
        else:
            urteil = GLEICH
        if fehlt and len(ps) > 1:
            hinweis = f"{hinweis} Nicht in allen Dateien gefunden.".strip()
        if urteil == GLEICH and not fehlt:
            gleiche += 1
        elif len(zeilen) >= MAX_POSITIONSZEILEN:
            weggelassen += 1
        else:
            zeilen.append({"angabe": f"Position „{name}“", "werte": [_zeige_position(p) if p else None for p in da], "urteil": urteil, "hinweis": hinweis})
    anzahl = [str(len(d)) for d in je]
    alle_gleich = gleiche == len(schluessel)
    kopf = {"angabe": "Positionen", "werte": anzahl, "urteil": GLEICH if alle_gleich else OFFEN if {z["urteil"] for z in zeilen} == {OFFEN} else ABWEICHEND,
            "hinweis": "" if alle_gleich else f"{gleiche} von {len(schluessel)} stimmen in allen Dateien überein; die übrigen stehen darunter." + (f" {weggelassen} weitere sind nicht aufgeführt." if weggelassen else "")}
    return [kopf, *zeilen], ""


# ---------------------------------------------------------------- Ergebnis
_REIHE = (*_ARTEN, *_DATEN, "Netto", "Steuersatz", "Umsatzsteuer", "Brutto", *_MENGEN)


def _rufnamen(belege: list[Beleg]) -> list[str]:
    """Wie ein Beleg in einer Mail heißt: „Angebot AN-12“, wenn das jeder Datei einen eigenen Namen gibt, sonst der Dateiname."""
    namen = []
    for b in belege:
        f = b.angaben.get(_SORTEN[b.sorte][1]) if b.sorte else None  # eine Mahnung hat keine eigene Nummer
        namen.append(f"{b.sorte} {f.zeige}" if f and f.wert else f"„{b.name}“")
    return [n if namen.count(n) == 1 or n.startswith("„") else f"{n} („{b.name}“)" for n, b in zip(namen, belege)]


def _kurztext(belege: list[Beleg], zeilen: list[dict]) -> str:
    namen = _rufnamen(belege)
    abweichend = [z for z in zeilen if z["urteil"] == ABWEICHEND and z["angabe"] != "Positionen" or z["urteil"] == NUR_EINE and z["angabe"].startswith("Position ")]
    if not abweichend:
        gleich = [z["angabe"] for z in zeilen if z["urteil"] == GLEICH]
        return f"Abgleich von {_und(namen)}: " + (f"keine Abweichung bei {_und(gleich).rstrip('.')}." if gleich else "keine Angabe ließ sich eindeutig gegenüberstellen.")
    aus = [f"Beim Abgleich von {_und(namen)} sind diese Unterschiede aufgefallen:"]
    for z in abweichend:
        aus.append(f"– {z['angabe']}: " + "; ".join(f"{n}: {w if w is not None else 'nicht angegeben'}" for n, w in zip(namen, z["werte"])) + (f" ({m.group()})" if (m := re.match(r"Differenz [^:]+", z["hinweis"])) else ""))
    return "\n".join([*aus, "Welche Angaben gelten?"])


def _zusammenfassung(zeilen: list[dict]) -> str:
    n = {u: [z["angabe"] for z in zeilen if z["urteil"] == u] for u in URTEILE}
    if not zeilen:
        return "In den Dateien wurden keine Angaben gefunden, die sich vergleichen lassen."
    if n[ABWEICHEND]:
        mehr = len(n[ABWEICHEND]) - 6
        kopf = "Abweichend: " + (_und(n[ABWEICHEND]) if mehr <= 0 else f"{', '.join(n[ABWEICHEND][:6])} und {mehr} weitere").rstrip(".") + "."
    elif n[GLEICH]:
        kopf = "Keine Abweichung in den Angaben, die sich vergleichen ließen."
    else:
        kopf = "Keine Angabe ließ sich eindeutig gegenüberstellen."
    return kopf + "".join(f" {len(n[u])} {'Angabe' if len(n[u]) == 1 else 'Angaben'} {u}." for u in (GLEICH, NUR_EINE, OFFEN) if n[u])


def vergleiche(pfade: list[Path]) -> dict:
    """{"dateien": [{"name", "art"}], "zeilen": [{"angabe", "werte": [str|None, …], "urteil", "hinweis"}], "zusammenfassung", "hinweise": [...], "kurztext"}; ValueError mit einem Satz für die Person."""
    pfade = [Path(p) for p in pfade]
    if len(pfade) < MIN_DATEIEN:
        raise ValueError("Für den Abgleich braucht es mindestens zwei Dateien.")
    if len(pfade) > MAX_DATEIEN:
        raise ValueError("Es lassen sich höchstens fünf Dateien auf einmal abgleichen.")
    if len(set(pfade)) != len(pfade):
        raise ValueError("Bitte verschiedene Dateien auswählen.")
    belege = [_lies(p) for p in pfade]
    zeilen = [z for a in _REIHE if (z := _zeile(a, belege)) is not None]
    positionen, warum_nicht = _positionszeilen(belege)
    zeilen += positionen
    hinweise = [f"„{b.name}“: {h}" for b in belege for h in b.hinweise] + ([warum_nicht] if warum_nicht and zeilen else [])
    if any(z["urteil"] == OFFEN for z in zeilen):
        hinweise.append("Nicht eindeutige Angaben bitte in den Dateien nachsehen oder dazu eine Frage stellen.")
    return {"dateien": [{"name": b.name, "art": f"{b.sorte}, {b.art}" if b.sorte and b.art != "E-Rechnung" else b.art} for b in belege], "zeilen": zeilen, "zusammenfassung": _zusammenfassung(zeilen), "hinweise": hinweise,
            "kurztext": _kurztext(belege, zeilen)}
