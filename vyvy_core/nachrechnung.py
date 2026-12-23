"""Belege, Tabellen und Mengen, vom Programm nachgerechnet, bevor das Modell antwortet (Phase 1.1, Eigentümer 23.12.2026: Das Programm rechnet und prüft, das Modell versteht und formuliert).

Gelesen wird die Form, in der auch das Modell eine Datei bekommt (vyvy_core/bueroweg.py): Zeilen einer PDF, Tabellen aus Word und Excel. Daraus entstehen Zahlen mit einer Rolle (Menge, Einzelpreis, Betrag, Summe, Steuer),
und gerechnet wird nur mit diesen Rollen. Es gibt keine Regel für einen Betrag, eine Branche oder eine Formulierung.

  pruefe(name, text)      ein Beleg oder eine Tabelle: Menge mal Preis, Summe, Steuer, Gesamtbetrag; Spalten, die zusammenhängen (neu minus alt = Verbrauch); Bestand unter dem Mindestbestand
  vergleiche(belege)      zwei Belege: Mengen je Artikel, Einzelpreise, Stunden auf Zettel und Rechnung

Ein falscher Befund ist schlimmer als keiner: Er macht eine richtige Rechnung falsch. Die erste Fassung beanstandete 106 von 175 richtigen Belegen eines unabhängigen Angriffs (23.12.2026). Seitdem gilt:

  1. Eine Abweichung wird nur gemeldet, wenn der übrige Beleg vollständig aufgeht und keine gedruckte Zahl sie erklären kann (ein weiterer Faktor, ein Rabatt, eine Zwischensumme, eine Zeile, die nicht mitzählt).
  2. Jede Zeile mit einer Zahl, die das Programm nicht versteht, nimmt ihm das Recht auf eine Aussage über Summen.
  3. Ein Artikel „fehlt“ erst, wenn seine Wörter nirgends im anderen Beleg stehen.
  4. „Stimmt“ heißt auf den Cent gleich. Was nur mit Rundung aufgeht, wird weder bestätigt noch beanstandet.

Ein zweiter Angriff am selben Tag zeigte: Die übrigen Fehlalarme waren fast alle vereinbart (Preis nach Fläche, Zuschlag für drei von acht Stunden, Aktionspreis, ein Hinweis unter der Tabelle). Darum zwei Stufen:

  5. „Passt nicht“ heißt es nur, wenn die gedruckte Zahl aussieht wie verschrieben oder verrechnet (`_verschrieben`). Jede andere Differenz steht als „fällt auf“ da: beide Zahlen, kein Urteil, dazu der Hinweis aus der Datei,
     falls einer zu der Zeile gehört."""

from __future__ import annotations

import datetime as dt
import re
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal
from itertools import combinations

from . import buerodatei as B
from . import tools as T
from .unterlagen_pruefung import PRUEF_FRAGE

D = Decimal
MAX_ZEILEN = 400  # eine längere Liste ist kein Beleg; das Programm soll keine Sekunden rechnen


@dataclass(frozen=True)
class Punkt:
    """Eine einzelne Abweichung, damit die Prüfung der Antwort sieht, ob sie genannt ist und ob die Richtung stimmt."""

    name: str  # Artikel oder Zeile; leer, wenn es um die Summe, die Steuer oder die Stunden geht
    zahlen: tuple[Decimal, ...]  # was dazu gehört, das Ergebnis der Rechnung zuerst
    soll: Decimal | None = None  # was richtig, bestellt oder vereinbart ist
    ist: Decimal | None = None  # was dasteht, geliefert oder berechnet ist
    taten: tuple[str, str] = ("", "")  # wie die beiden im Text heißen: „bestellt“, „geliefert“


@dataclass(frozen=True)
class Befund:
    text: str
    stimmt: bool  # False: etwas passt nicht zusammen
    thema: str  # beleg, tabelle, bestand, mengen, preise, stunden, skonto, gesamt
    punkte: tuple[Punkt, ...] = ()
    offen: tuple[str, ...] = ()  # Artikel, die sich nicht sicher zuordnen ließen: Wer „alles vollständig“ sagt, muss sie erwähnen
    auffaellig: bool = False  # zwei Zahlen passen nicht zueinander, es kann aber so vereinbart sein: ein Hinweis, kein Urteil
    gleich: tuple[Punkt, ...] = ()  # Artikel oder Zeilen, bei denen nichts zu beanstanden ist, mit ihren Zahlen


BELEGZAHLEN: ContextVar[frozenset] = ContextVar("belegzahlen", default=frozenset())  # Beträge und Summen, die in den Belegen dieses Zuges stehen oder aus ihren Zeilen folgen (`belegzahlen`)
BELEGPOSTEN: ContextVar[tuple] = ContextVar("belegposten", default=())  # (Posten, letzte Summe) je Zeile mit Menge und Preis: Wer „3 Stunden statt 3,5“ vorrechnet, braucht den Einzelpreis
BELEGSUMMEN: ContextVar[tuple] = ContextVar("belegsummen", default=())  # je Beleg mit Steuer: (Netto, Zwischensummen, Gesamtbetrag), wie sie dastehen
AKTUELL: ContextVar[tuple[Befund, ...]] = ContextVar("nachgerechnet", default=())  # die Befunde des laufenden Zuges; vyvy_core/antwortpruefung.py hält die Antwort dagegen


# ---------------------------------------------------------------- Zahlen
_Z = r"[-–]?\d{1,3}(?:[.']\d{3})+(?:[.,]\d{1,4})?|[-–]?\d+(?:[.,]\d{1,4})?"
_G = r"[-–]?(?:\d{1,3}(?:[.']\d{3})+|\d+)[.,]\d{2}"  # ein Betrag hat zwei Nachkommastellen
_CUR = r"(?:€|EUR\b|Euro\b|CHF\b|Fr\.|Franken\b|SFr\.)"
_UHR = re.compile(r"([01]?\d|2[0-4])[:.]([0-5]\d)(?::00)?(?:\s*(?:uhr|h))?", re.I)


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


def _verschrieben(soll: Decimal, ist: Decimal) -> bool:
    """Sieht die gedruckte Zahl aus wie die richtige, nur verschrieben oder verrechnet? Eine Ziffer anders, zu viel oder zu wenig, zwei Nachbarn vertauscht, oder der Übertrag einer Stelle vergessen (Unterschied genau 1, 10, 100 …)."""
    d = abs(soll - ist)
    if d >= 1 and re.fullmatch(r"10*", f"{d.normalize():f}"):
        return True
    n = 0 if soll == soll.to_integral_value() and ist == ist.to_integral_value() else 2
    a, b = (f"{abs(x):.{n}f}".replace(".", "") for x in (soll, ist))
    if len(a) == len(b):
        anders = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        return len(anders) == 1 or len(anders) == 2 and anders[1] == anders[0] + 1 and a[anders[0]] == b[anders[1]] and a[anders[1]] == b[anders[0]]
    kurz, lang = sorted((a, b), key=len)
    return len(lang) == len(kurz) + 1 and len(kurz) > 1 and any(lang[:i] + lang[i + 1:] == kurz for i in range(len(lang)))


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
    punkt = len(re.findall(r"\d\.\d\d(?![\d.])", text)) > 1 and not re.search(r"\d,\d", text)  # „109.25“ ohne Währung
    return _Stil((punkt or bool(re.search(r"\bCHF\b|\bFr\.|\bFranken\b|\d'\d{3}", text))) and not re.search(r"€|\bEUR\b", text))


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
    if any(re.search(r":\s*\S", c) for c in voll):  # „Kunde: Apotheke | Fahrzeug: G-316“
        return False
    return len(voll) >= 2 and len(voll) >= len(z) - 1 and all(_wert(c.strip()) is None and not _UHR.fullmatch(c.strip()) for c in voll) and any(_wert(c.strip()) is not None or _UHR.fullmatch(c.strip()) for r in danach[:3] for c in r if c.strip())


def _tabellen(text: str) -> list[_Tabelle]:
    aus: list[_Tabelle] = []
    blatt, roh, nummern, name, umbruch = False, [], [], "", ""

    def fertig(formeln: str = "") -> None:
        nonlocal roh, nummern
        anfang = 0
        while len(roh) - anfang >= 2:
            weiter = None
            for i, z in enumerate(roh[anfang:], anfang):
                if _ist_kopf(z, roh[i + 1:]):
                    breite = len(z)
                    daten, n = roh[i + 1:], nummern[i + 1:]
                    ende = next((k for k, r in enumerate(daten) if k >= 1 and _ist_kopf(r, daten[k + 1:]) and not _SUMME.fullmatch(r[0].strip())), len(daten))  # darunter beginnt die nächste Tabelle
                    spalten = [chr(65 + k) for k in range(min(breite, 26))]
                    t = _Tabelle(name, [c.strip() for c in z], [[c.strip() for c in r] for r in daten[:ende]], n[:ende] if blatt else [], dict(_FORMEL.findall(formeln)) if blatt else {})
                    if blatt:
                        t.alle = {f"{s}{nr}": c.strip() for r, nr in zip(roh, nummern) for s, c in zip(spalten, r)}
                    aus.append(t)
                    weiter = i + 1 + ende
                    break
            if weiter is None:
                break
            anfang = weiter
        roh, nummern = [], []

    alle_zeilen, tabstopp = text.splitlines()[:MAX_ZEILEN], False
    for nr, zeile in enumerate(alle_zeilen):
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
        if "\t" in zeile.strip() and "|" not in zeile:  # Word mit Tabstopps: „\t\t36\tRiesling\t10,90\t327,00“
            roh.append(re.split(r"\t", zeile.strip("\t\n ")))
            nummern.append("")
            tabstopp = True
            continue
        if tabstopp and roh and z and not re.search(r"\d", z.replace(",", "")) or tabstopp and roh and re.fullmatch(r"[_\-–=.]{5,}", z) or tabstopp and roh and not blatt and z and len(z) < 60 and not re.search(_G, z) and any("\t" in x.strip() for x in alle_zeilen[nr + 1: nr + 3]):  # die zweite Zeile einer Bezeichnung oder ein Strich
            continue
        tabstopp = False
        if " | " in zeile or zeile.rstrip().endswith(" |"):
            zellen = zeile.split("|")
            if umbruch and roh and len(zellen) == len(roh[-1]):  # ein Absatz in der ersten Zelle: „Siphon“, darunter „verchromt | 4“
                zellen[0] = f"{umbruch} {zellen[0].strip()}"
            umbruch = ""
            roh.append(zellen)
            nummern.append("")
            continue
        if roh and not blatt and z and not umbruch and "Tabellen:" in text and not re.search(r"\d", z) and len(z) < 60:
            umbruch = z
            continue
        umbruch = ""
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
_STEUER = re.compile(rf"(?i)(?P<darin>(?:darin|enthalten\w*|enth\.|inkl\w*\.?|davon|incl\w*\.?)\s+)?(?:(?:zzgl\.?|zuzgl\.?|zuzüglich\w*|plus|\+|und|die|der|gesetzl\w*\.?|ges\.|gültige\w*)\s*)*(?:(?P<s1>\d{{1,2}}(?:[.,]\d{{1,2}})?)\s*%\s*(?:ige\s+)?(?:gesetzl\w*\.?\s+)?{_UST}(?:-?\s?betrag)?|{_UST}(?:-?\s?betrag)?\s*(?:\(?\s*(?P<s2>\d{{1,2}}(?:[.,]\d{{1,2}})?)\s*%\s*\)?)?)(?:\s+(?:auf|von|aus)\s+(?:{_CUR}\s*)?(?P<basis>{_Z})(?:\s*{_CUR})?)?")
_UNKLAR = re.compile(r"(?i)\balternativ|\boptional|\bwahlweise|\beventual|\bbedarfs|\bnicht\s+(?:in|im)\b|\bstorn|\bgutschrift|\bfrei\s+haus\b.*\d|\bin\s+(?:der|den)\s+summe")
_ABZUG = re.compile(r"(?i)rabatt|nachlass|ermäßigung|ermässigung|\bskonto|\babz(?:ü|ue)gl|\babzug|\bminderung|\bgutschein|\banzahlung|\ba-?konto|\bbereits\s+(?:be|ge)zahlt")
_VEREINBART = re.compile(r"(?i)rabatt|nachlass|zuschlag|aufschlag|\bmindest|staffel|\bpausch|sonderpreis|aktion|vereinbart|\banteilig|\bgerundet|\bermäßigt|\breduziert|\bkurs\b|\w+kurs\b|umgerechnet|umrechnung|durchlaufend|steuerfrei|\bhöchstens|\bmaximal|\bdeckel|gedeckelt|\bhälfte|\bhalbe[rnms]?\b|"
                          r"\bmehrfach|\bmehreren\b|\beinmal\b|\bab\s+(?:dem|der)\b|\bnur\s+bis\b|\bUSD\b|\bGBP\b|\babzüglich|\babgezogen|\bgekürzt\b|\bweniger\b|\bohne\s+berechnung")  # Wörter, mit denen ein Beleg selbst sagt, dass anders gerechnet ist
_ZUSCHLAG = re.compile(r"(?i)zuschlag|aufschlag|aufpreis|gemeinkosten|provision|servicegebühr|bedienung")
_UEBERTRAG = re.compile(r"(?i)^(?:über|ueber)trag|^zwischensumme(?!\s+netto)")
_SUMME = re.compile(r"(?i)(?:(?:zwischen|gesamt|end)?summe|gesamt\w*|total|insgesamt|summen)\b.*|(?:erstattung|auszahlung)s?\w*(?:\s+(?:eur|chf|€))?|[a-zäöüß]+\s+(?:gesamt|insgesamt|total)")

_S_NAME = re.compile(r"(?i)(?!.*(?:\bnr\b|nummer|\bcode\b))(?:artikel|bezeichnung|leistung|material|position|produkt|ware|beschreibung|gegenstand|text|benennung|artikelbezeichnung|was)\b.*")
_S_MENGE = re.compile(r"(?i)(?:menge|anzahl|anz\.?|gelieferte\s+menge|berechnete\s+menge|stück|stueck|stk\.?|stückzahl|bestellmenge|liefermenge|stunden|std\.?|qty)(?:\s*\(.*\))?")
_S_PREIS = re.compile(r"(?i)(?:einzelpreis|einzel|e\.-?preis|preis/.+|(?:€|eur|chf|fr\.?)\s*(?:je|pro|/)\s*\w+|(?:je|pro)\s+\w+\s*(?:€|eur|chf|fr\.?)|stückpreis|preis\s+(?:je|pro)\s+\w+|e-?preis|ep|vereinbarter\s+preis|listenpreis|preis|stundensatz|ansatz|satz)(?:\s+(?:netto|chf|eur|€|in\s+\w+))*(?:\s*\(.*\))?")
_S_BETRAG = re.compile(r"(?i)(?:betrag|netto(?:betrag)?|gesamtbetrag|g-?preis|gesamt(?:preis)?|summe|wert|gp|total|lohn|positionsbetrag|zeilensumme|kosten)(?:\s+(?:netto|chf|eur|€|in\s+\w+))*(?:\s*\(.*\))?")
_S_EINHEIT = re.compile(r"(?i)(?:einheit|eh|me|gebinde|verpackung|ve)")
_S_ALT = re.compile(r"(?i).*\b(?:alt|alter|anfang|beginn|start|abfahrt|vorher|von)\b.*")
_S_NEU = re.compile(r"(?i).*\b(?:neu|neuer|ende|ziel|ankunft|nachher|bis|schluss)\b.*")


def _spalte(kopf: list[str], muster: re.Pattern) -> int | None:
    da = [i for i, h in enumerate(kopf) if muster.fullmatch(h.strip())]
    return da[0] if len(da) == 1 else None


_MIT_EINHEIT = re.compile(rf"({_Z})\s*([A-Za-zÄÖÜäöüß²³][A-Za-zÄÖÜäöüß²³.]{{0,13}})")


def _wert(c: str) -> Decimal | None:
    """Die Zahl einer Zelle, auch mit Einheit: „120 m“, „26 Std.“, „10,40 €“."""
    x = _zahl(c) if c else None
    return x if x is not None or not c else _zahl(m[1]) if (m := _MIT_EINHEIT.fullmatch(c.strip())) else None


@dataclass(frozen=True)
class _Rollen:
    """Was die Spalten einer Tabelle bedeuten."""

    name: int | None
    menge: int | None
    preis: int | None
    einheit: int | None
    betrag: int | None
    faktor: int | None = None  # Tage oder Nächte: Menge × Tage × Preis


def _rollen(t: _Tabelle) -> _Rollen:
    """Die Rollen folgen zuerst aus den Zahlen: Zwei Spalten, deren Produkt in den meisten Zeilen die dritte ergibt, sind Menge, Einzelpreis und Betrag, wie immer sie heißen („Auflage“, „Fr.“, „G-Preis“). Die Überschrift
    entscheidet nur, was die Zahlen offenlassen."""
    kopf, breite = t.kopf, len(t.kopf)
    name, menge, preis, einheit, betrag = _spalte(kopf, _S_NAME), _mengenspalte(kopf), _spalte(kopf, _S_PREIS), _spalte(kopf, _S_EINHEIT), _spalte(kopf, _S_BETRAG)
    daten = [z for z in t.zeilen if len(z) == breite and sum(bool(c) for c in z) >= min(3, breite)][:80]
    werte = [[_wert(c) for c in z] for z in daten]
    zahlig = [i for i in range(breite) if sum(r[i] is not None for r in werte) * 2 >= max(1, len(werte)) and any(r[i] is not None for r in werte)][-9:]
    genannt = {menge, preis, betrag} - {None}

    def passt(a: int, b: int, c: int) -> int:
        return sum(1 for r in werte if None not in (r[a], r[b], r[c]) and r[c] and 1 not in (r[a], r[b]) and abs(abs(r[a] * r[b]) - abs(r[c])) <= D("0.0051"))

    bekannt = passt(menge, preis, betrag) if None not in (menge, preis, betrag) else 0
    faktor = None
    beste = max(((passt(a, b, c), len({a, b, c} & genannt), c, a, b) for c in zahlig for a, b in combinations([i for i in zahlig if i != c], 2)), default=(0, 0, 0, 0, 0))
    if beste[0] > bekannt and (beste[0] >= 2 or beste[1] >= 1 and len(werte) <= 3):
        betrag, a, b = beste[2:]
        geld = lambda i: sum(_stellen(z[i]) == 2 or bool(re.search(_CUR, z[i])) for z in daten)  # noqa: E731
        menge, preis = (b, a) if (preis == a or menge == b or geld(a) > geld(b) and preis != b and menge != a) else (a, b)
    drei = lambda a, b, d, c: sum(1 for r in werte if None not in (r[a], r[b], r[d], r[c]) and r[c] and sum(x == 1 for x in (r[a], r[b], r[d])) <= 1 and abs(abs(r[a] * r[b] * r[d]) - abs(r[c])) <= D("0.0051"))  # noqa: E731
    dreifach = max(((drei(*x, c), c, *x) for c in zahlig[-3:] for x in combinations([i for i in zahlig if i < c], 3)), default=(0, 0, 0, 0, 0)) if len(zahlig) >= 4 else (0, 0, 0, 0, 0)
    if dreifach[0] >= 2 and dreifach[0] > max(bekannt, beste[0]):
        _, betrag, *drei_spalten = dreifach
        geld = lambda i: (bool(re.search(_CUR + r"|(?i:preis|satz)", kopf[i])), sum(_stellen(z[i]) == 2 for z in daten))  # noqa: E731
        preis = max(drei_spalten, key=geld)
        menge, faktor = (i for i in drei_spalten if i != preis)
    text = [i for i in range(breite) if i not in zahlig and i != einheit and sum(bool(z[i]) for z in daten) * 2 >= max(1, len(daten))]
    if name is None or daten and not any(z[name] for z in daten):
        laenge = lambda i: sum(len(z[i]) for z in daten if not re.fullmatch(r"[\d.:/ -]+|\S*\d\S*", z[i]))  # noqa: E731
        name = max(text, key=laenge) if text and laenge(max(text, key=laenge)) else None
    if menge is None and betrag is None and preis is None:  # Lieferschein, Bestellung, Preisliste: eine einzige Zahlenspalte
        frei = [i for i in zahlig if not _KENNUNG.fullmatch(kopf[i]) and [r[i] for r in werte] != [D(k) for k in range(1, len(werte) + 1)] and not all(re.fullmatch(r"\d{4,}", z[i]) for z in daten if z[i])]
        geld = [i for i in frei if all(_zahl(z[i]) is not None and (_stellen(z[i]) == 2 or re.search(_CUR, z[i])) for z in daten if z[i])]
        rest = [i for i in frei if i not in geld]
        geld = [i for i in geld if re.search(_CUR + r"|(?i:preis|satz|betrag|tarif)", kopf[i])] or geld if len(geld) > 1 else geld  # „10.01“ in der Spalte Tarif ist eine Nummer
        geld = [i for i in geld if re.search(_CUR, kopf[i])] or geld if len(geld) > 1 else geld
        if len(geld) == 1:
            preis = geld[0]
        elif len(rest) == 1 and not geld:
            menge = rest[0]
    return _Rollen(name, menge, preis, einheit if einheit not in (menge, preis, betrag, name) else None, betrag, faktor)


def _mengenspalte(kopf: list[str]) -> int | None:
    """„Menge“, auf einem Lieferschein auch „Geliefert“; nennt er bestellt und geliefert, zählt das Gelieferte."""
    menge = _spalte(kopf, _S_MENGE)
    return menge if menge is not None else _spalte(kopf, _S_GELIEFERT)


def _name(z: list[str], bis: int | None = None) -> str:
    """Womit eine Zeile beginnt: ihre ersten beiden Zellen, die keine reine Zahl sind."""
    worte = [c for c in z[:bis] if c and (_zahl(c) is None)]
    return ", ".join(worte[:2])[:80]


# ---------------------------------------------------------------- eine Zeile als Menge, Einzelpreis und Betrag
@dataclass(frozen=True)
class _Posten:
    name: str
    betrag: Decimal | None = None
    menge: Decimal | None = None
    preis: Decimal | None = None
    einheit: str = ""
    spiel: Decimal = D(0)  # was Rundung von Menge und Preis erklärt
    andere: tuple[Decimal, ...] = ()  # weitere Zahlen der Zeile, die den Betrag erklären könnten
    vergleichbar: bool = True  # Menge und Preis gelten für dieselbe Einheit
    satz: Decimal | None = None  # der Steuersatz der Zeile, wenn eine Spalte ihn nennt
    rabatt: Decimal = D(0)  # Prozent aus einer eigenen Spalte

    @property
    def _voll(self) -> Decimal:
        return self.menge * self.preis * (100 - self.rabatt) / 100

    @property
    def soll(self) -> Decimal | None:
        return _cent(self._voll) if self.menge is not None and self.preis is not None else None

    def rechnung(self, stil: _Stil) -> str:
        return f"{stil.zahl(self.menge)} × {stil.geld(self.preis)}" + (f" abzüglich {stil.zahl(self.rabatt)} %" if self.rabatt else "") + f" = {stil.geld(self.soll)}"

    @property
    def genau(self) -> bool:
        return self.soll is not None and self.vergleichbar and abs(self.soll - abs(self.betrag)) <= D("0.001")

    @property
    def falsch(self) -> bool:
        """Passt nicht, auch nicht gerundet, und keine Zahl der Zeile, kein üblicher Rabatt und kein einfacher Faktor erklärt es."""
        if self.soll is None or self.betrag == 0 or not self.vergleichbar or abs(self._voll - abs(self.betrag)) <= self.spiel + D("0.0101"):
            return False
        if abs(self.soll - abs(self.betrag)) <= D("0.0251") and self.betrag * 20 == (self.betrag * 20).to_integral_value():  # auf fünf Rappen gerundet
            return False
        return not _erklaerbar(self.menge, self.preis * (100 - self.rabatt) / 100, abs(self.betrag), self.andere, bool(re.fullmatch(r"(?i)std|stunden?|h", self.einheit)))

    @property
    def verschrieben(self) -> bool:
        """Ein Tippfehler im Betrag, oder der Betrag gehört zu einem Stück mehr oder weniger (Menge geändert, Betrag nicht)."""
        b = abs(self.betrag)
        return not (_VEREINBART.search(self.name) and len(self.name.split()) > 1) and (bool(self.rabatt) or not _ueblich(self._voll, b)) and (_verschrieben(self.soll, b) or self.menge >= 3 and self.menge == self.menge.to_integral_value() and any(_nahe(b, (self.menge + k) * self.preis * (100 - self.rabatt) / 100) for k in (1, -1)))


