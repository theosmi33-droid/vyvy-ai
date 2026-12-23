"""Der Beweisprüfer (Schritt 1.2): Das Modell sagt, welche Rechnungen auf einem Beleg gelten müssten; das Programm setzt die gedruckten Zahlen ein und rechnet nach.

Eine Wortliste für Spalten und Summenzeilen trägt nicht: Vier blinde Proben fanden mit ihr beim ersten Lauf 13, 40, 41 und 45 Prozent der Fehler (nachrechnung.py, 23.12.2026). Den Aufbau eines fremden Belegs erkennt ein Sprachmodell gut,
rechnen kann es schlecht. Darum die Teilung:

  nummeriere   Der Beleg bekommt Zeilennummern und Spaltenbuchstaben wie ein Tabellenblatt.
  das Modell   schreibt nur Formeln: „F9..F12 = B*E“, „Z14 = 19%*Z13“, „D31 = C12“ (berechnet gegen geliefert). Es gibt keine Zahl aus dem Beleg wieder, also kann es keine erfinden oder verlesen.
  pruefe       Jede Formel wird mit den gedruckten Zahlen ausgerechnet. Ein Prozentsatz muss im Beleg stehen. Was sich nicht beweisen lässt, bleibt ohne Aussage.

Eine Abweichung ist bewiesen, wenn eine einzige berichtigte Zelle alle Rechnungen des Belegs aufgehen lässt. Brechen mehrere unabhängig voneinander, hat eher das Modell den Aufbau falsch verstanden: Status UNSICHER, kein Befund."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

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
        if self.breite.get(zeile, len(z)) != len(z):  # eine Zeile mit anderer Spaltenzahl hat keine sichere Lage unter der Überschrift
            return None
        return _wert(z[i]) if i < len(z) else None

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

    @property
    def je_zeile(self) -> bool:
        return bool(re.search(r"(?<![A-Z(:,])[A-Z](?![A-Z\d(])", self.formel))


def lies_regeln(regeln: list[str]) -> list[Regel]:
    aus = []
    for r in regeln[:MAX_REGELN]:
        m = re.fullmatch(r"\s*([A-Z])(\d{1,3})(?:\.\.[A-Z](\d{1,3}))?\s*=\s*(.+?)\s*", r)
        if m and int(m[3] or m[2]) >= int(m[2]):
            aus.append(Regel(r, m[1], int(m[2]), int(m[3] or m[2]), m[4].replace(" ", "")))
    return aus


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

    _null_erlaubt = True

    @staticmethod
    def _prozent(x: Decimal | None, zeichen: str) -> Decimal | None:
        return x / 100 if zeichen and x is not None else x

    def _summe(self, inhalt: str) -> Decimal:
        s, n = D(0), 0
        for teil in inhalt.split(","):
            m = re.fullmatch(r"([A-Z])(\d+)(?::([A-Z])(\d+))?", teil)
            if not m:
                raise Unbeweisbar(f"SUMME({inhalt})")
            for k in range(int(m[2]), int(m[4] or m[2]) + 1):
                if (x := self.zelle(m[1], k)) is not None:
                    s, n = s + x, n + 1
        if not n:
            raise Unbeweisbar("leere Summe")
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
    ziele = {(r.spalte, k) for r in regeln for k in range(r.von, r.bis + 1)}
    for r in regeln:
        bis = r.bis
        if r.je_zeile and r.bis > r.von:  # endet die Zeilenregel zu früh, gilt sie auch für die Zeilen derselben Tabelle darunter
            while b.kopf.get(bis + 1) == b.kopf.get(r.von) is not None and (r.spalte, bis + 1) not in ziele and ("Z", bis + 1) not in ziele and b.wert(r.spalte, bis + 1) is not None and not N._SUMME.fullmatch(b.name(bis + 1)):
                bis += 1
        for k in range(r.von, bis + 1):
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


def _brauchbar(b: Blatt, regeln: list[Regel]) -> tuple[list[Regel], int]:
    """Regeln, die der Beleg trägt: Eine Zeilenregel muss in den meisten Zeilen aufgehen, ein Prozentsatz muss dastehen. Dazu, wie viele das Modell falsch verstanden hat."""
    gut, schlecht = [], 0
    for r in dict.fromkeys(regeln):
        g = _glieder(b, [r])
        if not g:
            continue
        falsch = sum(not x.geht for x in g)
        if not _prozente_belegt(b, r) or not _gleiche_art(b, r, g[0]) or r.je_zeile and len(g) > 1 and (falsch > max(1, len(g) // 4) or len(g) - falsch < 1):
            schlecht += 1
            continue
        gut.append(r)
    return gut, schlecht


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
    zellen = {*g.benutzt, g.ziel}
    return any(x.geht and (x.regel == g.regel or zellen & {*x.benutzt, x.ziel}) for x in glieder if x is not g)


def pruefe(b: Blatt, regeln: list[str]) -> Ergebnis:
    """Beweist oder widerlegt die Rechnungen des Belegs."""
    gelesen, schlecht = _brauchbar(b, lies_regeln(regeln))
    zwischen = [r for r in gelesen if _zwischen_belegen(b, r)]
    innen = [r for r in gelesen if r not in zwischen]
    glieder = _glieder(b, innen)
    offen = [g for g in glieder if not g.geht]
    befunde: list[N.Befund] = []
    if offen:
        if (g := _ein_fehler(b, innen, offen)) is None:
            return Ergebnis("UNSICHER", (), len(glieder), f"{len(offen)} Rechnungen gehen nicht auf, keine einzelne Berichtigung erklärt sie")
        if not _gestuetzt(g, glieder):
            return Ergebnis("UNSICHER", (), len(glieder), "eine Rechnung geht nicht auf, und keine andere bestätigt, dass sie so gemeint ist")
        befunde.append(_befund(b, innen, g))
    elif len(glieder) >= 2:
        namen = {b.beleg[g.zeile] for g in glieder}
        befunde.append(N.Befund(f"Nachgerechnet in {' und '.join('„' + b.namen[k] + '“' for k in sorted(namen))}, stimmt: {len(glieder)} Rechnungen aus {len(innen)} Regeln.", True, "beleg"))
    vergleich = _vergleich(b, zwischen)
    if vergleich is None:
        return Ergebnis("UNSICHER", tuple(befunde), len(glieder), "die Zuordnung zwischen den Belegen trägt nicht")
    befunde += vergleich
    return Ergebnis("SICHER" if befunde else "UNSICHER", tuple(befunde), len(glieder) + len(zwischen), f"{schlecht} Regeln verworfen" if schlecht else "")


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
    schwer = (fortlaufend or N._verschrieben(soll, ist)) and not _anders_erklaert(b, g)
    punkt = N.Punkt(b.name(g.zeile), (soll, ist), soll, ist)
    kopf = "Nachgerechnet" if schwer else "Fällt auf"
    return N.Befund(f"{kopf} in „{b.namen[b.beleg[g.zeile]]}“{', passt nicht' if schwer else ''}: {text}.{folge}", not schwer, "beleg", (punkt,), auffaellig=not schwer)


def _anders_erklaert(b: Blatt, g: Glied) -> bool:
    """Ergibt sich die gedruckte Summe, wenn ein Summand fehlt? Dann ist er vielleicht mit Absicht nicht dabei."""
    if "SUMME" not in g.regel.formel:
        return False
    return any((x := b.wert(*z)) is not None and x and abs(abs(g.soll - x) - abs(g.ist)) <= D("0.0101") for z in g.benutzt)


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


def _vergleich(b: Blatt, regeln: list[Regel]) -> list[N.Befund] | None:
    """Gleichungen zwischen zwei Belegen: Mengen, Preise, Stunden. None, wenn zu viele nicht passen: Dann hat das Modell die Belege falsch zugeordnet."""
    glieder = _glieder(b, regeln)
    if not glieder:
        return []
    offen = [g for g in glieder if not g.geht]
    if len(offen) > max(1, len(glieder) // 3):
        return None
    if not offen:
        return [N.Befund(f"Verglichen „{b.namen[0]}“ gegen „{b.namen[-1]}“: {len(glieder)} Angaben, alle gleich.", True, "mengen", gleich=tuple(N.Punkt(b.name(g.zeile), (g.ist,), g.soll, g.ist) for g in glieder))]
    teile, punkte = [], []
    for g in offen:
        s = _stil(b, g.zeile)
        zeige = s.geld if g.soll != g.soll.to_integral_value() and g.ist != g.ist.to_integral_value() else s.zahl
        quelle = next((z for z in g.benutzt if b.beleg[z[1]] != b.beleg[g.zeile]), None)
        woher = b.namen[b.beleg[quelle[1]]] if quelle else ""
        teile.append(f"{_wort(b, *g.ziel)}: in „{woher}“ {zeige(g.soll)}, in „{b.namen[b.beleg[g.zeile]]}“ {zeige(g.ist)}, Unterschied {zeige(abs(g.soll - g.ist))}")
        punkte.append(N.Punkt(b.name(g.zeile), (abs(g.soll - g.ist), g.soll, g.ist), g.soll, g.ist))
    return [N.Befund("Verglichen, Unterschiede: " + "; ".join(teile) + ".", False, "mengen", tuple(punkte), gleich=tuple(N.Punkt(b.name(g.zeile), (g.ist,), g.soll, g.ist) for g in glieder if g.geht))]
