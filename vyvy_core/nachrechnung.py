"""Belege, Tabellen und Mengen, vom Programm nachgerechnet, bevor das Modell antwortet (Phase 1.1, Eigentümer 23.12.2026: Das Programm rechnet und prüft, das Modell versteht und formuliert).

Gelesen wird die Form, in der auch das Modell eine Datei bekommt (vyvy_core/bueroweg.py): Zeilen einer PDF, Tabellen aus Word und Excel. Daraus entstehen Zahlen mit einer Rolle (Menge, Einzelpreis, Betrag, Summe, Steuer),
und gerechnet wird nur mit diesen Rollen. Es gibt keine Regel für einen Betrag, eine Branche oder eine Formulierung.

  pruefe(name, text)      ein Beleg oder eine Tabelle: Menge mal Preis, Summe, Steuer, Gesamtbetrag; Spalten, die zusammenhängen (neu minus alt = Verbrauch); Bestand unter dem Mindestbestand
  vergleiche(belege)      zwei Belege: Mengen je Artikel, Einzelpreise, Stunden auf Zettel und Rechnung

Ein `Befund` sagt entweder, was nachgerechnet ist und stimmt, oder was nicht zusammenpasst und was dann herauskäme. Ein falscher Befund ist schlimmer als keiner: Er macht eine richtige Rechnung falsch. Darum schweigt das
Programm, sobald eine Zeile eine Angabe enthält, die es nicht versteht (Rabatt, Preis je 100, Alternative, Zählerwechsel), und Rundung ist immer eine zulässige Erklärung. Welche der Zahlen falsch ist, weiß es nicht; es sagt nur,
was sich aus Menge und Einzelpreis ergibt."""

from __future__ import annotations

import datetime as dt
import re
from contextvars import ContextVar
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from itertools import combinations

from . import buerodatei as B
from . import tools as T
from .unterlagen_pruefung import PRUEF_FRAGE

D = Decimal
MAX_ZEILEN = 400  # eine längere Liste ist kein Beleg; das Programm soll keine Sekunden rechnen


@dataclass(frozen=True)
class Punkt:
    """Eine einzelne Abweichung, damit die Prüfung der Antwort sieht, ob sie genannt ist."""

    name: str  # Artikel oder Zeile; leer, wenn es um die Summe, die Steuer oder die Stunden geht
    zahlen: tuple[Decimal, ...]  # was dazu gehört, das Ergebnis der Rechnung zuerst


@dataclass(frozen=True)
class Befund:
    text: str
    stimmt: bool  # False: etwas passt nicht zusammen
    thema: str  # beleg, tabelle, bestand, mengen, preise, stunden, skonto, gesamt
    punkte: tuple[Punkt, ...] = ()


AKTUELL: ContextVar[tuple[Befund, ...]] = ContextVar("nachgerechnet", default=())  # die Befunde des laufenden Zuges; vyvy_core/antwortpruefung.py hält die Antwort dagegen


# ---------------------------------------------------------------- Zahlen
_Z = r"[-–]?\d{1,3}(?:[.']\d{3})+(?:[.,]\d{1,4})?|[-–]?\d+(?:[.,]\d{1,4})?"
_G = r"[-–]?(?:\d{1,3}(?:[.']\d{3})+|\d+)[.,]\d{2}"  # ein Betrag hat zwei Nachkommastellen
_CUR = r"(?:€|EUR\b|Euro\b|CHF\b|Fr\.|Franken\b|SFr\.)"
_UHR = re.compile(r"([01]?\d|2[0-4])[:.]([0-5]\d)(?:\s*(?:uhr|h))?", re.I)


def _zahl(s: str) -> Decimal | None:
    s = re.sub(rf"(?i)\s*{_CUR}\s*", "", B.einheitlich(s).strip()).replace("–", "-")
    if not re.fullmatch(_Z, s):
        return None
    minus, s = s.startswith("-"), s.lstrip("-")
    if re.fullmatch(r"\d{1,3}(?:'\d{3})+(?:[.,]\d+)?", s):
        x = D(s.replace("'", "").replace(",", "."))
    elif re.fullmatch(r"\d+\.\d{1,2}|\d+\.\d{4}|0\.\d+", s):  # 12.50 und 0.081 sind Dezimalpunkte, 1.250 ist tausendzweihundertfünfzig
        x = D(s)
    else:
        x = B.lies_zahl(s)
    return None if x is None else -x if minus else x


def _stellen(s: str) -> int:
    """Nachkommastellen, wie sie dastehen."""
    s = re.sub(rf"(?i)\s*{_CUR}\s*", "", s.strip())
    if re.search(r"\.\d{3}$", s) and not re.match(r"-?0\.", s) and "," not in s:
        return 0
    return len(m[1]) if (m := re.search(r"[.,](\d+)$", s)) else 0


def _halb(s: str) -> Decimal:
    """Wie weit eine gerundet geschriebene Zahl danebenliegen darf; eine ganze Zahl gilt als genau."""
    n = _stellen(s)
    return D("0.5").scaleb(-n) if n else D(0)


def _cent(x: Decimal) -> Decimal:
    return x.quantize(D("0.01"), ROUND_HALF_UP)


@dataclass(frozen=True)
class _Stil:
    schweiz: bool

    def geld(self, x: Decimal) -> str:
        s = f"{_cent(x):,.2f}"
        return s.replace(",", "'") if self.schweiz else s.replace(",", "X").replace(".", ",").replace("X", ".")

    def zahl(self, x: Decimal) -> str:
        x = x.normalize()
        n = max(0, -x.as_tuple().exponent)
        s = f"{x:,.{min(n, 4)}f}" if n else f"{x:,.0f}"
        return s.replace(",", "'") if self.schweiz else s.replace(",", "X").replace(".", ",").replace("X", ".")


def _stil(text: str) -> _Stil:
    return _Stil(bool(re.search(r"\bCHF\b|\bFr\.|\bFranken\b|\d'\d{3}", text)) and not re.search(r"€|\bEUR\b", text))


# ---------------------------------------------------------------- Tabellen
@dataclass
class _Tabelle:
    name: str
    kopf: list[str]
    zeilen: list[list[str]]
    nummern: list[str] = field(default_factory=list)  # die Zeilennummer in Excel, sonst leer
    formeln: dict[str, str] = field(default_factory=dict)
    alle: dict[str, str] = field(default_factory=dict)  # Zelladresse -> Inhalt


_FORMEL = re.compile(r"([A-Z]{1,3}\d{1,7})\s=([^;]+)")


def _ist_kopf(z: list[str], danach: list[list[str]]) -> bool:
    voll = [c for c in z if c.strip()]
    return len(voll) >= 2 and len(voll) >= len(z) - 1 and all(_zahl(c) is None and not _UHR.fullmatch(c.strip()) for c in voll) and any(_zahl(c) is not None or _UHR.fullmatch(c.strip()) for r in danach[:3] for c in r)


def _tabellen(text: str) -> list[_Tabelle]:
    aus: list[_Tabelle] = []
    blatt, roh, nummern, name = False, [], [], ""

    def fertig(formeln: str = "") -> None:
        nonlocal roh, nummern
        if len(roh) >= 2:
            for i, z in enumerate(roh):
                if _ist_kopf(z, roh[i + 1:]):
                    breite = len(z)
                    daten, n = roh[i + 1:], nummern[i + 1:]
                    ende = next((k for k, r in enumerate(daten) if len(r) == breite and k >= 1 and _ist_kopf(r, daten[k + 1:])), len(daten))  # darunter beginnt die nächste Tabelle
                    spalten = [chr(65 + k) for k in range(min(breite, 26))]
                    t = _Tabelle(name, [c.strip() for c in z], [[c.strip() for c in r] for r in daten[:ende]], n[:ende] if blatt else [], dict(_FORMEL.findall(formeln)) if blatt else {})
                    if blatt:
                        t.alle = {f"{s}{nr}": c.strip() for r, nr in zip(roh, nummern) for s, c in zip(spalten, r)}
                    aus.append(t)
                    break
        roh, nummern = [], []

    for zeile in text.splitlines()[:MAX_ZEILEN]:
        z = zeile.strip()
        if m := re.fullmatch(r"\[([^\]]+)\](?:.*)?", z):
            if not z.startswith("[Seite"):
                fertig()
                name = m[1]
                continue
        if re.match(r"\|\s*Zeile\s*\|", z):
            fertig()
            blatt = True
            continue
        if blatt and (m := re.match(r"\|\s*(\d+)\s*\|(.*)\|$", z)):
            nummern.append(m[1])
            roh.append(m[2].split("|"))
            continue
        if blatt:
            if z.startswith("Formeln:"):
                fertig(z)
            elif z:
                fertig()
            if not z.startswith("|"):
                blatt = False
        if " | " in zeile or zeile.rstrip().endswith(" |"):
            roh.append(zeile.split("|"))
            nummern.append("")
            continue
        if zeile.count(";") >= 2 and not z.endswith("."):
            roh.append(zeile.split(";"))
            nummern.append("")
            continue
        fertig()
    fertig()
    return aus