_EINHEITEN = (r"(?:Stk|Stck|Stück|St|Pack(?:ung(?:en)?|s)?|Pkg|Pck|Paket(?:e)?|Kartons?|Ktn|Kisten?|Dosen?|Kanister|Flaschen?|Rollen?|Sack|Säcke|Beutel|Eimer|Paletten?|Bund|Paar|Sets?|Satz|Sätze|kg|g|t|l|Liter|ml|m|m²|m2|qm|m³|m3|cbm|lfm|lfdm|cm|mm|"
              r"Std|Stunden?|h|Min|Tage?|Seiten?|Schachteln?|Kartuschen?|Tuben?|Blöcke|Block|Gebinde|Box(?:en)?|Bogen|Blatt|Harasse?|Einheit(?:en)?|Ballen|Fass|Fässer|Stangen?|Tafeln?|Platten?|Nächte|Nacht|Personen?|Pers|Mal|Fuhren?)\.?")
_FAKTOREN = [D(x) for x in (*range(2, 32), 50, 52, 60, 100, 144, 365, 500, 1000)] + [D(x) for x in ("1.19", "1.07", "1.20", "1.10", "1.13", "1.081", "1.026", "1.038", "1.05", "1.055", "1.077", "1.25", "1.5", "2.5")]
_PROZENTE = [D(x) for x in ("1", "2", "2.5", "3", "4", "5", "6", "7", "7.5", "8", "10", "12", "12.5", "15", "17.5", "20", "25", "30", "33", "35", "40", "45", "50", "60", "70", "75", "80", "90")]


def _nahe(x: Decimal, y: Decimal) -> bool:
    return abs(x - y) <= D("0.0151")


def _ueblich(s: Decimal, b: Decimal) -> bool:
    """Steht der Betrag in einem üblichen Verhältnis zu Menge mal Preis (Personen, Tage, ein runder Rabatt, die Steuer)? Dann ist er vielleicht so gemeint, auch wenn es nicht dasteht."""
    return any(_nahe(s * f, b) or _nahe(s / f, b) for f in _FAKTOREN) or any(_nahe(s * (1 - n / 100), b) or _nahe(s * (1 + n / 100), b) for n in _PROZENTE)


def _erklaerbar(m: Decimal, p: Decimal, b: Decimal, andere: tuple[Decimal, ...], stunden: bool = False) -> bool:
    """Ergibt sich der Betrag mit den übrigen Zahlen der Zeile: Maße, Tage, Personen, Preis je 100, Rabatt, Stunden und Minuten?"""
    s = abs(m * p)
    if not s or not s / 3 <= b <= s * 3 and not _ueblich(s, b):  # so weit verschreibt sich niemand: Dann ist die Zeile anders gemeint („Fenster 1,20 x 1,40   350,00“)
        return True
    if any(_nahe(s * f, b) or _nahe(s / f, b) for f in _FAKTOREN if f >= 2):
        return True
    ganz, teil = divmod(abs(m), 1)
    if stunden and any(_nahe((m + n / 60) * p, b) or _nahe((n + m / 60) * p, b) for n in andere if 0 < n < 60):  # „2 Std 45 Min“
        return True
    if teil and teil < D("0.6") and _nahe((ganz + teil * 100 / 60) * abs(p), b):  # „7,30 Std“ sind sieben Stunden dreißig
        return True
    da = [abs(x) for x in andere if x][:6]
    if any(_nahe(s * x * y, b) or _nahe(s + x * abs(p) * y / 100, b) or _nahe(s - x * abs(p) * y / 100, b) for i, x in enumerate(da) for k, y in enumerate(da) if i != k) or any(_nahe(s * x * y * z, b) for x, y, z in combinations(da, 3)):  # 3 Stück 1,20 × 1,40 m; 3 der 8 Stunden mit 50 % Zuschlag
        return True
    for n in {abs(x) for x in andere if x}:
        if any(_nahe(x, b) for x in (s * n, s / n, n * abs(p), s * (1 - n / 100), s * (1 + n / 100), s + n, s - n, s * n / 100, n * abs(m), n * abs(m) * (1 - abs(p) / 100), n * abs(m) * (1 + abs(p) / 100), n * abs(p) / 100, n * abs(p) / 1000, (abs(m) - n) * abs(p), (abs(m) + n) * abs(p))):
            return True
    return False


_JE = r"(?:à|á|a|zu\s+je|zu|je|x|×|\*|@|·)"
_PE = rf"(?:\s*(?:/|je|pro)\s*(?P<pe>(?:\d+\s*)?[A-Za-zÄÖÜäöüß²³]{{1,12}}\.?|\d+))?"
_P1 = re.compile(rf"(?P<name>\S.*?)\s+(?P<m>{_Z})\s*(?P<e>[A-Za-zÄÖÜäöüß²³.]{{1,14}})?\s*(?<![A-Za-zÄÖÜäöüß]){_JE}\s*(?:{_CUR}\s*)?(?P<p>{_G})(?:\s*{_CUR})?{_PE}\s*[=:]?\s*(?:{_CUR}\s*)?(?P<b>{_G}|(?<==\s)\d{{1,3}}(?:[.']?\d{{3}})*|(?<==)\d{{1,3}}(?:[.']?\d{{3}})*)(?:\s*{_CUR})?(?:\s+netto)?", re.I)
_P2 = re.compile(rf"(?:\d{{1,3}}[.)]\s+)?(?P<m>{_Z})\s*(?:(?P<e>{_EINHEITEN})|x|×)?\s+(?P<name>\S.*?)\s+(?:à|á|a|zu\s+je|zu|je|@)\s*(?:{_CUR}\s*)?(?P<p>{_G})(?:\s*{_CUR})?{_PE}\s*[=:]?\s*(?:{_CUR}\s*)?(?P<b>{_G}|(?<==\s)\d{{1,3}}(?:[.']?\d{{3}})*|(?<==)\d{{1,3}}(?:[.']?\d{{3}})*)(?:\s*{_CUR})?", re.I)
_P3 = re.compile(rf"(?:(?P<pos>\d{{1,3}})[.)]?\s+)?(?P<name>\S.*?)\s+(?P<m>{_Z})\s*(?P<e>[A-Za-zÄÖÜäöüß²³.]{{1,14}})?\s+(?:{_CUR}\s*)?(?P<p>{_G})(?:\s*{_CUR})?{_PE}\s+(?:{_CUR}\s*)?(?P<b>{_G})(?:\s*{_CUR})?", re.I)
_P3V = re.compile(rf"(?:(?P<pos>\d{{1,3}})[.)]?\s+)?(?P<m>{_Z})\s*(?P<e>{_EINHEITEN})?\s+(?P<name>\S.*?)\s+(?:{_CUR}\s*)?(?P<p>{_G})(?:\s*{_CUR})?{_PE}\s+(?:{_CUR}\s*)?(?P<b>{_G})(?:\s*{_CUR})?", re.I)
_PX = re.compile(rf"\d+\.\s+(?P<name>.+?):\s+Menge\s+(?P<m>{_Z})\s+×\s+Einzelpreis\s+(?P<p>{_Z})\s*{_CUR}(?:\s+je\s+(?P<pe>\S+))?\s+=\s+(?P<b>{_Z})\s*{_CUR}\s+netto.*", re.I)  # so schreibt bueroweg eine E-Rechnung aus
_AM_ENDE = re.compile(rf"(?P<name>\S.*?)[\s:]+(?P<b>(?:{_CUR}\s*)?{_G}(?:\s*{_CUR})?|(?:{_CUR}\s*)[-–]?\d{{1,3}}(?:[.']?\d{{3}})*(?:[.,][-–]{{1,2}})?|[-–]?\d{{1,3}}(?:[.']?\d{{3}})*(?:[.,][-–]{{1,2}}(?:\s*{_CUR})?|\s*{_CUR}))", re.I)
_NAMENLOS = re.compile(rf"(?P<m>[1-9]\d{{0,3}})\s+(?P<name>[A-ZÄÖÜ][a-zäöüß]{{2,}}.*)")  # „30 Leuchter mattgold“, nur neben Zeilen mit Einheit
_KOPFZEILE = re.compile(r"(?i)\b(?:menge|anzahl|stück|std)\b.*\b(?:preis|einzelpreis|e-?preis|ansatz|satz)\b.*\b(?:gesamt|betrag|summe|total|wert)\b")
_MENGE_VORN = re.compile(rf"(?:[-–•]\s*)?(?:\d{{1,3}}[.)]\s+)?(?P<m>{_Z})\s*(?:x\s+)?(?P<e>{_EINHEITEN})\s+(?P<name>[A-ZÄÖÜa-zäöü].*)")
_MENGE_HINTEN = re.compile(rf"(?:[-–•]\s*)?(?:\d{{1,3}}[.)]\s+)?(?P<name>[A-ZÄÖÜa-zäöü].*?[^:\s])\s+(?P<m>{_Z})\s*(?P<e>{_EINHEITEN})")
_MENGE_OHNE = re.compile(rf"(?P<name>[A-ZÄÖÜa-zäöü].*?[^:\s])\s+(?P<m>{_Z})")


def _lesungen(s: str) -> list[Decimal]:
    """„1.250“ ist tausendzweihundertfünfzig oder ein und ein viertel Kilo; beide Lesungen sind möglich."""
    x = _zahl(s)
    aus = [] if x is None else [x]
    if re.fullmatch(r"\d{1,3}[.,]\d{3}", s.strip()):
        aus.append(D(s.strip().replace(",", ".")))
    return aus


def _andere_zahlen(text: str) -> tuple[Decimal, ...]:
    return tuple(x for m in re.finditer(r"\d+(?:[.,]\d+)?", text) if (x := _zahl(m[0])) is not None)


def _posten_aus(m: re.Match) -> _Posten | None:
    g = m.groupdict()
    betrag, preis = _zahl(g["b"]), _zahl(g["p"])
    mengen = [x for x in _lesungen(g["m"]) if x]
    if betrag is None or preis is None or not mengen:
        return None
    menge = next((x for x in mengen if abs(x * preis - abs(betrag)) <= D("0.0051")), mengen[0])
    pe, e = (g.get("pe") or "").strip("."), (g.get("e") or "").strip(".")
    gleich = not pe or not pe[0].isdigit() and (not e or _gleiche_einheit(e, pe) or not re.fullmatch(_EINHEITEN, pe, re.I))
    rest = _andere_zahlen(" ".join(x for x in (g["name"], pe) if x))
    return _Posten(g["name"].strip(" .,:;-"), betrag, abs(menge), abs(preis), e, abs(menge) * _halb(g["p"]) + abs(preis) * _halb(g["m"]), rest, gleich)


def _gewaehlt(z: str, spalten: bool, vorn: bool) -> _Posten | None:
    """Eine Zeile lässt sich oft auf zwei Arten lesen („12 Sack Erde 70 l à 9,00  108,00“: 12 oder 70 Stück). Geht eine auf, gilt sie. Geht keine auf, gilt nur, was eindeutig ist: eine Menge mit Einheit am Anfang der Zeile,
    sonst die einzige Lesart."""
    arten = [p for rx in ([(_P3V if vorn else _P3)] if spalten else []) + [_P2, _P1] if (m := rx.fullmatch(z)) and (p := _posten_aus(m)) is not None]
    for p in arten:
        if p.genau:
            return p
    if any(not p.falsch for p in arten):
        return next(p for p in arten if not p.falsch)
    fest = [p for p in arten if re.match(rf"(?:\d{{1,3}}[.)]\s+)?{_Z}\s*{_EINHEITEN}\s", z, re.I) and z.startswith(tuple("0123456789")) and re.match(rf"(?:\d{{1,3}}[.)]\s+)?({_Z})", z) and _zahl(re.match(rf"(?:\d{{1,3}}[.)]\s+)?({_Z})", z)[1]) == p.menge]
    return fest[0] if fest else arten[0] if len({(p.menge, p.preis) for p in arten}) == 1 else None


# ---------------------------------------------------------------- ein Beleg als Folge von Beträgen
@dataclass(frozen=True)
class _Eintrag:
    art: str  # posten, abzug, summe, steuer, nebenbei
    wort: str
    betrag: Decimal
    posten: _Posten | None = None
    satz: Decimal | None = None
    basis: Decimal | None = None
    darin: bool = False
    luecke: bool = False  # die Formel dieser Summe lässt Zeilen darüber aus


_SUMMENWORT = re.compile(rf"(?i)(?:(?:zwischen|gesamt|end|waren|rechnungs|netto|brutto|auftrags|angebots|teil|zahl|rest|bestell)*(?:summe|betrag|wert|preis|total)|(?:summe|total|betrag)\w*|netto\w*|brutto\w*|total|gesamt|übertrag|uebertrag|subtotal|zu\s+(?:be)?zahlen\w*|insgesamt|zahlbar|saldo)\b(?:\s.*)?")
_RUNDUNG = re.compile(r"(?i)rundung\w*|\w*rundungsdifferenz|gerundet|rappenrundung")
_NEBENBEI = re.compile(r"(?i)^(?:davon|darin|hiervon|enthalten\w*|enth\.|inkl\w*\.?|incl\w*\.?|nachrichtlich|uvp|statt|listenpreis|gegeben|zurück|bar|rückgeld|trinkgeld)\b")
_NACH_BRUTTO = re.compile(r"(?i)\b(?:anzahlung|abschlag\w*|zahlung|bezahlt|gezahlt|a-?konto|akonto|skonto|gutschein|guthaben)\b")


_KEIN_POSTEN = re.compile(r"(?i)stammkapital|kontostand|\biban\b|\bbic\b|\btel(?:efon)?\b|kundennummer|\bust-?id|steuernummer|steuernr|handelsregister|\bHRB\b|^netto\b.*\bumsatzsteuer\b.*\bbrutto\b")  # Zeilen des Briefkopfs und der Fußzeile


def _betrag(roh: str) -> Decimal | None:
    s = re.sub(r"^([-–])\s+", r"\1", re.sub(rf"(?i){_CUR}", "", roh).strip())  # „- € 22,80“
    if m := re.fullmatch(r"([-–]?\d[\d.']*?)[.,][-–]{1,2}", s):
        s = m[1]
    return _zahl(s)


def _eintrag(wort: str, betrag: Decimal, p: _Posten | None, luecke: bool = False) -> _Eintrag | None:
    """Welche Rolle ein Betrag spielt; None, wenn seine Bedeutung offen ist (Alternative, Option)."""
    w = re.sub(rf"(?i)\s*{_CUR}$", "", wort.strip(" .:;-")).strip(" .:;-")
    if m := _STEUER.fullmatch(w):
        return _Eintrag("steuer", w, betrag, satz=_zahl(m["s1"] or m["s2"]) if m["s1"] or m["s2"] else None, basis=_zahl(m["basis"]) if m["basis"] else None, darin=bool(m["darin"]))
    if p is None and re.search(r"(?i)\b(?:exkl|ohne|excl|vor|inkl|incl|einschl|mit)\w*\.?\s*(?:\d{1,2}(?:[.,]\d)?\s*%\s*)?" + _UST, w) and not _UNKLAR.search(w):  # „Zwischentotal exkl. MWST“, „Leistungen (inkl. 10 % USt.)“: eine Summe mit Zusatz, keine Steuerzeile
        return _Eintrag("summe" if _SUMMENWORT.match(w) else "posten", w, betrag, luecke=luecke)
    if _UNKLAR.search(w) or p is None and re.search(rf"%|\b{_UST}\b", w, re.I) and not _SUMMENWORT.fullmatch(w) and not _ABZUG.search(w) and not _ZUSCHLAG.search(w):  # eine Steuerzeile, die das Programm nicht lesen kann, ist kein Posten
        return None
    if _NEBENBEI.match(w):
        return _Eintrag("nebenbei", w, betrag)
    if _RUNDUNG.fullmatch(w) and abs(betrag) < D("0.05"):
        return _Eintrag("rundung", w, betrag)
    if p is None and _SUMMENWORT.fullmatch(w):
        return _Eintrag("summe", w, betrag, luecke=luecke)
    if betrag < 0 or p is None and _ABZUG.search(w):
        return _Eintrag("abzug", w, betrag if betrag < 0 else -betrag, p)
    return _Eintrag("posten", w, betrag, p)


_ZELLKOPF = re.compile(r"(?i)(?:pos\.?|position|nr\.?|bezeichnung|artikel|leistung|beschreibung|menge|anzahl|einheit|einzelpreis|e-?preis|stückpreis|preis|betrag|gesamt(?:preis)?|summe)(?:\s+(?:netto|chf|eur|€))?")
_ZAHLZELLE = re.compile(rf"(?:{_CUR}\s*)?{_Z}(?:\s*{_CUR})?", re.I)


def _zusammengesetzt(zeilen: list[str]) -> list[str]:
    """Manche PDF liefern jede Zelle als eigene Zeile: „Fliesen legen“, „22“, „m²“, „38,00“, „836,00“. Beginnt die Tabelle mit mindestens drei solchen Überschriften, werden die Zellen wieder zu Zeilen."""
    for a in range(len(zeilen) - 5):
        n = next((k for k, z in enumerate(zeilen[a:]) if not _ZELLKOPF.fullmatch(z)), 0)
        if n >= 3:
            break
    else:
        return zeilen
    kopf, rest = zeilen[a:a + n], zeilen[a + n:]
    ist_name = lambda z: _ZAHLZELLE.fullmatch(z) is None and not re.fullmatch(_EINHEITEN, z, re.I) and re.fullmatch(r"\d+[.)]?", z) is None  # noqa: E731
    vor = next((i for i, h in enumerate(kopf) if _S_NAME.fullmatch(h) and not re.match(r"(?i)pos", h)), 0)  # so viele Zellen stehen vor dem Namen
    aus, reihe = [*zeilen[:a], " ".join(kopf)], []
    namen = [i for i, z in enumerate(rest) if ist_name(z)]
    grenzen = []
    for i in namen:
        eigene = vor if vor and i >= vor and not any(ist_name(z) for z in rest[i - vor:i]) and (i == vor or _ZAHLZELLE.fullmatch(rest[i - vor - 1])) else 0
        grenzen.append(i - eigene)
    for k, z in enumerate(rest):
        if k in grenzen and reihe:
            aus.append(" ".join(reihe))
            reihe = []
        reihe.append(z)
    return [*aus, " ".join(reihe)] if reihe else aus


def _glatte_zeilen(text: str) -> list[str]:
    aus = []
    for zeile in B.einheitlich(text).splitlines()[:MAX_ZEILEN]:
        z = re.sub(r"\s+", " ", re.sub(r"^\[Seite \d+\]\s*", "", zeile.strip()))
        if not z:
            continue
        z = re.sub(r"\bm\s?\?|\bm2\b", "m²", re.sub(r"\bm3\b", "m³", z))
        z = re.sub(r"(?<=[A-Za-zäöüß])(?=\d{1,3}(?:[.']\d{3})*[.,]\d{2}$)", " ", z)  # „Gesamtbetrag1.051,96“
        if not re.search(r"\d", z):
            z = re.sub(r"(?<=[a-zäöüß.])(?=(?:Einzelpreis|Gesamt|Betrag|Menge|Preis|Einheit|Anzahl|Bezeichnung)(?:[A-ZÄÖÜ]|\b))", " ", z)  # „BezeichnungEinzelpreisGesamt“
        aus.append(re.sub(r"(?<=\d[.,]\d\d)\s(?:[A-C]|\*{1,2})$", "", z))  # das Steuerkennzeichen hinter dem Betrag
    return _zusammengesetzt(aus)


_NUR_ZAHLEN = re.compile(rf"{_Z}\s*[A-Za-zÄÖÜäöüß²³.]{{0,14}}\s*(?:x|×|\*|à|a)\s*(?:{_CUR}\s*)?{_G}(?:\s*{_CUR})?\s*=?\s*(?:{_CUR}\s*)?{_G}(?:\s*{_CUR})?", re.I)


def _name_darueber(zeilen: list[str]) -> list[str]:
    """Kassenbons und manche Rechnungen schreiben „Helm Gr. S“ und darunter „1 x 39,95   39,95“: Das ist eine Zeile."""
    aus: list[str] = []
    for z in zeilen:
        if _NUR_ZAHLEN.fullmatch(z) and aus and not re.search(_G, aus[-1]) and re.search(r"[A-Za-zÄÖÜäöü]{3}", aus[-1]):
            aus[-1] = f"{aus[-1].strip(' :')} {z}"
        else:
            aus.append(z)
    return aus


def _aus_zeilen(text: str) -> tuple[list[_Eintrag], bool] | None:
    """Die Beträge eines Belegs der Reihe nach, und ob jede Zeile mit einer Ziffer zwischen dem ersten und dem letzten Betrag verstanden ist. None bei einer Tabelle."""
    zeilen = _name_darueber(_glatte_zeilen(text))
    if any(z.startswith("|") for z in zeilen) or sum(" | " in z for z in zeilen) > 1:  # ein einzelner Strich steht auch in der Fußzeile
        return None
    kopfzeile = next((z for z in zeilen if _KOPFZEILE.search(z) and not re.search(_G, z)), "")
    vorn = bool(re.match(r"(?i)(?:pos\.?\s+)?(?:menge|anzahl|stück)\b", kopfzeile))
    aus, offen, ganz = [], 0, True
    letzte = 0
    for nr, z in enumerate(zeilen):
        if z == kopfzeile:
            continue
        if "skonto" in z.casefold() and not re.search(_G + r"$", z) or _KEIN_POSTEN.search(z):
            continue
        if m := _PX.fullmatch(z):
            if p := _posten_aus(m):
                aus.append(_Eintrag("posten", p.name, p.betrag, p))
                letzte = nr
            continue
        if re.match(r"(?i)netto\b.*\bbrutto\b", z) and any(e.art == "posten" for e in aus):  # die Summenzeile einer E-Rechnung; ihre Beträge prüft vyvy_core/faktenkarte.py
            continue
        ende = _AM_ENDE.fullmatch(z)
        betrag = _betrag(ende["b"]) if ende else None
        p = _gewaehlt(z, bool(kopfzeile), vorn)
        if betrag is None and p is not None and re.search(r"=\s?[\d.']+$", z):
            betrag = p.betrag
        if betrag is None or p is None and re.search(r"(?<![\d.,])\d{1,3}\s\d{3}[.,]\d{2}$|\d,\s\d{2}$|\d[-–]$", z):  # „1 250,00“, „80, 00“, „6,60-“: Betrag oder Menge und Betrag?
            offen += bool(aus) and bool(re.search(r"\d", z)) or bool(re.search(rf"(?<![\d.,]){_G}(?![\d.,%]|\s*%)", z))  # ein Betrag, dessen Rolle offen ist, zählt auch vor dem ersten Posten
            continue
        e = _eintrag(p.name if p else ende["name"], betrag, p)
        if e is not None and p is None and e.art != "steuer" and (m := re.search(_G, e.wort)):  # zwei Beträge in einer Zeile: „pauschal 120,00  120,00“ ist einer, sonst sind die Rollen offen
            e = replace(e, wort=e.wort[: m.start()].strip(" .:;-")) if e.art == "posten" and _zahl(m[0]) == betrag and m.end() == len(e.wort) and m.start() else None
        ganz = ganz and e is not None and not offen
        offen = 0
        if e is not None:
            aus.append(e)
            letzte = nr
    if not aus:
        return None
    fest = {e.betrag for e in aus}
    ganz = ganz and not any(re.search(rf"(?<![\d.,]){_G}(?![\d.,%]|\s*%)", z) and not {_zahl(m[0]) for m in re.finditer(_G, z)} <= fest for z in zeilen[letzte + 1:] if not _KEIN_POSTEN.search(z) and "skonto" not in z.casefold())
    return (aus, ganz) if aus else None


