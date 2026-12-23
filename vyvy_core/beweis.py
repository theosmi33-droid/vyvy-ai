"""Der Beweisprüfer (Schritt 1.2): Das Modell sagt, welche Rechnungen auf einem Beleg gelten müssten; das Programm setzt die gedruckten Zahlen ein und rechnet nach.

Eine Wortliste für Spalten und Summenzeilen trägt nicht: Vier blinde Proben fanden mit ihr beim ersten Lauf 13, 40, 41 und 45 Prozent der Fehler (nachrechnung.py, 23.12.2026). Den Aufbau eines fremden Belegs erkennt ein Sprachmodell gut,
rechnen kann es schlecht. Darum die Teilung:

  nummeriere   Der Beleg bekommt Zeilennummern und Spaltenbuchstaben wie ein Tabellenblatt.
  das Modell   schreibt nur Formeln: „F9..F12 = B*E“, „Z14 = 19%*Z13“, „D31 = C12“ (berechnet gegen geliefert). Es gibt keine Zahl aus dem Beleg wieder, also kann es keine erfinden oder verlesen.
  pruefe       Jede Formel wird mit den gedruckten Zahlen ausgerechnet. Ein Prozentsatz muss im Beleg stehen. Was sich nicht beweisen lässt, bleibt ohne Aussage.

Eine Abweichung ist bewiesen, wenn eine einzige berichtigte Zelle alle Rechnungen des Belegs aufgehen lässt. Brechen mehrere unabhängig voneinander, hat eher das Modell den Aufbau falsch verstanden: Status UNSICHER, kein Befund."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from decimal import Decimal
from itertools import permutations

from . import nachrechnung as N

D = Decimal
MAX_ZEILEN = 220
MAX_REGELN = 60

SYSTEM = """Du bekommst Bürobelege als nummerierte Zeilen. Spalten einer Tabelle haben Buchstaben: [A], [B], [C] …
Schreibe die Rechnungen, die auf diesen Belegen gelten müssen, als Formeln. Rechne nichts aus und prüfe nichts. Schreibe keine Zahlen aus dem Beleg ab, außer Prozentsätzen.

Schreibweise:
- F9..F12 = B*E   gilt in jeder Zeile von 9 bis 12: Spalte F ist B mal E. Drei Faktoren: B*C*E. Rabattspalte D in Prozent: B*E*(1-D%).
- H6..H12 = H^+E-F   H^ ist Spalte H der Zeile davor (laufender Bestand). Uhrzeiten: F5..F9 = D-C-E/60 (Pause E in Minuten).
- Z14 = SUMME(F9:F12)   Z14 ist der Betrag am Ende der Zeile 14. Z15 = -5%*Z14 (Rabatt), Z17 = 19%*Z16 (Steuer), Z18 = Z16+Z17.
- Im Preis enthaltene Steuer: Z17 = Z16*19/119.
- G13 = SUMME(G5:G12)   die Summenzeile einer Spalte.
- Zwei Belege: D31 = C12 heißt, Menge oder Preis in Zeile 31 muss gleich der in Zeile 12 sein (derselbe Artikel, auch wenn er etwas anders heißt). B31 = Z20 heißt, die berechneten Stunden sind die Summe des Zettels.
Schreibe für jede Tabelle die Zeilenregel, für jede Summenzeile eine Formel, für jeden Artikel, der in beiden Belegen steht, die Gleichung der Menge und, wenn beide Preise nennen, des Preises.
Antworte nur mit JSON: {"regeln":["…","…"]}"""

BEISPIELE = [
    ("""BELEG 1 (rechnung.pdf)
1: Fahrradladen Speiche, Rechnung 71
2: [A] Nr [B] Teil [C] Anz. [D] à [E] Rab. [F] €
3: 1 | Schlauch 28" | 4 | 6,50 | 10 % | 23,40
4: 2 | Kette | 1 | 24,00 |  | 24,00
5: Summe Teile | 47,40
6: Arbeitszeit pauschal | 30,00
7: Netto | 77,40
8: 19 % Umsatzsteuer | 14,71
9: Bitte zahlen | 92,11""",
     '{"regeln":["F3..F4 = C*D*(1-E%)","Z5 = SUMME(F3:F4)","Z7 = Z5+Z6","Z8 = 19%*Z7","Z9 = Z7+Z8"]}'),
    ("""BELEG 1 (bestellung.xlsx)
1: Bestellung an Papier Meier
2: [A] Artikel [B] Stück [C] EK
3: Heft A5 | 40 | 0,80
4: Mappe blau | 25 | 1,10
5: Locher | 2 | 7,90
BELEG 2 (rechnung.docx)
6: Rechnung 2207, Papier Meier
7: [A] Pos [B] Menge [C] Bezeichnung [D] Preis [E] Betrag
8: 1 | 40 | Schulheft A5 kariert | 0,80 | 32,00
9: 2 | 25 | Mappe blau | 1,10 | 27,50
10: Gesamt inkl. MwSt. | 59,50
11: enthaltene MwSt. 19 % | 9,50""",
     '{"regeln":["E8..E9 = B*D","Z10 = SUMME(E8:E9)","Z11 = Z10*19/119","B8 = B3","B9 = B4","D8 = C3","D9 = C4"]}'),
    ("""BELEG 1 (zeiten.xlsx)
1: Arbeitszeit KW 9
2: [A] Tag [B] von [C] bis [D] Pause Min [E] Std
3: Mo | 07:00 | 15:30 | 30 | 8,00
4: Di | 07:00 | 12:00 | 0 | 5,00
5: Summe | 13,00
BELEG 2 (rechnung.pdf)
6: [A] Leistung [B] Std [C] Satz [D] Betrag
7: Montage | 13 | 52,00 | 676,00
8: Total | 676,00""",
     '{"regeln":["E3..E4 = C-B-D/60","Z5 = SUMME(E3:E4)","D7..D7 = B*C","Z8 = SUMME(D7:D7)","B7 = Z5"]}'),
    ("""BELEG 1 (kasse.xlsx)