# ---------------------------------------------------------------- Rollen von Zeilen und Spalten
_UST = r"(?:u\.?st\.?|mwst\.?|m\.w\.st\.?|mehrwertsteuer|umsatzsteuer|vat|steuer)"
_NETTO = re.compile(r"(?i)(?:(?:zwischen|gesamt|rechnungs|waren)?(?:summe|betrag|wert|total)\s+)?netto(?:betrag|summe|wert|gesamt)?(?:\s+(?:gesamt|summe|betrag))?|(?:zwischen|netto|waren)(?:summe|wert)(?:\s+netto)?|(?:total|summe|gesamt|betrag)\s+(?:exkl|ohne|excl|vor)\w*\.?\s*(?:\d+(?:[.,]\d+)?\s*%\s*)?" + _UST + r"|subtotal")
_BRUTTO = re.compile(r"(?i)brutto(?:betrag|summe|gesamt)?|(?:rechnungs|gesamt|end|zahl)(?:betrag|summe|preis)(?:\s+brutto)?|(?:total|summe|gesamt|betrag)(?:\s+(?:inkl|incl|einschl|mit)\w*\.?\s*(?:\d+(?:[.,]\d+)?\s*%\s*)?" + _UST + r"|\s+brutto)?|insgesamt|zu\s+(?:be)?zahlen(?:der\s+betrag)?|zahlbetrag")
_STEUER = re.compile(rf"(?i)(?P<darin>(?:darin|enthalten\w*|inkl\w*\.?|davon|incl\w*\.?)\s+)?(?:(?P<s1>\d{{1,2}}(?:[.,]\d{{1,2}})?)\s*%\s*(?:ige\s+)?{_UST}|{_UST}\s*(?:\(?\s*(?P<s2>\d{{1,2}}(?:[.,]\d{{1,2}})?)\s*%\s*\)?)?)(?:\s+(?:auf|von|aus)\s+(?:{_CUR}\s*)?(?P<basis>{_Z})(?:\s*{_CUR})?)?")
_UNKLAR = re.compile(r"(?i)\balternativ|\boptional|\bwahlweise|\beventual|\bbedarfs|\bnicht\s+(?:in|im)\b|\bstorn|\bgutschrift|\bfrei\s+haus\b.*\d|\bin\s+(?:der|den)\s+summe")
_ABZUG = re.compile(r"(?i)\brabatt|\bnachlass|\bskonto|\babz(?:ü|ue)gl|\babzug|\bminderung|\bgutschein|\banzahlung|\ba-?konto|\bbereits\s+(?:be|ge)zahlt")
_UEBERTRAG = re.compile(r"(?i)^(?:über|ueber)trag|^zwischensumme(?!\s+netto)")
_SUMME = re.compile(r"(?i)(?:(?:zwischen|gesamt|end)?summe|gesamt|total|insgesamt|summen)\b.*")

_S_NAME = re.compile(r"(?i)(?:artikel|bezeichnung|leistung|material|position|produkt|ware|beschreibung|gegenstand|text|benennung|artikelbezeichnung|was)\b.*")
_S_MENGE = re.compile(r"(?i)(?:menge|anzahl|stück|stueck|stk\.?|stückzahl|bestellmenge|liefermenge|stunden|std\.?|qty)(?:\s*\(.*\))?")
_S_PREIS = re.compile(r"(?i)(?:einzelpreis|stückpreis|preis\s+(?:je|pro)\s+\w+|e-?preis|ep|vereinbarter\s+preis|listenpreis|preis|stundensatz|ansatz|satz|tarif)(?:\s+(?:netto|chf|eur|€|in\s+\w+))*(?:\s*\(.*\))?")
_S_BETRAG = re.compile(r"(?i)(?:betrag|gesamt(?:preis)?|summe|wert|gp|total|lohn|positionsbetrag|zeilensumme|kosten)(?:\s+(?:netto|chf|eur|€|in\s+\w+))*(?:\s*\(.*\))?")
_S_EINHEIT = re.compile(r"(?i)(?:einheit|eh|me|gebinde|verpackung|ve)")
_S_ALT = re.compile(r"(?i).*\b(?:alt|alter|anfang|beginn|start|abfahrt|vorher|von)\b.*")
_S_NEU = re.compile(r"(?i).*\b(?:neu|neuer|ende|ziel|ankunft|nachher|bis|schluss)\b.*")


def _spalte(kopf: list[str], muster: re.Pattern) -> int | None:
    da = [i for i, h in enumerate(kopf) if muster.fullmatch(h.strip())]
    return da[0] if len(da) == 1 else None


def _name(z: list[str], bis: int | None = None) -> str:
    """Womit eine Zeile beginnt: ihre ersten beiden Zellen, die keine reine Zahl sind."""
    worte = [c for c in z[:bis] if c and (_zahl(c) is None)]
    return ", ".join(worte[:2])[:80]


# ---------------------------------------------------------------- Posten eines Belegs
@dataclass(frozen=True)
class _Posten:
    name: str
    betrag: Decimal | None = None
    menge: Decimal | None = None
    preis: Decimal | None = None
    einheit: str = ""
    spiel: Decimal = D(0)  # was Rundung von Menge, Preis und Betrag erklärt
    geprueft: bool = False  # Menge, Preis und Betrag stehen so da, dass das Produkt stimmen muss

    @property
    def soll(self) -> Decimal | None:
        return _cent(self.menge * self.preis) if self.geprueft else None

    @property
    def falsch(self) -> bool:
        return self.geprueft and abs(self.menge * self.preis - self.betrag) > self.spiel


_EINHEITEN = (r"(?:Stk|Stck|Stück|St|Pack(?:ung(?:en)?|s)?|Pkg|Pck|Paket(?:e)?|Kartons?|Ktn|Kisten?|Dosen?|Kanister|Flaschen?|Rollen?|Sack|Säcke|Beutel|Eimer|Paletten?|Bund|Paar|Sets?|Satz|Sätze|kg|g|t|l|Liter|m|m²|m2|qm|m³|m3|cbm|lfm|lfdm|"
              r"Std|Stunden?|h|Tage?|Seiten?|Schachteln?|Kartuschen?|Tuben?|Blöcke|Block|Gebinde|Box(?:en)?|Bogen|Blatt|Harasse?|Einheit(?:en)?|Ballen|Fass|Fässer|Tafeln?|Platten?|Nächte|Nacht|Personen?|Pers|Mal)\.?")
_JE = r"(?:à|á|a|zu\s+je|zu|je|x|×|\*|@|·)"
_P1 = re.compile(rf"(?P<name>\S.*?)\s+(?P<m>{_Z})\s*(?P<e>[A-Za-zÄÖÜäöüß²³.]{{1,14}})?\s*(?<![A-Za-zÄÖÜäöüß]){_JE}\s*(?:{_CUR}\s*)?(?P<p>{_G})(?:\s*{_CUR})?(?:\s*(?:/|je|pro)\s*[A-Za-zÄÖÜäöüß²³]{{1,12}}\.?)?\s*[=:]?\s*(?:{_CUR}\s*)?(?P<b>{_G})(?:\s*{_CUR})?(?:\s+netto)?", re.I)
_P2 = re.compile(rf"(?:\d{{1,3}}[.)]\s+)?(?P<m>{_Z})\s*(?:(?P<e>{_EINHEITEN})|x|×)?\s+(?P<name>\S.*?)\s+(?:à|á|a|zu\s+je|zu|je|@)\s*(?:{_CUR}\s*)?(?P<p>{_G})(?:\s*{_CUR})?\s*[=:]?\s*(?:{_CUR}\s*)?(?P<b>{_G})(?:\s*{_CUR})?", re.I)
_P3 = re.compile(rf"(?:\d{{1,3}}[.)]?\s+)?(?P<name>\S.*?)\s+(?P<m>{_Z})\s*(?P<e>[A-Za-zÄÖÜäöüß²³.]{{1,14}})?\s+(?:{_CUR}\s*)?(?P<p>{_G})(?:\s*{_CUR})?\s+(?:{_CUR}\s*)?(?P<b>{_G})(?:\s*{_CUR})?", re.I)
_P3V = re.compile(rf"(?:\d{{1,3}}[.)]?\s+)?(?P<m>{_Z})\s*(?P<e>{_EINHEITEN})?\s+(?P<name>\S.*?)\s+(?:{_CUR}\s*)?(?P<p>{_G})(?:\s*{_CUR})?\s+(?:{_CUR}\s*)?(?P<b>{_G})(?:\s*{_CUR})?", re.I)
_PE = re.compile(rf"\d+\.\s+(?P<name>.+?):\s+Menge\s+(?P<m>{_Z})\s+×\s+Einzelpreis\s+(?P<p>{_Z})\s*{_CUR}\s+=\s+(?P<b>{_Z})\s*{_CUR}\s+netto.*", re.I)  # so schreibt bueroweg eine E-Rechnung aus
_AM_ENDE = re.compile(rf"(?P<name>\S.*?)[\s:]+(?:{_CUR}\s*)?(?P<b>{_G})(?:\s*{_CUR})?", re.I)
_KOPFZEILE = re.compile(r"(?i)\b(?:menge|anzahl|stück|std)\b.*\b(?:preis|einzelpreis|e-?preis|ansatz|satz)\b.*\b(?:gesamt|betrag|summe|total|wert)\b")
_MENGE_VORN = re.compile(rf"(?:[-–•]\s*)?(?:\d{{1,3}}[.)]\s+)?(?P<m>{_Z})\s*(?:x\s+)?(?P<e>{_EINHEITEN})\s+(?P<name>[A-ZÄÖÜa-zäöü].*)")
_MENGE_HINTEN = re.compile(rf"(?:[-–•]\s*)?(?:\d{{1,3}}[.)]\s+)?(?P<name>[A-ZÄÖÜa-zäöü].*?[^:\s])\s+(?P<m>{_Z})\s*(?P<e>{_EINHEITEN})")
_MENGE_OHNE = re.compile(rf"(?P<name>[A-ZÄÖÜa-zäöü].*?[^:\s])\s+(?P<m>{_Z})")


def _posten_aus(m: re.Match) -> _Posten:
    g = m.groupdict()
    menge, preis, betrag = _zahl(g["m"]), _zahl(g["p"]), _zahl(g["b"])
    spiel = abs(menge) * _halb(g["p"]) + abs(preis) * _halb(g["m"]) + D("0.0051")
    return _Posten(g["name"].strip(" .,:;-"), betrag, menge, preis, (g.get("e") or "").strip("."), spiel if menge != menge.to_integral_value() or abs(menge) >= 100 else D("0.0051"), True)