def _aus_tabelle(t: _Tabelle) -> tuple[list[_Eintrag], bool] | None:
    """Dasselbe aus einer Tabelle mit einer Betragsspalte."""
    r = _rollen(t)
    s_name, s_menge, s_preis, s_einheit, s_betrag = r.name, r.menge, r.preis, r.einheit, r.betrag
    if s_betrag is None:
        return None
    fremd = [i for i in range(len(t.kopf)) if i not in (s_betrag, s_menge, s_preis, s_einheit, r.faktor) and not re.fullmatch(r"(?i)\s*(?:rabatt|rab\.?|nachlass)\b.*", t.kopf[i]) and not re.fullmatch(r"(?i)\s*(?:lfd\.?\s*)?(?:nr|pos|position|zeile|art(?:ikel)?\.?-?\s*nr|datum|tag|ust|mwst|steuer\w*|st\.?-?satz)\b.*", t.kopf[i])]
    s_rabatt = next((i for i, h in enumerate(t.kopf) if re.fullmatch(r"(?i)(?:rabatt|rab\.?|nachlass|disc\w*\.?)(?:\s*(?:in\s*)?%)?", h.strip())), None)
    s_satz = next((i for i, h in enumerate(t.kopf) if re.fullmatch(r"(?i)(?:ust|mwst|steuer|st)\.?(?:-?\s?satz)?(?:\s*(?:in\s*)?%)?", h.strip())), None)
    brutto, netto = r"(?i)inkl|brutto", r"(?i)exkl|netto|ohne"
    verschieden = s_preis is not None and any(re.search(x, t.kopf[s_preis]) and re.search(y, t.kopf[s_betrag]) for x, y in ((brutto, netto), (netto, brutto)))
    aus, ganz = [], True
    daten = [int(n) for n, z in zip(t.nummern, t.zeilen) if any(z)] if t.nummern else []
    for k, z in enumerate(t.zeilen):
        voll = [c for c in z if c]
        if not voll:
            continue
        breit = len(z) == len(t.kopf)
        roh = z[s_betrag] if breit else voll[-1]
        betrag = _betrag(roh) if roh else None
        if betrag is None:
            ganz = ganz and (not any(_zahl(c) is not None for c in voll) or len(voll) == 1)  # eine einzelne Zelle ist eine Zwischenüberschrift
            continue
        p = None
        if breit and s_menge is not None and s_preis is not None and (mm := re.fullmatch(rf"({_Z})\s*([A-Za-zÄÖÜäöüß²³.]*)", z[s_menge])) and _zahl(z[s_preis]) is not None:
            menge, preis = _zahl(mm[1]), _zahl(z[s_preis])
            if r.faktor is not None and (mal := _wert(z[r.faktor])):
                menge = menge * mal
            rest = [x for i in fremd for x in _andere_zahlen(z[i])] + [x for i in (s_menge, s_preis) for x in _andere_zahlen(re.sub(r"[^\d(]*\(", "(", t.kopf[i]) if "(" in t.kopf[i] else "")]
            if menge:
                p = _Posten((z[s_name] if s_name is not None else "") or _name(z, s_menge) or voll[0], betrag, abs(menge), abs(preis), (z[s_einheit] if s_einheit is not None else mm[2]).strip("."), abs(menge) * _halb(z[s_preis]) + abs(preis) * _halb(mm[1]) + _halb(roh) + (D("0.5") if not _stellen(roh) and _stellen(z[s_preis]) else D(0)), tuple(rest), not verschieden, _zahl(z[s_satz].rstrip("% ")) if s_satz is not None and z[s_satz] else None, (_zahl(z[s_rabatt].rstrip("% ")) or D(0)) if s_rabatt is not None and z[s_rabatt] else D(0))
        luecke = False
        if t.nummern and (f := t.formeln.get(f"{chr(65 + s_betrag)}{t.nummern[k]}")) and (m := re.fullmatch(r"=?\s*SUM\(([A-Z]+)(\d+):([A-Z]+)(\d+)\)\s*", f)):
            luecke = any(int(m[4]) < n < int(t.nummern[k]) for n in daten)
        e = _eintrag(voll[0] if p is None else p.name, betrag, p, luecke)
        if e is None:
            ganz = False
            continue
        aus.append(e)
    return (aus, ganz) if aus else None


def _mit_summen_daneben(text: str, folge: tuple[list[_Eintrag], bool] | None) -> tuple[list[_Eintrag], bool] | None:
    """Netto, Steuer und Gesamtbetrag stehen in Word oft als Absätze neben der Tabelle mit den Posten."""
    if not folge or any(e.art in ("summe", "steuer") for e in folge[0]) or not any(e.posten is not None for e in folge[0]):
        return folge
    neben = _aus_zeilen("\n".join(z for z in text.splitlines() if "|" not in z))
    dazu = [e for e in neben[0] if e.art != "posten"] if neben else []
    return ([*folge[0], *dazu], folge[1] and neben[1]) if any(e.art == "summe" for e in dazu) else folge


def _folge_des_belegs(text: str) -> tuple[list[_Eintrag], bool] | None:
    """Die Beträge des ganzen Belegs, gleich in welcher Form er vorliegt."""
    tabellen = _tabellen(text)
    folge = next((f for t in tabellen if (f := _aus_tabelle(t)) and any(e.posten is not None for e in f[0])), None)
    if folge is None:
        return _aus_zeilen(text) or next((f for t in tabellen if (f := _aus_tabelle(t))), None)
    return _mit_summen_daneben(text, folge) if len(tabellen) == 1 else folge


@dataclass(frozen=True)
class _Fehler:
    stelle: int
    art: str  # summe, steuer, gesamt
    soll: Decimal


@dataclass(frozen=True)
class _Lauf:
    fehler: tuple[_Fehler, ...]
    rollen: tuple[str, ...]  # wozu jede Zeile zählte: posten, zwischen (Summe seit der letzten), summe, gesamt, steuer, nebenbei
    genau: bool  # alles auf den Cent
    summen: int  # wie viele Summen und Steuern aufgingen


def _spiel(n: int) -> Decimal:
    return D("0.0101") + D("0.0051") * min(n, 12)


def _letzte_ist_summe(es: list[_Eintrag]) -> list[_Eintrag]:
    """„Zu überweisen“, „Offen bei Abreise“: Der letzte Betrag ohne Menge und Preis, nach einer Summe, Steuer oder einem Abzug, ist der Endbetrag, wie immer er heißt."""
    if len(es) >= 3 and es[-1].art == "posten" and es[-1].posten is None and es[-1].betrag > 0 and es[-2].art in ("summe", "steuer", "abzug", "rundung") and any(e.posten is not None for e in es):
        return [*es[:-1], replace(es[-1], art="summe")]
    return es