1: Vereinskasse
2: [A] Datum [B] Zweck [C] Ein [D] Aus [E] Stand
3: 01.03. | Anfang |  |  | 120,00
4: 04.03. | Beiträge | 60,00 |  | 180,00
5: 09.03. | Porto |  | 12,40 | 167,60
6: Summe |  | 60,00 | 12,40 | """,
     '{"regeln":["E4..E5 = E^+C-D","C6 = SUMME(C4:C5)","D6 = SUMME(D4:D5)"]}')]

GRAMMATIK = r'''root ::= "{\"regeln\":[" ( regel ( "," regel ){0,59} )? "]}"
regel ::= "\"" ziel " = " formel "\""
ziel ::= zelle ( ".." zelle )?
zelle ::= [A-Z] [0-9] [0-9]? [0-9]?
formel ::= ( "-" )? glied ( [-+*/] ( "-" )? glied ){0,14}
glied ::= summe | bezug | zahl | "(" ( "-" )? glied ( [-+*/] glied ){0,6} ")"
summe ::= "SUMME(" zelle ( ":" zelle )? ( "," zelle ( ":" zelle )? ){0,4} ")"
bezug ::= [A-Z] ( "^" | [0-9] [0-9]? [0-9]? )? ( "%" )?
zahl ::= [0-9] [0-9]? [0-9]? [0-9]? ( [.,] [0-9] [0-9]? )? ( "%" )?
'''


# ---------------------------------------------------------------- der Beleg als Blatt
@dataclass
class Blatt:
    zellen: dict[int, list[str]] = field(default_factory=dict)  # Zeile -> Zellen; eine Textzeile hat eine
    beleg: dict[int, int] = field(default_factory=dict)  # Zeile -> Beleg 0, 1 …
    kopf: dict[int, int] = field(default_factory=dict)  # Tabellenzeile -> Zeile ihrer Überschrift
    breite: dict[int, int] = field(default_factory=dict)  # Zeile -> Spaltenzahl der Tabelle, in oder unter der sie steht
    namen: list[str] = field(default_factory=list)
    text: str = ""

    def wert(self, spalte: str, zeile: int) -> Decimal | None:
        z = self.zellen.get(zeile)
        if z is None:
            return None
        if spalte == "Z":
            return next((x for c in reversed(z) if (x := _wert(c)) is not None), None)
        i = ord(spalte) - 65
        if self.breite.get(zeile, 0) != len(z) or sum(bool(c) for c in z) <= 2:  # keine Tabellenzeile: Eine Summenzeile hat meist nur einen Betrag, den meint jeder Buchstabe; bei mehreren ist die Lage unsicher
            zahlen = [x for c in z if (x := _wert(c)) is not None]
            return zahlen[0] if len(zahlen) == 1 else None
        return _wert(z[i]) if i < len(z) else None

    def tabellenzeile(self, zeile: int) -> bool:
        return zeile in self.kopf and sum(bool(c) for c in self.zellen[zeile]) > 2

    def leer(self, spalte: str, zeile: int) -> bool:
        z, i = self.zellen.get(zeile) or [], ord(spalte) - 65
        return i < len(z) and not z[i].strip("-–— ")

    def name(self, zeile: int) -> str:
        worte = [c for c in self.zellen.get(zeile, []) if c and _wert(c) is None and re.search(r"[A-Za-zÄÖÜäöü]{2}", c)]
        return (max(worte, key=len) if len(self.zellen.get(zeile, [])) > 2 and worte else worte[0] if worte else f"Zeile {zeile}")[:70]

    def titel(self, spalte: str, zeile: int) -> str:
        k = self.kopf.get(zeile)
        z = self.zellen.get(k, []) if k else []
        i = ord(spalte) - 65
        return z[i].strip() if spalte != "Z" and i < len(z) else ""


def _wert(c: str) -> Decimal | None:
    """Zahl, Betrag, Menge mit Einheit, Prozentsatz oder Uhrzeit (in Stunden) einer Zelle."""
    c = c.strip()
    if not c:
        return None
    if m := N._UHR.fullmatch(c) if ":" in c else None:
        return D(int(m[1])) + D(int(m[2])) / 60
    if m := re.fullmatch(r"([\d.,]+)\s*%", c):
        return N._zahl(m[1])
    if (x := N._betrag(c)) is not None:
        return x
    if (x := N._wert(c)) is not None:
        return x
    return N._betrag(m[1]) if (m := re.search(rf"(?:^|[\s:=])((?:{N._CUR}\s*)?[-–]?\s?{N._G}(?:\s*{N._CUR})?)$", c, re.I)) else None


def _zeilen(form: str) -> list[list[str]]:
    aus = []
    for zeile in form.splitlines():
        z = re.sub(r"^\[Seite \d+\]\s*", "", zeile.rstrip())
        if not z.strip() or z.strip() == "Tabellen:" or re.match(r"\s*\|\s*Zeile\s*\||Formeln:", z) or re.fullmatch(r"[\s_\-=–.]+", z):
            continue
        if m := re.match(r"\s*\|\s*\d+\s*\|(.*)\|\s*$", z):
            zellen = [c.strip() for c in m[1].split("|")]
        elif " | " in z or z.rstrip().endswith(" |"):
            zellen = [c.strip() for c in z.split("|")]
        elif "\t" in z.strip():
            zellen = [c.strip() for c in z.strip("\t ").split("\t")]
        else:
            zellen = [z.strip()]
        if any(zellen):
            aus.append(zellen)
    return aus


def nummeriere(belege: list[tuple[str, str]]) -> Blatt:
    """Alle Belege als ein Blatt mit fortlaufenden Zeilen. Belege sind (Name, Form wie in bueroweg.nachrechenform)."""
    b, aus, nr = Blatt(), [], 0
    for k, (name, form) in enumerate(belege):
        b.namen.append(name)
        aus.append(f"BELEG {k + 1} ({name})")
        kopf, breite = None, 0
        for zellen in _zeilen(form)[:MAX_ZEILEN]:
            nr += 1
            if nr > 999:
                break
            b.beleg[nr] = k
            voll = [c for c in zellen if c]
            ist_kopf = len(voll) >= 3 and all(_wert(c) is None for c in voll) and len(zellen) <= 25
            if ist_kopf and (kopf is None or len(zellen) != breite or nr - 1 not in b.kopf):
                kopf, breite = nr, len(zellen)
            elif ist_kopf and kopf is not None and sum(len(c) > 25 for c in voll) == 0 and not any(_wert(c) is not None for c in b.zellen.get(nr - 1, [])):
                kopf = nr
            b.zellen[nr] = zellen
            if len(voll) >= 3 and kopf is None and len(zellen) <= 25:
                kopf, breite = nr, len(zellen)  # eine Tabelle ohne Überschrift: Die erste Zeile trägt die Buchstaben
            if kopf is not None:
                b.breite[nr] = breite
            if kopf is not None and len(zellen) == breite and nr != kopf:
                b.kopf[nr] = kopf
            if nr == kopf:
                aus.append(f"{nr}: " + " ".join(f"[{chr(65 + i)}] {c}".rstrip() for i, c in enumerate(zellen)))
            elif len(voll) >= 3 or len(zellen) == breite and len(voll) > 2:
                aus.append(f"{nr}: " + " | ".join(c[:70] for c in zellen))
            else:
                aus.append(f"{nr}: " + " | ".join(c[:160] for c in voll))
    b.text = "\n".join(aus)
    return b


def nachrichten(blatt: Blatt) -> list[dict]:
    aus = [{"role": "system", "content": SYSTEM}]
    for frage, antwort in BEISPIELE:
        aus += [{"role": "user", "content": frage}, {"role": "assistant", "content": antwort}]
    return [*aus, {"role": "user", "content": blatt.text}]


# ---------------------------------------------------------------- Formeln
_TEIL = re.compile(r"SUMME\(([^()]*)\)|([A-Z])\^(%?)|([A-Z])(\d{1,3})(%?)|([A-Z])(%?)(?![A-Z(])|(\d+(?:[.,]\d+)?)(%?)|([-+*/()])")


class Unbeweisbar(ValueError):
    pass


@dataclass(frozen=True)
class Regel:
    text: str
    spalte: str
    von: int
    bis: int
    formel: str
    zeilen: tuple[int, ...] = ()  # wenn es nicht alle von `von` bis `bis` sind

    @property
    def reihen(self) -> tuple[int, ...]:
        return self.zeilen or tuple(range(self.von, self.bis + 1))

    @property
    def je_zeile(self) -> bool:
        return bool(re.search(r"(?<![A-Z(:,])[A-Z](?![A-Z\d(])", self.formel))


def lies_regeln(regeln: list[str]) -> list[Regel]:
    aus = []
    for r in regeln[:MAX_REGELN]:
        m = re.fullmatch(r"\s*([A-Z])(\d{1,3})(?:\.\.[A-Z](\d{1,3}))?\s*=\s*(.+?)\s*", r)
        if m and int(m[3] or m[2]) >= int(m[2]):
            formel = m[4].replace(" ", "")
            formel = re.sub(rf"\*\(1-{m[1]}(?:{m[2]})?%\)", "", formel)  # ein Rabatt aus der Zielspalte selbst: Es gibt keine Rabattspalte
            formel = re.sub(r"(\([A-Z]\d*-[A-Z]\d*\))\*24(?!\d)", r"\1", formel)  # Uhrzeiten zählen hier schon in Stunden
            if not m[3]:
                formel = re.sub(rf"(?<=[A-Y]){m[2]}(?!\d)", "", formel) if "SUMME" not in formel and re.fullmatch(rf"[^A-Z]*(?:[A-Y]{m[2]}[^A-Z\d]*(?:\d+(?:[.,]\d+)?%?[^A-Z\d]*)?)+", formel) else formel  # „F11 = B11*C11“ ist die Zeilenregel B*C
            leer = re.fullmatch(rf"-?[\d.,]+%?|{m[1]}(?:{m[2]})?|[A-Z]\^?[+*]0|0|-?[A-Z]", formel)  # eine abgeschriebene Zahl oder „D = D“ ist keine Rechnung
            if not leer:
                aus.append(Regel(r, m[1], int(m[2]), int(m[3] or m[2]), formel))
    return _zusammen(aus)


def _zusammen(regeln: list[Regel]) -> list[Regel]:
    """Zeilenregeln gleicher Form für einzelne Zeilen („F11 = B*C“, „F13 = B*C“) sind eine Regel."""
    aus: dict[tuple, Regel] = {}
    for r in regeln:
        k = (r.spalte, r.formel) if r.je_zeile else (r.text, r.von)
        alt = aus.get(k)
        aus[k] = r if alt is None else replace(alt, von=min(alt.von, r.von), bis=max(alt.bis, r.bis), zeilen=tuple(sorted({*alt.reihen, *r.reihen})))
    return list(aus.values())


Zelle = tuple[str, int]


class _Rechner:
    """Rechnet eine Formel mit den gedruckten Zahlen; `ersatz` überschreibt einzelne Zellen."""

    def __init__(self, blatt: Blatt, ersatz: dict[Zelle, Decimal] | None = None) -> None:
        self.b, self.ersatz, self.benutzt = blatt, ersatz or {}, set()

    def zelle(self, spalte: str, zeile: int) -> Decimal | None:
        self.benutzt.add((spalte, zeile))
        for s in (spalte, *(("Z",) if spalte != "Z" else tuple(chr(65 + i) for i in range(len(self.b.zellen.get(zeile, [])))))):
            if (s, zeile) in self.ersatz and (s == spalte or self.b.wert(s, zeile) == self.b.wert(spalte, zeile)):
                return self.ersatz[(s, zeile)]
        return self.b.wert(spalte, zeile)

    def rechne(self, formel: str, zeile: int) -> Decimal:
        teile, stelle = [], 0
        self.rechnet = bool(re.search(r"(?<![A-Z(:,])[A-Z](?![A-Z\d(])", formel) and re.search(r"[-+*/]", formel))  # in einer Zeilenregel zählt eine leere Zelle null, sonst ist sie keine Angabe
        while stelle < len(formel):
            if not (m := _TEIL.match(formel, stelle)):
                raise Unbeweisbar(f"nicht lesbar: {formel}")
            stelle = m.end()
            if m[1] is not None:
                teile.append(self._summe(m[1]))
            elif m[2]:
                teile.append(self._prozent(self._davor(m[2], zeile), m[3]))
            elif m[4]:
                teile.append(self._prozent(self._da(m[4], int(m[5])), m[6]))
            elif m[7]:
                if self.b.leer(m[7], zeile) and not m[8] and "*" in formel:
                    raise Unbeweisbar("ein Faktor fehlt")  # „pauschal“: ohne Menge oder Preis ist nichts zu multiplizieren
                teile.append(self._prozent(self._da(m[7], zeile), m[8]))
            elif m[9]:
                teile.append(self._prozent(N._zahl(m[9]), m[10]))
            else:
                teile.append(m[11])
        wert, rest = self._ausdruck(teile, 0)
        if rest != len(teile):
            raise Unbeweisbar("Klammer")
        return wert

    def _davor(self, spalte: str, zeile: int) -> Decimal:
        """Der Wert der Spalte in der Zeile davor. Ein Anfangsbestand steht oft allein in einer kurzen Zeile, dann zählt deren Betrag."""
        for k in range(zeile - 1, 0, -1):
            if self.b.beleg.get(k) != self.b.beleg.get(zeile) or k == self.b.kopf.get(zeile):
                break
            if (x := self.zelle(spalte, k)) is not None:
                return x
            if sum(bool(c) for c in self.b.zellen[k]) <= 2 and (x := self.zelle("Z", k)) is not None:
                return x
        raise Unbeweisbar("keine Zeile davor")

    def _da(self, spalte: str, zeile: int) -> Decimal | None:
        x = self.zelle(spalte, zeile)
        if x is None and spalte != "Z" and self.b.leer(spalte, zeile):
            return D(0) if self._null_erlaubt else None
        if x is None:
            raise Unbeweisbar(f"{spalte}{zeile} ist keine Zahl")
        return x

    @property
    def _null_erlaubt(self) -> bool:
        return self.rechnet

    @staticmethod
    def _prozent(x: Decimal | None, zeichen: str) -> Decimal | None:
        return x / 100 if zeichen and x is not None else x

    def _summe(self, inhalt: str) -> Decimal:
        s, n, ohne = D(0), 0, 0
        for teil in inhalt.split(","):
            m = re.fullmatch(r"([A-Z])(\d+)(?::([A-Z])(\d+))?", teil)
            if not m:
                raise Unbeweisbar(f"SUMME({inhalt})")
            for k in range(int(m[2]), int(m[4] or m[2]) + 1):
                if k > int(m[2]) and int(m[2]) in self.b.kopf and (not self.b.tabellenzeile(k) or N._UEBERTRAG.match(self.b.name(k))):
                    continue  # Übertrag und Zwischensumme stehen zwischen den Posten und zählen nicht doppelt
                if (x := self.zelle(m[1], k)) is not None:
                    s, n = s + x, n + 1
                elif self.b.tabellenzeile(k) and m[1] != "Z" and not self.b.leer(m[1], k):
                    ohne += 1
        if not n or ohne:
            raise Unbeweisbar("leere oder lückenhafte Summe")
        return s

    def _ausdruck(self, t: list, i: int) -> tuple[Decimal, int]:
        x, i = self._glied(t, i)
        while i < len(t) and t[i] in ("+", "-"):
            y, k = self._glied(t, i + 1)
            x, i = (x + y if t[i] == "+" else x - y), k
        return x, i

    def _glied(self, t: list, i: int) -> tuple[Decimal, int]:
        x, i = self._faktor(t, i)
        while i < len(t) and t[i] in ("*", "/"):
            y, k = self._faktor(t, i + 1)
            if t[i] == "/" and not y:
                raise Unbeweisbar("Division durch null")
            x, i = (x * y if t[i] == "*" else x / y), k
        return x, i

    def _faktor(self, t: list, i: int) -> tuple[Decimal, int]:
        if i >= len(t):
            raise Unbeweisbar("unvollständig")
        if t[i] == "-":
            x, k = self._faktor(t, i + 1)
            return -x, k
        if t[i] == "(":
            x, k = self._ausdruck(t, i + 1)
            if k >= len(t) or t[k] != ")":
                raise Unbeweisbar("Klammer")
            return x, k + 1
        if not isinstance(t[i], Decimal):
            raise Unbeweisbar("Zeichen")
        return t[i], i + 1


# ---------------------------------------------------------------- der Beweis
@dataclass(frozen=True)
class Glied:
    """Eine Rechnung an einer Stelle: Diese Zelle muss diesen Wert haben."""

    regel: Regel
    zeile: int
    soll: Decimal
    ist: Decimal
    benutzt: frozenset[Zelle]

    @property
    def ziel(self) -> Zelle:
        return (self.regel.spalte, self.zeile)

    @property
    def geht(self) -> bool:
        return abs(abs(self.soll) - abs(self.ist)) <= self.spiel

    @property
    def spiel(self) -> Decimal:
        summe = "SUMME" in self.regel.formel or "+" in self.regel.formel
        return D("0.0051") if not summe and self.ist != self.ist.to_integral_value() else D("0.0101") if abs(self.ist) < 10 else D("0.0251")


@dataclass(frozen=True)
class Ergebnis:
    status: str  # SICHER, UNSICHER
    befunde: tuple[N.Befund, ...] = ()
    glieder: int = 0
    grund: str = ""


def _prozente_belegt(b: Blatt, r: Regel) -> bool:
    """Ein Prozentsatz der Formel muss im Beleg stehen, in der Zeile selbst oder irgendwo im selben Beleg."""
    saetze = [x for x in re.findall(r"(?<![A-Z\d])(\d+(?:[.,]\d+)?)%", r.formel)] + re.findall(r"\*(\d+(?:[.,]\d+)?)/1\d\d(?:[.,]\d+)?", r.formel)
    text = " ".join(c for k, z in b.zellen.items() if b.beleg[k] == b.beleg.get(r.von) for c in z)
    da = {x for m in re.finditer(r"(\d{1,3}(?:[.,]\d{1,2})?)\s*%", text) if (x := N._zahl(m[1])) is not None}
    return all(N._zahl(x) in da for x in saetze)


def _glieder(b: Blatt, regeln: list[Regel], ersatz: dict[Zelle, Decimal] | None = None) -> list[Glied]:
    aus = []
    ziele = {(r.spalte, k) for r in regeln for k in r.reihen}
    for r in regeln:
        reihen = list(r.reihen)
        if r.je_zeile and r.bis > r.von and not r.zeilen:  # endet die Zeilenregel zu früh, gilt sie auch für die Zeilen derselben Tabelle darunter
            while b.kopf.get(reihen[-1] + 1) == b.kopf.get(r.von) is not None and (r.spalte, reihen[-1] + 1) not in ziele and ("Z", reihen[-1] + 1) not in ziele and b.wert(r.spalte, reihen[-1] + 1) is not None and not N._SUMME.fullmatch(b.name(reihen[-1] + 1)):
                reihen.append(reihen[-1] + 1)
        for k in reihen:
            if b.beleg.get(k) != b.beleg.get(r.von) or r.je_zeile and r.von in b.kopf and not b.tabellenzeile(k):
                continue
            rechner = _Rechner(b, ersatz)
            ist = rechner.zelle(r.spalte, k)
            if ist is None:
                continue
            rechner.benutzt.clear()
            try:
                soll = rechner.rechne(r.formel, k)
            except (Unbeweisbar, ArithmeticError, TypeError):
                continue
            n = 2 if N._stellen(next((c for c in reversed(b.zellen[k]) if _wert(c) == b.wert(r.spalte, k)), "")) or soll != soll.to_integral_value() else 0
            aus.append(Glied(r, k, soll.quantize(D(1).scaleb(-n), N.ROUND_HALF_UP), ist, frozenset(rechner.benutzt)))
    return aus


_FEST = {"1", "15", "24", "30", "45", "60", "100"}


def _missverstanden(b: Blatt, r: Regel, g: Glied) -> bool:
    """Bricht eine einzelne Rechnung, weil das Modell eine falsche Stelle meint? Dann sagt sie nichts über den Beleg: ein bloßer Verweis, eine abgeschriebene Zahl, eine ganz andere Größenordnung, eine Summe über sich selbst, oder
    der gedruckte Wert ergibt sich genau aus einer anderen Zelle oder mit anderem Vorzeichen."""
    f = r.formel
    if re.fullmatch(r"-?[A-Z]\d+", f) or any(z == g.ziel for z in g.benutzt):
        return True
    if any(x not in _FEST for x in re.findall(r"(?<![A-Z\d.,])(\d+(?:[.,]\d+)?)(?![\d.,]*%)", re.sub(r"\*[\d.,]+/[\d.,]+|SUMME\([^)]*\)|/\(100\+[\d.,]+\)", "", f))):
        return True
    a, c = abs(g.soll), abs(g.ist)
    if not c or not a or not D("0.2") <= a / c <= 5 and not N._verschrieben(a, c):
        return True
    if "SUMME" in f:
        return False
    betraege = {abs(x) for k in b.zellen if b.beleg[k] == b.beleg[g.zeile] and k != g.zeile and (x := b.wert("Z", k)) is not None} | {abs(x) for z in g.benutzt if (x := b.wert(*z)) is not None}
    spiel = D("0.0101")
    if m := re.search(r"(\d+(?:[.,]\d+)?)%\*[A-Z]\d+|[A-Z]\d+\*(\d+(?:[.,]\d+)?)/", f):
        satz = N._zahl(m[1] or m[2])
        return any(abs(x * satz / t - c) <= spiel for x in betraege for t in (D(100), 100 + satz) if x)
    if re.fullmatch(r"-?[A-Z]\d+(?:[-+][A-Z]\d+)+", f):
        eigene = [abs(x) for z in g.benutzt if (x := b.wert(*z)) is not None]
        return any(abs(abs(x + v * y) - c) <= spiel for x in eigene for y in betraege if y != c and x != c for v in (1, -1) if y not in (0, x))
    return False


def _brauchbar(b: Blatt, regeln: list[Regel]) -> tuple[list[Regel], int]:
    """Regeln, die der Beleg trägt: Eine Zeilenregel muss in den meisten Zeilen aufgehen, ein Prozentsatz muss dastehen. Dazu, wie viele das Modell falsch verstanden hat."""
    gut, schlecht = [], 0
    for r in dict.fromkeys(regeln):
        g = _glieder(b, [r])
        if not g:
            continue
        falsch = sum(not x.geht for x in g)
        if not r.je_zeile and falsch and not _zwischen_belegen(b, r) and _missverstanden(b, r, next(x for x in g if not x.geht)):
            schlecht += 1
            continue
        if not _prozente_belegt(b, r) or not _gleiche_art(b, r, g[0]) or r.je_zeile and len(g) > 1 and (falsch > max(1, len(g) // 4) or len(g) - falsch < 1):
            schlecht += not _zwischen_belegen(b, r)
            continue
        gut.append(r)
    return gut, schlecht


_FORMEN = ("A*B", "A*B*C", "A*B*(1-C%)", "A*B/C", "A+B-C", "A-B-C/60", "A-B-C", "A-B", "T^+A-B")  # was auf Bürobelegen in Zeilen vorkommt; T ist die Zielspalte


def _passt(b: Blatt, r: Regel) -> tuple[int, int]:
    g = _glieder(b, [r])
    return sum(x.geht for x in g), len(g)


def _berichtige(b: Blatt, r: Regel) -> Regel:
    """Das Modell erkennt die Art der Rechnung, verzählt sich aber bei Buchstaben und Grenzen. Geht seine Fassung nicht auf, sucht das Programm die nächstliegende, die aufgeht: andere Spalten derselben Tabelle, die Steuer netto statt
    enthalten, der Bereich bis zum Ende der Tabelle. Übernommen wird nur, was sich an den gedruckten Zahlen bestätigt; ein Fehler im Beleg bleibt dabei ein Bruch in einer Zeile."""
    gut, n = _passt(b, r)
    if n and gut == n:
        return r
    if m := re.fullmatch(r"(-?)([A-Z]\d+)\*(\d+(?:[.,]\d+)?)/1(\d\d?(?:[.,]\d+)?)|(-?)(\d+(?:[.,]\d+)?)%\*([A-Z]\d+)", r.formel):
        satz, zelle = (m[3], m[2]) if m[2] else (m[6], m[7])
        anders = replace(r, formel=f"{satz}%*{zelle}" if m[2] else f"{zelle}*{satz}/(100+{satz})")
        return anders if _passt(b, anders)[0] else r
    if m := re.fullmatch(r"SUMME\(([A-Z])(\d+):[A-Z](\d+)\)", r.formel):
        return next((x for x in _andere_bereiche(b, r, int(m[2]), int(m[3])) if _passt(b, x)[0]), r)
    return _andere_spalten(b, r, gut, n) if r.je_zeile and r.von in b.kopf else r


def _andere_bereiche(b: Blatt, r: Regel, von: int, bis: int):
    kopf = b.kopf.get(von) or b.kopf.get(bis)
    if kopf is None:
        return
    zeilen = [k for k in b.kopf if b.kopf[k] == kopf and k not in r.reihen and b.tabellenzeile(k)]
    for a, z in dict.fromkeys(((von, bis), (min(zeilen, default=von), max(zeilen, default=bis)))):
        for i in range(len(b.zellen[kopf])):
            yield replace(r, formel=f"SUMME({chr(65 + i)}{a}:{chr(65 + i)}{z})")


def _andere_spalten(b: Blatt, r: Regel, gut: int, n: int) -> Regel:
    reihen = [k for k in r.reihen if b.tabellenzeile(k)]
    spalten = [chr(65 + i) for i in range(min(len(b.zellen[b.kopf[r.von]]), 12))]
    spalten = [c for c in spalten if 2 * sum(b.wert(c, k) is not None for k in reihen) >= len(reihen) > 0]
    form = re.sub(rf"{r.spalte}\^", "T^", r.formel)
    eigene = list(dict.fromkeys(re.findall(r"(?<![A-Z(:,])([A-Z])(?![A-Z\d(^])|(?<=\()([A-Z])(?![A-Z\d(^])", form.replace("T^", "#"))))
    eigene = [x or y for x, y in eigene]
    for i, x in enumerate(eigene):
        form = re.sub(rf"(?<![A-Z]){x}(?![A-Z(^\d])", "abc"[i] if i < 3 else x, form)
    beste, stand = r, (gut * 3 >= 2 * n and gut >= 2, gut, 0)
    for rang, f in enumerate(dict.fromkeys((form, *(x.replace("A", "a").replace("B", "b").replace("C", "c") for x in _FORMEN)))):
        if rang and stand[0]:
            break  # die Form des Modells trägt, nur ihre Spalten waren falsch
        frei = sorted(set(re.findall(r"[abc]", f)))
        if not frei or len(eigene) > 3 and rang == 0:
            continue
        for wahl in permutations(spalten, len(frei) + 1):
            ziel, *quellen = wahl
            formel = f.replace("T^", f"{ziel}^")
            for x, y in zip(frei, quellen, strict=True):
                formel = formel.replace(x, y)
            x = replace(r, spalte=ziel, formel=formel)
            if (p := _passt_schnell(b, x, reihen)) is None:
                continue
            g, m, cent = p
            traegt = g * 3 >= 2 * m and m * 2 >= len(reihen) and (g >= 3 or g >= 2 and cent or g == m and cent and rang == 0)
            if traegt and (neu := (True, g, ziel == r.spalte)) > stand:
                beste, stand = x, neu
    return beste


def _passt_schnell(b: Blatt, r: Regel, reihen: list[int]) -> tuple[int, int, bool] | None:
    """(aufgegangen, geprüft, mit Cent) über die Zeilen; None, sobald mehr als ein Drittel bricht. Zeilen, in denen ein Faktor eins oder ein Summand null ist, belegen nichts."""
    gut = n = 0
    cent = False
    for k in reihen:
        rechner = _Rechner(b)
        ist = b.wert(r.spalte, k)
        if ist is None:
            continue
        try:
            soll = rechner.rechne(r.formel, k)
        except (Unbeweisbar, ArithmeticError, TypeError):
            continue
        n += 1
        werte = [b.wert(*z) for z in rechner.benutzt]
        if abs(abs(soll) - abs(ist)) <= D("0.0051") or ist == ist.to_integral_value() and abs(abs(soll) - abs(ist)) <= D("0.0101"):
            gut += 1
            cent = cent or bool(N._stellen(_gedruckt(b, (r.spalte, k)))) and not any(x in (0, 1, ist) for x in werte)
        elif 3 * (n - gut) > max(3, len(reihen)):
            return None
    return (gut, n, cent) if gut else None


def _gegenstueck(b: Blatt, r: Regel) -> list[Regel]:
    """Vergleiche zwischen zwei Belegen Zeile für Zeile: „C15..C17 = C6“ meint C15 = C6, C16 = C7 …; nennt das Modell eine Zeile, deren Name schlechter passt als der einer anderen, gilt die bessere."""
    m = re.fullmatch(r"([A-Y])(\d+)", r.formel)
    if not m or not b.tabellenzeile(r.von) or not b.tabellenzeile(int(m[2])):
        return [r]
    aus, kopf = [], b.kopf[int(m[2])]
    andere = [k for k in b.kopf if b.kopf[k] == kopf and b.tabellenzeile(k)]
    for i, k in enumerate(r.reihen):
        genannt = int(m[2]) + (i if r.bis > r.von else 0)
        punkte = {x: _aehnlich(b, k, x) for x in andere}
        beste = max(punkte, key=lambda x: (punkte[x], x == genannt), default=genannt)
        if punkte.get(beste, 0) > punkte.get(genannt, 0) + 0.25 or genannt not in punkte:
            genannt = beste
        if r.bis == r.von or punkte.get(genannt, 0) > 0:
            aus.append(Regel(r.text, r.spalte, k, k, f"{m[1]}{genannt}"))
    return aus


def _spalten_der_paare(b: Blatt, regeln: list[Regel]) -> list[Regel]:
    """Nennt das Modell für den Vergleich eine Spalte ohne Zahlen, gilt die Spalte, in der die zugeordneten Zeilen meistens gleich sind."""
    aus, gruppen = [], {}
    for r in regeln:
        if (m := re.fullmatch(r"([A-Y])(\d+)", r.formel)) and b.tabellenzeile(r.von) and b.tabellenzeile(int(m[2])):
            gruppen.setdefault((r.spalte, m[1], b.kopf[r.von], b.kopf[int(m[2])]), []).append((r, int(m[2])))
        else:
            aus.append(r)
    for (ziel, quelle, k1, k2), paare in gruppen.items():
        if not any(b.wert(ziel, r.von) is not None and b.wert(quelle, q) is not None for r, q in paare):
            def gleich(x: str, y: str) -> int:
                return sum((w := b.wert(x, r.von)) is not None and w == b.wert(y, q) for r, q in paare)

            wahl = [(gleich(x, y), x, y) for x in (chr(65 + i) for i in range(min(len(b.zellen[k1]), 24))) for y in (chr(65 + i) for i in range(min(len(b.zellen[k2]), 24)))
                    if not all(b.wert(x, r.von) == i + 1 for i, (r, _) in enumerate(paare)) and re.search(_MENGE, b.titel(x, paare[0][0].von)) and re.search(_MENGE, b.titel(y, paare[0][1]))]
            n, x, y = max(wahl, default=(0, ziel, quelle))
            if 2 * n >= len(paare) and n:
                ziel, quelle = x, y
        aus += [replace(r, spalte=ziel, formel=f"{quelle}{q}") for r, q in paare]
    return list(dict.fromkeys(aus))


def _aehnlich(b: Blatt, x: int, y: int) -> float:
    """Wie viel die Bezeichnungen und Kennungen zweier Zeilen gemeinsam haben, 0 bis 1."""
    a, c = ({w for z in b.zellen[k] if _wert(z) is None for w in re.findall(r"[a-zäöüß]{3,}|\d+[a-z]*", z.lower())} for k in (x, y))
    return len(a & c) / min(len(a), len(c)) * (0.5 + 0.5 * min(len(a), len(c)) / max(len(a), len(c))) if a and c else 0.0


def _gedruckt(b: Blatt, z: Zelle) -> str:
    roh, i = b.zellen.get(z[1], []), ord(z[0]) - 65
    return roh[i] if z[0] != "Z" and i < len(roh) else next((c for c in reversed(roh) if _wert(c) is not None), "")


def _gleiche_art(b: Blatt, r: Regel, g: Glied) -> bool:
    """Eine Summe hat die Art ihrer Summanden: Stückzahlen ergeben keinen Betrag mit Cent."""
    if not re.fullmatch(r"SUMME\([^()]*\)", r.formel) or not N._stellen(_gedruckt(b, g.ziel)):
        return True
    return any(N._stellen(_gedruckt(b, z)) or ":" in _gedruckt(b, z) for z in g.benutzt)


def _gestuetzt(g: Glied, glieder: list[Glied]) -> bool:
    """Ein Bruch zählt nur, wenn das Modell die Stelle nachweislich verstanden hat: Dieselbe Regel geht anderswo auf, oder eine aufgehende Rechnung benutzt eine seiner Zellen."""
    if g.regel.formel.startswith("SUMME(") and len(g.benutzt) >= 3 and N._verschrieben(abs(g.soll), abs(g.ist)):
        return True  # mehrere Werte einer Spalte und darunter fast dieselbe Zahl: ein Zahlendreher
    zellen = {*g.benutzt, g.ziel}
    return any(x.geht and (x.regel == g.regel or zellen & {*x.benutzt, x.ziel}) for x in glieder if x is not g)


def pruefe(b: Blatt, regeln: list[str]) -> Ergebnis:
    """Beweist oder widerlegt die Rechnungen des Belegs. „Stimmt“ steht nur da, wenn jede genannte Rechnung wirklich ausgeführt wurde."""
    gelesene = [r for r in lies_regeln(regeln) if _zwischen_belegen(b, r) or not re.fullmatch(rf"{r.spalte}\d+", r.formel) or b.kopf.get(int(r.formel[1:])) != b.kopf.get(r.von)]  # „D8 = D7“ in einer Liste rechnet nichts
    alle = list(dict.fromkeys(y for r in gelesene for y in (_gegenstueck(b, r) if _zwischen_belegen(b, r) else [_berichtige(b, r)])))
    gelesen, schlecht = _brauchbar(b, alle)
    zwischen = _spalten_der_paare(b, [r for r in alle if _zwischen_belegen(b, r)])
    innen = [r for r in gelesen if r not in zwischen]
    offen_geblieben = schlecht + sum(not _glieder(b, [r]) for r in alle if not _zwischen_belegen(b, r))
    glieder = _glieder(b, innen)
    befunde: list[N.Befund] = []
    grund = f"{offen_geblieben} Rechnungen ließen sich nicht ausführen" if offen_geblieben else ""
    if offen := [g for g in glieder if not g.geht]:
        g = _ein_fehler(b, innen, offen)
        if g is None:  # mehrere Brüche: Eine Zeilenregel, die in mindestens zwei anderen Zeilen aufgeht, trägt allein; der Rest bleibt offen
            feste = [x for x in offen if x.regel.je_zeile and sum(y.geht and y.regel == x.regel for y in glieder) >= 2]
            g = feste[0] if len(feste) == 1 else None
        if g is None:
            grund = f"{len(offen)} Rechnungen gehen nicht auf, keine einzelne Berichtigung erklärt sie"
        elif not _gestuetzt(g, glieder):
            grund = "eine Rechnung geht nicht auf, und keine andere bestätigt, dass sie so gemeint ist"
        else:
            befunde.append(_befund(b, innen, g))
            grund = ""
    vergleich, unklar = _vergleich(b, zwischen)
    grund = grund or unklar
    if not grund and not befunde and (rest := _ungeprueft(b, glieder)):
        grund = f"ungeprüft blieb: {', '.join(b.name(k) for k in rest[:3])}"
    if not grund and not befunde and len(glieder) >= 2:
        namen = {b.beleg[g.zeile] for g in glieder}
        befunde.append(N.Befund(f"Nachgerechnet in {' und '.join('„' + b.namen[k] + '“' for k in sorted(namen))}, stimmt: {len(glieder)} Rechnungen.", True, "beleg"))
    befunde += vergleich
    return Ergebnis("SICHER" if befunde and not grund else "UNSICHER", tuple(befunde), len(glieder), grund)


def _ungeprueft(b: Blatt, glieder: list[Glied]) -> list[int]:
    """Zeilen unter oder über der Tabelle mit einem Betrag, den keine Rechnung berührt. Solange es sie gibt, steht nirgends „stimmt“."""
    benutzt = {z[1] for g in glieder for z in {*g.benutzt, g.ziel}}
    belege = {b.beleg[g.zeile] for g in glieder}
    return [k for k, z in b.zellen.items() if b.beleg[k] in belege and k not in benutzt and not b.tabellenzeile(k) and 2 <= sum(bool(c) for c in z) <= 3 and N._stellen(z[-1]) == 2 and _wert(z[-1])]


def _zwischen_belegen(b: Blatt, r: Regel) -> bool:
    return any(b.beleg.get(int(k)) not in (None, b.beleg.get(r.von)) for k in re.findall(r"[A-Z](\d+)", r.formel))


def _ein_fehler(b: Blatt, regeln: list[Regel], offen: list[Glied]) -> Glied | None:
    """Die eine Zelle, deren berichtigter Wert alles aufgehen lässt. Rechnet der Beleg mit dem falschen Wert weiter, bricht nur ein Glied; dann ist es dieses."""
    if len(offen) == 1:
        return offen[0]
    for g in offen:
        rest = [x for x in _glieder(b, regeln, {g.ziel: g.soll}) if not x.geht]
        if not rest:
            return g
    return None


def _folge(b: Blatt, regeln: list[Regel], g: Glied) -> list[tuple[int, Decimal, Decimal]]:
    """Was sich weiter unten ändert, wenn die Zelle berichtigt ist: alle Formeln noch einmal, der Reihe nach."""
    ersatz, aus = {g.ziel: g.soll}, []
    for _ in range(4):
        neu = False
        for x in sorted(_glieder(b, regeln, ersatz), key=lambda x: x.zeile):
            if x.ziel != g.ziel and not x.geht and x.ziel not in ersatz:
                gedruckt = b.wert(*x.ziel)
                ersatz[x.ziel] = x.soll
                aus.append((x.zeile, x.soll, gedruckt))
                neu = True
        if not neu:
            break
    return aus


def _stil(b: Blatt, zeile: int) -> N._Stil:
    return N._stil("\n".join(" ".join(z) for k, z in b.zellen.items() if b.beleg[k] == b.beleg[zeile]))


def _wort(b: Blatt, spalte: str, zeile: int) -> str:
    name, titel = b.name(zeile), b.titel(spalte, zeile)
    return f"„{name}“" + (f", {titel}" if titel else "")


def _befund(b: Blatt, regeln: list[Regel], g: Glied) -> N.Befund:
    s = _stil(b, g.zeile)
    zeige = lambda x: s.geld(x) if x != x.to_integral_value() or N._stellen(next((c for c in reversed(b.zellen[g.zeile]) if _wert(c) == g.ist), "")) == 2 else s.zahl(x)  # noqa: E731
    soll, ist = abs(g.soll), abs(g.ist)
    text = f"{_wort(b, *g.ziel)}: {_in_worten(b, g, s)} = {zeige(soll)}, angegeben sind {zeige(ist)} (Unterschied {zeige(abs(soll - ist))})"
    weiter = [(k, x, y) for k, x, y in _folge(b, regeln, g) if y is not None]
    folge = " Dann wäre richtig: " + "; ".join(f"{b.name(k)} {s.geld(x)} statt {s.geld(y)}" for k, x, y in weiter[-4:]) + "." if weiter else ""
    fortlaufend = "^" in g.regel.formel  # ein laufender Bestand folgt allein aus den Zeilen darüber, vereinbaren lässt sich daran nichts
    gerundet = _aus_gerundetem_preis(b, g)
    schwer = (fortlaufend or N._verschrieben(soll, ist)) and not gerundet and not _anders_erklaert(b, g)
    punkt = N.Punkt(b.name(g.zeile), (soll, ist), soll, ist)
    kopf = "Nachgerechnet" if schwer else "Fällt auf"
    return N.Befund(f"{kopf} in „{b.namen[b.beleg[g.zeile]]}“{', passt nicht' if schwer else ''}: {text}.{' Ein auf Cent gerundeter Einzelpreis würde das erklären.' if gerundet else folge}", not schwer, "beleg", (punkt,), auffaellig=not schwer)


def _anders_erklaert(b: Blatt, g: Glied) -> bool:
    """Ergibt sich die gedruckte Summe, wenn ein Summand fehlt? Dann ist er vielleicht mit Absicht nicht dabei."""
    if "SUMME" not in g.regel.formel:
        return False
    return any((x := b.wert(*z)) is not None and x and abs(abs(g.soll - x) - abs(g.ist)) <= D("0.0101") for z in g.benutzt)


def _aus_gerundetem_preis(b: Blatt, g: Glied) -> bool:
    """5.000 Stück zu „0,04 €“ für 210,00: Gedruckt ist ein gerundeter Preis (0,042). Der Unterschied liegt dann unter einem halben Cent je Stück."""
    if "*" not in g.regel.formel or not g.regel.je_zeile:
        return False
    werte = [abs(x) for z in g.benutzt if (x := b.wert(*z))]
    return len(werte) == 2 and abs(abs(g.soll) - abs(g.ist)) <= max(werte) * D("0.005") and max(werte) >= 100


def _in_worten(b: Blatt, g: Glied, s: N._Stil) -> str:
    """Die Formel mit ihren Zahlen: „12 × 48,00“."""
    if m := re.fullmatch(r"SUMME\(([A-Z])(\d+):[A-Z](\d+)\)", g.regel.formel):
        n = sum(b.wert(m[1], k) is not None for k in range(int(m[2]), int(m[3]) + 1))
        return f"{n} Werte zusammen"

    def zelle(spalte: str, zeile: int, prozent: str) -> str:
        roh = b.zellen.get(zeile, [])
        i = ord(spalte) - 65
        t = roh[i] if spalte != "Z" and i < len(roh) else next((c for c in reversed(roh) if _wert(c) is not None), "")
        return re.sub(r"\s*%$", "", t.strip() or "0") + ("%" if prozent else "")

    def ersetze(m: re.Match) -> str:
        if m[1] is not None:
            return "Summe"
        if m[2]:
            oben = next((k for k in range(g.zeile - 1, 0, -1) if b.wert(m[2], k) is not None), g.zeile)
            return zelle(m[2], oben, m[3])
        if m[4]:
            return zelle(m[4], int(m[5]), m[6])
        if m[7]:
            return zelle(m[7], g.zeile, m[8])
        if m[9]:
            return m[9] + (m[10] and " %")
        return {"*": " × ", "/": " / ", "+": " plus ", "-": " minus "}.get(m[11], m[11])

    return re.sub(r"\s+", " ", _TEIL.sub(ersetze, g.regel.formel)).strip()


_CODE = re.compile(r"\b[A-Za-zÄÖÜ]{1,5}[-–./]?\d{1,8}[A-Za-z]{0,3}\b")


def _vergleich(b: Blatt, regeln: list[Regel]) -> tuple[list[N.Befund], str]:
    """Gleichungen zwischen zwei Belegen (Mengen, Preise, Stunden) und was dabei übrig bleibt. Dazu der Grund, wenn die Zuordnung nicht trägt."""
    if not regeln:
        return [], "die Belege wurden nicht miteinander verglichen" if len(b.namen) > 1 else ""
    je_ziel: dict[Zelle, list[Glied]] = {}
    for g in _glieder(b, regeln):
        je_ziel.setdefault(g.ziel, []).append(g)
    glieder = [next((g for g in gs if g.geht or _daneben(b, g)), gs[-1]) for gs in je_ziel.values()]  # nennt das Modell für eine Zelle zwei Gegenstücke, zählt das passende
    ohne = {k for r in regeln for k in r.reihen} - {g.zeile for g in glieder}
    if not glieder:
        return [], "kein Vergleich zwischen den Belegen ließ sich ausführen"
    offen = [g for g in glieder if not (g.geht or _daneben(b, g))]
    if len(offen) > max(1, len(glieder) // 3):
        return [], "die Zuordnung zwischen den Belegen trägt nicht"
    gleich = tuple(N.Punkt(b.name(g.zeile), (g.ist,), g.soll, g.ist) for g in glieder if g not in offen)
    aus = []
    if offen:
        teile, punkte = [], []
        for g in offen:
            s = _stil(b, g.zeile)
            zeige = s.geld if g.soll != g.soll.to_integral_value() and g.ist != g.ist.to_integral_value() else s.zahl
            quelle = _quelle(b, g)
            woher = b.namen[b.beleg[quelle[1]]] if quelle else ""
            teile.append(f"{_wort(b, *g.ziel)}: in „{woher}“ {zeige(g.soll)}, in „{b.namen[b.beleg[g.zeile]]}“ {zeige(g.ist)}, Unterschied {zeige(abs(g.soll - g.ist))}")
            punkte.append(N.Punkt(b.name(g.zeile), (abs(g.soll - g.ist), g.soll, g.ist), g.soll, g.ist))
        aus.append(N.Befund("Verglichen, Unterschiede: " + "; ".join(teile) + ".", False, "mengen", tuple(punkte), gleich=gleich))
    hinweise = [*_andere_kennung(b, glieder), *_nur_in_einem(b, glieder, regeln), *_andere_prozente(b)]
    aus += [N.Befund(f"Fällt auf: {h} Bitte am Beleg nachsehen.", True, "mengen", auffaellig=True) for h in hinweise]
    if ohne:
        return aus, f"{len(ohne)} Zeilen ließen sich nicht vergleichen"
    if not aus:
        aus.append(N.Befund(f"Verglichen „{b.namen[0]}“ gegen „{b.namen[-1]}“: {len(glieder)} Angaben, alle gleich.", True, "mengen", gleich=gleich))
    return aus, ""


def _quelle(b: Blatt, g: Glied) -> Zelle | None:
    return next((z for z in sorted(g.benutzt) if b.beleg[z[1]] != b.beleg[g.zeile]), None)


def _daneben(b: Blatt, g: Glied) -> bool:
    """Steht der gesuchte Wert in einer anderen Spalte derselben Zeile, hat das Modell nur die Spalte verwechselt. Eine laufende Nummer zählt nicht."""
    for i, c in enumerate(b.zellen.get(g.zeile, [])):
        s = chr(65 + i)
        if s != g.regel.spalte and _wert(c) == g.soll and not any(b.kopf.get(k) == b.kopf.get(g.zeile) is not None and b.wert(s, k) == g.soll + (k - g.zeile) for k in (g.zeile - 1, g.zeile + 1)):
            return True
    return False


def _paare(b: Blatt, glieder: list[Glied]) -> dict[int, int]:
    """Zeile des einen Belegs -> Zeile des anderen, soweit das Modell genau eine nennt und beide in einer Tabelle stehen."""
    aus = {}
    for g in glieder:
        andere = {z[1] for z in g.benutzt if b.beleg[z[1]] != b.beleg[g.zeile]}
        if len(andere) == 1 and g.zeile in b.kopf and (k := andere.pop()) in b.kopf:
            aus[g.zeile] = k
    return aus


def _andere_kennung(b: Blatt, glieder: list[Glied]) -> list[str]:
    """Zugeordnete Zeilen mit verschiedenen Artikelkennungen („TN-240“ gegen „TN-247“), wenn die Kennungen der anderen Zeilen übereinstimmen."""
    codes = {k: [{x.lower().replace("–", "-") for c in b.zellen[z] if _wert(c) is None for x in _CODE.findall(c)} for z in (k, v)] for k, v in _paare(b, glieder).items()}
    if sum(bool(x) and x == y for x, y in codes.values()) < 2:
        return []
    return [f"„{b.name(k)}“ in „{b.namen[b.beleg[k]]}“ und „{b.name(v)}“ in „{b.namen[b.beleg[v]]}“ tragen verschiedene Kennungen." for k, v in _paare(b, glieder).items() if codes[k][0] and codes[k][1] and codes[k][0] != codes[k][1]]


def _nur_in_einem(b: Blatt, glieder: list[Glied], regeln: list[Regel]) -> list[str]:
    """Positionen, die nur auf einem der beiden Belege stehen. Eine Preisliste oder ein Zettel mit mehr Einträgen fällt nicht auf: Verglichen sein müssen Mengen."""
    paare = _paare(b, glieder)
    mengen = [g for g in glieder if g.geht and _ist_menge(b, g) and (z := _quelle(b, g)) and not N._stellen(_gedruckt(b, z)) and re.search(_MENGE, b.titel(*z) or "menge")]
    if len(set(paare.values())) < 2 or len(mengen) < 2 and 2 * len(mengen) < len(paare):
        return []
    genannt = {k for r in regeln for k in [*r.reihen, *(int(x) for x in re.findall(r"[A-Z](\d+)", r.formel))]}
    aus: list[tuple[int, str]] = []
    for seite in (list(paare), list(paare.values())):
        koepfe = {b.kopf[k] for k in seite}
        spalte = next((g.regel.spalte if seite[0] in paare else (_quelle(b, g) or ("Z", 0))[0] for g in mengen), "Z")
        for k, kopf in b.kopf.items():
            if kopf in koepfe and k not in genannt and b.wert(spalte, k) is not None and sum(bool(c) for c in b.zellen[k]) >= 3 and not N._SUMME.fullmatch(b.name(k)):
                aus.append((k, f"„{b.name(k)}“ steht nur in „{b.namen[b.beleg[k]]}“."))
    return [t for k, t in aus if not any(b.beleg[k] != b.beleg[x] and _aehnlich(b, k, x) >= 0.6 for x, _ in aus)][:5]


_MENGE = r"(?i)menge|anz|stück|stk|geliefert|fl\.|std|stunden|einheiten|gewicht"


def _ist_menge(b: Blatt, g: Glied) -> bool:
    return bool(re.search(_MENGE, b.titel(g.regel.spalte, g.zeile))) or g.ist == g.ist.to_integral_value() and not N._stellen(_gedruckt(b, g.ziel))


def _andere_prozente(b: Blatt) -> list[str]:
    """Dieselbe Zeile unter der Tabelle mit einem anderen Prozentsatz („8 % Nachlass“ gegen „3 % Nachlass“)."""
    zeilen: dict[str, dict[int, set[str]]] = {}
    for k, z in b.zellen.items():
        if k not in b.kopf and _wert(z[-1]) is not None and (m := re.search(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*%", b.name(k))):
            wort = re.sub(r"[^a-zäöüß]", "", re.sub(r"\d+(?:[.,]\d+)?\s*%", "", b.name(k)).lower())
            zeilen.setdefault(wort, {}).setdefault(b.beleg[k], set()).add(m[1])
    return [f"„{next(b.name(k) for k in b.zellen if b.beleg[k] == y and next(iter(je[y])) + ' %' in b.name(k).replace('%', ' %').replace('  ', ' '))}“ in „{b.namen[y]}“, in „{b.namen[x]}“ dagegen {next(iter(je[x]))} %."
            for je in zeilen.values() if len(je) == 2 for x, y in [sorted(je)] if len(je[x]) == len(je[y]) == 1 and N._zahl(next(iter(je[x]))) != N._zahl(next(iter(je[y])))]