def _lesarten(z: str, spalten: bool, vorn: bool) -> dict[str, _Posten]:
    """Die Arten, wie sich eine Zeile als Menge, Einzelpreis und Betrag lesen lässt. Bei „12 Sack Erde 70 l à 9,00  108,00“ kann die Menge 12 oder 70 sein."""
    if re.search(r"%|(?i:\b(?:je|pro)|/)\s*\d+\s*(?![\d.,'])", re.sub(rf"(?i)\bje\s+(?:{_CUR}\s*)?{_G}", " ", z)):
        return {}
    muster = {"hinten": _P1, "vorn": _P2, **({"spalten": _P3V if vorn else _P3} if spalten else {})}
    return {k: _posten_aus(m) for k, rx in muster.items() if (m := rx.fullmatch(z)) and _zahl(m["m"]) and _zahl(m["p"]) is not None}


def _uebliche_lesart(zeilen: list[dict[str, _Posten]]) -> str:
    """Die Lesart, mit der die meisten Zeilen dieses Belegs aufgehen; leer, wenn keine vorn liegt."""
    geht = {k: sum(1 for z in zeilen if k in z and not z[k].falsch) for k in ("spalten", "vorn", "hinten")}
    beste = sorted(geht, key=lambda k: -geht[k])
    return beste[0] if geht[beste[0]] and geht[beste[0]] > geht[beste[1]] else ""


def _gewaehlt(arten: dict[str, _Posten], ueblich: str) -> _Posten | None:
    """Geht genau eine Lesart auf, gilt sie. Geht keine auf, gilt nur die übliche des Belegs oder die einzige; sonst bleibt die Zeile ungeprüft."""
    passend = [p for p in arten.values() if not p.falsch]
    if passend:
        return arten[ueblich] if ueblich in arten and not arten[ueblich].falsch else passend[0]
    return arten.get(ueblich) or (next(iter(arten.values())) if len(arten) == 1 else None)


@dataclass
class _Beleg:
    posten: list[_Posten] = field(default_factory=list)
    netto: Decimal | None = None
    steuern: list[tuple[Decimal | None, Decimal, Decimal | None]] = field(default_factory=list)  # Satz, Betrag, Bemessungsgrundlage
    darin: bool = False  # die Steuer ist im Betrag enthalten, die Posten sind brutto
    brutto: Decimal | None = None
    lueckenlos: bool = True  # jede Zeile zwischen dem ersten Posten und der Summe ist verstanden
    netto_wort: str = "Netto"
    brutto_wort: str = "Gesamtbetrag"


def _glatte_zeilen(text: str) -> list[str]:
    return [z for zeile in B.einheitlich(text).splitlines()[:MAX_ZEILEN] if (z := re.sub(r"\s+", " ", re.sub(r"^\[Seite \d+\]\s*", "", zeile.strip())))]


def _beleg_aus_zeilen(text: str) -> _Beleg | None:
    """Posten und Summen einer Rechnung, eines Angebots oder eines Bons aus Zeilen mit einem Betrag am Ende."""
    b, spalten, vorn, rest = _Beleg(), False, False, []
    phase, zeilen = "posten", _glatte_zeilen(text)
    kopfzeile = next((z for z in zeilen if _KOPFZEILE.search(z) and not re.search(_G, z)), "")
    if kopfzeile:
        spalten, vorn = True, bool(re.match(r"(?i)(?:pos\.?\s+)?(?:menge|anzahl|stück)\b", kopfzeile))
    ueblich = _uebliche_lesart([_lesarten(z, spalten, vorn) for z in zeilen])
    for z in zeilen:
        if " | " in z or z.startswith("|"):
            return None
        if z == kopfzeile:
            continue
        if m := _PE.fullmatch(z):
            b.posten.append(_posten_aus(m))
            continue
        ende = _AM_ENDE.fullmatch(z)
        if ende is None:
            if phase == "posten" and b.posten and re.search(_G, z):
                rest.append(z)  # ein Betrag mitten in der Zeile, zwischen den Posten
            continue
        wort, betrag = ende["name"].strip(" .:;-"), _zahl(ende["b"])
        ohne_cur = re.sub(rf"(?i)\s*{_CUR}$", "", wort).strip(" .:;-")
        if m := _STEUER.fullmatch(ohne_cur):
            satz = _zahl(m["s1"] or m["s2"]) if m["s1"] or m["s2"] else None
            b.steuern.append((satz, betrag, _zahl(m["basis"]) if m["basis"] else None))
            b.darin = b.darin or bool(m["darin"])
            phase = "summen"
            continue
        if _UEBERTRAG.match(ohne_cur):
            if betrag != sum((p.betrag for p in b.posten), D(0)):
                b.lueckenlos = False
            if ohne_cur.lower().startswith("zwischensumme"):
                b.netto, b.netto_wort = betrag, ohne_cur
            continue
        if phase == "posten" and _NETTO.fullmatch(ohne_cur):
            b.netto, b.netto_wort, phase = betrag, ohne_cur, "summen"
            continue
        if _BRUTTO.fullmatch(ohne_cur) and b.posten:
            if phase == "posten" and not b.steuern:
                b.brutto, b.brutto_wort, phase = betrag, ohne_cur, "gesamt"  # „Summe EUR 312,00“ direkt unter den Posten
            elif b.brutto is None:
                b.brutto, b.brutto_wort = betrag, ohne_cur
            elif phase == "gesamt" and b.steuern and not b.darin and b.netto is None:  # erst „Summe“, dann Steuer, dann „Gesamtbetrag“: die Summe war das Netto
                b.netto, b.netto_wort, b.brutto, b.brutto_wort = b.brutto, b.brutto_wort, betrag, ohne_cur
            phase = "gesamt" if phase == "gesamt" and not b.steuern else "summen"
            continue
        if phase != "posten":
            continue
        if rest:
            b.lueckenlos, rest = False, []
        if _UNKLAR.search(z):
            b.lueckenlos = False
            continue
        if _ABZUG.search(wort) and not re.search(_G, wort):  # „Nachlass 5 %   -52,30“
            b.posten.append(_Posten(wort, betrag if betrag < 0 else -betrag))
            b.lueckenlos = b.lueckenlos and betrag < 0
            continue
        if (p := _gewaehlt(_lesarten(z, spalten, vorn), ueblich)) is not None:
            b.posten.append(p)
        else:
            name = re.split(rf"\s+(?:{_Z})(?=\s|$)", wort)[0].strip(" .,:;-") or wort
            b.posten.append(_Posten(name, betrag))
    if phase == "gesamt" and b.steuern and not b.darin and b.netto is None and b.brutto is not None:
        b.lueckenlos = False
    return b if b.posten and (b.netto is not None or b.brutto is not None or sum(p.geprueft for p in b.posten) >= 1) else None


def _beleg_aus_tabelle(t: _Tabelle) -> _Beleg | None:
    """Eine Tabelle mit Betragsspalte, unter deren Posten Netto, Steuer und Gesamtbetrag stehen."""
    s_betrag = _spalte(t.kopf, _S_BETRAG)
    if s_betrag is None:
        return None
    s_menge, s_preis, s_einheit = _spalte(t.kopf, _S_MENGE), _spalte(t.kopf, _S_PREIS), _spalte(t.kopf, _S_EINHEIT)
    b, breite, phase = _Beleg(), len(t.kopf), "posten"
    for z in t.zeilen:
        voll = [c for c in z if c]
        if not voll:
            continue
        roh = z[s_betrag] if len(z) == breite else voll[-1]  # Word lässt leere Zellen am Rand weg
        betrag, wort = _zahl(roh), voll[0].strip(" .:;-")
        if betrag is None:
            if any(_zahl(c) is not None for c in voll[1:]) and phase == "posten":
                b.lueckenlos = False
            continue
        if m := _STEUER.fullmatch(wort):
            b.steuern.append((_zahl(m["s1"] or m["s2"]) if m["s1"] or m["s2"] else None, betrag, _zahl(m["basis"]) if m["basis"] else None))
            b.darin, phase = b.darin or bool(m["darin"]), "summen"
        elif phase == "posten" and _NETTO.fullmatch(wort):
            b.netto, b.netto_wort, phase = betrag, wort, "summen"
        elif _BRUTTO.fullmatch(wort) and b.posten:
            if b.brutto is not None and phase == "gesamt" and b.steuern and b.netto is None and not b.darin:
                b.netto, b.netto_wort = b.brutto, b.brutto_wort
            if b.brutto is None or phase == "gesamt":
                b.brutto, b.brutto_wort = betrag, wort
            phase = "gesamt" if phase == "posten" else phase
        elif phase == "posten":
            if _UNKLAR.search(" ".join(voll)):
                b.lueckenlos = False
                continue
            menge = preis = None
            if len(z) == breite and s_menge is not None and s_preis is not None:
                mm = re.fullmatch(rf"({_Z})\s*([A-Za-zÄÖÜäöüß²³.]*)", z[s_menge])
                menge, preis = _zahl(mm[1]) if mm else None, _zahl(z[s_preis])
            if _ABZUG.search(wort) and menge is None:
                b.posten.append(_Posten(wort, betrag if betrag < 0 else -betrag))
                b.lueckenlos = b.lueckenlos and betrag < 0
            elif menge and preis is not None and not re.search(r"%|(?i:je|pro|/)\s*\d", " ".join(voll)):
                spiel = abs(menge) * _halb(z[s_preis]) + abs(preis) * _halb(mm[1]) + max(_halb(roh), D("0.0051") if _stellen(roh) else D("0.5") if _stellen(z[s_preis]) else D(0))
                eng = max(_halb(roh), D("0.0051") if _stellen(roh) or not _stellen(z[s_preis]) else D("0.5"))
                b.posten.append(_Posten(_name(z, s_menge) or wort, betrag, menge, preis, (z[s_einheit] if s_einheit is not None else mm[2]).strip("."), spiel if menge != menge.to_integral_value() or abs(menge) >= 100 else eng, True))
            else:
                b.posten.append(_Posten(wort, betrag))
    return b if b.posten and (b.netto is not None or b.brutto is not None) else None