def _netto_je_satz(es: list[_Eintrag]) -> list[_Eintrag]:
    """„Netto 7 %  2.480,00“, darunter „7 % MwSt.  173,60“: Das Netto je Satz ist die Grundlage der Steuerzeile daneben, keine Summe aller Posten."""
    aus = list(es)
    for i, e in enumerate(aus):
        if e.art == "summe" and (m := re.search(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*%", e.wort)):
            satz = _zahl(m[1])
            k = next((k for k in (i + 1, i + 2, i - 1) if 0 <= k < len(aus) and aus[k].art == "steuer" and aus[k].satz == satz and aus[k].basis is None), None)
            if k is not None:
                aus[i], aus[k] = replace(e, art="nebenbei"), replace(aus[k], basis=e.betrag)
    return aus


def _laufe(es: list[_Eintrag]) -> _Lauf:
    """Geht die Folge der Beträge auf? Eine Zeile, die gleich der Summe davor ist, ist eine Zwischensumme, wie immer sie heißt. Bei Zweifeln gilt die Deutung mit den wenigsten Widersprüchen."""
    beste: list[_Lauf] = []
    schritte = 0
    es = _netto_je_satz(es)

    def weiter(i: int, s: Decimal, g: Decimal, t: Decimal, n: int, ng: int, fehler: tuple, rollen: tuple, genau: bool, summen: int, gesamt: bool) -> None:
        nonlocal schritte
        schritte += 1
        if schritte > 3000 or len(fehler) > 2 or beste and len(fehler) > len(beste[0].fehler):
            return
        if i == len(es):
            lauf = _Lauf(fehler, rollen, genau, summen)
            if not beste or (len(fehler), -summen) < (len(beste[0].fehler), -beste[0].summen):
                beste[:] = [lauf]
            return
        e = es[i]
        if e.art == "nebenbei":
            return weiter(i + 1, s, g, t, n, ng, fehler, (*rollen, "nebenbei"), genau, summen, gesamt)
        if e.art == "rundung":  # vor dem Gesamtbetrag ausgewiesen: zählt mit, ist aber kein Posten
            return weiter(i + 1, s, g, t + e.betrag, n, ng, fehler, (*rollen, "nebenbei"), genau, summen, gesamt)
        if e.art == "steuer":
            if gesamt and not e.darin and any(x.art == "steuer" and x.betrag == e.betrag for x in es[:i]):  # die Steuer noch einmal in einer Übersicht
                return weiter(i + 1, s, g, t, n, ng, fehler, (*rollen, "nebenbei"), genau, summen, gesamt)
            basis = e.basis if e.basis is not None else s
            soll = None if e.satz is None else _cent(basis * e.satz / (100 + e.satz)) if e.darin else _cent(basis * e.satz / 100)
            mehrere = sum(x.art == "steuer" for x in es) > 1 and e.basis is None
            neu_t = t if e.darin else t + e.betrag
            if soll is None or mehrere:
                return weiter(i + 1, s, g, neu_t, n, ng, fehler, (*rollen, "steuer?"), False, summen, gesamt)
            if abs(soll - e.betrag) <= _spiel(n):
                return weiter(i + 1, s, g, neu_t, n, ng, fehler, (*rollen, "steuer"), genau and abs(soll - e.betrag) <= D("0.001"), summen + 1, gesamt)
            return weiter(i + 1, s, g, neu_t, n, ng, (*fehler, _Fehler(i, "steuer", soll)), (*rollen, "steuer"), genau, summen, gesamt)
        if e.art == "summe" and (darin := next((x.betrag for x in reversed(es[:i]) if x.art == "steuer" and x.darin), None)) is not None and _NETTO.fullmatch(e.wort) and abs(s - darin - e.betrag) <= D("0.0101"):  # Bruttopreise: „Netto“ unter der enthaltenen Steuer
            return weiter(i + 1, s, g, t, n, ng, fehler, (*rollen, "nebenbei"), genau, summen, gesamt)
        moeglich = [("gesamt" if t else "summe", s + t)] + ([("zwischen", g)] if not t and ng and g != s else [])
        for rolle, soll in moeglich:
            if e.art == "summe" and (n or s) or e.art == "posten" and e.posten is None and n > 1:
                if abs(soll - e.betrag) <= (_spiel(n) if not t else D("0.0601")):
                    weiter(i + 1, soll if rolle != "zwischen" else s, D(0), D(0), n if rolle != "gesamt" else 0, 0, fehler, (*rollen, rolle), genau and abs(soll - e.betrag) <= D("0.001"), summen + 1, gesamt or rolle == "gesamt")
        if e.art in ("posten", "abzug"):
            weiter(i + 1, s + e.betrag, g + e.betrag, t, n + 1, ng + 1, fehler, (*rollen, "posten"), genau, summen, gesamt)
        elif not n and not s:
            weiter(i + 1, e.betrag, e.betrag, t, 1, 1, fehler, (*rollen, "posten"), genau, summen, gesamt)
        else:
            f = (*fehler, _Fehler(i, "gesamt" if t else "summe", s + t))
            for danach in {e.betrag, s + t}:  # rechnet der Beleg mit der gedruckten Summe weiter oder mit der richtigen?
                weiter(i + 1, danach, D(0), D(0), 0, 0, f, (*rollen, "gesamt" if t else "summe"), genau, summen, gesamt or bool(t))

    weiter(0, D(0), D(0), D(0), 0, 0, (), (), True, 0, False)
    return beste[0] if beste else _Lauf((_Fehler(0, "summe", D(0)),) * 3, (), False, 0)


def _beste_folge(es: list[_Eintrag]) -> tuple[list[_Eintrag], _Lauf]:
    """Vor dem ersten Posten steht oft noch eine Zeile, die auf eine Zahl endet („Rechnung Nr. 2026.15“, „Stammkapital 25.000,00“). Weggelassen werden vorn solche Zeilen, bis der Beleg aufgeht; „Standmiete 1.000,00“ nicht, das
    kann ein Posten sein, der in der Summe fehlt."""
    es = _letzte_ist_summe(_netto_je_satz(es))
    voll = _laufe(es)
    if not voll.fehler:
        return es, voll
    for k in range(1, len(es)):
        if es[k - 1].posten is not None or es[k - 1].art != "posten" or not re.search(r"(?i)\bnr\b|nummer|rechnung|auftrag|angebot|bestellung|kunde|seite|datum|\bvom\b|kapital|umsatz|\btel", es[k - 1].wort):
            break
        lauf = _laufe(es[k:])
        if not lauf.fehler and lauf.summen:
            return es[k:], lauf
    return es, voll


def _ausgelassen(es: list[_Eintrag], bis: int, ziel: Decimal) -> list[str] | None:
    """Welche ein oder zwei Zeilen nicht mitzählen oder abgezogen werden müssen, damit sich die gedruckte Summe ergibt. None, wenn es so nicht geht."""
    xs = [(e.wort, e.betrag) for e in es[:bis] if e.art in ("posten", "abzug", "summe")]
    s = sum((e.betrag for e in es[:bis] if e.art in ("posten", "abzug")), D(0))
    spiel = _spiel(len(xs))
    einzeln = [(w, f * x) for w, x in xs[:60] for f in (1, 2)]
    for w, a in einzeln:
        if abs(s - a - ziel) <= spiel or abs(a - ziel) <= spiel:
            return [w] if abs(s - a - ziel) <= spiel else []
    if _verschrieben(s, ziel):  # zwei Zeilen, die zusammen gerade den Zahlendreher ergeben, sind Zufall
        return None
    for (v, a), (w, b) in combinations(einzeln, 2):
        if abs(s - a - b - ziel) <= spiel or abs(a + b - ziel) <= spiel:
            return [v, w] if abs(s - a - b - ziel) <= spiel else []
    return None


def _teilsumme(es: list[_Eintrag], bis: int, ziel: Decimal, spiel: Decimal) -> bool:
    """Ist die Grundlage der Steuer die Summe irgendeines Teils der Posten? Dann sind die übrigen vielleicht steuerfrei."""
    xs = [int(e.betrag * 100) for e in es[:bis] if e.art in ("posten", "abzug")][:16]
    da = {0}
    for x in xs:
        da |= {d + x for d in da}
    return any(abs(D(d) / 100 - ziel) <= spiel for d in da if d)


def _neu_gerechnet(es: list[_Eintrag], lauf: _Lauf, ersatz: dict[int, Decimal]) -> list[tuple[int, Decimal]] | None:
    """Die Beträge, die sich mit den berichtigten Zeilen ändern, der Reihe nach. None, sobald einer davon sich nicht sicher ergibt (mehrere Steuersätze, ein Nachlass ohne Prozentsatz)."""
    s = g = t = salt = D(0)
    aus = []
    for i, (e, rolle) in enumerate(zip(es, lauf.rollen)):
        if rolle == "nebenbei":
            continue
        if rolle == "posten":
            neu = ersatz.get(i, e.betrag)
            if e.art == "abzug" and i not in ersatz and s != salt:
                m = re.search(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*%", e.wort)
                if not m or abs(_cent(salt * _zahl(m[1]) / 100) + e.betrag) > D("0.0101"):
                    if not _NACH_BRUTTO.search(e.wort):
                        return None
                else:
                    neu = -_cent(s * _zahl(m[1]) / 100)
                    aus.append((i, neu))
            s, g, salt = s + neu, g + neu, salt + e.betrag
        elif rolle.startswith("steuer"):
            if s != salt and e.basis is not None and e.satz is not None and not e.darin and i not in ersatz and all(es[k].posten is not None and es[k].posten.satz is not None for k in ersatz if es[k].art == "posten"):  # zwei Sätze, und jede Zeile nennt ihren
                anders = sum((x - es[k].betrag for k, x in ersatz.items() if es[k].posten is not None and es[k].posten.satz == e.satz), D(0))
                neu = _cent((e.basis + anders) * e.satz / 100) if anders else e.betrag
                if neu != e.betrag:
                    aus.append((i, neu))
                t += neu
                continue
            if s != salt and (e.satz is None or rolle == "steuer?" or e.basis is not None):
                return None
            neu = e.betrag if s == salt else _cent(s * e.satz / (100 + e.satz)) if e.darin else _cent(s * e.satz / 100)
            if i in ersatz:
                neu = ersatz[i]
            if neu != e.betrag:
                aus.append((i, neu))
            if not e.darin:
                t += neu
        else:
            neu = g if rolle == "zwischen" else s + t
            if rolle != "zwischen":
                s, salt = neu, e.betrag
            g, t = D(0), D(0)
            if abs(neu - e.betrag) > D("0.0601"):
                aus.append((i, neu))
            elif rolle != "zwischen" and neu != e.betrag:
                s = salt = e.betrag  # nur gerundet
    return aus


def _folgetext(es: list[_Eintrag], neu: list[tuple[int, Decimal]] | None, stil: _Stil, wenn: str) -> str:
    if not neu:
        return ""
    g, teile = stil.geld, []
    for i, x in neu:
        wort = f"{stil.zahl(es[i].satz)} % Steuer" if es[i].art == "steuer" else es[i].wort
        teile.append(f"{wort} {g(x)} statt {g(es[i].betrag)}")
    i, x = neu[-1]
    rund = f" (auf fünf Rappen gerundet {g((x * 20).to_integral_value(ROUND_HALF_UP) / 20)})" if stil.schweiz and x * 20 != (x * 20).to_integral_value() else ""
    teile[-1] = f"{es[i].wort if es[i].art != 'steuer' else stil.zahl(es[i].satz) + ' % Steuer'} {g(x)}{rund} statt {g(es[i].betrag)}, Unterschied {g(abs(x - es[i].betrag))}"
    return f" {wenn} richtig: " + "; ".join(teile) + "."


def _freitext(text: str) -> list[str]:
    """Was eine Datei neben Tabelle und Posten in Sätzen sagt: „Provision höchstens 500 Euro im Monat“, „OG links: im November halbe Miete“. Auch als einzelne Zelle unter einer Excel-Tabelle."""
    aus, nr = [], 0
    for zeile in B.einheitlich(text).splitlines()[:MAX_ZEILEN]:
        z = re.sub(r"^\[Seite \d+\]\s*", "", zeile.strip())
        if z.startswith("|"):
            zellen = [c.strip() for c in z.strip("|").split("|")][1:]
            voll = [c for c in zellen if c]
            z = voll[0] if len(voll) == 1 and len(zellen) > 1 else ""
        nr += bool(zeile.strip())
        if nr <= 3 and z and not re.search(r"[.!]$|:\s", z):  # Überschrift und Absender
            continue
        if z and " | " not in z and not re.fullmatch(r"\[.*\]|Formeln:.*", z) and not re.search(rf"{_G}(?:\s*{_CUR})?$", z) and len(z.split()) >= 3:
            aus.append(z)
    return aus


def _dazu(freitext: list[str], name: str, *zahlen: Decimal) -> str:
    """Der Satz der Datei, der zu dieser Zeile gehört oder überhaupt sagt, dass anders gerechnet ist."""
    kern = _kernworte(name) or worte(name)
    for z in freitext:
        if "skonto" in z.casefold():
            continue
        satz = len(z.split()) >= 4 and re.search(r":\s|[.!]$", z)
        if _VEREINBART.search(z) or satz and (kern & worte(z) or set(zahlen) & set(_andere_zahlen(z))):
            return z[:160]
    return ""


_HINWEIS = "Ob das so vereinbart ist, steht nicht dabei."


def _pruefe_beleg(name: str, es: list[_Eintrag], ganz: bool, stil: _Stil, freitext: list[str]) -> tuple[list[Befund], Decimal | None]:
    """Menge mal Preis, Summen, Steuer. Gemeldet wird höchstens eine Art von Fehler, und nur, wenn alles andere am Beleg aufgeht. Dazu der Gesamtbetrag, der sich richtig ergibt."""
    g, z = stil.geld, stil.zahl
    es, lauf = _beste_folge(es)
    if any(re.search(r"(?i)brutto(?:lohn|gehalt|bezüge)|netto(?:lohn|gehalt|bezüge)|lohnsteuer|krankenversicherung|rentenversicherung|\bAHV\b", e.wort) for e in es):  # eine Lohnabrechnung zieht ab, ohne ein Minus zu schreiben
        return [], None
    posten = [(i, e.posten) for i, e in enumerate(es) if e.posten is not None and e.posten.soll is not None]
    falsch = [(i, p) for i, p in posten if p.falsch]
    genau = [p for _, p in posten if p.genau]
    zahlbar = next((e.betrag for e, r in zip(reversed(es), reversed(lauf.rollen)) if r in ("gesamt", "summe")), None) if lauf.rollen and not lauf.fehler else None
    if not lauf.summen and not (posten and not falsch):
        return [], None

    richtige = tuple(Punkt(p.name, (abs(p.betrag), p.menge, p.preis), abs(p.betrag), abs(p.betrag)) for p in genau)

    def melde(mangel: list[str], punkte: list[Punkt], folge: str) -> list[Befund]:
        return [Befund(f"Nachgerechnet in „{name}“, passt nicht: " + "; ".join(mangel) + "." + folge, False, "beleg", tuple(punkte), gleich=richtige)]

    def melde_auffaellig(was: list[str], punkte: list[Punkt], satz: str = "", folge: str = "") -> list[Befund]:
        return [Befund(f"Fällt auf in „{name}“: " + "; ".join(was) + ". " + (f"Im Beleg steht dazu: „{satz}“." if satz else _HINWEIS + folge), True, "beleg", tuple(punkte), auffaellig=True, gleich=richtige)]

    if falsch and ganz and len(falsch) <= max(1, len(genau)) and (lauf.summen or len(lauf.fehler) == 1):
        saetze = [_dazu(freitext, p.name, p.soll, abs(p.betrag)) for _, p in falsch]
        if any(saetze) or not all(p.verschrieben for _, p in falsch):
            offen, folge, richtig = [(p, satz) for (_, p), satz in zip(falsch, saetze)], "", zahlbar
            if any(_VEREINBART.search(p.name) and len(p.name.split()) > 1 for _, p in falsch):  # „Störungsdienst (davon 3 Std mit 50 % Zuschlag)“ sagt es selbst
                return [], zahlbar
            if not any(saetze) and len(offen) == len(falsch) and not lauf.fehler:  # beide Rechnungen nennen: die gedruckte und die nach Menge und Einzelpreis
                neu = _neu_gerechnet(es, lauf, {i: p.soll.copy_sign(p.betrag) for i, p in falsch})
                folge = _folgetext(es, neu, stil, "Falls nicht, wäre")
                richtig = next((x for i, x in reversed(neu or []) if lauf.rollen[i] in ("gesamt", "summe")), None)
            return (melde_auffaellig([f"Position „{p.name}“: {p.rechnung(stil)}, angegeben sind {g(abs(p.betrag))} ({g(abs(abs(p.betrag) - p.soll))} {'mehr' if abs(p.betrag) > p.soll else 'weniger'})" for p, _ in offen], [Punkt(p.name, (p.soll, abs(p.betrag)), p.soll, abs(p.betrag)) for p, _ in offen], next((x for _, x in offen if x), ""), folge) if offen else [],
                    richtig)
    if falsch:
        if not ganz or len(falsch) > max(1, len(genau)) or not lauf.summen and len(lauf.fehler) != 1:
            return [], None
        mangel = [f"Position „{p.name}“: {p.rechnung(stil)}, angegeben sind {g(abs(p.betrag))} ({g(abs(abs(p.betrag) - p.soll))} zu {'viel' if abs(p.betrag) > p.soll else 'wenig'})" for _, p in falsch]
        punkte = [Punkt(p.name, (p.soll, abs(p.betrag)), p.soll, abs(p.betrag)) for _, p in falsch]
        ersatz = {i: p.soll.copy_sign(p.betrag) for i, p in falsch}
        if lauf.fehler:  # vielleicht ist nur die Zeile verschrieben, und die Summe rechnet schon richtig
            anders = _laufe([replace(e, betrag=ersatz[i]) if i in ersatz else e for i, e in enumerate(es)])
            return (melde([*mangel[:-1], mangel[-1] + "; die Summe rechnet mit dem richtigen Betrag"], punkte, ""), None) if not anders.fehler and anders.summen else ([], None)
        neu = _neu_gerechnet(es, lauf, ersatz)
        summen = [x for i, x in neu or [] if lauf.rollen[i] in ("gesamt", "summe")]
        return melde(mangel, punkte, _folgetext(es, neu, stil, "Stimmen Menge und Einzelpreis, wäre")), summen[-1] if summen else None
    if not lauf.fehler:
        if not ganz or not lauf.genau or len(genau) != len(posten) or any(r == "steuer?" for r in lauf.rollen) or any(e.art == "nebenbei" and re.search(r"\d\s*%", e.wort) for e in es):
            return [], zahlbar if ganz else None
        for i, e in enumerate(es):  # „Rabatt 10 %   -329,60“ unter 3.926,00, „Nachtzuschlag 25 %   74,48“ unter 212,80
            if (e.art == "abzug" or e.art == "posten" and _ZUSCHLAG.search(e.wort)) and e.posten is None and i and len(prozente := re.findall(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*%", e.wort)) == 1:
                p, davor = _zahl(prozente[0]), es[i - 1].betrag if es[i - 1].art == "summe" else sum((x.betrag for x in es[:i] if x.art in ("posten", "abzug")), D(0))
                soll, ist = _cent(davor * p / 100), abs(e.betrag)
                if not p or abs(soll - ist) <= D("0.0151") or e.art == "posten" and soll == 0:
                    continue
                anderer = (ist * 100 / davor).quantize(D("0.1"), ROUND_HALF_UP) if davor else D(0)
                if _teilsumme(es, i, ist * 100 / p, D("0.5")):  # gilt nur für einen Teil der Posten
                    return [], zahlbar
                if re.search(r"(?i)%\s*(?:\w+\s+)?(?:auf|für|bei)\b", e.wort):  # „10 % auf den Unterricht von Deniz“: welche Posten gemeint sind, weiß das Programm nicht, wohl aber, dass kein Teil dazu passt
                    return melde_auffaellig([f"{e.wort.strip()}: angegeben sind {g(ist)}, das wären {z(p)} % von {g(ist * 100 / p)}; diesen Betrag ergeben keine Posten des Belegs"], [Punkt("", (ist,), None, None, ("", e.wort))], _dazu(freitext, "", ist)), zahlbar
                text = f"{e.wort.strip()} von {g(davor)} sind {g(soll)}, angegeben sind {g(ist)} (Unterschied {g(abs(soll - ist))})" + (f"; das wären {z(anderer)} %" if anderer and abs(_cent(davor * anderer / 100) - ist) <= D("0.0101") else "")
                punkt, satz = Punkt("", (soll, ist), soll, ist, ("", e.wort)), _dazu(freitext, "", ist)
                folge = _folgetext(es, [x for x in _neu_gerechnet(es, lauf, {i: soll.copy_sign(e.betrag)}) or [] if x[0] != i], stil, "Mit dem richtigen Betrag wäre")
                return (melde([text], [punkt], folge), None) if (_verschrieben(soll, ist) or "das wären" in text) and not satz else (melde_auffaellig([text], [punkt], satz, "" if satz else folge), zahlbar)
        steuern = [e for e in es if e.art == "steuer" and not e.darin]
        if len(steuern) > 1 and all(e.basis is not None for e in steuern):  # zwei Sätze, jeder mit seiner Grundlage: Zusammen müssen sie das Netto ergeben
            netto = next((e.betrag for e in reversed(es[: es.index(steuern[0])]) if e.art == "summe"), None)
            netto = sum((e.betrag for e in es if e.art in ("posten", "abzug")), D(0)) if netto is None else netto
            if netto is None or abs(sum((e.basis for e in steuern), D(0)) - netto) > D("0.0101"):
                return [], zahlbar
            steuern = []
        for i, e in enumerate(es):  # „19 % USt auf 834,00“ unter einem Netto von 934,00
            if e in steuern and e.basis is not None and i and es[i - 1].art == "summe" and e.basis != es[i - 1].betrag:
                netto, soll = es[i - 1].betrag, _cent(es[i - 1].betrag * e.satz / 100) if e.satz else e.betrag
                if _teilsumme(es, i, e.basis, D("0.0101")) or _dazu(freitext, "", e.basis):
                    return [], zahlbar
                text, punkt = f"Die Steuer ist auf {g(e.basis)} gerechnet, {es[i - 1].wort} ist {g(netto)}; {z(e.satz)} % davon sind {g(soll)}, angegeben sind {g(e.betrag)} (Unterschied {g(abs(soll - e.betrag))})", Punkt("", (soll, e.betrag, netto, e.basis), soll, e.betrag)
                return (melde([text], [punkt], ""), None) if _verschrieben(netto, e.basis) else (melde_auffaellig([text], [punkt]), zahlbar)
        geprueft = ([f"{len(genau)} Position{'en' if len(genau) > 1 else ''} (Menge × Einzelpreis)"] if genau else []) + [f"{es[i].wort} {g(es[i].betrag)}" if r != "steuer" else f"{z(es[i].satz)} % Steuer {g(es[i].betrag)}" for i, r in enumerate(lauf.rollen) if r in ("summe", "zwischen", "steuer", "gesamt")]
        return ([Befund(f"Nachgerechnet in „{name}“, stimmt: " + ", ".join(geprueft) + ".", True, "beleg", gleich=richtige)] if geprueft else []), zahlbar
    if not ganz or len(lauf.fehler) != 1 or any(p.genau is False for _, p in posten):
        return [], None
    f = lauf.fehler[0]
    e = es[f.stelle]
    davor = [x for x in es[:f.stelle] if x.art in ("posten", "abzug")]
    unterschied = f" (Unterschied {g(abs(f.soll - e.betrag))})"
    punkt = Punkt("", (f.soll, e.betrag), f.soll, e.betrag, ("", e.wort))
    if f.art == "summe":
        danach = [x for x in es[f.stelle + 1:] if x.art == "summe"]
        if len(davor) < 2 or not e.luecke and (any(abs(x.betrag - f.soll) <= _spiel(len(davor)) for x in danach) or any(_nahe(f.soll, e.betrag * k) or _nahe(f.soll * k, e.betrag) for k in _FAKTOREN if k >= 2) or not genau and not lauf.summen or _VEREINBART.search(e.wort)):
            return [], None
        weg, satz = _ausgelassen(es, f.stelle, e.betrag), _dazu(freitext, "", e.betrag, f.soll)
        text = f"Die Positionen ergeben zusammen {g(f.soll)}, als {e.wort} angegeben sind {g(e.betrag)}{unterschied}"
        if not e.luecke and (weg is not None or satz or _ueblich(f.soll, e.betrag) or not _verschrieben(f.soll, e.betrag)):
            if weg == [] or not weg and not e.betrag / 2 <= f.soll <= e.betrag * 2:
                return [], None
            neu = _neu_gerechnet(es, replace(lauf, rollen=tuple("summe" if i == f.stelle else r for i, r in enumerate(lauf.rollen))), {}) if not satz else None
            return melde_auffaellig([text + (f"; ohne {' und '.join(f'„{w}“' for w in weg)} geht die Summe auf" if weg else "")], [punkt], satz, _folgetext(es, neu, stil, "Falls nicht, wäre")), None
        if e.luecke and weg:  # die Formel der Summe endet zu früh
            text, punkt = text + f"; nicht mitgezählt ist {' und '.join(f'„{w}“' for w in weg)}", replace(punkt, name=weg[0])
        neu = _neu_gerechnet(es, replace(lauf, rollen=tuple("summe" if i == f.stelle else r for i, r in enumerate(lauf.rollen))), {})
        return melde([text], [punkt], _folgetext(es, neu, stil, "Stimmen die Positionen, wäre")), next((x for i, x in reversed(neu or []) if lauf.rollen[i] in ("gesamt", "summe")), None)
    if f.art == "steuer":
        grundlage = e.betrag * 100 / e.satz if e.satz and not e.darin else e.betrag * (100 + e.satz) / e.satz if e.satz else D(0)
        if e.basis is None and _teilsumme(es, f.stelle, grundlage, _spiel(len(davor)) * 100 / (e.satz or D(1))) or not lauf.summen or e.betrag == 0:
            return [], None
        text = f"{z(e.satz)} % Steuer {'in' if e.darin else 'auf'} {g(e.basis if e.basis is not None else sum((x.betrag for x in davor), D(0)))} sind {g(f.soll)}, angegeben sind {g(e.betrag)}{unterschied}"
        basis = e.basis if e.basis is not None else sum((x.betrag for x in davor), D(0))
        anderer = (e.betrag * 100 / basis).quantize(D("0.1"), ROUND_HALF_UP) if basis and not e.darin else D(0)
        if anderer and anderer != e.satz and abs(_cent(basis * anderer / 100) - e.betrag) <= D("0.0101"):
            text += f"; das wären {z(anderer)} %"
        if satz := _dazu(freitext, "", e.betrag, _cent(grundlage)):
            return melde_auffaellig([text], [punkt], satz), None
        neu = _neu_gerechnet(es, lauf, {f.stelle: f.soll}) if not e.darin else None
        return melde([text], [punkt], _folgetext(es, [x for x in neu or [] if x[0] != f.stelle], stil, "Mit der richtigen Steuer wäre")), None
    steuer = sum((x.betrag for x in es[:f.stelle] if x.art == "steuer" and not x.darin), D(0))
    netto = f.soll - steuer
    if any(abs(e.betrag - x) <= D("0.0601") for x in (netto, netto - steuer)) or _ausgelassen(es, f.stelle, e.betrag - steuer) is not None or not lauf.summen:
        return [], None
    text = f"{g(netto)} plus {g(steuer)} Steuer ergeben {g(f.soll)}, als {e.wort} angegeben sind {g(e.betrag)}{unterschied}"
    satz = _dazu(freitext, "", e.betrag, abs(f.soll - e.betrag))
    if satz or _VEREINBART.search(e.wort):
        return melde_auffaellig([text], [punkt], satz), None
    return melde([text], [punkt], ""), f.soll if f.stelle == max(i for i, x in enumerate(es) if x.art == "summe") else None


_SKONTO = re.compile(r"(?i)(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:%|prozent)\s*skonto|skonto\s*(?:von\s*)?(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:%|prozent)")
_TAGE = re.compile(r"(?i)\b(\d{1,3})\s*(?:kalender)?tage?n?\b")
_BELEGDATUM = re.compile(r"(?im)^\W*(?:\[Seite 1\]\s*)?(?:rechnungs|beleg)?datum\s*:?\s*(\d{1,2})\.(\d{1,2})\.(\d{4})\b|\b(?:rechnungsdatum|belegdatum)\s*:?\s*(\d{1,2})\.(\d{1,2})\.(\d{4})|^\W*(?:\[Seite 1\]\s*)?(?:schluss|teil|e-)?rechnung(?:\s*(?:nr\.?|nummer))?\s*[:\w/.-]*\s+vom\s+(\d{1,2})\.(\d{1,2})\.(\d{4})\s*(?:$|[,;|·(–-])")
_SKONTO_WORT = re.compile(r"(?i)skonto(?:abzug|betrag)?|prozent|bei|zahlung(?:seingang)?|zahlbar|zahlen|innerhalb|innert|binnen|in|von|vom|ab|nach|mit|bis|zum|zur|der|die|das|den|dem|des|kalendertag\w*|tag\w*|(?:rechnungs|beleg)?datum|rechnung|rechnungs(?:erhalt|stellung|eingang|betrag|betrags|datums)|gesamtbetrag\w*|erhalt|zugang|eingang|lieferung|lieferdatum|lieferdatums|"
                          r"abnahme|zustellung|gewähren|wir|ihnen|sie|dürfen|können|abziehen|abzug|ohne|netto|einen|ein|betrag|zahlungsziel|zahlungsbedingungen?|oder|und|sonst|danach|sofort|fällig|bitte|auf|ihr|uhr|rein|eur|euro|chf")


def _skonto(name: str, text: str, gedruckt: Decimal | None, richtig: Decimal | None, stil: _Stil) -> list[Befund]:
    """Skontobetrag, Zahlbetrag und letzter Tag, wenn der Beleg genau eine Skontofrist nennt und sein Gesamtbetrag feststeht."""
    zeilen = _glatte_zeilen(text)
    klauseln = [k for z in zeilen for k in re.split(r"[;]|,(?!\d)|\.(?=\s|$)|\boder\b", z) if "skonto" in k.lower()]
    treffer = [(m, _TAGE.findall(k), k) for k in klauseln for m in _SKONTO.finditer(k)]
    tag = re.findall(r"\b(\d{1,2})\.\s?(\d{1,2})\.(\d{4})\b", treffer[0][2]) if len(treffer) == 1 else []
    if gedruckt is None or len(treffer) != 1 or (len(treffer[0][1]) != 1 if not tag else len(tag) != 1 or bool(treffer[0][1])) or re.search(r"(?i)skonto\w*\s+(?:auf|vom)\s+(?:den\s+)?(?:netto|waren|material)", text) or any(_NACH_BRUTTO.search(z) and re.search(_G, z) for z in zeilen):
        return []
    if any(not _SKONTO_WORT.fullmatch(w) for w in re.findall(r"[A-Za-zÄÖÜäöüß]+", treffer[0][2])):  # „auf die Ziegel 3 % Skonto“: gilt nicht für den ganzen Betrag
        return []
    satz, tage, klausel = _zahl(treffer[0][0][1] or treffer[0][0][2]), int(treffer[0][1][0]) if treffer[0][1] else 0, treffer[0][2]
    daten = {tuple(int(x) for x in m.groups() if x) for m in _BELEGDATUM.finditer(text)}
    bis = f" bei Zahlung bis {int(tag[0][0]):02d}.{int(tag[0][1]):02d}.{tag[0][2]}" if tag else ""
    if not tag and len(daten) == 1 and not re.search(r"(?i)erhalt|zugang|eingang|liefer|abnahme|zustellung", klausel) and not re.search(r"\d{1,2}\.\d{1,2}\.", klausel):
        t, mo, j = daten.pop()
        try:
            ende = dt.date(j, mo, t) + dt.timedelta(days=tage)
            bis = f" bei Zahlung bis {T.WEEKDAYS[ende.weekday()]}, {ende.strftime('%d.%m.%Y')} ({tage} Tage ab Rechnungsdatum)"
        except ValueError:
            pass
    zeile = lambda x: f"{stil.zahl(satz)} % von {stil.geld(x)} sind {stil.geld(x * satz / 100)}, zu zahlen {stil.geld(x - _cent(x * satz / 100))}"  # noqa: E731
    if richtig is not None and richtig != gedruckt:
        return [Befund(f"Skonto in „{name}“{bis}: vom nachgerechneten Betrag {zeile(richtig)}; vom angegebenen Betrag {zeile(gedruckt)}.", True, "skonto")]
    abzug = _cent(gedruckt * satz / 100)
    return [Befund(f"Skonto in „{name}“{bis}: {zeile(gedruckt)}.", True, "skonto", gleich=(Punkt("", (gedruckt - abzug, abzug, gedruckt), gedruckt - abzug, gedruckt),))]


def _beleg(name: str, text: str, es: list[_Eintrag], ganz: bool, stil: _Stil) -> list[Befund]:
    aus, richtig = _pruefe_beleg(name, es, ganz, stil, _freitext(text))
    letzte = max((i for i, e in enumerate(es) if e.art == "summe"), default=-1)
    gedruckt = es[letzte].betrag if letzte >= 0 and richtig is not None and not any(e.art == "steuer" and not e.darin for e in es[letzte + 1:]) else None  # nie vom Netto, wenn darunter noch die Steuer steht
    return aus + _skonto(name, text, gedruckt, richtig, stil)


# ---------------------------------------------------------------- Spalten, die zusammenhängen
@dataclass(frozen=True)
class _Beziehung:
    art: str  # produkt, differenz (b minus a), rest (a minus b), summe, zeit, bilanz (Anfang, Zugang, Abgang)
    a: int
    b: int
    c: int
    pause: int | None = None  # bei „bilanz“ die dritte Spalte
    vorzeichen: tuple[int, ...] = (1, 1)
    weitere: tuple[int, ...] = ()  # noch eine Spalte: Stand, abgefüllt, verkauft, Bruch


@dataclass(frozen=True)
class _Zelle:
    text: str
    zahl: Decimal | None
    zeit: Decimal | None  # Minuten
    halb: Decimal


def _zelle(c: str) -> _Zelle:
    m = _UHR.fullmatch(c) if ":" in c else None
    return _Zelle(c, _wert(c) if c and m is None else None, D(int(m[1]) * 60 + int(m[2])) if m else None, _halb(c) if c else D(0))


_KENNUNG = re.compile(r"(?i)(?:lfd\.?\s*)?(?:nr|pos|zeile|jahr|plz|id|konto|tel|durchwahl|postleitzahl|\w*nummer|\w*nr|woche|kw|monat)\b.*")


def _werte(t: _Tabelle) -> tuple[list[list[str]], dict[int, str], list[list[_Zelle]]]:
    """Die Datenzeilen ohne Summen, je Spalte ihre Art (zahl oder zeit) und die gelesenen Zellen."""
    breite = len(t.kopf)
    daten = [z for z in t.zeilen if len(z) == breite and not any(_SUMME.fullmatch(c) for c in z[:3] if c) and sum(bool(c) for c in z) >= min(3, breite)]
    if len(daten) >= 4:  # „Woche | 2673,00 | 3980,30 | …“: Eine letzte Zeile, die in zwei Spalten die Summe der übrigen ist, ist selbst eine Summe
        oben, unten = daten[:-1], daten[-1]
        treffer = sum(1 for i in range(breite) if (x := _wert(unten[i])) is not None and x and None not in (ws := [_wert(z[i]) if z[i] else D(0) for z in oben]) and len([w for w in ws if w]) > 1 and sum(ws, D(0)) == x)
        if treffer >= 2:
            daten = oben
    zellen, arten = [[_zelle(c) for c in z] for z in daten], {}
    for i in range(breite):
        voll = [z[i] for z in zellen if z[i].text]
        if len(voll) * 2 < len(daten) or not voll:
            continue
        if all(c.zeit is not None for c in voll):
            arten[i] = "zeit"
        elif sum(c.zahl is not None for c in voll) >= 0.8 * len(voll) and not _KENNUNG.fullmatch(t.kopf[i]):
            arten[i] = "zahl"
    return daten, arten, zellen


def _ergebnis(bz: _Beziehung, z: list[_Zelle], kopf: list[str]) -> tuple[Decimal, Decimal] | None:
    """Was in der letzten Spalte stehen müsste, und was Rundung erklärt."""
    if bz.art == "zeit":
        von, bis, pause = z[bz.a].zeit, z[bz.b].zeit, D(0)
        if von is None or bis is None or von == bis:
            return None
        if bz.pause is not None and z[bz.pause].text:
            p = z[bz.pause]
            if p.zahl is None and p.zeit is None:
                return None
            pause = p.zeit if p.zeit is not None else p.zahl if re.search(r"(?i)min", kopf[bz.pause]) or p.zahl >= 5 else p.zahl * 60
        return (bis - von + (1440 if bis < von else 0) - pause) / 60, D("0.2501")  # Arbeitszeiten werden oft auf die Viertelstunde gerundet
    a, b, c = z[bz.a], z[bz.b], z[bz.c]
    if a.zahl is None or b.zahl is None:
        return None
    if bz.art == "produkt":
        x = a.zahl * b.zahl
        return x, abs(a.zahl) * b.halb + abs(b.zahl) * a.halb + (c.halb or (D("0.5") if x != x.to_integral_value() else D(0))) + D("0.0001")
    if bz.art == "bilanz":
        d = z[bz.pause]
        dritte = D(0) if d.zahl is None and not d.text.strip("-– ") else d.zahl
        for k, v in zip(bz.weitere, bz.vorzeichen[2:]):
            if z[k].zahl is None or dritte is None:
                return None
            dritte += v * bz.vorzeichen[1] * z[k].zahl
        return None if dritte is None else (a.zahl + bz.vorzeichen[0] * b.zahl + bz.vorzeichen[1] * dritte, a.halb + b.halb + d.halb + c.halb + D("0.0001"))
    x = b.zahl - a.zahl if bz.art == "differenz" else a.zahl - b.zahl if bz.art == "rest" else a.zahl + b.zahl
    return x, a.halb + b.halb + c.halb + (D("0.5") if not c.halb and x != x.to_integral_value() else D(0)) + D("0.0001")


def _nichtssagend(bz: _Beziehung, z: list[_Zelle]) -> bool:
    return bz.art not in ("zeit", "bilanz") and (z[bz.a].zahl in (0, None) or z[bz.b].zahl in (0, None) or bz.art == "produkt" and 1 in (z[bz.a].zahl, z[bz.b].zahl))


def _erwartet(bz: _Beziehung, kopf: list[str]) -> bool:
    """Nennen die Überschriften die Beziehung selbst? Dann genügen zwei Zeilen, in denen sie aufgeht, statt drei."""
    h = [kopf[i] for i in (bz.a, bz.b, bz.c)]
    if bz.art == "produkt":
        return bool((_S_MENGE.fullmatch(h[0]) and _S_PREIS.fullmatch(h[1]) or _S_PREIS.fullmatch(h[0]) and _S_MENGE.fullmatch(h[1])) and _S_BETRAG.fullmatch(h[2]))
    if bz.art == "differenz":
        return bool(_S_ALT.fullmatch(h[0]) and _S_NEU.fullmatch(h[1]))
    return bz.art == "zeit" and bz.pause is not None


def _beziehungen(t: _Tabelle) -> tuple[list[tuple[_Beziehung, list[int], list[int]]], list[list[str]], list[list[_Zelle]], dict[int, str]]:
    """Je Ergebnisspalte höchstens eine Beziehung zu zwei Spalten links davon, die in fast allen Zeilen aufgeht."""
    daten, arten, zellen = _werte(t)
    if not 2 <= len(daten) <= 200:
        return [], daten, zellen, arten
    zahlen, zeiten = [i for i, a in arten.items() if a == "zahl"][:14], [i for i, a in arten.items() if a == "zeit"]
    aus, r = [], _rollen(t)
    posten = _Beziehung("produkt", r.menge, r.preis, r.betrag) if None not in (r.menge, r.preis, r.betrag) else None
    for c in zahlen:
        moeglich = [posten] if posten is not None and posten.c == c and not (posten.a < c and posten.b < c) else []
        moeglich += [_Beziehung(art, a, b, c) for a, b in combinations([i for i in zahlen if i < c], 2) for art in ("produkt", "differenz", "rest", "summe")]
        if len(zeiten) == 2 and max(zeiten) < c and re.search(r"(?i)stunde|std|dauer|zeit|\bh\b", t.kopf[c]):
            moeglich += [_Beziehung("zeit", *zeiten, c, p) for p in [None, *(i for i in zahlen if i < c and re.search(r"(?i)pause", t.kopf[i]))]]
        treffer = []
        for bz in moeglich:
            passt, nicht = [], []
            for i, z in enumerate(zellen):
                if z[c].zahl is None or (soll := _ergebnis(bz, z, t.kopf)) is None:
                    continue
                (passt if abs(z[c].zahl - soll[0]) <= soll[1] else nicht).append(i)
                if len(nicht) > max(1, len(daten) // 5):
                    break
            echt = [i for i in passt if not _nichtssagend(bz, zellen[i])]
            if len(echt) >= (2 if _erwartet(bz, t.kopf) or posten is not None and bz.art == "produkt" and {bz.a, bz.b, bz.c} == {posten.a, posten.b, posten.c} else 3) and len(nicht) <= max(1, len(daten) // 5):
                treffer.append((len(passt), bz, passt, nicht))
        if not treffer and 3 <= sum(i < c for i in zahlen) <= 7:  # Anfangsbestand plus Zugang minus Abgang
            for a, b, d in combinations([i for i in zahlen if i < c], 3):
                for vz in ((1, -1), (-1, 1), (1, 1), (-1, -1)):
                    bz = _Beziehung("bilanz", a, b, c, d, vz)
                    werte = [(i, z[c].zahl, _ergebnis(bz, z, t.kopf)) for i, z in enumerate(zellen)]
                    passt = [i for i, x, soll in werte if x is not None and soll is not None and abs(x - soll[0]) <= soll[1]]
                    nicht = [i for i, x, soll in werte if x is not None and soll is not None and i not in passt]
                    if len([i for i in passt if sum(zellen[i][k].zahl not in (0, None) for k in (a, b, d)) >= 2 and not (z := zellen[i])[c].zahl in {x.zahl for x in (z[a], z[b], z[d])}]) >= 3 and len(nicht) <= max(1, len(daten) // 5):
                        treffer.append((len(passt), bz, passt, nicht))
        stand = [i for i in zahlen if i < c and worte(t.kopf[i]) & worte(t.kopf[c]) & {"stand", "bestand", "lagerstand", "lagerbestand"}]
        if not treffer and len(stand) == 1 and len(uebrig := [i for i in zahlen if stand[0] < i < c]) == 3:  # „Stand 01.11.“, abgefüllt, verkauft, Bruch, „Stand 30.11.“
            for v in ((x, y, w) for x in (1, -1) for y in (1, -1) for w in (1, -1)):
                bz = _Beziehung("bilanz", stand[0], uebrig[0], c, uebrig[1], v, (uebrig[2],))
                werte = [(i, z[c].zahl, _ergebnis(bz, z, t.kopf)) for i, z in enumerate(zellen)]
                passt = [i for i, x, soll in werte if x is not None and soll is not None and x == soll[0]]
                nicht = [i for i, x, soll in werte if x is not None and soll is not None and x != soll[0]]
                if len(passt) >= 2 and len(nicht) <= 1:
                    treffer.append((len(passt), bz, passt, nicht))
        treffer.sort(key=lambda x: (-x[0], x[1].pause is None))
        if treffer and (len(treffer) == 1 or treffer[0][0] > treffer[1][0] or not treffer[0][3] or treffer[0][1].art == treffer[1][1].art == "zeit"):  # bei Zeiten gilt im Zweifel die Rechnung mit Pause
            aus.append(treffer[0][1:])
    return aus, daten, zellen, arten


_SONDERZEILE = re.compile(r"(?i)privat|krank|urlaub|feiertag|ferien|\bfrei\b|wechsel|storn|korrektur|korrigiert|eingang|zugang|verschnitt|gutschrift|\brück|retour|umbuchung|ausgleich|übertrag|sonder|\bneu\w*\b|ersatz|schätz|pauschal")


def _hat_grund(i: int, bz: _Beziehung, passt: list[int], zellen: list[list[_Zelle]], soll: Decimal, nur_klare: bool = False) -> bool:
    """Unterscheidet sich diese Zeile noch anders von denen, in denen es aufgeht? Dann hat die Abweichung vielleicht ihren Grund: ein Vermerk, eine andere Art von Fahrt, ein Zugang, den die übrigen Zeilen nicht haben."""
    z, ist, dabei = zellen[i], zellen[i][bz.c].zahl, {bz.a, bz.b, bz.c, bz.pause}
    if ist == 0 or any(_SONDERZEILE.search(c.text) or _ABZUG.search(c.text) or c.zahl is None and abs(ist - soll) in _andere_zahlen(re.sub(r"\S*[A-Za-zÄÖÜäöüß][-/.]?\d\S*|\d+[-/.]\d\S*", " ", c.text)) for k, c in enumerate(z) if k not in dabei):
        return True
    for k, c in enumerate(z):
        if k in dabei or not c.text:
            continue
        andere = [zellen[j][k].text for j in passt]
        verschieden = len(set(andere))
        if c.zahl is not None:
            if c.zahl and (abs(abs(ist - soll) - abs(c.zahl)) <= D("0.0101") or all(zellen[j][k].zahl in (0, None) for j in passt) or c.text not in andere and verschieden * 2 <= len(andere)):
                return True
        elif not nur_klare and c.text not in andere and (verschieden * 2 <= len(andere) or sum(bool(x) for x in andere) * 2 <= len(andere)):
            return True
    return False


_WORT = {"produkt": "{a} × {b}", "differenz": "{b} minus {a}", "rest": "{a} minus {b}", "summe": "{a} plus {b}"}


def _folgen(t: _Tabelle, spalte: int, alt_neu: list[tuple[Decimal, Decimal]], daten: list[list[str]], stil: _Stil) -> list[str]:
    """Was sich unter der Tabelle ändert, wenn die Zeilen berichtigt sind: die Summe und jede Zelle darunter, die sich eindeutig aus ihr ergibt (Summe mal Satz, Summe plus Steuer)."""
    unterschied = sum((n - a for a, n in alt_neu), D(0))
    gesamt = sum((x for z in daten if (x := _zahl(z[spalte])) is not None), D(0))
    werte: list[tuple[str, Decimal, Decimal]] = []  # Bezeichnung, alt, neu
    aus = []
    for z in t.zeilen:
        voll = [c for c in z if c]
        if len(z) == len(t.kopf) and any(z is d for d in daten) or len(voll) < 2:
            continue
        x = _zahl(z[spalte] if len(z) == len(t.kopf) and not (len(voll) == 2 and _zahl(z[spalte]) is None) else voll[-1])  # „Summe Stunden“ steht manchmal selbst in der Spalte und der Wert daneben
        if x is None:
            continue
        wort = voll[0].strip(" .:;-")
        if (_SUMME.fullmatch(wort) or x == gesamt) and not werte and abs(x - gesamt) <= D("0.011"):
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
    zeige = lambda a, n: (stil.zahl if a == a.to_integral_value() and n == n.to_integral_value() else stil.geld)  # noqa: E731
    return [f"{w} {zeige(a, n)(n)} statt {zeige(a, n)(a)} (Unterschied {zeige(a, n)(abs(n - a))})" for w, a, n in aus]


_ZAEHLT_ZUSAMMEN = re.compile(r"(?i)stunde|std|\bh\b|dauer|betrag|verbrauch|strecke|km\b|kilometer|differenz|summe|wert|gesamt|lohn|kosten|umsatz|spesen|einnahme")


def _pruefe_tabelle(name: str, t: _Tabelle, stil: _Stil, freitext: list[str]) -> list[Befund]:
    aus: list[Befund] = []
    bezuege, daten, zellen, arten = _beziehungen(t)
    ort = f"„{name}“" + (f", Blatt {t.name}" if t.name else "")
    berichtigt = set()
    nr = lambda z: t.nummern[next(k for k, x in enumerate(t.zeilen) if x is z)] if t.nummern else ""  # noqa: E731
    for bz, passt, nicht in bezuege:
        rechnung = f"{t.kopf[bz.a]} {'plus' if bz.vorzeichen[0] > 0 else 'minus'} {t.kopf[bz.b]} {'plus' if bz.vorzeichen[1] > 0 else 'minus'} {t.kopf[bz.pause]}" + "".join(f" {'plus' if v > 0 else 'minus'} {t.kopf[k]}" for k, v in zip(bz.weitere, bz.vorzeichen[2:])) if bz.art == "bilanz" else _WORT[bz.art].format(a=t.kopf[bz.a], b=t.kopf[bz.b]) if bz.art != "zeit" else f"{t.kopf[bz.b]} minus {t.kopf[bz.a]}" + (f" minus {t.kopf[bz.pause]}" if bz.pause is not None else "")
        gleich = tuple(Punkt(_name(daten[i], bz.a) or _name(daten[i]), (zellen[i][bz.c].zahl,)) for i in passt)
        if bz.art == "differenz" and (b := _luecken(ort, t, bz, daten, zellen, nr, stil)) is not None:
            aus.append(b)
        if not nicht:
            if len(passt) == len(daten) and all(abs(zellen[i][bz.c].zahl - _ergebnis(bz, zellen[i], t.kopf)[0]) <= D("0.0051") for i in passt):
                aus.append(Befund(f"Nachgerechnet in {ort}, stimmt in allen {len(daten)} Zeilen: {t.kopf[bz.c]} = {rechnung}.", True, "tabelle", gleich=gleich))
            continue
        berichtigt.add(bz.c)
        if any(_hat_grund(i, bz, passt, zellen, x, nur_klare=x > 0 and _verschrieben(x.quantize(D("0.01")), zellen[i][bz.c].zahl)) for i in nicht for x in [_ergebnis(bz, zellen[i], t.kopf)[0]]):
            continue
        teile, alt_neu, punkte, satz, schwer = [], [], [], "", True
        for i in nicht:
            z = daten[i]
            soll, ist = _ergebnis(bz, zellen[i], t.kopf)[0], zellen[i][bz.c].zahl
            soll = soll.quantize(D(1).scaleb(-max(_stellen(z[bz.c]), 2 if soll != soll.to_integral_value() else 0)), ROUND_HALF_UP)
            zeile = _name(z, bz.a) or _name(z)
            satz = satz or _dazu(freitext, zeile, soll, ist, abs(soll - ist))
            ohne_pause = bz.art == "zeit" and bz.pause is not None and zellen[i][bz.pause].text and (o := _ergebnis(replace(bz, pause=None), zellen[i], t.kopf)) is not None and abs(o[0] - ist) <= D("0.01")
            schwer = schwer and soll > 0 and (_verschrieben(soll, ist) or bool(ohne_pause))
            alt_neu.append((ist, soll))
            punkte.append(Punkt(zeile, (soll, ist), soll, ist))
            zeige = stil.geld if _stellen(z[bz.c]) == 2 else stil.zahl
            teile.append(f"{'Zeile ' + nr(z) + ' ' if nr(z) else ''}({zeile}): {rechnung} = {zeige(soll)}, eingetragen sind {zeige(ist)}" + (", die Pause ist nicht abgezogen" if ohne_pause else ""))
        if satz or not schwer:
            aus.append(Befund(f"Fällt auf in {ort}: " + "; ".join(teile) + ". " + (f"In der Datei steht dazu: „{satz}“" + ("" if satz.endswith(".") else ".") if satz else "Ob das einen Grund hat, steht nicht dabei."), True, "tabelle", tuple(punkte), auffaellig=True, gleich=gleich))
            continue
        text = f"Nachgerechnet in {ort}, passt nicht: " + "; ".join(teile) + "."
        if folgen := _folgen(t, bz.c, alt_neu, daten, stil):
            text += " Damit wäre richtig: " + "; ".join(folgen) + "."
        elif _ZAEHLT_ZUSAMMEN.search(t.kopf[bz.c]) and len(t.zeilen) == len(daten) and all(z[bz.c].zahl is not None for z in zellen):
            alt = sum((z[bz.c].zahl for z in zellen), D(0))
            neu = alt + sum((n - a for a, n in alt_neu), D(0))
            zeige = stil.geld if any(_stellen(z[bz.c]) == 2 for z in daten) and not re.search(r"(?i)stunde|std|km", t.kopf[bz.c]) else stil.zahl
            text += f" Alle Zeilen zusammen ergeben dann {zeige(neu)} statt {zeige(alt)}."
        aus.append(Befund(text, False, "tabelle", tuple(punkte), gleich=gleich))
    if not any(b.punkte for b in aus):
        aus += (_laufend(ort, t, stil) if not any(bz.art == "differenz" for bz, _, _ in bezuege) else []) or _fester_satz(ort, t, daten, zellen, arten, {bz.c for bz, _, _ in bezuege}, stil, freitext)
    if not berichtigt:
        aus += _unter_der_tabelle(ort, t, daten, arten, stil, freitext)
    return aus + [b for i, a in arten.items() if a == "zahl" and i not in berichtigt and (b := _spaltensumme(ort, t, i, stil, freitext)) is not None]


_SATZ_JE = re.compile(rf"(?i)({_Z})\s*(?:€|eur|euro|chf|fr\.?|ct|cent)?\s*(?:/|je|pro|x|×|\*)\s*(?:[a-zäöüß]+[enr]\s+)?(?:km|kilometer|std|stunde|h|m³|kwh|stück|stk|seite|person|tag|nacht|einheit|kopie)", re.I)


def _unter_der_tabelle(ort: str, t: _Tabelle, daten: list[list[str]], arten: dict[int, str], stil: _Stil, freitext: list[str]) -> list[Befund]:
    """Zeilen unter den Daten, die aus der Summe folgen: „Kilometergeld 0,30 €/km“, „Endbestand“ aus Anfangsbestand und Buchungen."""
    unten: list[tuple[str, Decimal]] = []
    letzte = max((k for k, z in enumerate(t.zeilen) if z in daten), default=-1)
    for z in t.zeilen[letzte + 1:]:
        voll = [c for c in z if c]
        if len(voll) == 2 and (x := _betrag(voll[1])) is not None and _betrag(voll[0]) is None:
            unten.append((voll[0].strip(" .:;-"), x))
    if not 1 < len(unten) <= 6:
        return []
    aus = []

    def melde(text: str, soll: Decimal, ist: Decimal, wort: str) -> None:
        satz, punkt = _dazu(freitext, "", soll, ist), (Punkt("", (soll, ist), soll, ist, ("", wort)),)
        schwer = _verschrieben(soll, ist) and not satz
        aus.append(Befund(f"{'Nachgerechnet' if schwer else 'Fällt auf'} in {ort}{', passt nicht' if schwer else ''}: {text}, als {wort} eingetragen sind {stil.geld(ist)} (Unterschied {stil.geld(abs(soll - ist))})." + (f" In der Datei steht dazu: „{satz}“" if satz else ""), not schwer, "tabelle", punkt, auffaellig=not schwer))

    for k, (wort, ist) in enumerate(unten):
        if k and (m := _SATZ_JE.search(wort)) and (satz := _zahl(m[1])):
            moeglich = [(w, x) for w, x in unten[:k] if not _SATZ_JE.search(w)]
            if len(moeglich) == 1 and abs(_cent(moeglich[0][1] * satz) - ist) > D("0.0101"):
                w, x = moeglich[0]
                melde(f"{w} {stil.zahl(x)} × {stil.zahl(satz) if _stellen(m[1]) != 2 else stil.geld(satz)} = {stil.geld(x * satz)}", _cent(x * satz), ist, wort)
    anfang, ende = ([(w, x) for w, x in unten if re.match(muster, w, re.I)] for muster in (r"(?:anfangs?|vortrag|übertrag|alter\s+(?:stand|bestand|saldo)|bestand\s+(?:alt|anfang|am\s+anfang))", r"(?:end|schluss|neuer\s+(?:stand|bestand|saldo)|bestand\s+(?:neu|ende|am\s+ende)|(?:soll-?\s*|rechnerischer\s+)?kassenbestand)"))
    geld = [i for i, a in arten.items() if a == "zahl" and _S_BETRAG.fullmatch(t.kopf[i])]
    if len(anfang) == len(ende) == 1 and len(geld) == 1 and all(_zahl(z[geld[0]]) is not None for z in daten if z[geld[0]]):
        bewegung = sum((_zahl(z[geld[0]]) for z in daten if z[geld[0]]), D(0))
        soll, ist = anfang[0][1] + bewegung, ende[0][1]
        if soll != ist:
            melde(f"{anfang[0][0]} {stil.geld(anfang[0][1])} und Buchungen {stil.geld(bewegung)} ergeben {stil.geld(soll)}", soll, ist, ende[0][0])
        else:
            aus.append(Befund(f"Nachgerechnet in {ort}, stimmt: {ende[0][0]} {stil.geld(ist)}.", True, "tabelle"))
    return aus


def _laufend(ort: str, t: _Tabelle, stil: _Stil) -> list[Befund]:
    """Ein Kassenbuch oder Konto: Jeder Bestand ist der vorige plus Einnahme minus Ausgabe. Steht das in den meisten Zeilen so, fällt die Zeile auf, die eine Buchung auslässt oder falsch rechnet."""
    breite = len(t.kopf)
    zeilen = [z for z in t.zeilen if len(z) == breite and any(z) and not any(_SUMME.fullmatch(c) for c in z if c)]
    if not 4 <= len(zeilen) <= 200:
        return []
    werte = [[_wert(c) for c in z] for z in zeilen]
    leer = lambda i, k: D(0) if not zeilen[i][k].strip("-– ") else werte[i][k]  # noqa: E731
    zahlig = [k for k in range(breite) if sum(r[k] is not None for r in werte) >= 2 and not _KENNUNG.fullmatch(t.kopf[k])]
    for c in reversed(zahlig):
        reihe = [i for i, r in enumerate(werte) if r[c] is not None]
        if len(reihe) < 4:
            continue
        links = [k for k in zahlig if k != c]
        for plus, minus in [*((a, b) for a in links for b in links if a != b), *((a, None) for a in links)]:
            schritte = [(i, j, werte[i][c], leer(j, plus), D(0) if minus is None else leer(j, minus)) for i, j in zip(reihe, reihe[1:])]
            schritte = [x for x in schritte if None not in x[3:] and (x[3] or x[4])]
            nicht = [x for x in schritte if x[2] + x[3] - x[4] != werte[x[1]][c]]
            beide = minus is None or any(x[3] for x in schritte if x not in nicht) and any(x[4] for x in schritte if x not in nicht)
            if len(schritte) - len(nicht) < (3 if re.search(r"(?i)bestand|saldo|stand|kasse|konto", t.kopf[c]) else 5) or len(nicht) > max(1, len(schritte) // 5) or not beide:
                continue
            wort = f"{t.kopf[c]} der Zeile davor plus {t.kopf[plus]}" + (f" minus {t.kopf[minus]}" if minus is not None else "")
            if not nicht:
                return [Befund(f"Nachgerechnet in {ort}, stimmt in allen {len(schritte)} Zeilen: {t.kopf[c]} = {wort}.", True, "tabelle")]
            i, j, vorher, zu, ab = nicht[0]
            soll, ist = vorher + zu - ab, werte[j][c]
            zeile, nr = _name(zeilen[j]), t.nummern[t.zeilen.index(zeilen[j])] if t.nummern else ""
            bewegung = " plus ".join(stil.geld(x) for x in (zu,) if x) + (f" minus {stil.geld(ab)}" if ab else "")
            grund = "; die Buchung ist nicht eingerechnet" if ist == vorher else ""
            letzter = werte[reihe[-1]][c]
            folge = f" Alle Bestände danach sind um {stil.geld(abs(ist - soll))} zu {'hoch' if ist > soll else 'niedrig'}, der letzte wäre {stil.geld(letzter - (ist - soll))} statt {stil.geld(letzter)}." if reihe[-1] != j else ""
            schwer = bool(grund) or _verschrieben(soll, ist)
            text = f"{'Zeile ' + nr + ' ' if nr else ''}({zeile}): {stil.geld(vorher)} {bewegung if bewegung.startswith(' minus') else 'plus ' + bewegung} = {stil.geld(soll)}, als {t.kopf[c]} eingetragen sind {stil.geld(ist)}{grund}".replace("  ", " ")
            return [Befund(f"{'Nachgerechnet' if schwer else 'Fällt auf'} in {ort}{', passt nicht' if schwer else ''}: {text}.{folge}", not schwer, "tabelle", (Punkt(zeile, (soll, ist), soll, ist),), auffaellig=not schwer)]
    return []


def _fester_satz(ort: str, t: _Tabelle, daten: list[list[str]], zellen: list[list[_Zelle]], arten: dict[int, str], vergeben: set[int], stil: _Stil, freitext: list[str]) -> list[Befund]:
    """„Kilometersatz 0,30 € je Kilometer“ steht im Text, die Tabelle hat nur Kilometer und Betrag: In jeder Zeile muss der Betrag dieser Satz mal die Menge sein."""
    genannt = {x for z in [*freitext, *t.kopf] for m in _SATZ_JE.finditer(z) if (x := _zahl(m[1]))}
    zahlen = [i for i in range(len(t.kopf)) if arten.get(i) != "zeit" and sum(z[i].zahl is not None for z in zellen) >= 2]
    for satz in genannt:
        for a, c in ((a, c) for c in zahlen for a in zahlen if a < c and c not in vergeben):
            paare = [(i, _cent(z[a].zahl * satz), z[c].zahl) for i, z in enumerate(zellen) if z[a].zahl and z[c].zahl is not None]
            nicht = [x for x in paare if abs(x[1] - x[2]) > D("0.0101")]
            if len(paare) - len(nicht) < 2 or len(nicht) > max(1, len(paare) // 4):
                continue
            if not nicht:
                return [Befund(f"Nachgerechnet in {ort}, stimmt in allen {len(paare)} Zeilen: {t.kopf[c]} = {t.kopf[a]} × {stil.geld(satz)}.", True, "tabelle")]
            i, soll, ist = nicht[0]
            schwer = len(nicht) == 1 and _verschrieben(soll, ist)
            return [Befund(f"{'Nachgerechnet' if schwer else 'Fällt auf'} in {ort}{', passt nicht' if schwer else ''}: ({_name(daten[i], a)}): {t.kopf[a]} {zellen[i][a].text} × {stil.geld(satz)} = {stil.geld(soll)}, eingetragen sind {stil.geld(ist)} (Unterschied {stil.geld(abs(soll - ist))}).", not schwer, "tabelle",
                           (Punkt(_name(daten[i], a), (soll, ist), soll, ist),), auffaellig=not schwer)]
    return []


def _luecken(ort: str, t: _Tabelle, bz: _Beziehung, daten: list[list[str]], zellen: list[list[_Zelle]], nr, stil: _Stil) -> Befund | None:
    """Ein Fahrtenbuch oder eine Ablesung desselben Zählers: Der neue Stand einer Zeile ist der alte der nächsten. Gilt das für die meisten Zeilen, ist eine Lücke oder ein Rückschritt dazwischen auffällig."""
    paare = [(i, zellen[i][bz.b].zahl, zellen[i + 1][bz.a].zahl) for i in range(len(zellen) - 1)]
    if len(paare) < 3 or any(None in p for p in paare):
        return None
    anders = [(i, a, b) for i, a, b in paare if a != b]
    if not anders or len(anders) > max(1, len(paare) // 4) or len(paare) - len(anders) < 3:
        return None
    z = stil.zahl
    teile = [f"zwischen {'Zeile ' + nr(daten[i]) + ' und ' + nr(daten[i + 1]) if nr(daten[i]) else _name(daten[i], bz.a) + ' und ' + _name(daten[i + 1], bz.a)}: {t.kopf[bz.b]} {z(a)}, danach {t.kopf[bz.a]} {z(b)}, " + (f"{z(b - a)} nicht eingetragen" if b > a else f"{z(a - b)} doppelt") for i, a, b in anders]
    return Befund(f"Fällt auf in {ort}: " + "; ".join(teile) + ".", True, "tabelle", tuple(Punkt(_name(daten[i + 1], bz.a), (abs(b - a), a, b)) for i, a, b in anders), auffaellig=True)


def _spaltensumme(ort: str, t: _Tabelle, i: int, stil: _Stil, freitext: list[str]) -> Befund | None:
    """Eine Summenzeile unter einer Spalte. Mehrere Summenzeilen, eine fehlende Zelle, ein Abzug oder ein Übertrag dazwischen: schweigen. Zählen eine oder zwei Zeilen offenbar nicht mit, steht das als Hinweis da."""
    zeilen = [(z, voll) for z in t.zeilen if (voll := [c for c in z if c])]
    summen = [k for k, (_, voll) in enumerate(zeilen) if _SUMME.fullmatch(voll[0].strip(" .:;-"))]
    if len(summen) != 1 or summen[0] < 2 or summen[0] > 200:
        return None
    z, voll = zeilen[summen[0]]
    genannt = {k for k, h in enumerate(t.kopf) if (worte(h) - {"min"}) & worte(voll[0])}  # „Total Stunden“ unter einer Tabelle, deren letzte Spalte die Tätigkeit ist
    ist = _zahl(z[i]) if len(z) == len(t.kopf) and not (len(voll) == 2 and _zahl(z[i]) is None) else _zahl(voll[-1]) if (genannt == {i} if genannt else i == len(t.kopf) - 1) else None
    darueber = [x for x, _ in zeilen[: summen[0]]]
    if ist is None or any(len(x) != len(t.kopf) or _zahl(x[i]) is None or _ABZUG.search(" ".join(x)) or _UEBERTRAG.match(" ".join(x)) or _UNKLAR.search(" ".join(x)) or _NEBENBEI.match(x[0]) for x in darueber):
        return None
    werte = [_zahl(x[i]) for x in darueber]
    soll, spiel = sum(werte, D(0)), sum((_halb(x[i]) for x in darueber), D(0)) + _halb(voll[-1]) + D("0.0001")
    zeige = stil.geld if any(w != w.to_integral_value() for w in [*werte, ist]) else stil.zahl
    if soll == ist:
        return Befund(f"Nachgerechnet in {ort}, stimmt: {voll[0]} {t.kopf[i]} {zeige(ist)}.", True, "tabelle")
    if abs(soll - ist) <= spiel or re.search(r"(?i)satz|preis|durchschnitt|schnitt|stand|bestand|saldo|quote|%|\bje\b|\bpro\b|person|kopf|mitarbeiter|leute|teilnehm|kund|gäste|besuch|mitglied|patient", t.kopf[i]) or re.search(r"(?i)kasse|saldo|bestand", t.name):
        return None
    if ist in (1, 100) or len(werte) > 60 or (abs(ist) < max(abs(w) for w in werte) or abs(ist - soll) * 2 > abs(soll)) and not (zeige is stil.geld and _verschrieben(soll, ist)):  # ein Durchschnitt, ein Höchstwert, gerundete Anteile
        return None
    ganze, satz = zeige is not stil.geld and all(w == w.to_integral_value() for w in werte), _dazu(freitext, "", soll, ist, abs(soll - ist))
    ohne = next(([k] for k, a in enumerate(werte) if abs(soll - a - ist) <= spiel), None) or (None if _verschrieben(soll, ist) else next(([k, m] for (k, a), (m, b) in combinations(enumerate(werte), 2) if abs(soll - a - b - ist) <= spiel), None))
    text = f"Die {len(werte)} Werte der Spalte {t.kopf[i]} ergeben zusammen {zeige(soll)}, als {voll[0]} eingetragen sind {zeige(ist)} (Unterschied {zeige(abs(soll - ist))})"
    punkt = (Punkt("", (soll, ist), soll, ist),)
    if ohne or satz or not _verschrieben(soll, ist):
        if ganze and not ohne and not satz:  # Personen, Stück, Besuche: Was mehrfach vorkommt, zählt oft nur einmal
            return None
        zusatz = f"; ohne {' und '.join('„' + (_name(darueber[k]) or 'Zeile ' + str(k + 1)) + '“' for k in ohne)} geht die Summe auf" if ohne and len(ohne) == 1 else ""
        return None if ohne and not zusatz and not satz else Befund(f"Fällt auf in {ort}: {text}{zusatz}." + (f" In der Datei steht dazu: „{satz}“" if satz else ""), True, "tabelle", punkt, auffaellig=True)
    return Befund(f"Nachgerechnet in {ort}, passt nicht: {text}.", False, "tabelle", punkt)


_S_IST = re.compile(r"(?i)(?:lager)?bestand(?:\s+(?:ist|aktuell))?|ist(?:-?\s*bestand)?|aktuell(?:er\s+bestand)?|vorrat|vorhanden")
_S_MIN = re.compile(r"(?i)(?:mindest|melde|min(?:imal)?\.?-?\s*)bestand|minimum|mindestmenge|min\.?")
_S_SOLL = re.compile(r"(?i)(?:soll|ziel|höchst|maximal|max\.?-?\s*)-?bestand|soll|maximum|ziel|max\.?")


def _pruefe_bestand(name: str, t: _Tabelle, stil: _Stil) -> list[Befund]:
    """Artikel unter dem Mindestbestand und wie viele bis zum Sollbestand fehlen."""
    ist, mind, soll = (_spalte(t.kopf, m) for m in (_S_IST, _S_MIN, _S_SOLL))
    if ist is None or mind is None or not re.search(r"(?i)bestand|lager|vorrat|inventar|material", " ".join([*t.kopf, t.name])) or any((_zahl(c) or 0) < 0 for z in t.zeilen for c in z):  # „Messstelle, Ist, Min, Max“ ist ein Kühlprotokoll
        return []
    zeilen, punkte, genug = [], [], []
    for z in t.zeilen:
        if len(z) != len(t.kopf) or None in (i := _zahl(z[ist]), m := _zahl(z[mind])):
            continue
        if i >= m:
            genug.append(Punkt(z[0], tuple(x for c in z if (x := _zahl(c)) is not None) + (i - m,), _zahl(z[soll]) if soll is not None else m, i))
        else:
            s = _zahl(z[soll]) if soll is not None else None
            weitere = [c for k, c in enumerate(z[: min(ist, mind)]) if c][:3]
            punkte.append(Punkt(z[0], tuple(x for x in ((s - i) if s is not None else None, m - i, i, m, s) if x is not None), s if s is not None else m, i))
            zeilen.append(f"{', '.join(weitere)}: Bestand {stil.zahl(i)}, Mindestbestand {stil.zahl(m)}" + (f", bis zum Sollbestand {stil.zahl(s)} fehlen {stil.zahl(s - i)}" if s is not None and s > i else f", es fehlen {stil.zahl(m - i)}"))
    if not zeilen or len(zeilen) > 25:
        return []
    return [Befund(f"Unter dem Mindestbestand in „{name}“ ({len(zeilen)} von {len(t.zeilen)} Artikeln): " + "; ".join(zeilen) + ".", False, "bestand", tuple(punkte), gleich=tuple(genug))]


_S_BESTELLT = re.compile(r"(?i)bestellt(?:e\s+menge)?|bestellmenge|auftragsmenge")
_S_GELIEFERT = re.compile(r"(?i)geliefert(?:e\s+menge)?|liefermenge|erhalten|ausgeliefert")


def _pruefe_lieferung(name: str, text: str, tabellen: list[_Tabelle], stil: _Stil) -> list[Befund]:
    """Ein Lieferschein, der bestellte und gelieferte Menge selbst nebeneinander nennt."""
    paare: list[tuple[str, Decimal, Decimal]] = []
    for t in tabellen:
        s_name, b, g = (_spalte(t.kopf, m) for m in (_S_NAME, _S_BESTELLT, _S_GELIEFERT))
        if None in (s_name, b, g):
            continue
        for z in t.zeilen:
            if len(z) == len(t.kopf) and z[s_name] and None not in (x := _zahl(z[b]), y := _zahl(z[g])):
                paare.append((z[s_name], x, y))
    if not tabellen:
        kopf = False
        for z in _glatte_zeilen(text):
            if re.fullmatch(r"(?i)(?:pos\.?\s+)?(?:artikel|bezeichnung|ware|material)\w*\s+bestellt\s+geliefert", z):
                kopf = True
            elif kopf and (m := re.fullmatch(r"(\S.*?)\s+(\d{1,5})\s+(\d{1,5})", z)):
                paare.append((m[1], D(m[2]), D(m[3])))
            elif kopf and re.search(r"\d", z):
                kopf = False
    if len(paare) < 2:
        return []
    fehlt = [(n, b, g) for n, b, g in paare if g != b]
    gesagt = [v for n, b, g in fehlt for v in [_vermerk_zur_menge(n, abs(b - g), _vermerke(text, [_Posten(n)]))] if v]
    if not fehlt:
        return [Befund(f"Mengen in „{name}“: bei allen {len(paare)} Artikeln ist so viel geliefert wie bestellt.", True, "mengen", gleich=tuple(Punkt(n, (b,), b, g, ("bestellt", "geliefert")) for n, b, g in paare))]
    z = stil.zahl
    return [Befund(f"Mengen in „{name}“, Abweichungen: " + "; ".join(f"{n}: bestellt {z(b)}, geliefert {z(g)}, {'es fehlen ' + z(b - g) if b > g else z(g - b) + ' mehr'}" for n, b, g in fehlt) + "." + (f" Der Lieferschein sagt dazu: „{gesagt[0]}“" if gesagt else ""), len(gesagt) == len(fehlt), "mengen", tuple(Punkt(n, (abs(b - g), b, g), b, g, ("bestellt", "geliefert")) for n, b, g in fehlt), auffaellig=len(gesagt) == len(fehlt), gleich=tuple(Punkt(n, (b,), b, g, ("bestellt", "geliefert")) for n, b, g in paare if b == g))]


def _steuersatz(name: str, text: str, stil: _Stil) -> list[Befund]:
    """Ein Steuersatz, den es im Land des Belegs nicht (mehr) gibt: 7,7 % auf einer Schweizer Rechnung von 2026."""
    from . import angaben as A

    folge = _folge_des_belegs(text)
    saetze = {e.satz for e in folge[0] if e.art == "steuer" and e.satz} if folge else set()
    jahre = {int(j) for j in re.findall(r"\b\d{1,2}\.\s?(?:\d{1,2}\.|[A-Za-zä]+)\s?(20\d\d)\b", text)}
    if not saetze or not jahre or min(jahre) < 2024 or not re.search(_CUR, text, re.I):  # ohne Währung ist das Land offen
        return []
    laender = ["CH"] if stil.schweiz else ["DE", "AT"]
    gueltig = {_zahl(str(x).replace(".", ",")) for land in laender for x in (A.UMSATZSTEUER[land][1], *A.UMSATZSTEUER[land][2])}
    falsch = sorted(saetze - gueltig)
    if not falsch or None in gueltig:
        return []
    heute, folge_text = "; ".join(A.umsatzsteuer(land) for land in laender), ""
    es, lauf = _beste_folge(folge[0])
    stellen = [i for i, e in enumerate(es) if e.art == "steuer" and e.satz == falsch[0] and not e.darin]
    neu = min(gueltig, key=lambda x: abs(x - falsch[0]))
    if len(falsch) == 1 and len(stellen) == 1 and not lauf.fehler and lauf.rollen[stellen[0]] == "steuer":
        e = es[stellen[0]]
        steuer = _cent((e.basis if e.basis is not None else e.betrag * 100 / e.satz).quantize(D("0.01")) * neu / 100) if e.basis is not None else _cent(sum((x.betrag for x in es[: stellen[0]] if x.art in ("posten", "abzug")), D(0)) * neu / 100)
        weiter = [x for x in _neu_gerechnet(es, lauf, {stellen[0]: steuer}) or [] if x[0] != stellen[0]]
        folge_text = f" Mit {stil.zahl(neu)} % wären es {stil.geld(steuer)} statt {stil.geld(e.betrag)}." + _folgetext(es, weiter, stil, "Dann wäre")
    return [Befund(f"Fällt auf in „{name}“: {' und '.join(stil.zahl(x) for x in falsch)} % Umsatzsteuer gibt es dort nicht (mehr). {heute}.{folge_text}", True, "beleg", (Punkt("", (falsch[0],)),), auffaellig=True)]


_MONATE = ("januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember")
_TAG_MIT_DATUM = re.compile(r"(?i)\b(montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonnabend|sonntag|(?:mo|di|mi|do|fr|sa|so)(?=\.?\s*[,|]))\.?\s*[,|]?\s*(?:den\s+|dem\s+)?(\d{1,2})\.\s?(?:(\d{1,2})\.|(jänner|" + "|".join(_MONATE) + r"))\s?(\d{4})\b")


def _wochentage(name: str, text: str) -> list[Befund]:
    """„Montag, 15.12.2026“ gibt es nicht: Der Tag oder das Datum ist falsch, und wer danach geht, kommt vielleicht am falschen Tag."""
    funde = []
    for m in _TAG_MIT_DATUM.finditer(B.einheitlich(text)):
        try:
            tag = dt.date(int(m[5]), int(m[3]) if m[3] else 1 if m[4].lower() == "jänner" else _MONATE.index(m[4].lower()) + 1, int(m[2]))
        except ValueError:
            continue
        genannt = "samstag" if m[1].lower() == "sonnabend" else m[1].lower()
        richtig = T.WEEKDAYS[tag.weekday()]
        if not richtig.lower().startswith(genannt):
            funde.append(f"„{' '.join(m[0].replace('|', ' ').split())}“: Der {tag.strftime('%d.%m.%Y')} ist ein {richtig}")
    return [Befund(f"Tag und Datum in „{name}“ passen nicht zusammen: " + "; ".join(list(dict.fromkeys(funde))[:4]) + ". Welches von beiden stimmt, muss jemand klären.", False, "termin")] if funde else []


def pruefe(name: str, text: str, gelesen: str = "") -> list[Befund]:
    """Alles, was sich an einem Beleg oder einer Tabelle nachrechnen lässt. Ein Lesefehler führt zu keinem Befund, nie zu einem falschen. `gelesen` ist dieselbe Datei in der Form, die das Modell bekommt: Damit wird gerechnet,
    wenn die Lesung nach der Lage auf der Seite nichts ergibt."""
    if gelesen and gelesen != text:
        return pruefe(name, text) or pruefe(name, gelesen)
    try:
        stil, aus = _stil(text), []
        tabellen = _tabellen(text)
        gekuerzt = "[gekürzt" in text or "…gekürzt" in text or len(text.splitlines()) > MAX_ZEILEN
        for t in tabellen:
            folge = _mit_summen_daneben(text, _aus_tabelle(t)) if len(tabellen) == 1 else _aus_tabelle(t)
            if folge and any(e.art in ("summe", "steuer") for e in folge[0]) and any(e.art == "steuer" or _NETTO.fullmatch(e.wort) or e.art == "summe" and re.match(r"(?i)rechnungs|zahl|zu\s+zahlen|end|angebots|gesamtbetrag", e.wort) for e in folge[0]):
                aus += [] if gekuerzt else _beleg(name, text, *folge, stil)
            elif not gekuerzt or t is not tabellen[-1]:
                aus += _pruefe_tabelle(name, t, stil, _freitext(text))
            aus += _pruefe_bestand(name, t, stil)
        if not tabellen and not gekuerzt and (folge := _aus_zeilen(text)):
            aus += _beleg(name, text, *folge, stil)
        return aus + _von_blatt_zu_blatt(name, tabellen, stil) + _pruefe_lieferung(name, text, tabellen, stil) + _steuersatz(name, text, stil) + _wochentage(name, text)
    except (ArithmeticError, ValueError, LookupError, TypeError, StopIteration):
        return []


def _von_blatt_zu_blatt(name: str, tabellen: list[_Tabelle], stil: _Stil) -> list[Befund]:
    """Ein Kassenbuch mit einem Blatt je Monat: Der Endbestand des einen ist der Anfangsbestand des nächsten."""
    def wert(t: _Tabelle, muster: str) -> Decimal | None:
        da = [x for z in t.zeilen for k, c in enumerate(z) if c and re.search(muster, c) for x in [next((_wert(d) for d in reversed(z[k + 1:]) if d), None)] if x is not None]
        return da[0] if len(da) == 1 else None

    aus = []
    for t, u in zip(tabellen, tabellen[1:]):
        ende, anfang = wert(t, r"(?i)\b(?:end|schluss|kassen)bestand|\bneuer\s+saldo|\bendsaldo"), wert(u, r"(?i)\banfangsbestand|\bvortrag|\bübertrag|\balter\s+saldo|\banfangssaldo")
        if t.kopf == u.kopf and t.name and u.name and None not in (ende, anfang) and ende != anfang:
            schwer = _verschrieben(ende, anfang)
            aus.append(Befund(f"{'Nachgerechnet' if schwer else 'Fällt auf'} in „{name}“{', passt nicht' if schwer else ''}: Blatt {t.name} endet mit {stil.geld(ende)}, Blatt {u.name} beginnt mit {stil.geld(anfang)} (Unterschied {stil.geld(abs(ende - anfang))}).", not schwer, "tabelle", (Punkt("", (ende, anfang), ende, anfang),), auffaellig=not schwer))
    return aus


EINDEUTIG = (".xlsx", ".xlsm", ".csv", ".xml")  # Formate, in denen Spalten und Zellen feststehen


def schnellspur(befunde: list[Befund], namen: list[str]) -> list[Befund]:
    """Ein Urteil über zwei Belege nur, wenn beide in einem Format vorliegen, dessen Aufbau feststeht. In PDF und Word ist der Aufbau erschlossen: Dort stehen dieselben Zahlen als Hinweis da, bis der Beweisprüfer (Schritt 1.2) sie
    bestätigt. Vier der fünf Fehlalarme in den Erstläufen der blinden Proben waren solche Vergleiche."""
    if all(n.lower().endswith(EINDEUTIG) for n in namen):
        return befunde
    return [b if b.stimmt else replace(b, stimmt=True, auffaellig=True, text=b.text.replace(", Abweichungen:", ", Unterschiede:") + " Bitte am Beleg nachsehen.") for b in befunde]


def belegzahlen(text: str) -> frozenset[Decimal]:
    """Beträge und Mengen, die im Beleg stehen oder aus seinen Zeilen folgen: Summen einiger Posten („Zuschlag und Versand zusammen 14,90“), einer Spalte („Einnahmen 3'411.85“), einer Gruppe („17,75 Stunden in der Schule Findorff“).
    Nennt die Antwort eine davon, ist sie nicht erfunden."""
    try:
        aus = {x for m in re.finditer(rf"(?<![\w.,'/])[-–]?{_G}(?![\w']|[.,]\d)", B.einheitlich(text)) if (x := _zahl(m[0])) is not None}
        if folge := _folge_des_belegs(text):
            es = [e for e in folge[0] if e.art in ("posten", "abzug")]
            betraege = [e.betrag for e in es]
            groesse = range(2, len(betraege) + 1) if len(betraege) <= 10 else (2, 3, len(betraege)) if len(betraege) <= 40 else ()
            aus |= {sum(x, D(0)) for n in groesse for x in combinations(betraege, n)}
            abzuege = [e.betrag for e in es if e.betrag < 0]
            aus |= {sum(abzuege, D(0))} if abzuege else set()
        for t in _tabellen(text):
            daten, arten, zellen = _werte(t)
            for i in (i for i, h in enumerate(t.kopf) if not _KENNUNG.fullmatch(h)):
                werte = [(k, z[i].zahl) for k, z in enumerate(zellen) if z[i].zahl is not None]
                if len(werte) < 2 or len(werte) > 200:
                    continue
                aus |= {sum((x for _, x in werte), D(0)), sum((x for _, x in werte if x > 0), D(0)), sum((x for _, x in werte if x < 0), D(0))}
                for spalte in (j for j in range(len(t.kopf)) if arten.get(j) is None and j != i):
                    gruppen: dict[str, Decimal] = {}
                    for k, x in werte:
                        gruppen[daten[k][spalte]] = gruppen.get(daten[k][spalte], D(0)) + x
                    aus |= set(gruppen.values())
        return frozenset(abs(x) for x in aus if x)
    except (ArithmeticError, ValueError, LookupError, TypeError, StopIteration):
        return frozenset()


def belegsummen(text: str) -> tuple:
    """(Netto, Zwischensummen, Gesamtbetrag) eines Belegs, der Steuer ausweist und bei dem Netto plus Steuer den Gesamtbetrag ergibt; sonst leer. Eine Zahlung danach (Akonto, Restbetrag) macht den Zahlbetrag offen: leer."""
    try:
        if not (folge := _folge_des_belegs(text)):
            return ()
        es, lauf = _beste_folge(folge[0])
        steuer = [i for i, e in enumerate(es) if e.art == "steuer" and not e.darin]
        summen = [(i, e.betrag) for i, e in enumerate(es) if e.art == "summe"]
        davor, danach = [x for i, x in summen if steuer and i < steuer[0]], [x for i, x in summen if steuer and i > steuer[-1]]
        if len(danach) != 1 or any(e.art == "abzug" for e in es[steuer[-1]:]) or not (davor or es):
            return ()
        netto = davor[-1] if davor else sum((e.betrag for e in es[: steuer[0]] if e.art in ("posten", "abzug")), D(0))
        if abs(netto + sum((es[i].betrag for i in steuer), D(0)) - danach[0]) > D("0.0601"):
            return ()
        return ((netto, tuple(davor[:-1]), danach[0]),)
    except (ArithmeticError, ValueError, LookupError, TypeError, StopIteration):
        return ()


def merke(befunde: list[Befund], formen: list[str]) -> None:
    """Was die Prüfung der Antwort in diesem Zug über die gelesenen Belege weiß."""
    AKTUELL.set(tuple(befunde))
    folgen = [f[0] for t in formen if (f := _sicher(_folge_des_belegs, t))]
    BELEGPOSTEN.set(tuple((e.posten, next((x.betrag for x in reversed(es) if x.art == "summe"), None)) for es in folgen for e in es if e.posten is not None and e.posten.menge is not None)[:40])
    BELEGSUMMEN.set(tuple(x for t in formen for x in belegsummen(t)))
    gerechnet = {x for b in befunde for m in re.finditer(rf"(?<![\w.,']){_G}(?![\w']|[.,]\d)", b.text) if (x := _zahl(m[0])) is not None}
    ohne_steuer = [t for t in formen if not belegsummen(t)]  # mit Steuer stehen die berichtigten Beträge schon im Befund; der Unterschied allein vom Bruttobetrag abgezogen wäre falsch
    gedruckt = {x for t in ohne_steuer for z in _glatte_zeilen(t) if (m := _AM_ENDE.fullmatch(z)) and re.search(r"(?i)summe|gesamt|total|betrag", m["name"]) and (x := _betrag(m["b"])) is not None}
    gedruckt |= {x for t in ohne_steuer for tab in _sicher(_tabellen, t) or [] for z in tab.zeilen if len(voll := [c for c in z if c]) == 2 or voll and _SUMME.fullmatch(voll[0]) for c in voll if (x := _betrag(c)) is not None}
    unterschiede = {p.ist - p.soll for b in befunde if b.thema in ("beleg", "tabelle") for p in b.punkte if p.soll is not None and p.ist is not None}
    berichtigt = {g - d for g in gedruckt for d in unterschiede}  # „Statt 101,60 Euro bleiben 91,70“: die gedruckte Summe ohne den gefundenen Fehler
    BELEGZAHLEN.set(frozenset().union(*(belegzahlen(t) for t in formen), gerechnet, {x for x in berichtigt if x > 0}))


def _sicher(rechne, text: str):
    try:
        return rechne(text)
    except (ArithmeticError, ValueError, LookupError, TypeError, StopIteration):
        return None


# ---------------------------------------------------------------- zwei Belege
_SORTEN = {"Bestellung": r"bestell(?:ung|schein|liste|nummer)", "Auftrag": r"(?:auftrag(?:sbestätigung|snummer)?|(?:buchungs|bestell|reservierungs)?bestätigung)", "Angebot": r"angebot(?:snummer)?|offerte|kostenvoranschlag", "Preisliste": r"(?:\w*preis(?:liste|blatt)|preise)", "Lieferschein": r"lieferschein(?:nummer)?", "Rechnung": r"(?:(?:schluss|teil|abschlags|gruppen|sammel|monats|e-)?rechnung(?:snummer)?|faktura|honorarnote)",
           "Stundenzettel": r"(?:stunden(?:zettel|liste|nachweis|blatt)?|(?:zeit|ausbildungs|unterrichts|leistungs|fahrten|arbeits)?nachweis|fahrten(?:liste|buch)|rapport)"}
_SOLL = ("Bestellung", "Auftrag", "Angebot", "Preisliste")
_RANG = ("Rechnung", "Lieferschein", "Stundenzettel", "Auftrag", "Bestellung", "Angebot", "Preisliste")  # steht mehreres im Kopf, ist es der Beleg, der im Ablauf später kommt: Eine Rechnung nennt die Bestellung, nie umgekehrt


@dataclass
class _Liste:
    datei: str
    sorte: str
    posten: list[_Posten]
    text: str  # der ganze Beleg, geglättet: Was darin vorkommt, „fehlt“ nicht
    ganz: bool  # nicht gekürzt
    pauschal: list[_Posten] = field(default_factory=list)  # Posten nur mit Betrag: Anfahrt, Zustellung
    vermerke: list[str] = field(default_factory=list)  # „2 gebrochen, nur 48 angenommen“: ändert die Menge, steht aber in keiner Spalte
    preis_mit_steuer: bool = False
    teil: bool = False  # eine Teil- oder Abschlagsrechnung: Was darauf fehlt, kommt später
    folge: tuple[list[_Eintrag], bool] | None = None  # alle Beträge des Belegs der Reihe nach
    saetze: list[str] = field(default_factory=list)  # was der Beleg neben den Posten in Worten sagt


_GEBINDE = re.compile(r"(?i)\w*er-?pack\w*|\bim\s+(?:karton|pack|bund|gebinde)\w*|\bgebinde|\bje\s+(?:karton|pack\w*|kiste)\b|\b\d+\s*(?:stück|stk|st|flaschen|rollen)\.?\s+(?:je|pro|im)\b")
_VERMERK = re.compile(r"(?i)beschädigt|beschaedigt|gebrochen|zerbrochen|bruch\b|defekt|kaputt|\bfehl(?:t|en|te|ten|end\w*|menge\w*)\b|\bzurück|retour|\bnicht\s+(?:angenommen|geliefert|vorhanden|lieferbar|enthalten)|nachliefer|nachgeliefert|storn|"
                      r"teilliefer|\brest\b|\bnur\s+\d|\bstatt\b|angenommen|abweich|ausverkauft|vergriffen|rückstand")


def _sorte(name: str, text: str) -> str:
    """Bestellung, Lieferschein, Rechnung …: das Wort, mit dem eine der ersten Zeilen beginnt, auch hinter dem Namen der Firma („Deko Ammerland - Lieferschein 118“), dann der Name des Blatts oder der Datei. „Ihre Bestellung
    vom …“ auf einem Lieferschein zählt nicht."""
    da = set()
    for z in _glatte_zeilen(text)[:12]:
        blatt = re.fullmatch(r"\[([^\]]+)\]", z)
        if z.startswith("|"):
            break
        for s, m in _SORTEN.items():
            if re.match(rf"(?i)\W*(?:\d{{1,2}}\.\s+)?{m}(?![a-zäöüß])(?!\s+(?:an|zu|und)\b)", blatt[1] if blatt else z) or not blatt and re.search(rf"(?i)\s[-–|,]\s{m}(?![a-zäöüß])(?=\s*(?:nr\.?|nummer)?\s*[\w/-]*\d|\s*$)", z):
                if not (s == "Preisliste" and not blatt and not re.match(r"(?i)\W*(?:\w*preis(?:liste|blatt)|preise\s+(?:für|ab|gültig|netto|\d))", z)):
                    da.add(s)
    if da:
        return min(da, key=_RANG.index)
    datei = name.replace("_", " ").replace("-", " ")
    da = [s for s, m in _SORTEN.items() if re.search(rf"(?i)(?<![a-zäöüß]){m}(?![a-zäöüß])", datei)]
    return da[0] if len(da) == 1 else ""


def _vermerke(text: str, posten: list[_Posten]) -> list[str]:
    """Zeilen, die zu einem der Artikel etwas über Schaden, Rückgabe oder Nachlieferung sagen; der übliche Fußtext („Reklamationen innerhalb von 8 Tagen“) nennt keinen."""
    aus = []
    for z in _glatte_zeilen(text):
        w = worte(z)
        if _VERMERK.search(z) and not re.fullmatch(r"\[.*\]", z) and any(_kernworte(p.name) & w for p in posten) and not any(_MENGE_VORN.fullmatch(z) or _MENGE_HINTEN.fullmatch(z) or (p.betrag is not None and z.endswith(str(p.betrag))) for p in posten[:1]):
            if not (z.count("|") and not re.search(r"(?i)bemerkung|vermerk|hinweis|notiz|" + _VERMERK.pattern.removeprefix("(?i)"), z)):
                aus.append(z.strip("| ")[:160])
    return aus[:3]


def _liste(name: str, text: str) -> _Liste | None:
    """Die Artikel eines Belegs mit Menge oder Preis, aus allen Tabellen oder Zeilen."""
    sorte, glatt = _sorte(name, text), " ".join(_glatte_zeilen(text))
    ganz = "[gekürzt" not in text and len(text.splitlines()) <= MAX_ZEILEN
    posten, steuer, teil = [], False, bool(re.search(r"(?i)\b(?:teil|abschlags)rechnung|teillieferung", " ".join(_glatte_zeilen(text)[:12])))
    for t in _tabellen(text):
        r = _rollen(t)
        s_name, s_menge, s_preis, s_einheit, s_betrag = r.name, r.menge, r.preis, r.einheit, r.betrag
        if s_name is None or (s_menge is None and s_preis is None):
            continue
        steuer = steuer or s_preis is not None and bool(re.search(r"(?i)inkl|brutto|mit\s+(?:mwst|ust|steuer)", t.kopf[s_preis]))
        je = re.search(r"(?i)\b(?:je|pro|per)\s+(\d+|[a-zäöüß]+)", t.kopf[s_preis]) if s_preis is not None else None
        im_kopf = m[1].strip(".") if s_menge is not None and (m := re.search(rf"\(\s*(?:in\s+)?({_EINHEITEN})\s*\)", t.kopf[s_menge], re.I)) else ""  # „Menge (Karton)“
        for z in t.zeilen:
            if len(z) != len(t.kopf) or not z[s_name] or _SUMMENWORT.fullmatch(z[s_name]) or _STEUER.fullmatch(z[s_name]):
                continue
            mm = re.fullmatch(rf"({_Z})\s*([A-Za-zÄÖÜäöüß²³.]*)", z[s_menge]) if s_menge is not None else None
            preis = _zahl(z[s_preis]) if s_preis is not None else None
            if mm is None and preis is None:
                continue
            einheit = (z[s_einheit] if s_einheit is not None else mm[2] if mm else "").strip(".") or im_kopf
            posten.append(_Posten(z[s_name], _zahl(z[s_betrag]) if s_betrag is not None else None, _zahl(mm[1]) if mm else None, preis, einheit, vergleichbar=not (je and je[1].isdigit() and je[1] != "1")))
    if posten:
        return _Liste(name, sorte, posten, glatt, ganz, vermerke=_vermerke(text, posten), preis_mit_steuer=steuer, teil=teil)
    folge = _aus_zeilen(text)
    if folge and (mit := [e.posten for e in folge[0] if e.art == "posten" and e.posten is not None and e.posten.menge is not None]):
        return _Liste(name, sorte, mit, glatt, ganz, [_Posten(e.wort, e.betrag) for e in folge[0] if e.art == "posten" and e.posten is None], _vermerke(text, mit), any(e.darin for e in folge[0]) or not any(e.art == "steuer" for e in folge[0]), teil)
    spalte = False
    mit_einheit = sum(bool(_MENGE_VORN.fullmatch(z)) for z in _glatte_zeilen(text)) >= 1
    for z in _glatte_zeilen(text):
        if re.fullmatch(r"(?i)(?:pos\.?\s+)?(?:artikel|bezeichnung|ware|material)\w*\s+(?:menge|anzahl|stück)(?:\s+einheit)?", z):
            spalte = True
            continue
        if m := _MENGE_VORN.fullmatch(z) or _MENGE_HINTEN.fullmatch(z) or (_MENGE_OHNE.fullmatch(z) if spalte else None) or (_NAMENLOS.fullmatch(z) if mit_einheit else None):
            if ":" not in m["name"] and not re.search(r"\d{1,2}\.\d{1,2}\.\d{2,4}", z) and not ((g := re.search(rf"\d\s*({_EINHEITEN})$", m["name"])) and _gleiche_einheit(g[1], m.groupdict().get("e") or "")):  # „80 Stk 20 Stk“: geliefert und Rückstand
                posten.append(_Posten(m["name"].strip(" .,;-"), None, _zahl(m["m"]), None, (m.groupdict().get("e") or "").strip(".")))
    return _Liste(name, sorte, posten, glatt, ganz, vermerke=_vermerke(text, posten), teil=teil) if len(posten) >= 2 else None


_FUELL = {"der", "die", "das", "und", "für", "in", "aus", "ca", "inkl", "à", "je"}


def worte(name: str) -> frozenset[str]:
    """Die Wörter und Zahlen eines Textes ohne Endungen; „4m“ und „4 m“ sind gleich. Eine Einheit fällt nur direkt hinter einer Zahl weg: „Gr. M“ und „Gr. L“ bleiben verschieden."""
    s = re.sub(rf"(?i)\s*\(\s*(?:{_EINHEITEN})\s*\)|,\s*(?:{_EINHEITEN})\s*$", " ", name.casefold())  # „Kopierpapier A4 (Karton)“, „Schrauben 5x50, Pack“: das Gebinde gehört nicht zum Namen
    s = re.sub(rf"(?i)(\d(?:[\d.,]*\d)?)\s*(?:{_EINHEITEN})(?![a-zäöüß])", r"\1 ", s)
    return frozenset(re.sub(r"(?<=[a-zäöüß]{4})(?:en|n|(?<!s)s|e)$", "", w) for w in re.findall(r"[a-zäöüß]+|\d+(?:[.,]\d+)?", s) if w not in _FUELL)


def _kernworte(name: str) -> frozenset[str]:
    """Die Wörter, an denen man den Artikel erkennt: ohne Maße, Größen und reine Einheitenwörter."""
    return frozenset(w for w in worte(name) if len(w) > 3 and not w[0].isdigit() and not re.fullmatch(_EINHEITEN, w, re.I))


def nennt(worte_im_text: frozenset[str], name: str) -> bool:
    """Kommt der Artikel oder die Zeile im Text vor? Mehr als die Hälfte der Wörter genügt; Maße im Namen zählen nicht („Flächenreiniger 5 l“)."""
    w = {x for x in worte(name) if not x[0].isdigit() and len(x) > 1}
    return bool(w) and len(w & worte_im_text) * 2 > len(w)


def _paare(a: list[_Posten], b: list[_Posten]) -> tuple[list[tuple[_Posten, _Posten]], list[_Posten], list[_Posten]] | None:
    """Gleiche Artikel: dieselben Wörter und Zahlen. None, wenn eine Bezeichnung in einem Beleg doppelt steht."""
    wa, wb = [worte(p.name) for p in a], [worte(p.name) for p in b]
    if len(set(wa)) < len(wa) or len(set(wb)) < len(wb) or frozenset() in wa or frozenset() in wb:
        return None
    paare = [(p, b[wb.index(w)]) for p, w in zip(a, wa) if w in wb]
    nur_a, nur_b = [p for p, w in zip(a, wa) if w not in wb], [p for p, w in zip(b, wb) if w not in wa]
    for eins, viele, tausch in ((nur_a, nur_b, False), (nur_b, nur_a, True)):  # „Teelichter weiß“ 9 gegen „Charge A“ 5 und „Charge B“ 4: zusammen dieselbe Ware
        for p in list(eins):
            teile = [q for q in viele if worte(p.name) < worte(q.name)]
            if len(teile) > 1 and p.menge is not None and sum((q.menge or D(0) for q in teile), D(0)) == p.menge:
                paare.append((p, p) if not tausch else (replace(p), p))
                eins.remove(p)
                for q in teile:
                    viele.remove(q)
    return paare, nur_a, nur_b


def _vielleicht_gleich(nur_a: list[_Posten], nur_b: list[_Posten]) -> list[tuple[_Posten, _Posten]]:
    """„Brückenglied Zirkon“ und „Brückenglied Zirkon Zahn 45“: Ein einziger Artikel enthält den anderen ganz. Das kann derselbe sein oder nicht („Riesling“, „Riesling Auslese“): ein Hinweis, kein Urteil."""
    aus = []
    for p in nur_a:
        nah = [q for q in nur_b if worte(p.name) < worte(q.name) or worte(q.name) < worte(p.name)]
        if len(nah) == 1 and _kernworte(p.name) & _kernworte(nah[0].name):
            aus.append((p, nah[0]))
    return aus


def _kommt_vor(p: _Posten, x: _Liste) -> bool:
    """Steht im anderen Beleg irgendwo ein kennzeichnendes Wort dieses Artikels? Dann ist er vielleicht nur anders geschrieben."""
    kern = _kernworte(p.name) or worte(p.name)
    da = worte(x.text)
    return any(w in da or len(w) > 5 and any(w in v or len(v) > 5 and v in w for v in da) for w in kern)


def _rolle(x: _Liste) -> str:
    return f"{x.sorte} „{x.datei}“" if x.sorte else f"„{x.datei}“"


def _gleiche_einheit(a: str, b: str) -> bool:
    stamm = lambda e: {"stück": "st", "stck": "st", "stk": "st", "std": "h", "stunde": "h", "stunden": "h", "liter": "l", "qm": "m²", "m2": "m²", "lfm": "m", "lfdm": "m", "packung": "pack", "packungen": "pack", "packs": "pack", "pkg": "pack", "pck": "pack", "säcke": "sack", "sätze": "satz", "blöcke": "block"}.get(  # noqa: E731
        e.casefold().strip("."), re.sub(r"(?<=[a-zäöü]{3})(?:en|n|s|e)$", "", e.casefold().strip(".")))
    return stamm(a) == stamm(b) or stamm(stamm(a)) == stamm(stamm(b))


def _laut_vermerk(p: _Posten, vermerke: list[str]) -> Decimal | None:
    """Die Menge, die nach den Vermerken des Lieferscheins wirklich blieb: „2 Dielen gebrochen“, „angenommen: 48 Dielen“. Nur, wenn jeder Vermerk zu diesem Artikel dieselbe ergibt."""
    mengen = set()
    for v in vermerke:
        if not _kernworte(p.name) & worte(v):
            continue
        if re.search(r"(?i)\bin\s+ordnung\b|unbeschädigt|unversehrt|\baußen\b|\bumkarton|\bverpackung\b|\btrotzdem\b|\bdennoch\b", v):  # „2 Karton außen beschädigt, Inhalt in Ordnung“
            return None
        zahlen = [x for m in re.finditer(rf"(?<![\w.,]){_Z}(?![\d%]|[.,]\d)", v.replace(p.name, " ")) if (x := _zahl(m[0])) is not None]
        if len(zahlen) != 1 or p.menge is None or zahlen[0] >= p.menge or "|" in v:
            return None
        mengen.add(zahlen[0] if re.search(r"(?i)angenommen|erhalten|übernommen|\bnur\b", v) else p.menge - zahlen[0])
    return mengen.pop() if len(mengen) == 1 else None


def _vermerk_zur_menge(name: str, menge: Decimal, vermerke: list[str]) -> str:
    """Der Vermerk, der genau diese Fehlmenge nennt („6 Kasten Cola nicht am Lager, Rest folgt am 19.05.“): Dann ist sie bekannt und kein Versehen."""
    return next((v for v in vermerke if _kernworte(name) & worte(v) and menge in _andere_zahlen(v)), "")


_LEISTUNG = re.compile(r"(?i)fracht|versand|porto|liefer|zustell|anfahrt|fahrt|verpackung|montage|einbau|arbeits|lohn|service|gebühr|pauschal|entsorg|beratung|maut|zuschlag|pfand")
_TAT = {"Bestellung": "bestellt", "Auftrag": "beauftragt", "Angebot": "angeboten", "Lieferschein": "geliefert", "Rechnung": "berechnet"}


def _vergleiche_mengen(a: _Liste, b: _Liste, stil: _Stil) -> list[Befund]:
    mit = [[p for p in x.posten if p.menge is not None] for x in (a, b)]
    if "Preisliste" in (a.sorte, b.sorte) or not all(mit) or (p := _paare(*mit)) is None:  # in einer Preisliste ist die Menge die Preiseinheit oder eine Mindestabnahme
        return []
    paare, nur_a, nur_b = p
    if not paare or len(paare) * 2 < min(len(mit[0]), len(mit[1])):  # zwei Belege über Verschiedenes
        return []
    if any(pa.einheit and pb.einheit and not _gleiche_einheit(pa.einheit, pb.einheit) for pa, pb in paare):
        return []
    gleichartig = a.sorte == b.sorte or not a.sorte or not b.sorte  # zwei Rechnungen: Keine sagt, was die andere sein soll
    lieferung = a.sorte in ("Bestellung", "Auftrag") and b.sorte == "Lieferschein"  # nur hier „fehlt“ etwas; aus einem Angebot muss niemand alles bestellen
    ta, tb = (f"in „{x.datei}“" for x in (a, b)) if gleichartig else (_TAT.get(x.sorte, f"in „{x.datei}“") for x in (a, b))
    z, mangel, gleich, offen, punkte, passt = stil.zahl, [], [], [], [], []
    for pa, pb in paare:
        e = f" {pa.einheit or pb.einheit}" if pa.einheit or pb.einheit else ""
        if pa.menge == pb.menge:
            gleich.append(pa.name)
            chargen = tuple(q.menge for x in mit for q in x if q.menge is not None and worte(pa.name) < worte(q.name))
            passt.append(Punkt(pa.name, (pa.menge, *chargen), pa.menge, pb.menge, (ta, tb)))
            continue
        gross, klein = max(pa.menge, pb.menge), min(pa.menge, pb.menge)
        if (not pa.einheit or not pb.einheit) and klein and gross % klein == 0 and any(_GEBINDE.search(v) and any(w in v.lower() for w in _kernworte(pa.name)) or _GEBINDE.search(v) and any(k in w for w in _kernworte(pa.name) for k in _kernworte(v)) for x in (a, b) for v in x.saetze):  # „2“ und „Handschuhe im Zehnerpack“ gegen 20 Stück
            offen.append(f"{pa.name} ({ta} {z(pa.menge)}, {tb} {z(pb.menge)})")
            continue
        punkte.append(Punkt(pa.name, (abs(pa.menge - pb.menge), pa.menge, pb.menge), pa.menge, pb.menge, (ta, tb)))
        unterschied = f"es fehlen {z(pa.menge - pb.menge)}" if lieferung and pb.menge < pa.menge else f"das sind {z(abs(pb.menge - pa.menge))} {'mehr' if pb.menge > pa.menge else 'weniger'}" if not gleichartig else f"Unterschied {z(abs(pa.menge - pb.menge))}"
        if pa.preis is not None and pa.preis == pb.preis and pa.vergleichbar and pb.vergleichbar:  # zwei Rechnungen: was die andere Menge ausmacht
            unterschied += f", bei {stil.geld(pa.preis)} je Einheit sind das {stil.geld(abs(pa.menge - pb.menge) * pa.preis)}"
        mangel.append(f"{pa.name}: {ta} {z(pa.menge)}{e}, {tb} {z(pb.menge)}, {unterschied}")
    for x, y, tat, liste in ((a, b, ta, nur_a), (b, a, tb, nur_b)):
        for q in liste:
            if y.teil:
                continue
            if "Lieferschein" in (a.sorte, b.sorte) and x.sorte == "Rechnung" and (_LEISTUNG.search(q.name) or re.fullmatch(r"(?i)std|stunden?|h|km|pauschale?", q.einheit)):  # Fracht und Montage stehen auf keinem Lieferschein
                continue
            if not y.ganz or nur_a and nur_b or _kommt_vor(q, y):  # bleibt auf beiden Seiten etwas übrig, ist es vielleicht derselbe Artikel unter zwei Namen
                offen.append(f"{q.name} ({tat} {z(q.menge)})")
                continue
            punkte.append(Punkt(q.name, (q.menge, D(0)), q.menge if x is a else D(0), D(0) if x is a else q.menge, (ta, tb)))
            wert = f" zu {stil.geld(q.preis)}" if q.preis is not None and x.sorte == "Rechnung" else ""
            mangel.append(f"{q.name}: {tat} {z(q.menge)}{' ' + q.einheit if q.einheit else ''}{wert}, steht nicht in {_rolle(y)}" + (f", es fehlen {z(q.menge)}" if lieferung and x is a else ""))
    kosten, folge = [], ""
    if (r := next((x for x in (a, b) if x.sorte == "Rechnung"), None)) is not None and not gleichartig:
        for pa, pb in paare:
            berechnet, sonst = (pa, pb) if r is a else (pb, pa)
            wirklich = _laut_vermerk(sonst, (b if r is a else a).vermerke)
            wirklich = sonst.menge if wirklich is None else wirklich
            if berechnet.preis is not None and berechnet.vergleichbar and wirklich < berechnet.menge:
                zuviel = berechnet.menge - wirklich
                kosten.append(f"{berechnet.name}: berechnet {z(berechnet.menge)}, " + (f"nach dem Vermerk erhalten {z(wirklich)}" if wirklich != sonst.menge else f"{ta if r is b else tb} {z(wirklich)}") + f", das sind {z(zuviel)} zu viel berechnet, bei {stil.geld(berechnet.preis)} je Einheit {stil.geld(zuviel * berechnet.preis)} netto")
                folge = _mit_anderer_menge(r.folge, berechnet, wirklich, stil, "Nur mit der gelieferten Menge wäre") if r.folge is not None and len(kosten) == 1 else ""
                if wirklich != sonst.menge:
                    punkte.append(Punkt(berechnet.name, (zuviel, wirklich, berechnet.menge)))
        nur_berechnet = [q for q in (nur_a if r is a else nur_b) if any(p.name == q.name for p in punkte)]
        if len(nur_berechnet) == 1 and not kosten and r.folge is not None:
            folge = _mit_anderer_menge(r.folge, nur_berechnet[0], D(0), stil, f"Ohne „{nur_berechnet[0].name}“ wäre")
    if a.sorte in ("Angebot", "Auftrag", "Bestellung") and b.sorte == "Rechnung" and a.ganz:  # „Zustellpauschale 65,00“ steht nur auf der Rechnung
        mangel += [f"{p.name}: berechnet {stil.geld(p.betrag)}, steht nicht in {_rolle(a)}" for p in b.pauschal if p.betrag > 0 and not _kommt_vor(p, a) and p.betrag not in _andere_zahlen(a.text) and any(x.betrag is not None for x in a.posten)]
    kopf = f"Mengen verglichen, {_rolle(a)} gegen {_rolle(b)}"
    zusatz = (f" {'; '.join(kosten)}." if kosten else "") + folge + "".join(f" Vermerk in „{x.datei}“: {'; '.join(f'„{v}“' for v in x.vermerke)}" + ("." if any("nach dem Vermerk" in k for k in kosten) else ", hier nicht eingerechnet.") for x in (a, b) if x.vermerke)
    zusatz += f" Nicht sicher zuzuordnen, bitte ansehen: {', '.join(offen)}." if offen else ""
    vermerk = bool(a.vermerke or b.vermerke)
    if not mangel:
        return [Befund(f"{kopf}: {'Die gedruckten Mengen der ' + str(len(gleich)) + ' Artikel sind gleich' if not offen else 'Gleich sind ' + ', '.join(gleich)}.{zusatz}", not any("nach dem Vermerk" in k for k in kosten), "mengen", tuple(punkte), tuple(x.partition(" (")[0] for x in offen), auffaellig=vermerk and not any("nach dem Vermerk" in k for k in kosten), gleich=tuple(passt))]
    if lieferung and punkte and all(p.soll is not None and p.ist is not None and p.ist < p.soll and _vermerk_zur_menge(p.name, p.soll - p.ist, b.vermerke) for p in punkte):  # der Lieferschein kündigt den Rest selbst an
        return [Befund(f"{kopf}, Teillieferung: " + "; ".join(mangel) + "." + (f" Gleich: {', '.join(gleich)}." if gleich else "") + zusatz.replace(", hier nicht eingerechnet", ""), True, "mengen", tuple(punkte), tuple(x.partition(" (")[0] for x in offen), auffaellig=True, gleich=tuple(passt))]
    return [Befund(f"{kopf}, {'Unterschiede' if gleichartig else 'Abweichungen'}: " + "; ".join(mangel) + "." + (f" Gleich: {', '.join(gleich)}." if gleich else "") + zusatz, gleichartig and not vermerk or a.sorte == "Angebot" and b.sorte in ("Bestellung", "Auftrag"), "mengen", tuple(punkte), tuple(x.partition(" (")[0] for x in offen), gleich=tuple(passt))]


def _vergleiche_preise(a: _Liste, b: _Liste, stil: _Stil) -> list[Befund]:
    """Einzelpreise desselben Artikels; mit der Menge der Rechnung, was der Unterschied ausmacht. Unterscheiden sich alle um denselben Faktor oder um die Steuer, ist nur die Grundlage eine andere."""
    mit = [[p for p in x.posten if p.preis is not None] for x in (a, b)]
    if not all(mit) or (p := _paare(*mit)) is None or not p[0] or not any(x.preis == y.preis for x, y in p[0]) and a.preis_mit_steuer != b.preis_mit_steuer and any(x.preis_mit_steuer and x.sorte != "Preisliste" or "inkl" in x.text.casefold() for x in (a, b)):
        return []
    unsicher = [(pa, pb) for pa, pb in _vielleicht_gleich(p[1], p[2]) if pa.preis != pb.preis]
    vielleicht = [Befund(f"Fällt auf beim Vergleich, {_rolle(a)} gegen {_rolle(b)}: " + "; ".join(f"„{pa.name}“ {stil.geld(pa.preis)}, „{pb.name}“ {stil.geld(pb.preis)}" for pa, pb in unsicher[:4]) + ". Ob das derselbe Artikel ist, muss jemand entscheiden.", True, "preise",
                         tuple(Punkt(pa.name, (pa.preis, pb.preis)) for pa, pb in unsicher[:4]), auffaellig=True)] if unsicher and not (a.sorte == b.sorte) else []
    paare = [(pa, pb) for pa, pb in p[0] if pa.vergleichbar and pb.vergleichbar and (not pa.einheit or not pb.einheit or _gleiche_einheit(pa.einheit, pb.einheit))]
    anders = [(pa, pb) for pa, pb in paare if pa.preis != pb.preis]
    if not paare or any(0 in (pa.preis, pb.preis) for pa, pb in anders):
        return []
    knapp = lambda x, y: abs(x - y) <= D("0.0051")  # noqa: E731  0,62 mal 1,13 ist nicht 0,69
    if any(knapp(pa.preis * f, pb.preis) or knapp(pb.preis * f, pa.preis) for pa, pb in anders for f in _FAKTOREN if f in (D("1.19"), D("1.07"), D("1.20"), D("1.13"), D("1.081"), D("1.026")) or f == f.to_integral_value()):
        return []
    mangel, punkte = [], []
    for pa, pb in anders:
        punkte.append(Punkt(pa.name, (abs(pa.preis - pb.preis), pa.preis, pb.preis), pa.preis, pb.preis, (_TAT.get(a.sorte, ""), _TAT.get(b.sorte, ""))))
        menge = pb.menge if pb.menge is not None else pa.menge
        mangel.append(f"{pa.name}: {_rolle(a)} {stil.geld(pa.preis)}, {_rolle(b)} {stil.geld(pb.preis)}, Unterschied {stil.geld(abs(pa.preis - pb.preis))} je Einheit" + (f", bei {stil.zahl(menge)} sind das {stil.geld(menge * abs(pa.preis - pb.preis))}" if menge is not None else ""))
    if not mangel:
        return vielleicht + [Befund(f"Einzelpreise verglichen, {_rolle(a)} gegen {_rolle(b)}: alle {len(paare)} gemeinsamen Artikel gleich.", True, "preise", gleich=tuple(Punkt(x.name, (x.preis,), x.preis, x.preis) for x, _ in paare))]
    gleichartig = a.sorte == b.sorte or not a.sorte or not b.sorte
    folge = ""
    if b.sorte == "Rechnung" and not gleichartig and b.folge is not None and b.folge[1]:
        es, lauf = _beste_folge(b.folge[0])
        ersatz = {i: _cent(pb.menge * pa.preis) for pa, pb in anders for i, e in enumerate(es) if e.posten is pb and pb.genau}
        if not lauf.fehler and len(ersatz) == len(anders):
            folge = _folgetext(es, _neu_gerechnet(es, lauf, ersatz), stil, f"Mit den Preisen aus {_rolle(a)} wäre")
    return vielleicht + [Befund(f"Einzelpreise verglichen, {_rolle(a)} gegen {_rolle(b)}, {'Unterschiede' if gleichartig else 'Abweichungen'}: " + "; ".join(mangel) + "." + folge, gleichartig, "preise", tuple(punkte), gleich=tuple(Punkt(x.name, (x.preis,), x.preis, x.preis) for x, y in paare if x.preis == y.preis))] if len(mangel) <= 12 else []


def _vergleiche_gesamt(a: tuple[str, str], b: tuple[str, str], stil: _Stil) -> list[Befund]:
    """Zwei Belege mit Preisen: der Unterschied ihrer Gesamtbeträge, wenn in beiden Netto und Steuer genau den Gesamtbetrag ergeben."""
    betraege = []
    for _, text in (a, b):
        if m := re.search(rf"(?i)\bnetto\s+({_G})\s*{_CUR}?,\s*umsatzsteuer\s+({_G})\s*{_CUR}?,\s*brutto\s+({_G})", B.einheitlich(text)):
            n, s, g = (_zahl(m[k]) for k in (1, 2, 3))
        else:
            folge = _folge_des_belegs(text)
            es, lauf = _beste_folge(folge[0]) if folge and folge[1] else ([], None)
            if lauf is None or lauf.fehler or [r for r in lauf.rollen if r.startswith("steuer")] != ["steuer"] or lauf.rollen[-1] != "gesamt":
                return []
            g, s = es[-1].betrag, next(e.betrag for e, r in zip(es, lauf.rollen) if r == "steuer")
            n = g - s
        if None in (n, s, g) or abs(n + s - g) > D("0.0601"):
            return []
        betraege.append((n, g))
    (na, ga), (nb, gb) = betraege
    g = stil.geld
    return [Befund(f"Gesamtbeträge verglichen: „{a[0]}“ netto {g(na)}, brutto {g(ga)}; „{b[0]}“ netto {g(nb)}, brutto {g(gb)}; Unterschied netto {g(abs(na - nb))}, brutto {g(abs(ga - gb))}.", True, "gesamt")]


_S_LISTE = {"Stunden": re.compile(r"(?i)(?!.*(?:preis|satz|lohn|betrag|je\b|€|eur|chf)).*\b(?:stunden|std\.?|arbeitszeit|zeit\s*\(h\)|dauer\s*\((?:h|std\.?)\))(?:\W.*|$)|h"),
            "Kilometer": re.compile(r"(?i)(?!.*(?:stand|beginn|start|ende|ziel|anfang|alt|neu|satz|je\b|€|eur|chf)).*\b(?:km|kilometer|gefahrene?\w*|strecke)\b.*"),
            "Einheiten": re.compile(r"(?i)(?!.*(?:preis|satz|betrag|je\b|€|eur|chf)).*\b(?:einheiten|lektionen|unterrichtseinheiten)\b.*")}
_EINHEIT_DER_LISTE = {"Stunden": r"(?i)std|stunden?|h", "Kilometer": r"(?i)km|kilometer", "Einheiten": r"(?i)einheiten?|ue|lektionen?|"}


@dataclass(frozen=True)
class _Zettel:
    summe: Decimal
    gruppen: tuple[tuple[Decimal, ...], ...]  # je Textspalte die Summe je Eintrag: Gehört nur ein Teil davon auf die Rechnung (kein Urlaub, nur ein Kunde), ist das kein Fehler
    mehrere: bool  # der Zettel hält Kunden, Personen oder nicht berechnete Zeiten auseinander

    def teil(self, menge: Decimal) -> bool:
        return any(len(g) <= 12 and any(sum(x, D(0)) == menge for n in range(1, len(g)) for x in combinations(g, n)) for g in self.gruppen if len(g) > 1)


def _zettel(text: str, art: str) -> _Zettel | None:
    """Die Stunden oder Kilometer aller Blätter und Tabellen eines Nachweises zusammen."""
    gesamt, je_spalte, mehrere = D(0), {}, False
    for t in _tabellen(text):
        treffer = [i for i, h in enumerate(t.kopf) if _S_LISTE[art].fullmatch(h.strip())]
        r = _rollen(t)
        if not treffer or r.preis is not None and r.betrag is not None:
            continue
        i = treffer[-1]
        if any(z[i] and _wert(z[i]) is None for z in t.zeilen if len(z) == len(t.kopf)):
            return None
        daten = [z for z in t.zeilen if len(z) == len(t.kopf) and z[i] and not any(_SUMME.fullmatch(c.strip(" .:;-")) for c in z if c and _wert(c) is None) and sum(bool(c) for c in z) >= min(3, len(t.kopf))]
        werte = [_wert(z[i]) for z in daten]
        if not werte:
            continue
        summen = [x for z in t.zeilen if z not in daten and (voll := [c for c in z if c]) and _SUMME.fullmatch(voll[0].strip(" .:;-")) and (x := _wert(voll[-1])) is not None]
        if summen and summen != [sum(werte, D(0))]:
            return None
        if any(re.search(r"(?i)person|anzahl|leute|mann\b|köpfe|monteure|helfer", h) and any((_wert(z[k]) or 0) > 1 for z in daten) for k, h in enumerate(t.kopf) if k != i):  # „2 Personen, 8 Stunden“ sind sechzehn
            return None
        gesamt += sum(werte, D(0))
        for k, h in enumerate(t.kopf):
            eintraege = [z[k].casefold() for z in daten]
            if k == i or all(_wert(x) is not None or _UHR.fullmatch(x) or re.fullmatch(r"[\d.\s]*", x) for x in eintraege):
                continue
            if re.search(r"(?i)kunde|projekt|auftrag|baustelle|mitarbeiter|name|monteur|berechn|abrechn|verrechn|art\b|kostenstelle", h) and len({x for x in eintraege if x}) > 1:
                mehrere = True
            spalte = je_spalte.setdefault(h.casefold(), {})
            for x, w in zip(eintraege, werte):
                spalte[x] = spalte.get(x, D(0)) + w
    return _Zettel(gesamt, tuple(tuple(x.values()) for x in je_spalte.values()), mehrere) if gesamt else None


def _mit_anderer_menge(folge: tuple[list[_Eintrag], bool], p: _Posten, menge: Decimal, stil: _Stil, wenn: str) -> str:
    """Netto, Steuer und Gesamtbetrag der Rechnung, wenn diese Position eine andere Menge hätte. Leer, wenn die Rechnung selbst nicht aufgeht."""
    es, lauf = _beste_folge(folge[0])
    stelle = next((i for i, e in enumerate(es) if e.posten is p), None)
    if not folge[1] or lauf.fehler or stelle is None or p.preis is None or not p.genau:
        return ""
    return _folgetext(es, _neu_gerechnet(es, lauf, {stelle: _cent(menge * p.preis)}), stil, wenn)


def _vergleiche_nachweis(belege: list[tuple[str, str]], stil: _Stil) -> list[Befund]:
    """Ein Stundenzettel oder Fahrtenbuch gegen die eine Position mit dieser Einheit auf der Rechnung."""
    for art, einheit in _EINHEIT_DER_LISTE.items():
        nachweis = [(n, s) for n, t in belege if (s := _zettel(t, art)) is not None]
        if len(nachweis) != 1:
            continue
        for name, text in belege:
            if name == nachweis[0][0]:
                continue
            folge = _folge_des_belegs(text)
            alle = [e.posten for e in folge[0] if e.posten is not None and e.posten.menge is not None] if folge else []
            if art == "Einheiten" and (len(alle) != 1 or _sorte(name, text) != "Rechnung"):
                continue
            passend = [p for p in alle if re.fullmatch(einheit, p.einheit)] or [p for p in alle if art == "Stunden" and re.search(r"(?i)stunden?\b", p.name)]
            if len(passend) != 1:
                continue
            p, zettel = passend[0], nachweis[0][1]
            s, thema = zettel.summe, art.lower()
            kopf = f"{art} verglichen, „{name}“ gegen „{nachweis[0][0]}“"
            if p.menge == s:
                return [Befund(f"{kopf}: beide {stil.zahl(s)} {art}.", True, thema, gleich=(Punkt("", (s,), s, s, ("aufgeschrieben", "berechnet")),))]
            if p.menge < s and (zettel.mehrere or zettel.teil(p.menge)):  # nur ein Teil gehört auf diese Rechnung
                return []
            d, geld = p.menge - s, ""
            if p.preis is not None:
                netto = _cent(abs(d) * p.preis)
                saetze = {e.satz for e in folge[0] if e.art == "steuer" and e.satz is not None} | {_zahl(m[1]) for m in re.finditer(r"(?i)(\d{1,2}(?:[.,]\d)?)\s*%\s*(?:umsatzsteuer|mwst|ust)", text)}
                satz = next(iter(saetze)) if len(saetze) == 1 else None
                geld = f"; bei {stil.geld(p.preis)} je { {'Stunden': 'Stunde', 'Einheiten': 'Einheit'}.get(art, art)} sind das {stil.geld(netto)} netto" + (f", mit {stil.zahl(satz)} % Steuer {stil.geld(netto * (100 + satz) / 100)} brutto" if satz is not None else "")
            weiter = _mit_anderer_menge(folge, p, s, stil, f"Mit den {art if art != 'Kilometer' else 'Kilometern'} vom Nachweis wäre")
            return [Befund(f"{kopf}: berechnet {stil.zahl(p.menge)}, aufgeschrieben {stil.zahl(s)}, {stil.zahl(abs(d))} {art} {'mehr' if d > 0 else 'weniger'} berechnet als aufgeschrieben{geld}.{weiter}", False, thema, (Punkt("", (abs(d), p.menge, s), s, p.menge, ("aufgeschrieben", "berechnet")),))]
    return []


def _vergleiche_abzug(a: _Liste, b: _Liste, stil: _Stil) -> list[Befund]:
    """8 % Nachlass im Angebot, 3 % auf der Rechnung."""
    if b.sorte != "Rechnung" or a.sorte not in ("Angebot", "Auftrag", "Bestellung") or a.folge is None or b.folge is None or not b.folge[1]:
        return []
    seiten = []
    for x in (a, b):
        es = [(e, _zahl(m[1])) for e in x.folge[0] if e.art == "abzug" and e.posten is None and not _NACH_BRUTTO.search(e.wort) and (m := re.search(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*%", e.wort))]
        if len(es) > 1:
            return []
        seiten.append(es[0] if es else None)
    if seiten[0] is None or seiten[1] is not None and seiten[1][1] == seiten[0][1]:
        return []
    soll, folge, z = seiten[0][1], "", stil.zahl
    if seiten[1] is None:
        return [Befund(f"Nachlass verglichen: {_rolle(a)} nennt „{seiten[0][0].wort.strip()}“ ({stil.geld(abs(seiten[0][0].betrag))}), auf {_rolle(b)} fehlt er.", False, "abzug", (Punkt("", (abs(seiten[0][0].betrag), soll)),))]
    es, lauf = _beste_folge(b.folge[0])
    i = next((i for i, e in enumerate(es) if e is seiten[1][0]), None)
    if i and not lauf.fehler:
        davor = es[i - 1].betrag if es[i - 1].art == "summe" else sum((x.betrag for x in es[:i] if x.art in ("posten", "abzug")), D(0))
        folge = _folgetext(es, _neu_gerechnet(es, lauf, {i: -_cent(davor * soll / 100)}), stil, f"Mit {z(soll)} % wäre")
    return [Befund(f"Nachlass verglichen: {_rolle(a)} {z(soll)} % ({stil.geld(abs(seiten[0][0].betrag))}), {_rolle(b)} {z(seiten[1][1])} % ({stil.geld(abs(seiten[1][0].betrag))}).{folge}", False, "abzug",
                   (Punkt("", (soll, seiten[1][1], abs(seiten[0][0].betrag), abs(seiten[1][0].betrag)), soll, seiten[1][1]),))]


def vergleiche(belege: list[tuple[str, ...]]) -> list[Befund]:
    """Was zwei Belege eines Gesprächs zusammen ergeben. Nur für genau zwei: Bei dreien ist nicht klar, welcher gegen welchen gilt. Jeder Beleg ist (Name, Text) oder (Name, nach der Lage gelesen, wie das Modell es liest)."""
    if belege and len(belege[0]) == 3:
        return vergleiche([(n, form) for n, form, _ in belege]) or vergleiche([(n, text) for n, _, text in belege])
    if len(belege) != 2:
        return []
    try:
        stil = _stil("\n".join(t for _, t in belege))
        if aus := _vergleiche_nachweis(belege, stil):
            return aus
        listen = [_liste(n, t) for n, t in belege]
        if None in listen:
            return []
        for x, (_, t) in zip(listen, belege):
            x.saetze, x.folge = _freitext(t), _folge_des_belegs(t)
            for p in x.posten:  # derselbe Posten, damit _mit_anderer_menge ihn in der Folge findet
                if x.folge and (e := next((e for e in x.folge[0] if e.posten is not None and e.posten.name == p.name and e.posten.menge == p.menge), None)):
                    x.posten[x.posten.index(p)] = e.posten
        a, b = sorted(listen, key=lambda x: x.sorte not in _SOLL)  # was sein soll, zuerst; sonst in der Reihenfolge des Gesprächs
        return _vergleiche_mengen(a, b, stil) + _vergleiche_preise(a, b, stil) + _vergleiche_abzug(a, b, stil) + (_vergleiche_gesamt(*belege, stil) if a.sorte == b.sorte or {a.sorte, b.sorte} <= {"Angebot", "Auftrag", "Bestellung", "Rechnung"} else [])
    except (ArithmeticError, ValueError, LookupError, TypeError, StopIteration):
        return []


# ---------------------------------------------------------------- was davon zur Frage gehört
_PRUEFT = re.compile(r"(?i)\b(?:check\w*|nach(?:ge)?rechn\w*|nachzähl\w*|pass(?:t|en)|stimmen|haut\s+(?:das\s+)?hin|ok(?:ay)?|in\s+ordnung|abweich\w*|unterschied\w*|vergleich\w*|verglichen|abgleich\w*|differenz\w*|übereinstimm\w*|gegenüber|komplett|alles\s+da|zu\s+(?:viel|wenig|hoch|teuer)|"
                     r"mehr|weniger|höher|niedriger|teurer|billiger)\b|\brechne?\w*\b[^.?!]{0,60}\bnach\b")
_GELDFRAGE = re.compile(r"(?i)\bskonto|\bzahl|\büberweis|\bueberweis|\bbegleich|\bbetrag|\bkost|\bwie\s*viel|\bbis\s+wann|\bfällig|\bfaellig")
MAX_BEFUNDE = 6


def fragt_nach_pruefung(frage: str) -> bool:
    return bool(PRUEF_FRAGE.search(frage) or _PRUEFT.search(frage))


def zeilen(frage: str, befunde: list[Befund], wissen: str = "") -> list[str]:
    """Was das Programm an den gelesenen Belegen nachgerechnet hat, für das Modell und die Person. Eine Abweichung steht immer da, auch ungefragt; was stimmt, nur wenn die Person danach fragt."""
    prueft, geld = fragt_nach_pruefung(frage), bool(_GELDFRAGE.search(frage))
    zeigen = [b for b in befunde if not b.stimmt or b.thema in ("mengen", "preise", "stunden", "kilometer", "einheiten", "abzug", "gesamt") or prueft and b.thema != "skonto" or geld and b.thema == "skonto"]
    if "Die Summe in " in wissen:  # die Prüfung der Excel-Datei nennt die unvollständige Summe schon, mit der Zelle
        zeigen = [b for b in zeigen if " Werte der Spalte " not in b.text]
    zeigen.sort(key=lambda b: b.stimmt)
    return [f"Vom Programm geprüft: {b.text}" for b in zeigen[:MAX_BEFUNDE]]