# ---------------------------------------------------------------- ein Beleg
def _pruefe_beleg(name: str, b: _Beleg, stil: _Stil) -> list[Befund]:
    """Menge mal Preis, Summe der Posten, Steuer, Gesamtbetrag. Daraus, wenn etwas nicht passt, was richtig wäre."""
    g, z = stil.geld, stil.zahl
    falsch = [p for p in b.posten if p.falsch]
    if len(falsch) > max(1, sum(p.geprueft for p in b.posten) // 2):  # passt es meistens nicht, ist die Spalte etwas anderes als Menge oder Preis
        return []
    summe = sum((p.betrag for p in b.posten), D(0))
    berichtigt = summe + sum((p.soll - p.betrag for p in falsch), D(0))
    basis, basis_wort = (b.brutto, b.brutto_wort) if b.netto is None else (b.netto, b.netto_wort)
    satz = b.steuern[0][0] if len(b.steuern) == 1 else None
    runden = D("0.051")  # Rundung je Zeile oder auf fünf Rappen: Ein paar Cent sind kein Rechenfehler
    mangel = [f"Position „{p.name}“: {z(p.menge)} × {g(p.preis)} = {g(p.soll)}, angegeben sind {g(p.betrag)} ({g(abs(p.betrag - p.soll))} zu {'viel' if p.betrag > p.soll else 'wenig'})" for p in falsch]
    punkte = [Punkt(p.name, (p.soll, p.betrag)) for p in falsch]
    geprueft = [f"{sum(p.geprueft for p in b.posten)} Positionen (Menge × Einzelpreis)"] if any(p.geprueft for p in b.posten) else []
    richtig = basis  # was bei Netto stehen müsste
    if basis is not None and len(b.posten) >= 2 or basis is not None and falsch:
        if abs(summe - basis) <= runden:
            richtig = berichtigt
            geprueft.append(f"Summe der Positionen {g(summe)}")
        elif falsch and abs(berichtigt - basis) <= runden:  # nur die Zeile ist verschrieben, die Summe rechnet schon richtig
            mangel[-1] += f"; {basis_wort} {g(basis)} rechnet mit dem richtigen Betrag"
        elif b.lueckenlos and not falsch and (abs(summe - basis) * 2 <= abs(summe) or sum(p.geprueft for p in b.posten) * 2 > len(b.posten)):  # sind die meisten Zeilen nachgerechnet, sind es wirklich die Posten
            mangel.append(f"Die Positionen ergeben zusammen {g(summe)}, als {basis_wort} angegeben sind {g(basis)}")
            punkte.append(Punkt("", (summe, basis)))
            richtig = summe
        elif falsch:
            richtig = None
    elif basis is not None and falsch:
        richtig = None
    steuer_soll = None
    if b.netto is not None and satz is not None and not b.darin:
        steuer_soll = _cent(b.netto * satz / 100)
        if b.steuern[0][2] not in (None, b.netto):
            steuer_soll = None
        elif abs(steuer_soll - b.steuern[0][1]) > D("0.011") + D("0.005") * len(b.posten):
            punkte.append(Punkt("", (steuer_soll, b.steuern[0][1])))
            mangel.append(f"{z(satz)} % Steuer auf {g(b.netto)} sind {g(steuer_soll)}, angegeben sind {g(b.steuern[0][1])}")
        else:
            geprueft.append(f"{z(satz)} % Steuer")
    if b.netto is not None and b.steuern and b.brutto is not None and not b.darin:
        gesamt = b.netto + sum((s[1] for s in b.steuern), D(0))
        if abs(gesamt - b.brutto) > runden:
            punkte.append(Punkt("", (gesamt, b.brutto)))
            mangel.append(f"{g(b.netto)} plus {g(gesamt - b.netto)} Steuer ergeben {g(gesamt)}, als {b.brutto_wort} angegeben sind {g(b.brutto)}")
        else:
            geprueft.append(b.brutto_wort)
    if not mangel:
        return [Befund(f"Nachgerechnet in „{name}“, stimmt: " + ", ".join(geprueft) + ".", True, "beleg")] if geprueft and b.lueckenlos and not (basis is not None and len(b.posten) >= 2 and abs(summe - basis) > runden) else []
    text = f"Nachgerechnet in „{name}“, passt nicht: " + "; ".join(mangel) + "."
    if richtig is not None and basis is not None and richtig != basis:
        folge = [f"{basis_wort} {g(richtig)} statt {g(basis)}"]
        if b.netto is not None and satz is not None and not b.darin:
            neu = _cent(richtig * satz / 100)
            folge.append(f"{z(satz)} % Steuer {g(neu)} statt {g(b.steuern[0][1])}")
            if b.brutto is not None:
                fuenfer = (richtig + neu).quantize(D("0.01")) * 20
                rund = f" (auf fünf Rappen gerundet {g(fuenfer.to_integral_value(ROUND_HALF_UP) / 20)})" if stil.schweiz and fuenfer != fuenfer.to_integral_value() else ""
                folge.append(f"{b.brutto_wort} {g(richtig + neu)}{rund} statt {g(b.brutto)}, Unterschied {g(abs(b.brutto - richtig - neu))}")
        text += f" {'Stimmen Menge und Einzelpreis, wäre' if falsch else 'Stimmen die Positionen, wäre'} richtig: " + "; ".join(folge) + "."
    elif richtig is not None and b.netto is not None and steuer_soll is not None and b.brutto is not None and not falsch and abs(steuer_soll - b.steuern[0][1]) > D("0.011") + D("0.005") * len(b.posten):
        text += f" Mit der richtigen Steuer wäre {b.brutto_wort} {g(b.netto + steuer_soll)} statt {g(b.brutto)}."
    return [Befund(text, False, "beleg", tuple(punkte))]


def richtiger_gesamtbetrag(b: _Beleg) -> Decimal | None:
    """Der Gesamtbetrag, der sich aus Mengen, Preisen und einem Steuersatz ergibt; None, wenn das nicht eindeutig ist."""
    summe = sum((p.betrag for p in b.posten), D(0))
    neu = summe + sum((p.soll - p.betrag for p in b.posten if p.falsch), D(0))
    if b.netto is None:
        return neu if b.brutto is not None and abs(summe - b.brutto) <= D("0.011") else None
    if len(b.steuern) != 1 or b.steuern[0][0] is None or abs(summe - b.netto) > D("0.011"):
        return None
    return neu + _cent(neu * b.steuern[0][0] / 100)


_SKONTO = re.compile(r"(?i)(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:%|prozent)\s*skonto|skonto\s*(?:von\s*)?(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:%|prozent)")
_TAGE = re.compile(r"(?i)\b(\d{1,3})\s*(?:kalender)?tage?n?\b")
_BELEGDATUM = re.compile(r"(?i)\b(?:rechnungsdatum|belegdatum|datum)\s*:?\s*(\d{1,2})\.(\d{1,2})\.(\d{4})|\brechnung\b[^\n]{0,40}?\bvom\s+(\d{1,2})\.(\d{1,2})\.(\d{4})")


def _skonto(name: str, text: str, b: _Beleg, stil: _Stil) -> list[Befund]:
    """Skontobetrag, Zahlbetrag und letzter Tag, wenn der Beleg genau eine Skontofrist nennt; zählt der richtige Gesamtbetrag, mit ihm."""
    klauseln = [k for z in _glatte_zeilen(text) for k in re.split(r"[;]|,(?!\d)|\.(?=\s|$)", z) if "skonto" in k.lower()]
    treffer = [(m, _TAGE.findall(k)) for k in klauseln for m in _SKONTO.finditer(k)]
    if len(treffer) != 1 or len(treffer[0][1]) != 1 or b.brutto is None or re.search(r"(?i)skonto\w*\s+(?:auf|vom)\s+(?:den\s+)?(?:netto|waren|material)", text):
        return []
    satz, tage = _zahl(treffer[0][0][1] or treffer[0][0][2]), int(treffer[0][1][0])
    daten = {tuple(int(x) for x in (m[1:4] if m[1] else m[4:7])) for m in (list(x.groups()) and [None, *x.groups()] for x in _BELEGDATUM.finditer(text)) if m}
    bis = ""
    if len(daten) == 1:
        t, mo, j = daten.pop()
        try:
            ende = dt.date(j, mo, t) + dt.timedelta(days=tage)
            bis = f" bei Zahlung bis {T.WEEKDAYS[ende.weekday()]}, {ende.strftime('%d.%m.%Y')} ({tage} Tage ab Rechnungsdatum)"
        except ValueError:
            pass
    zeile = lambda x: f"{stil.zahl(satz)} % von {stil.geld(x)} sind {stil.geld(x * satz / 100)}, zu zahlen {stil.geld(x - _cent(x * satz / 100))}"  # noqa: E731
    neu = richtiger_gesamtbetrag(b)
    text = f"Skonto in „{name}“{bis}: "
    if neu is not None and any(p.falsch for p in b.posten) and neu != b.brutto:
        return [Befund(text + f"vom nachgerechneten Betrag {zeile(neu)}; vom angegebenen Betrag {zeile(b.brutto)}.", True, "skonto")]
    return [Befund(text + zeile(b.brutto) + ".", True, "skonto")]


# ---------------------------------------------------------------- Spalten, die zusammenhängen
@dataclass(frozen=True)
class _Beziehung:
    art: str  # produkt, differenz, summe, zeit
    a: int
    b: int
    c: int
    pause: int | None = None


def _zeit(c: str) -> Decimal | None:
    m = _UHR.fullmatch(c.strip())
    return D(int(m[1]) * 60 + int(m[2])) if m and ":" in c else None


def _werte(t: _Tabelle) -> tuple[list[list[str]], dict[int, str]]:
    """Die Datenzeilen ohne Summen und je Spalte ihre Art: zahl oder zeit."""
    breite = len(t.kopf)
    daten = [z for z in t.zeilen if len(z) == breite and not any(_SUMME.fullmatch(c) for c in z[:3] if c) and sum(bool(c) for c in z) >= min(3, breite)]
    arten = {}
    for i in range(breite):
        voll = [z[i] for z in daten if z[i]]
        if len(voll) * 2 < len(daten) or not voll:
            continue
        if sum(_zeit(c) is not None for c in voll) == len(voll):
            arten[i] = "zeit"
        elif sum(_zahl(c) is not None for c in voll) >= 0.8 * len(voll) and not re.fullmatch(r"(?i)(?:lfd\.?\s*)?(?:nr|pos|zeile|jahr|plz|id|konto|tel|durchwahl|postleitzahl|artikelnummer|kundennummer)\b.*", t.kopf[i]):
            arten[i] = "zahl"
    return daten, arten


def _ergebnis(bz: _Beziehung, z: list[str], kopf: list[str]) -> tuple[Decimal, Decimal] | None:
    """Was in der letzten Spalte stehen müsste, und was Rundung erklärt."""
    if bz.art == "zeit":
        von, bis = _zeit(z[bz.a]), _zeit(z[bz.b])
        if von is None or bis is None:
            return None
        pause = D(0)
        if bz.pause is not None and z[bz.pause]:
            p = _zeit(z[bz.pause]) if ":" in z[bz.pause] else _zahl(z[bz.pause])
            if p is None:
                return None
            pause = p if ":" in z[bz.pause] or re.search(r"(?i)min", kopf[bz.pause]) or p >= 5 else p * 60
        dauer = (bis - von + (1440 if bis < von else 0) - pause) / 60
        return dauer, max(_halb(z[bz.c]), D("0.0051"))
    a, b = _zahl(z[bz.a]), _zahl(z[bz.b])
    if a is None or b is None:
        return None
    if bz.art == "produkt":
        genau = abs(a) < 100 and abs(b) < 100 and a == a.to_integral_value() or a == a.to_integral_value() and b == b.to_integral_value()
        spiel = D(0) if genau else abs(a) * _halb(z[bz.b]) + abs(b) * _halb(z[bz.a])
        return a * b, spiel + (_halb(z[bz.c]) or (D("0.5") if (a * b) != (a * b).to_integral_value() else D(0))) + D("0.0001")
    return (b - a if bz.art == "differenz" else a - b if bz.art == "rest" else a + b), _halb(z[bz.a]) + _halb(z[bz.b]) + _halb(z[bz.c]) if max(_stellen(z[i]) for i in (bz.a, bz.b, bz.c)) > 2 else D("0.0051")


def _nichtssagend(bz: _Beziehung, z: list[str]) -> bool:
    if bz.art == "zeit":
        return False
    a, b = _zahl(z[bz.a]), _zahl(z[bz.b])
    return a in (0, None) or b in (0, None) or (bz.art == "produkt" and (a == 1 or b == 1))


def _erwartet(bz: _Beziehung, kopf: list[str]) -> bool:
    """Nennen die Überschriften die Beziehung selbst? Dann genügt schon eine Zeile, in der sie aufgeht."""
    h = [kopf[i] for i in (bz.a, bz.b, bz.c)]
    if bz.art == "produkt":
        return bool((_S_MENGE.fullmatch(h[0]) and _S_PREIS.fullmatch(h[1]) or _S_PREIS.fullmatch(h[0]) and _S_MENGE.fullmatch(h[1])) and _S_BETRAG.fullmatch(h[2]))
    if bz.art == "differenz":
        return bool(_S_ALT.fullmatch(h[0]) and _S_NEU.fullmatch(h[1]))
    return bz.art == "zeit"


def _beziehungen(t: _Tabelle) -> tuple[list[tuple[_Beziehung, list[int], list[int]]], list[list[str]]]:
    """Je Ergebnisspalte höchstens eine Beziehung zu zwei Spalten links davon, die in fast allen Zeilen aufgeht."""
    daten, arten = _werte(t)
    if not 1 <= len(daten) <= MAX_ZEILEN or len(arten) > 12:
        return [], daten
    zahlen, zeiten = [i for i, a in arten.items() if a == "zahl"], [i for i, a in arten.items() if a == "zeit"]
    aus = []
    for c in zahlen + zeiten:
        moeglich = [_Beziehung(art, a, b, c) for a, b in combinations([i for i in zahlen if i < c], 2) for art in ("produkt", "differenz", "rest", "summe")] if c in zahlen else []
        if c in zahlen and len(zeiten) == 2 and max(zeiten) < c:
            moeglich += [_Beziehung("zeit", *zeiten, c, p) for p in [None, *(i for i in zahlen if i < c)]]
        treffer = []
        for bz in moeglich:
            passt, nicht = [], []
            for i, z in enumerate(daten):
                ist, soll = _zahl(z[c]), _ergebnis(bz, z, t.kopf)
                if ist is None or soll is None:
                    continue
                (passt if abs(ist - soll[0]) <= soll[1] else nicht).append(i)
            echt = [i for i in passt if not _nichtssagend(bz, daten[i])]
            if len(echt) >= (1 if _erwartet(bz, t.kopf) else 3) and len(nicht) <= max(1, len(daten) // 5) and len(nicht) < len(echt) + (1 if _erwartet(bz, t.kopf) else 0):
                treffer.append((len(passt), bz, passt, nicht))
        treffer.sort(key=lambda x: (-x[0], x[1].pause is None))
        if treffer and (len(treffer) == 1 or treffer[0][0] > treffer[1][0] or not treffer[0][3]):
            aus.append(treffer[0][1:])
    return aus, daten


_WORT = {"produkt": "{a} × {b}", "differenz": "{b} minus {a}", "rest": "{a} minus {b}", "summe": "{a} plus {b}"}


def _folgen(t: _Tabelle, spalte: int, alt_neu: list[tuple[Decimal, Decimal]], daten: list[list[str]], stil: _Stil) -> list[str]:
    """Was sich unter der Tabelle ändert, wenn die Zeilen berichtigt sind: die Summe und jede Zelle darunter, die sich eindeutig aus ihr ergibt (Summe mal Satz, Summe plus Steuer)."""
    unterschied = sum((n - a for a, n in alt_neu), D(0))
    gesamt = sum((x for z in daten if (x := _zahl(z[spalte])) is not None), D(0))
    werte: list[tuple[str, Decimal, Decimal]] = []  # Bezeichnung, alt, neu
    aus = []
    for z in t.zeilen:
        voll = [c for c in z if c]
        if len(z) == len(t.kopf) and z in daten or len(voll) < 2:
            continue
        x = _zahl(z[spalte] if len(z) == len(t.kopf) else voll[-1])
        if x is None:
            continue
        wort = voll[0].strip(" .:;-")
        if _SUMME.fullmatch(wort) and not werte and abs(x - gesamt) <= D("0.011"):
            werte.append((wort, x, x + unterschied))
            aus.append(werte[-1])
            continue
        if not werte:
            continue
        neu = set()
        if m := re.search(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*%", wort):
            f = _zahl(m[1]) / 100
            neu |= {_cent(n * f) for _, a, n in werte if a != n and abs(_cent(a * f) - x) <= D("0.011")}
        for (_, a1, n1), (_, a2, n2) in combinations(werte, 2):
            neu |= {f(n1, n2) for f in (lambda p, q: p * q, lambda p, q: p + q, lambda p, q: p - q) if abs(f(a1, a2) - x) <= D("0.011")}
        n = neu.pop() if len(neu) == 1 else x
        werte.append((wort, x, n))
        if n != x:
            aus.append(werte[-1])
    zeige = stil.geld if any(a != a.to_integral_value() for _, a, _ in aus) else stil.zahl
    return [f"{w} {(stil.zahl if a == a.to_integral_value() and n == n.to_integral_value() else zeige)(n)} statt {(stil.zahl if a == a.to_integral_value() and n == n.to_integral_value() else zeige)(a)} (Unterschied {(stil.zahl if a == a.to_integral_value() and n == n.to_integral_value() else zeige)(abs(n - a))})" for w, a, n in aus]


def _bemerkung(z: list[str], daten: list[list[str]], arten: dict[int, str]) -> bool:
    """Steht in dieser Zeile ein Wort in einer Spalte, die sonst leer ist („Zählerwechsel“)? Dann hat die Abweichung vielleicht ihren Grund."""
    return any(z[i] and i not in arten and sum(bool(x[i]) for x in daten) * 2 <= len(daten) for i in range(len(z)))


def _pruefe_tabelle(name: str, t: _Tabelle, stil: _Stil) -> list[Befund]:
    aus: list[Befund] = []
    bezuege, daten = _beziehungen(t)
    _, arten = _werte(t)
    ort = f"„{name}“" + (f", Blatt {t.name}" if t.name else "")
    for bz, passt, nicht in bezuege:
        rechnung = _WORT[bz.art].format(a=t.kopf[bz.a], b=t.kopf[bz.b]) if bz.art != "zeit" else f"{t.kopf[bz.b]} minus {t.kopf[bz.a]}" + (f" minus {t.kopf[bz.pause]}" if bz.pause is not None else "")
        nicht = [i for i in nicht if not _bemerkung(daten[i], daten, arten)]
        if not nicht:
            if len(passt) == len(daten):
                aus.append(Befund(f"Nachgerechnet in {ort}, stimmt in allen {len(daten)} Zeilen: {t.kopf[bz.c]} = {rechnung}.", True, "tabelle"))
            continue
        teile, alt_neu, punkte = [], [], []
        for i in nicht:
            z = daten[i]
            soll = _ergebnis(bz, z, t.kopf)[0]
            ist = _zahl(z[bz.c])
            soll = soll.quantize(D(1).scaleb(-max(_stellen(z[bz.c]), 2 if soll != soll.to_integral_value() else 0)), ROUND_HALF_UP)
            alt_neu.append((ist, soll))
            punkte.append(Punkt(_name(z, bz.a) or _name(z), (soll, ist)))
            geld = _stellen(z[bz.c]) == 2
            zeige = stil.geld if geld else stil.zahl
            nr = t.nummern[t.zeilen.index(z)] if t.nummern else ""
            teile.append(f"{'Zeile ' + nr + ' ' if nr else ''}({_name(z, bz.a) or _name(z)}): {rechnung} = {zeige(soll)}, eingetragen sind {zeige(ist)}")
        text = f"Nachgerechnet in {ort}, passt nicht: " + "; ".join(teile) + "."
        if folgen := _folgen(t, bz.c, alt_neu, daten, stil):
            text += " Damit wäre richtig: " + "; ".join(folgen) + "."
        aus.append(Befund(text, False, "tabelle", tuple(punkte)))
    berichtigt = {bz.c for bz, _, nicht in bezuege if nicht}
    return aus + [b for i, a in arten.items() if a == "zahl" and i not in berichtigt and (b := _spaltensumme(ort, t, i, daten, stil)) is not None]


def _spaltensumme(ort: str, t: _Tabelle, i: int, daten: list[list[str]], stil: _Stil) -> Befund | None:
    """Eine Summenzeile unter einer Spalte. Mehrere Summenzeilen, eine fehlende Zelle, ein Abzug oder ein Übertrag dazwischen: schweigen."""
    zeilen = [(z, voll) for z in t.zeilen if (voll := [c for c in z if c])]
    summen = [k for k, (_, voll) in enumerate(zeilen) if _SUMME.fullmatch(voll[0].strip(" .:;-"))]
    if len(summen) != 1 or summen[0] < 2:
        return None
    z, voll = zeilen[summen[0]]
    ist = _zahl(z[i]) if len(z) == len(t.kopf) else _zahl(voll[-1]) if i == len(t.kopf) - 1 else None
    darueber = [x for x, _ in zeilen[: summen[0]]]
    if ist is None or any(len(x) != len(t.kopf) or _zahl(x[i]) is None or _ABZUG.search(" ".join(x)) or _UEBERTRAG.match(" ".join(x)) or _UNKLAR.search(" ".join(x)) for x in darueber):
        return None
    werte = [_zahl(x[i]) for x in darueber]
    soll = sum(werte, D(0))
    zeige = stil.geld if any(w != w.to_integral_value() for w in [*werte, ist]) else stil.zahl
    if abs(soll - ist) <= D("0.011"):
        return Befund(f"Nachgerechnet in {ort}, stimmt: {voll[0]} {t.kopf[i]} {zeige(ist)}.", True, "tabelle")
    if abs(ist) < max(abs(w) for w in werte) or abs(ist - soll) * 2 > abs(soll) or ist in (1, 100):  # ein Durchschnitt, ein Höchstwert, gerundete Anteile
        return None
    return Befund(f"Nachgerechnet in {ort}, passt nicht: Die {len(werte)} Werte der Spalte {t.kopf[i]} ergeben zusammen {zeige(soll)}, als {voll[0]} eingetragen sind {zeige(ist)}.", False, "tabelle", (Punkt("", (soll, ist)),))


_S_IST = re.compile(r"(?i)(?:lager)?bestand(?:\s+(?:ist|aktuell))?|ist(?:-?\s*bestand)?|aktuell(?:er\s+bestand)?|vorrat|vorhanden")
_S_MIN = re.compile(r"(?i)(?:mindest|melde|min(?:imal)?\.?-?\s*)bestand|minimum|mindestmenge|min\.?")
_S_SOLL = re.compile(r"(?i)(?:soll|ziel|höchst|maximal|max\.?-?\s*)-?bestand|soll|maximum|ziel|max\.?")


def _pruefe_bestand(name: str, t: _Tabelle, stil: _Stil) -> list[Befund]:
    """Artikel unter dem Mindestbestand und wie viele bis zum Sollbestand fehlen."""
    ist, mind, soll = (_spalte(t.kopf, m) for m in (_S_IST, _S_MIN, _S_SOLL))
    if ist is None or mind is None:
        return []
    zeilen, punkte = [], []
    for z in t.zeilen:
        if len(z) != len(t.kopf) or None in (i := _zahl(z[ist]), m := _zahl(z[mind])):
            continue
        if i < m:
            s = _zahl(z[soll]) if soll is not None else None
            weitere = [c for k, c in enumerate(z[: min(ist, mind)]) if c][:3]
            punkte.append(Punkt(z[0], tuple(x for x in ((s - i) if s is not None else None, m - i, i, m, s) if x is not None)))
            zeilen.append(f"{', '.join(weitere)}: Bestand {stil.zahl(i)}, Mindestbestand {stil.zahl(m)}" + (f", bis zum Sollbestand {stil.zahl(s)} fehlen {stil.zahl(s - i)}" if s is not None and s > i else f", es fehlen {stil.zahl(m - i)}"))
    if not zeilen or len(zeilen) > 25:
        return []
    return [Befund(f"Unter dem Mindestbestand in „{name}“ ({len(zeilen)} von {len(t.zeilen)} Artikeln): " + "; ".join(zeilen) + ".", False, "bestand", tuple(punkte))]


def pruefe(name: str, text: str) -> list[Befund]:
    """Alles, was sich an einem Beleg oder einer Tabelle nachrechnen lässt. Ein Lesefehler führt zu keinem Befund, nie zu einem falschen."""
    try:
        stil, aus = _stil(text), []
        tabellen = _tabellen(text)
        for t in tabellen:
            if (b := _beleg_aus_tabelle(t)) and (b.netto is not None or b.steuern):
                aus += _pruefe_beleg(name, b, stil) + _skonto(name, text, b, stil)
            else:
                aus += _pruefe_tabelle(name, t, stil)
            aus += _pruefe_bestand(name, t, stil)
        if not tabellen and (b := _beleg_aus_zeilen(text)):
            aus += _pruefe_beleg(name, b, stil) + _skonto(name, text, b, stil)
        return aus
    except (ArithmeticError, ValueError, LookupError):
        return []


# ---------------------------------------------------------------- zwei Belege
_SORTEN = {"Bestellung": r"bestell(?:ung|schein|liste)", "Auftrag": r"auftrag(?:sbestätigung)?", "Angebot": r"angebot|offerte|kostenvoranschlag", "Preisliste": r"preis(?:liste|e|blatt)", "Lieferschein": r"liefer(?:schein|ung)", "Rechnung": r"(?:schluss|teil|e-)?rechnung",
           "Stundenzettel": r"stunden(?:zettel|liste|nachweis)?|zeitnachweis|rapport"}
_SOLL = ("Bestellung", "Auftrag", "Angebot", "Preisliste")


@dataclass
class _Liste:
    datei: str
    sorte: str
    posten: list[_Posten]
    lueckenlos: bool
    pauschal: list[_Posten] = field(default_factory=list)  # Posten nur mit Betrag: Anfahrt, Zustellung
    vermerke: list[str] = field(default_factory=list)  # „2 gebrochen, nur 48 angenommen“: ändert die Menge, steht aber in keiner Spalte


_VERMERK = re.compile(r"(?i)beschädigt|beschaedigt|gebrochen|zerbrochen|bruch\b|defekt|kaputt|\bfehl(?:t|en|te|ten|end\w*|menge\w*)\b|\bzurück|retour|\bnicht\s+(?:angenommen|geliefert|vorhanden|lieferbar|enthalten)|nachliefer|nachgeliefert|reklam|\bmangel|\bmängel|storn|"
                      r"teilliefer|\brest\b|\bnur\s+\d|\bstatt\b|angenommen|abweich|\bersatz|ausverkauft|vergriffen|rückstand")


def _vermerke(zeilen: list[str], posten: list[_Posten]) -> list[str]:
    """Zeilen nach dem ersten Artikel, die selbst kein Artikel sind und von Schaden, Rückgabe oder Nachlieferung sprechen."""
    namen = {p.name for p in posten}
    erste = next((i for i, z in enumerate(zeilen) if any(n and n in z for n in namen)), len(zeilen))
    return [z[:160] for z in zeilen[erste + 1:] if _VERMERK.search(z) and not (any(n in z for n in namen) and re.search(r"\d\s*$", z))][:3]


def _sorte(name: str, text: str) -> str:
    """Bestellung, Lieferschein, Rechnung …: aus dem Titel des Blatts, den ersten Zeilen und dem Dateinamen, wenn alle dasselbe sagen."""
    kopf = " \n".join(z for z in text.splitlines()[:9] if not z.startswith("| "))
    for quelle in (kopf, name.replace("_", " ").replace("-", " ")):
        da = [s for s, m in _SORTEN.items() if re.search(rf"(?i)(?<![a-zäöüß]){m}(?![a-zäöüß])", quelle)]
        if len(da) == 1:
            return da[0]
    return ""


def _liste(name: str, text: str) -> _Liste | None:
    """Die Artikel eines Belegs mit Menge oder Preis."""
    sorte = _sorte(name, text)
    for t in _tabellen(text):
        s_name, s_menge, s_preis, s_einheit, s_betrag = (_spalte(t.kopf, m) for m in (_S_NAME, _S_MENGE, _S_PREIS, _S_EINHEIT, _S_BETRAG))
        if s_name is None or (s_menge is None and s_preis is None):
            continue
        posten, ganz = [], True
        for z in t.zeilen:
            voll = [c for c in z if c]
            if not voll or _SUMME.fullmatch(voll[0]) or _NETTO.fullmatch(voll[0]) or _BRUTTO.fullmatch(voll[0]) or _STEUER.fullmatch(voll[0]):
                continue
            if len(z) != len(t.kopf):
                ganz = False
                continue
            mm = re.fullmatch(rf"({_Z})\s*([A-Za-zÄÖÜäöüß²³.]*)", z[s_menge]) if s_menge is not None else None
            p = _zahl(z[s_preis]) if s_preis is not None else None
            if mm is None and p is None:
                ganz = ganz and not any(_zahl(c) is not None for c in voll)
                continue
            posten.append(_Posten(z[s_name], _zahl(z[s_betrag]) if s_betrag is not None else None, _zahl(mm[1]) if mm else None, p, (z[s_einheit] if s_einheit is not None else mm[2] if mm else "").strip(".")))
        bemerkung = [f"{z[s_name]}: {c}" for z in t.zeilen if len(z) == len(t.kopf) for c, h in zip(z, t.kopf) if c and re.match(r"(?i)(?:bemerkung|hinweis|vermerk|notiz|anmerkung)", h)]
        frei = [z for z in _glatte_zeilen(text) if "|" not in z]
        return _Liste(name, sorte, posten, ganz, vermerke=[*bemerkung[:3], *(z[:160] for z in frei if _VERMERK.search(z))][:3]) if posten else None
    if b := _beleg_aus_zeilen(text):
        posten = [p for p in b.posten if p.menge is not None]
        if posten:
            return _Liste(name, sorte, posten, b.lueckenlos, [p for p in b.posten if p.menge is None], _vermerke(_glatte_zeilen(text), posten))
    posten, ganz, spalte = [], True, False
    for z in _glatte_zeilen(text):
        if re.fullmatch(r"(?i)(?:pos\.?\s+)?(?:artikel|bezeichnung|ware|material)\w*\s+(?:menge|anzahl|stück)(?:\s+einheit)?", z):
            spalte = True
            continue
        if m := _MENGE_VORN.fullmatch(z) or _MENGE_HINTEN.fullmatch(z) or (_MENGE_OHNE.fullmatch(z) if spalte else None):
            if ":" not in m["name"] and not re.search(r"\d{1,2}\.\d{1,2}\.\d{2,4}", z):
                posten.append(_Posten(m["name"].strip(" .,;-"), None, _zahl(m["m"]), None, (m.groupdict().get("e") or "").strip(".")))
        elif posten and re.search(rf"\d\s*{_EINHEITEN}(?![A-Za-zÄÖÜäöüß])", z):
            ganz = False
    return _Liste(name, sorte, posten, ganz, vermerke=_vermerke(_glatte_zeilen(text), posten)) if len(posten) >= 2 else None


_FUELL = {"der", "die", "das", "und", "mit", "für", "in", "aus", "ca", "inkl", "à", "je"}


def worte(name: str) -> frozenset[str]:
    return frozenset(re.sub(r"(?<=[a-zäöüß]{4})(?:en|er|n|s|e)$", "", w) for w in re.findall(r"[a-zäöüß]+|\d+(?:[.,]\d+)?", name.casefold()) if w not in _FUELL and not re.fullmatch(rf"(?i){_EINHEITEN}", w) or w.isdigit())


def nennt(worte_im_text: frozenset[str], name: str) -> bool:
    """Kommt der Artikel oder die Zeile im Text vor? Mehr als die Hälfte der Wörter genügt; Maße im Namen zählen nicht („Flächenreiniger 5 l“)."""
    w = {x for x in worte(name) if not x[0].isdigit() and len(x) > 1}
    return bool(w) and len(w & worte_im_text) * 2 > len(w)


def _paare(a: list[_Posten], b: list[_Posten]) -> tuple[list[tuple[_Posten, _Posten]], list[_Posten], list[_Posten]] | None:
    """Gleiche Artikel über ihre Bezeichnung: dieselben Wörter, oder die Wörter des einen stecken eindeutig im anderen. None, wenn eine Bezeichnung in einem Beleg doppelt steht."""
    wa, wb = [worte(p.name) for p in a], [worte(p.name) for p in b]
    if len(set(wa)) < len(wa) or len(set(wb)) < len(wb) or frozenset() in wa or frozenset() in wb:
        return None
    paare, frei = [], set(range(len(b)))
    offen = []
    for i, w in enumerate(wa):
        if w in wb:
            j = wb.index(w)
            paare.append((i, j))
            frei.discard(j)
        else:
            offen.append(i)
    rest = []
    for i in offen:
        j = [k for k in frei if wa[i] < wb[k] or wb[k] < wa[i]]
        if len(j) == 1 and sum(1 for o in offen if wa[o] < wb[j[0]] or wb[j[0]] < wa[o]) == 1:
            paare.append((i, j[0]))
            frei.discard(j[0])
        else:
            rest.append(i)
    return [(a[i], b[j]) for i, j in sorted(paare)], [a[i] for i in rest], [b[j] for j in sorted(frei)]


def _rolle(x: _Liste) -> str:
    return f"{x.sorte} „{x.datei}“" if x.sorte else f"„{x.datei}“"


def _laut_vermerk(p: _Posten, vermerke: list[str]) -> Decimal | None:
    """Die Menge, die nach den Vermerken des Lieferscheins wirklich blieb: „2 Dielen gebrochen“, „angenommen: 48 Dielen“. Nur, wenn jeder Vermerk zu diesem Artikel dieselbe ergibt."""
    mengen = set()
    for v in vermerke:
        if not nennt(worte(v), p.name) and not (worte(p.name) & worte(v)):
            continue
        ohne_namen = v.replace(p.name, " ")
        zahlen = [x for m in re.finditer(rf"(?<![\w.,]){_Z}(?![\d%]|[.,]\d)", ohne_namen) if (x := _zahl(m[0])) is not None]
        if len(zahlen) != 1 or zahlen[0] >= p.menge:
            return None
        mengen.add(zahlen[0] if re.search(r"(?i)angenommen|erhalten|übernommen|\bnur\b", v) else p.menge - zahlen[0])
    return mengen.pop() if len(mengen) == 1 else None


_TAT = {"Bestellung": "bestellt", "Auftrag": "beauftragt", "Angebot": "angeboten", "Lieferschein": "geliefert", "Rechnung": "berechnet"}


def _vergleiche_mengen(a: _Liste, b: _Liste, stil: _Stil) -> list[Befund]:
    mit = [[p for p in x.posten if p.menge is not None] for x in (a, b)]
    if not all(mit) or (p := _paare(*mit)) is None:
        return []
    paare, nur_a, nur_b = p
    if not paare or len(paare) * 2 < min(len(mit[0]), len(mit[1])):  # zwei Belege über Verschiedenes
        return []
    if nur_a and nur_b:  # vielleicht derselbe Artikel unter zwei Namen: Ein „fehlt“ wäre geraten
        return []
    gleichartig = a.sorte == b.sorte or not a.sorte or not b.sorte  # zwei Rechnungen: Keine sagt, was die andere sein soll
    ta, tb = (f"in „{x.datei}“" for x in (a, b)) if gleichartig else (_TAT.get(x.sorte, f"in „{x.datei}“") for x in (a, b))
    z, mangel, gleich, punkte = stil.zahl, [], [], []
    for pa, pb in paare:
        if pa.einheit and pb.einheit and not _gleiche_einheit(pa.einheit, pb.einheit):
            return []
        if pa.menge != pb.menge:
            punkte.append(Punkt(pa.name, (abs(pa.menge - pb.menge), pa.menge, pb.menge)))
        e = f" {pa.einheit or pb.einheit}" if pa.einheit or pb.einheit else ""
        if pa.menge == pb.menge:
            gleich.append(pa.name)
        elif gleichartig:
            mangel.append(f"{pa.name}: {ta} {z(pa.menge)}{e}, {tb} {z(pb.menge)}, Unterschied {z(abs(pa.menge - pb.menge))}")
        elif pb.menge < pa.menge:
            mangel.append(f"{pa.name}: {ta} {z(pa.menge)}{e}, {tb} {z(pb.menge)}, es fehlen {z(pa.menge - pb.menge)}")
        else:
            mangel.append(f"{pa.name}: {ta} {z(pa.menge)}{e}, {tb} {z(pb.menge)}, das sind {z(pb.menge - pa.menge)} mehr")
    if nur_a and not b.lueckenlos or nur_b and not a.lueckenlos:
        return []
    kosten = []
    if (r := next((x for x in (a, b) if x.sorte == "Rechnung"), None)) is not None and not gleichartig:
        for pa, pb in paare:
            berechnet, sonst = (pa, pb) if r is a else (pb, pa)
            wirklich = _laut_vermerk(sonst, (b if r is a else a).vermerke)
            wirklich = sonst.menge if wirklich is None else wirklich
            if berechnet.preis is not None and wirklich < berechnet.menge:
                zuviel = berechnet.menge - wirklich
                kosten.append(f"{berechnet.name}: berechnet {z(berechnet.menge)}, " + (f"nach dem Vermerk erhalten {z(wirklich)}" if wirklich != sonst.menge else f"{ta if r is b else tb} {z(wirklich)}") + f", das sind {z(zuviel)} zu viel berechnet, bei {stil.geld(berechnet.preis)} je Einheit {stil.geld(zuviel * berechnet.preis)} netto")
                if wirklich != sonst.menge:
                    punkte.append(Punkt(berechnet.name, (zuviel, wirklich, berechnet.menge)))
    if a.sorte in ("Angebot", "Auftrag", "Bestellung") and b.sorte == "Rechnung" and any(p.betrag is not None for p in a.posten):  # „Zustellpauschale 65,00“ steht nur auf der Rechnung
        bekannt = [worte(p.name) for p in [*a.posten, *a.pauschal]]
        mangel += [f"{p.name}: berechnet {stil.geld(p.betrag)}, steht nicht in {_rolle(a)}" for p in b.pauschal if p.betrag > 0 and not any(worte(p.name) & w for w in bekannt)]
    mangel += [f"{p.name}: {ta} {z(p.menge)}{' ' + p.einheit if p.einheit else ''}, steht nicht in {_rolle(b)}" + ("" if gleichartig else f", es fehlen {z(p.menge)}") for p in nur_a]
    mangel += [f"{p.name}: {tb} {z(p.menge)}{' ' + p.einheit if p.einheit else ''}, steht nicht in {_rolle(a)}" for p in nur_b]
    punkte += [Punkt(p.name, (p.menge,)) for p in [*nur_a, *nur_b]]
    kopf = f"Mengen verglichen, {_rolle(a)} gegen {_rolle(b)}"
    vermerk = "".join(f" Vermerk in „{x.datei}“: {'; '.join(f'„{v}“' for v in x.vermerke)}" + ("." if any("nach dem Vermerk" in k for k in kosten) else ", hier nicht eingerechnet.") for x in (a, b) if x.vermerke)
    vermerk = (f" {'; '.join(kosten)}." if kosten else "") + vermerk
    if not mangel:
        return [Befund(f"{kopf}: Die gedruckten Mengen der {len(gleich)} Artikel sind gleich.{vermerk}", not vermerk, "mengen", tuple(punkte))]
    return [Befund(f"{kopf}, {'Unterschiede' if gleichartig else 'Abweichungen'}: " + "; ".join(mangel) + "." + (f" Gleich: {', '.join(gleich)}." if gleich else "") + vermerk, gleichartig and not vermerk, "mengen", tuple(punkte))]


def _gleiche_einheit(a: str, b: str) -> bool:
    stamm = lambda e: {"stück": "st", "stck": "st", "stk": "st", "std": "h", "stunde": "h", "stunden": "h", "liter": "l", "qm": "m²", "m2": "m²", "packung": "pack", "packungen": "pack", "packs": "pack", "pkg": "pack", "säcke": "sack", "sätze": "satz", "blöcke": "block"}.get(e.casefold(), re.sub(r"(?<=[a-zäöü]{3})(?:en|n|s|e)$", "", e.casefold()))  # noqa: E731
    return stamm(a) == stamm(b) or stamm(stamm(a)) == stamm(stamm(b))


def _vergleiche_preise(a: _Liste, b: _Liste, stil: _Stil) -> list[Befund]:
    """Einzelpreise desselben Artikels; mit der Menge der Rechnung, was der Unterschied ausmacht."""
    mit = [[p for p in x.posten if p.preis is not None] for x in (a, b)]
    if not all(mit) or (p := _paare(*mit)) is None or not p[0]:
        return []
    mangel, gleich, punkte = [], 0, []
    for pa, pb in p[0]:
        if pa.preis == pb.preis:
            gleich += 1
            continue
        punkte.append(Punkt(pa.name, (abs(pa.preis - pb.preis), pa.preis, pb.preis)))
        menge = pb.menge if pb.menge is not None else pa.menge
        mangel.append(f"{pa.name}: {_rolle(a)} {stil.geld(pa.preis)}, {_rolle(b)} {stil.geld(pb.preis)}, Unterschied {stil.geld(abs(pa.preis - pb.preis))} je Einheit" + (f", bei {stil.zahl(menge)} sind das {stil.geld(menge * abs(pa.preis - pb.preis))}" if menge is not None else ""))
    if not mangel:
        return [Befund(f"Einzelpreise verglichen, {_rolle(a)} gegen {_rolle(b)}: alle {gleich} gemeinsamen Artikel gleich.", True, "preise")]
    gleichartig = a.sorte == b.sorte or not a.sorte or not b.sorte
    return [Befund(f"Einzelpreise verglichen, {_rolle(a)} gegen {_rolle(b)}, {'Unterschiede' if gleichartig else 'Abweichungen'}: " + "; ".join(mangel) + ".", gleichartig, "preise", tuple(punkte))] if len(mangel) <= 12 else []


def _vergleiche_gesamt(a: tuple[str, str], b: tuple[str, str], stil: _Stil) -> list[Befund]:
    """Zwei Belege derselben Sorte: der Unterschied ihrer Gesamtbeträge, wenn in beiden Netto und Steuer genau den Gesamtbetrag ergeben."""
    betraege = []
    for _, text in (a, b):
        m = re.search(rf"(?i)\bnetto\s+({_G})\s*{_CUR}?,\s*umsatzsteuer\s+({_G})\s*{_CUR}?,\s*brutto\s+({_G})", B.einheitlich(text))
        x = None if m else _beleg_aus_zeilen(text) or next((y for t in _tabellen(text) if (y := _beleg_aus_tabelle(t))), None)
        n, s, g = (_zahl(m[1]), _zahl(m[2]), _zahl(m[3])) if m else (x.netto, sum((y[1] for y in x.steuern), D(0)), x.brutto) if x and x.steuern and not x.darin else (None, None, None)
        if None in (n, s, g) or abs(n + s - g) > D("0.051"):
            return []
        betraege.append((n, g))
    (na, ga), (nb, gb) = betraege
    g = stil.geld
    return [Befund(f"Gesamtbeträge verglichen: „{a[0]}“ netto {g(na)}, brutto {g(ga)}; „{b[0]}“ netto {g(nb)}, brutto {g(gb)}; Unterschied netto {g(abs(na - nb))}, brutto {g(abs(ga - gb))}.", True, "gesamt")]


_S_STUNDEN = re.compile(r"(?i)(?:arbeits|gesamt)?(?:stunden|std\.?|zeit\s*\(h\)|dauer\s*\((?:h|std\.?)\))(?:\s*\(h\))?")


def _stunden_des_zettels(text: str) -> Decimal | None:
    for t in _tabellen(text):
        i = _spalte(t.kopf, _S_STUNDEN)
        if i is None or _spalte(t.kopf, _S_PREIS) is not None:
            continue
        daten, _ = _werte(t)
        werte = [_zahl(z[i]) for z in daten]
        if len(werte) < 2 or None in werte:
            return None
        summen = [x for z in t.zeilen if z not in daten and (voll := [c for c in z if c]) and _SUMME.fullmatch(voll[0]) and (x := _zahl(voll[-1])) is not None]
        s = sum(werte, D(0))
        return s if not summen or summen == [s] else None
    return None


def _vergleiche_stunden(belege: list[tuple[str, str]], stil: _Stil) -> list[Befund]:
    """Ein Stundenzettel gegen die eine Position mit Stunden auf der Rechnung."""
    zettel = [(n, s) for n, t in belege if (s := _stunden_des_zettels(t)) is not None]
    if len(zettel) != 1:
        return []
    for name, text in belege:
        if name == zettel[0][0]:
            continue
        b = _beleg_aus_zeilen(text) or next((x for t in _tabellen(text) if (x := _beleg_aus_tabelle(t))), None)
        std = [p for p in b.posten if p.menge is not None and (re.fullmatch(r"(?i)std|stunden?|h", p.einheit) or re.search(r"(?i)\bstunden?\b", p.name))] if b else []
        if len(std) != 1:
            continue
        p, s = std[0], zettel[0][1]
        kopf = f"Stunden verglichen, „{name}“ gegen „{zettel[0][0]}“"
        if p.menge == s:
            return [Befund(f"{kopf}: beide {stil.zahl(s)} Stunden.", True, "stunden")]
        d, geld = p.menge - s, ""
        if p.preis is not None:
            netto = _cent(abs(d) * p.preis)
            saetze = {x[0] for x in b.steuern if x[0] is not None} | {_zahl(m[1]) for m in re.finditer(r"(?i)(\d{1,2}(?:[.,]\d)?)\s*%\s*(?:umsatzsteuer|mwst|ust)", text)}
            geld = f"; bei {stil.geld(p.preis)} je Stunde sind das {stil.geld(netto)} netto" + (f", mit {stil.zahl(next(iter(saetze)))} % Steuer {stil.geld(netto * (100 + next(iter(saetze))) / 100)} brutto" if len(saetze) == 1 else "")
        return [Befund(f"{kopf}: berechnet {stil.zahl(p.menge)}, auf dem Zettel {stil.zahl(s)}, {stil.zahl(abs(d))} Stunden {'mehr' if d > 0 else 'weniger'} berechnet als aufgeschrieben{geld}.", False, "stunden", (Punkt("", (abs(d), p.menge, s)),))]
    return []


def vergleiche(belege: list[tuple[str, str]]) -> list[Befund]:
    """Was zwei Belege eines Gesprächs zusammen ergeben. Nur für genau zwei: Bei dreien ist nicht klar, welcher gegen welchen gilt."""
    if len(belege) != 2:
        return []
    try:
        stil = _stil("\n".join(t for _, t in belege))
        if aus := _vergleiche_stunden(belege, stil):
            return aus
        listen = [_liste(n, t) for n, t in belege]
        if None in listen:
            return []
        a, b = sorted(listen, key=lambda x: x.sorte not in _SOLL)  # was sein soll, zuerst; sonst in der Reihenfolge des Gesprächs
        return _vergleiche_mengen(a, b, stil) + _vergleiche_preise(a, b, stil) + (_vergleiche_gesamt(*belege, stil) if a.sorte == b.sorte or {a.sorte, b.sorte} <= {"Angebot", "Auftrag", "Bestellung", "Rechnung"} else [])
    except (ArithmeticError, ValueError, LookupError):
        return []


# ---------------------------------------------------------------- was davon zur Frage gehört
_PRUEFT = re.compile(r"(?i)\b(?:check\w*|nach(?:ge)?rechn\w*|nachzähl\w*|pass(?:t|en)|ok(?:ay)?|in\s+ordnung|abweich\w*|unterschied\w*|vergleich\w*|verglichen|abgleich\w*|differenz\w*|übereinstimm\w*|gegenüber|komplett|alles\s+da|zu\s+(?:viel|wenig|hoch|teuer)|"
                     r"mehr|weniger|höher|niedriger|teurer|billiger)\b|\brechne?\w*\b[^.?!]{0,60}\bnach\b")
_GELDFRAGE = re.compile(r"(?i)\bskonto|\bzahl|\büberweis|\bueberweis|\bbegleich|\bbetrag|\bkost|\bwie\s*viel|\bbis\s+wann|\bfällig|\bfaellig")
MAX_BEFUNDE = 6


def fragt_nach_pruefung(frage: str) -> bool:
    return bool(PRUEF_FRAGE.search(frage) or _PRUEFT.search(frage))


def zeilen(frage: str, befunde: list[Befund], wissen: str = "") -> list[str]:
    """Was das Programm an den gelesenen Belegen nachgerechnet hat, für das Modell und die Person. Eine Abweichung steht immer da, auch ungefragt; was stimmt, nur wenn die Person danach fragt."""
    prueft, geld = fragt_nach_pruefung(frage), bool(_GELDFRAGE.search(frage))
    zeigen = [b for b in befunde if not b.stimmt or b.thema in ("mengen", "preise", "stunden", "gesamt") or prueft and b.thema != "skonto" or geld and b.thema == "skonto"]
    if "Die Summe in " in wissen:  # die Prüfung der Excel-Datei nennt die unvollständige Summe schon, mit der Zelle
        zeigen = [b for b in zeigen if " Werte der Spalte " not in b.text]
    zeigen.sort(key=lambda b: b.stimmt)
    return [f"Vom Programm geprüft: {b.text}" for b in zeigen[:MAX_BEFUNDE]]
