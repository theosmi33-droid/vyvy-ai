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

SYSTEM = """Du bekommst Bürobelege als nummerierte Zeilen. Vor jeder Zahl steht ihr Buchstabe: In Zeile 9 heißt „F:32,00“ F9. Unter einer Tabelle hat der letzte Betrag einer Zeile den Buchstaben Z, davor stehen Y, X, W.
Schreibe die Rechnungen, die auf diesen Belegen gelten müssen, als Formeln. Rechne nichts aus und prüfe nichts. Schreibe keine Zahlen aus dem Beleg ab, außer Prozentsätzen.

Schreibweise:
- F9..F12 = B*E   gilt in jeder Zeile von 9 bis 12: F ist B mal E. Drei Faktoren: B*C*E. Nur wenn es eine Rabattspalte D gibt: B*E*(1-D%).
- H6..H12 = H^+E-F   H^ ist H aus der Zeile davor (laufender Bestand). Uhrzeiten: F5..F9 = D-C-E/60 (Pause E in Minuten).
- Z14 = SUMME(F9:F12)   die Summe über alle Posten. Nur bestimmte Zeilen: SUMME(F9,F11). Kommen zur Summe weitere Beträge: Z17 = Z14+Z15+Z16.
- Z15 = -5%*Z14 (Rabatt), Z17 = 19%*Z16 (Steuer auf netto), Z17 = Z16*19/119 (Steuer im Preis enthalten), Z18 = X18*Y18 (Menge mal Preis in der Zeile).
- Zwei Belege: D31 = C12 heißt, die Menge in Zeile 31 muss gleich der in Zeile 12 sein (derselbe Artikel, auch wenn er etwas anders heißt); ebenso der Einzelpreis. B31 = Z20 heißt, die berechneten Stunden sind die Summe des Zettels. Summen und Gesamtbeträge zweier Belege nicht gleichsetzen.
Schreibe für jede Tabelle die Zeilenregel, für jede Zeile mit einem Betrag unter der Tabelle eine Formel, für jeden Artikel, der in beiden Belegen steht, die Gleichung der Menge und, wenn beide Preise nennen, des Preises.
Antworte nur mit JSON: {"regeln":["…","…"]}"""

BEISPIELE = [
    ("""BELEG 1 (rechnung.pdf)
1: Fahrradladen Speiche, Rechnung 71
2: [A] Nr [B] Teil [C] Anz. [D] à [E] Rab. [F] €
3: A:1 | Schlauch 28" | C:4 | D:6,50 | E:10 % | F:23,40
4: A:2 | Kette | C:1 | D:24,00 |  | F:24,00
5: Summe Teile | Z:47,40
6: Arbeitszeit X:1,5 Std. × Y:40,00 | Z:60,00
7: Netto | Z:107,40
8: 19 % Umsatzsteuer | Z:20,41
9: Bitte zahlen | Z:127,81""",
     '{"regeln":["F3..F4 = C*D*(1-E%)","Z5 = SUMME(F3:F4)","Z6 = X6*Y6","Z7 = Z5+Z6","Z8 = 19%*Z7","Z9 = Z7+Z8"]}'),
    ("""BELEG 1 (bestellung.xlsx)
1: Bestellung an Papier Meier
2: [A] Artikel [B] Stück [C] EK
3: Heft A5 | B:40 | C:0,80
4: Mappe blau | B:25 | C:1,10
BELEG 2 (rechnung.docx)
5: Rechnung 2207, Papier Meier
6: [A] Pos [B] Bezeichnung [C] Menge × Preis [D] Betrag
7: A:1 | Schulheft A5 kariert | C:40 × E:0,80 | D:32,00
8: A:2 | Mappe blau | C:25 × E:1,10 | D:27,50
9: Gesamt inkl. MwSt. | Z:59,50
10: enthaltene MwSt. 19 %: Y:9,50, netto Z:50,00""",
     '{"regeln":["D7..D8 = C*E","Z9 = SUMME(D7:D8)","Y10 = Z9*19/119","Z10 = Z9-Y10","C7 = B3","C8 = B4","E7 = C3","E8 = C4"]}'),
    ("""BELEG 1 (zeiten.xlsx)
1: Arbeitszeit KW 9
2: [A] Tag [B] von [C] bis [D] Pause Min [E] Std
3: Mo | B:07:00 | C:15:30 | D:30 | E:8,00
4: Di | B:07:00 | C:12:00 | D:0 | E:5,00
5: Summe | Z:13,00
BELEG 2 (rechnung.pdf)
6: A:13 Std Montage Y:52,00 Z:676,00
7: A:1 Pauschale Anfahrt Y:35,00 Z:35,00
8: Total | Z:711,00""",
     '{"regeln":["E3..E4 = C-B-D/60","Z5 = SUMME(E3:E4)","Z6..Z7 = A*Y","Z8 = SUMME(Z6:Z7)","A6 = Z5"]}'),
    ("""BELEG 1 (kasse.xlsx)
1: Vereinskasse
2: [A] Datum [B] Zweck [C] Ein [D] Aus [E] Stand
3: 01.03. | Anfang |  |  | E:120,00
4: 04.03. | Beiträge | C:60,00 |  | E:180,00
5: 09.03. | Porto |  | D:12,40 | E:167,60
6: Summe |  | C:60,00 | D:12,40 | """,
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
    zahlen: dict[int, dict[str, str]] = field(default_factory=dict)  # Zeile -> Buchstabe -> gedruckte Zahl
    beleg: dict[int, int] = field(default_factory=dict)  # Zeile -> Beleg 0, 1 …
    kopf: dict[int, int] = field(default_factory=dict)  # Tabellenzeile -> Zeile ihrer Überschrift
    dazu: dict[tuple[int, str], int] = field(default_factory=dict)  # (Kopfzeile, Buchstabe) -> Spalte, in der eine zweite Zahl steht („7,75 Std. × 38,60 €“)
    namen: list[str] = field(default_factory=list)
    text: str = ""

    def gedruckt(self, spalte: str, zeile: int) -> str:
        z = self.zahlen.get(zeile) or {}
        if spalte in z or zeile in self.kopf and sum(bool(c) for c in self.zellen[zeile]) > 2:
            return z.get(spalte, "")
        return next(iter(z.values())) if len(z) == 1 else ""  # eine Summenzeile hat meist nur einen Betrag, den meint jeder Buchstabe

    def wert(self, spalte: str, zeile: int) -> Decimal | None:
        return _wert(self.gedruckt(spalte, zeile))

    def tabellenzeile(self, zeile: int) -> bool:
        return zeile in self.kopf and sum(bool(c) for c in self.zellen[zeile]) > 2

    def leer(self, spalte: str, zeile: int) -> bool:
        z, i = self.zellen.get(zeile) or [], ord(spalte) - 65
        return zeile in self.kopf and i < len(z) and not z[i].strip("-–— ")

    def name(self, zeile: int) -> str:
        z = self.zellen.get(zeile, [])
        if len(z) == 1:
            return re.sub(r"\s+", " ", re.sub(rf"(?:{N._CUR}\s*)?[-–]?(?<![\w.,]){N._Z}(?![\w,.]*\d)(?:\s*{N._CUR})?", "", z[0], flags=re.I)).strip(" :,|")[:70] or f"Zeile {zeile}"
        worte = [c for c in z if c and _wert(c) is None and re.search(r"[A-Za-zÄÖÜäöü]{2}", c)]
        return (max(worte, key=len) if len(z) > 2 and worte else worte[0] if worte else f"Zeile {zeile}")[:70]

    def titel(self, spalte: str, zeile: int) -> str:
        k = self.kopf.get(zeile)
        z = self.zellen.get(k, []) if k else []
        i = self.dazu.get((k or 0, spalte), ord(spalte) - 65)
        return z[i].strip() if i < len(z) else ""


def _wert(c: str, hinten: bool = True) -> Decimal | None:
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
    return N._betrag(m[1]) if hinten and (m := re.search(rf"(?:^|[\s:=])((?:{N._CUR}\s*)?[-–]?\s?{N._G}(?:\s*{N._CUR})?)$", c, re.I)) else None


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


_IM_TEXT = re.compile(rf"""(?<![\w.,/§:'’-])(?P<z>(?:{N._CUR}\s*)?[-–]?\s?(?:{N._G}|\d{{1,4}}(?:[.,]\d{{1,3}})?))(?P<nach>\s*{N._CUR}|(?=(?:\s*[A-Za-zÄÖÜäöü²³]+\.?){{0,2}}\s*(?:×|x|\*|à|a|zu|@)\s*(?:{N._CUR}\s*)?\d)|(?![\w]|[.,:/-]\d|\s*%|\.\s?[A-Z]?[a-zä]*\s?\d{{4}}))""", re.I)


def _im_text(t: str) -> list[tuple[int, int, str]]:
    """Zahlen in einem Text, mit denen man rechnen kann: Beträge, Mengen vor oder nach einem Malzeichen, Dezimalzahlen. Daten, Kennungen und Prozentsätze gehören nicht dazu."""
    if re.search(r"(?i)\biban\b|\bbic\b|\btel\b|steuernummer|\bust-?id|\buid\b|\bhr[ab]\b|@", t):
        return []
    aus = []
    for m in _IM_TEXT.finditer(t):
        roh, davor = m["z"], t[: m.start("z")].rstrip()
        geld = bool(re.search(r"[.,]\d{2}$", roh)) and not re.match(r"\s*(?:\.|uhr|h\b)", t[m.end("z"):], re.I)
        mal = bool(re.search(r"(?:×|\bx|\*|\bà|@)\s*$", davor, re.I)) or bool(re.match(rf"(?:\s*[A-Za-zÄÖÜäöü²³]+\.?){{0,2}}\s*(?:×|x|\*|à|zu|@)\s*(?:{N._CUR}\s*)?\d", t[m.end("z"):], re.I))
        if geld or mal or re.search(r"[.,]\d{1,3}$", roh) and not re.search(r"\d[.,]$", davor):
            a = m.start("z") + len(roh) - len(roh.lstrip())
            aus.append((a, m.end("z"), roh.strip()))
    return aus


def _adressiere(b: Blatt, nr: int, zellen: list[str], tabelle: bool, kopf: int | None) -> str:
    """Schreibt vor jede Zahl ihren Buchstaben und merkt sich beides."""
    zahlen: dict[str, str] = {}
    aus = []
    if tabelle:
        frei = len(zellen)
        for i, c in enumerate(zellen):
            stellen = [] if _wert(c, False) is not None else _im_text(c)
            if _wert(c, False) is not None:
                zahlen[chr(65 + i)] = c
                aus.append(f"{chr(65 + i)}:{c}")
                continue
            if len(stellen) >= 2 and frei < 21 and kopf is not None:
                buchstaben = [chr(65 + i), *(chr(65 + frei + n) for n in range(len(stellen) - 1))]
                frei += len(stellen) - 1
                b.dazu.update({(kopf, x): i for x in buchstaben})
                zahlen.update(zip(buchstaben, (x[2] for x in stellen), strict=False))
                for (a, _, _), x in reversed(list(zip(stellen, buchstaben, strict=False))):
                    c = f"{c[:a]}{x}:{c[a:]}"
            aus.append(c[:80])
        b.zahlen[nr] = zahlen
        return " | ".join(aus)
    teile: list[tuple[int, int, str]] = []  # (Zelle, Stelle, Zahl) von links nach rechts
    for i, c in enumerate(zellen):
        if _wert(c, False) is not None and not re.fullmatch(r"[\d.,]+\s*%", c.strip()) and (N._stellen(c) or len(zellen) > 1):
            teile.append((i, 0, c))
        else:
            teile += [(i, a, x) for a, _, x in _im_text(c)]
    vorn = zellen[0]
    if len(teile) >= 2 and teile[0][1] and re.match(r"\d{1,4}\s+\D", vorn) or len(teile) >= 2 and re.match(rf"{N._Z}\s+[A-Za-zÄÖÜäöü]", vorn) and not re.match(r"\d{1,2}\.\s*\D|\d{5}\b", vorn):
        m = re.match(N._Z, vorn)
        teile = [t for t in teile if (t[0], t[1]) != (0, 0)]
        zahlen["A"] = m[0]
        erste = [(0, 0, "A")]
    else:
        erste = []
    letzte = teile[-6:]
    marken = erste + [(i, a, "ZYXWVU"[len(letzte) - 1 - n]) for n, (i, a, _) in enumerate(letzte)]
    zahlen.update({"ZYXWVU"[len(letzte) - 1 - n]: x for n, (_, _, x) in enumerate(letzte)})
    neu = list(zellen)
    for i, a, x in sorted(marken, reverse=True):
        neu[i] = f"{neu[i][:a]}{x}:{neu[i][a:]}"
    b.zahlen[nr] = zahlen
    return " | ".join(c[:170] for c in neu if c)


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
            ist_kopf = len(voll) >= 3 and all(_wert(c) is None for c in voll) and len(zellen) <= 20
            if ist_kopf and (kopf is None or len(zellen) != breite or nr - 1 not in b.kopf):
                kopf, breite = nr, len(zellen)
            elif ist_kopf and kopf is not None and sum(len(c) > 25 for c in voll) == 0 and not b.zahlen.get(nr - 1):
                kopf = nr
            b.zellen[nr] = zellen
            if len(voll) >= 3 and kopf is None and len(zellen) <= 20:
                kopf, breite = nr, len(zellen)  # eine Tabelle ohne Überschrift: Die erste Zeile trägt die Buchstaben
            if kopf is not None and len(zellen) == breite and nr != kopf:
                b.kopf[nr] = kopf
            if nr == kopf and ist_kopf:
                aus.append(f"{nr}: " + " ".join(f"[{chr(65 + i)}] {c}".rstrip() for i, c in enumerate(zellen)))
                b.zahlen[nr] = {}
            else:
                if nr == kopf:
                    b.kopf[nr] = nr
                aus.append(f"{nr}: " + _adressiere(b, nr, zellen, len(zellen) == breite and kopf is not None and breite >= 3, kopf))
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
            formel = re.sub(r"\*\(1[-+]0%\)", "", formel)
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
        if spalte not in (self.b.zahlen.get(zeile) or {}) and self.b.wert(spalte, zeile) is not None:
            spalte = next(iter(self.b.zahlen[zeile]))  # derselbe Betrag unter seinem richtigen Buchstaben
        self.benutzt.add((spalte, zeile))
        return self.ersatz[(spalte, zeile)] if (spalte, zeile) in self.ersatz else self.b.wert(spalte, zeile)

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
                self._ist_satz(m[4], int(m[5]), m[6])
                teile.append(self._prozent(self._da(m[4], int(m[5])), m[6]))
            elif m[7]:
                if self.b.leer(m[7], zeile) and not m[8] and "*" in formel:
                    raise Unbeweisbar("ein Faktor fehlt")  # „pauschal“: ohne Menge oder Preis ist nichts zu multiplizieren
                self._ist_satz(m[7], zeile, m[8])
                teile.append(self._prozent(self._da(m[7], zeile), m[8]))
            elif m[9]:
                teile.append(self._prozent(N._zahl(m[9]), m[10]))
            else:
                teile.append(m[11])
        wert, rest = self._ausdruck(teile, 0)
        if rest != len(teile):
            raise Unbeweisbar("Klammer")
        return wert

    def _ist_satz(self, spalte: str, zeile: int, prozent: str) -> None:
        if prozent and (x := self.b.wert(spalte, zeile)) is not None and "%" not in self.b.gedruckt(spalte, zeile) and not (abs(x) <= 100 and re.search(r"(?i)%|rab|nachl|ust|mwst|satz", self.b.titel(spalte, zeile))):
            raise Unbeweisbar(f"{spalte}{zeile} ist kein Prozentsatz")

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
                if k > int(m[2]) and int(m[2]) in self.b.kopf and (not self.b.tabellenzeile(k) and _SUMMENZEILE.search(self.b.name(k)) or N._UEBERTRAG.match(self.b.name(k))):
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
            x, i = (x + y if t[i] == "+" else x - abs(y)), k  # „- 1.500,00“ wird abgezogen, nicht zweimal verneint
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
                dazu = replace(r, von=reihen[-1] + 1, bis=reihen[-1] + 1, zeilen=(reihen[-1] + 1,))
                bau = lambda k: (frozenset(b.zahlen.get(k, {})), bool(re.search(r"\d", b.zellen[k][0])))  # noqa: E731
                if bau(reihen[-1] + 1) != bau(r.bis) and not all(x.geht for x in _glieder(b, [dazu], ersatz)):
                    break  # was das Modell nicht genannt hat und nicht aufgeht, ist eher eine Summenzeile als ein Fehler
                reihen.append(reihen[-1] + 1)
        for k in reihen:
            if b.beleg.get(k) != b.beleg.get(r.von) or r.je_zeile and (r.von in b.kopf and not b.tabellenzeile(k) or r.bis > r.von and _SUMMENZEILE.search(b.name(k)) and "^" in r.formel):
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
            n = 2 if N._stellen(b.gedruckt(r.spalte, k)) or soll != soll.to_integral_value() else 0
            aus.append(Glied(r, k, soll.quantize(D(1).scaleb(-n), N.ROUND_HALF_UP), ist, frozenset(rechner.benutzt)))
    return aus


_FEST = {"1", "15", "24", "30", "45", "60", "100"}


def _missverstanden(b: Blatt, r: Regel, g: Glied) -> bool:
    """Bricht eine einzelne Rechnung, weil das Modell eine falsche Stelle meint? Dann sagt sie nichts über den Beleg. Verstanden ist eine Stelle, wenn ihre Form eindeutig ist (der Prozentsatz steht in der Zeile selbst, die Glieder
    stehen lückenlos darüber, die Summe geht über die ganze Spalte) und keine andere gedruckte Zahl den Wert erklärt."""
    f, a, c = r.formel, abs(g.soll), abs(g.ist)
    if re.fullmatch(r"-?[A-Z]\d+", f) and not _uebertrag(b, g) or any(z == g.ziel for z in g.benutzt) or _abgeschrieben(b, g):
        return True
    if _uebertrag(b, g):
        return False
    if not c or not a or not D("0.2") <= a / c <= 5 and not N._verschrieben(a, c):
        return True
    if any(x is not None and abs(abs(x) - a) <= D("0.0101") for s, t in b.zahlen.get(g.zeile, {}).items() if s != r.spalte for x in [_wert(t)]):
        return True
    spiel = D("0.0101")
    if m := re.fullmatch(r"SUMME\(([A-Z])(\d+):[A-Z](\d+)\)", f):
        kopf = b.kopf.get(int(m[2]))
        zeilen = [k for k in b.kopf if b.kopf[k] == kopf and b.tabellenzeile(k) and b.wert(m[1], k) is not None and k != g.zeile and not _SUMMENZEILE.search(b.name(k)) and k != kopf] if kopf is not None else []
        ganz = not zeilen or int(m[2]) <= min(zeilen) and int(m[3]) >= max(zeilen)
        summanden = [abs(x) for z in g.benutzt if (x := b.wert(*z))]
        return not ganz or not N._verschrieben(a, c) and not any(abs(abs(a - c) - n * x) <= spiel for x in summanden for n in (1, 2))
    if "SUMME" in f:
        return True
    betraege = {abs(x) for k in b.zellen if b.beleg[k] == b.beleg[g.zeile] and k != g.zeile for t in b.zahlen.get(k, {}).values() if N._stellen(t) and (x := _wert(t)) is not None}
    if m := re.search(r"(\d+(?:[.,]\d+)?)%\*([A-Z])(\d+)|([A-Z])(\d+)\*(\d+(?:[.,]\d+)?)/", f):
        satz, grund = N._zahl(m[1] or m[6]), int(m[3] or m[5])
        eigener = satz in {N._zahl(x) for x in re.findall(r"(\d+(?:[.,]\d+)?)\s*%", " ".join(b.zellen[g.zeile]))}
        basis = b.wert(*next(z for z in g.benutzt if z[1] == grund)) if any(z[1] == grund for z in g.benutzt) else None
        if any(N._stellen(t) == 2 and s != r.spalte for s, t in b.zahlen.get(g.zeile, {}).items()) and grund != g.zeile:
            return True  # die Grundlage steht in der Zeile selbst („13 % von 1.744,00“)
        fremd = any(x and x != abs(basis or 0) and any(abs(x * satz / t - c) <= spiel for t in (D(100), 100 + satz)) for x in betraege)
        return fremd or not (N._verschrieben(a, c) or _anderer_satz(g, b) or eigener and 0 < g.zeile - grund <= 2)
    if re.fullmatch(r"-?[A-Z]\d+(?:[-+][A-Z]\d+)+", f):
        zeilen = sorted(z[1] for z in g.benutzt)
        eigene = [abs(x) for z in g.benutzt if (x := b.wert(*z)) is not None]
        if any(abs(abs(x + v * y) - c) <= spiel for x in eigene for y in betraege if y != c and x != c for v in (1, -1) if y not in (0, x)) and not N._verschrieben(a, c):
            return True
        return not (N._verschrieben(a, c) or zeilen == list(range(zeilen[0], zeilen[-1] + 1)) and zeilen[-1] == g.zeile - 1 or any(abs(abs(a - c) - n * x) <= spiel for x in eigene for n in (1, 2)))
    return any(z[1] != g.zeile for z in g.benutzt)  # ein Produkt gilt innerhalb seiner Zeile


def _uebertrag(b: Blatt, g: Glied) -> bool:
    """„Endbestand September“ und „Übertrag aus September“ sind dieselbe Zahl, weiter unten noch einmal gedruckt."""
    return bool(re.fullmatch(r"[A-Z]\d+", g.regel.formel)) and N._verschrieben(abs(g.soll), abs(g.ist)) and any(re.search(r"(?i)übertrag|vortrag|anfangsbestand|endbestand", b.name(k)) for k in (g.zeile, *(z[1] for z in g.benutzt)))


def _abgeschrieben(b: Blatt, g: Glied) -> bool:
    """Eine Zahl in der Formel, die das Modell abgeschrieben hat, trägt nur einen Zahlendreher, und nur, wenn sie auf dem Beleg steht („0,30 € je km“ in der Überschrift)."""
    ohne = re.sub(r"\*[\d.,]+/[\d.,]+|/\(100\+[\d.,]+\)|\*[\d.,]+/\(100\+[\d.,]+\)", "", g.regel.formel)
    text = " ".join(c for k, z in b.zellen.items() if b.beleg[k] == b.beleg[g.zeile] for c in z)
    return any(x not in _FEST and not (N._verschrieben(abs(g.soll), abs(g.ist)) and re.search(rf"(?<![\d.,]){re.escape(x)}(?![\d.,]*\d)", text)) for x in re.findall(r"(?<![A-Z\d.,:(])(\d+(?:[.,]\d+)?)(?![\d.,]*%)", ohne))


def _anderer_satz(g: Glied, b: Blatt) -> bool:
    """Ergibt sich der gedruckte Betrag aus derselben Grundlage mit einem anderen glatten Prozentsatz? Dann ist die Stelle verstanden und der Satz falsch."""
    grund = next((abs(x) for z in g.benutzt if (x := b.wert(*z))), None)
    if not grund:
        return False
    satz = abs(g.ist) / grund * 100
    return any(abs(x * 2 - (x * 2).to_integral_value()) <= D("0.01") or x.quantize(D("0.1")) in (D("7.7"), D("8.1"), D("2.6"), D("3.8")) and abs(x - x.quantize(D("0.1"))) <= D("0.01") for x in (satz, satz * 100 / (100 - satz) if satz < 60 else satz))


_SUMMENZEILE = re.compile(r"(?i)\b(?:summen?|zwischensumme|total|gesamt|endbestand|übertrag|saldo)\b")


def _brauchbar(b: Blatt, regeln: list[Regel]) -> tuple[list[Regel], int]:
    """Regeln, die der Beleg trägt: Eine Zeilenregel muss in den meisten Zeilen aufgehen, ein Prozentsatz muss dastehen. Dazu, wie viele das Modell falsch verstanden hat."""
    gut, schlecht = [], 0
    for r in dict.fromkeys(regeln):
        g = _glieder(b, [r])
        if not g:
            continue
        falsch = sum(not x.geht for x in g)
        bruch = next((x for x in g if not x.geht), None)
        if bruch is not None and not _zwischen_belegen(b, r) and (_missverstanden(b, r, bruch) if not r.je_zeile else _abgeschrieben(b, bruch) or any((b.kopf.get(z[1]), z[0]) in b.dazu for z in bruch.benutzt) and not N._verschrieben(abs(bruch.soll), abs(bruch.ist)) or not D("0.1") <= abs(bruch.soll) / (abs(bruch.ist) or 1) <= 10):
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
        grund, steuer = b.wert(zelle[0], int(zelle[1:])), b.wert(r.spalte, r.von)
        if not _passt(b, anders)[0] or grund is None or steuer is None:
            return r
        dritte = abs(grund) + abs(steuer) if m[2] else abs(grund) - abs(steuer)  # netto + Steuer = brutto steht auf dem Beleg, sonst wäre „19 % auf den Bruttobetrag“ kein Fehler mehr
        gedruckt = {abs(x) for k in b.zellen if b.beleg[k] == b.beleg[r.von] for t in b.zahlen.get(k, {}).values() if (x := _wert(t)) is not None}
        nahe = any(abs(dritte - x) <= D("0.06") for x in gedruckt)
        return anders if nahe or not m[2] and re.search(r"(?i)darin|enthalten|inkl|davon", " ".join(b.zellen[r.von])) else r
    if re.fullmatch(r"-?[A-Z]\d+(?:[-+][A-Z]\d+)+", r.formel):
        return next((x for x in _andere_kette(b, r) if _passt(b, x)[0]), r)
    if m := re.fullmatch(r"SUMME\(([A-Z])(\d+):[A-Z](\d+)\)", r.formel):
        return next((x for x in _andere_bereiche(b, r, int(m[2]), int(m[3])) if _passt(b, x)[0]), r)
    return _andere_spalten(b, r, gut, n) if r.je_zeile else r


def _andere_kette(b: Blatt, r: Regel):
    """„Z14 = Z12+Z13“ kann die Rundungszeile meinen: Dann ist erst die Zeile darunter die Summe, mit der Rundung."""
    if (r.spalte, r.von + 1) and b.beleg.get(r.von + 1) == b.beleg.get(r.von) and N._RUNDUNG.match(b.name(r.von)):
        yield replace(r, von=r.von + 1, bis=r.von + 1, formel=f"{r.formel}+{r.spalte}{r.von}")


def _andere_bereiche(b: Blatt, r: Regel, von: int, bis: int):
    kopf = b.kopf.get(von) or b.kopf.get(bis)
    if kopf is None:
        return
    zeilen = [k for k in b.kopf if b.kopf[k] == kopf and k not in r.reihen and b.tabellenzeile(k)]
    for a, z in dict.fromkeys(((von, bis), (min(zeilen, default=von), max(zeilen, default=bis)))):
        for x in sorted({c for k in zeilen for c in b.zahlen.get(k, {})}):
            yield replace(r, formel=f"SUMME({x}{a}:{x}{z})")


def _andere_spalten(b: Blatt, r: Regel, gut: int, n: int) -> Regel:
    reihen = [k for k in r.reihen if b.tabellenzeile(k) or r.von not in b.kopf]
    spalten = sorted({c for k in reihen for c in b.zahlen.get(k, {})})[:9]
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

            wahl = [(gleich(x, y), x, y) for x in sorted(b.zahlen.get(paare[0][0].von, {})) for y in sorted(b.zahlen.get(paare[0][1], {}))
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
    return b.gedruckt(*z)


def _gleiche_art(b: Blatt, r: Regel, g: Glied) -> bool:
    """Eine Summe hat die Art ihrer Summanden: Stückzahlen ergeben keinen Betrag mit Cent."""
    if not re.fullmatch(r"SUMME\([^()]*\)", r.formel) or not N._stellen(_gedruckt(b, g.ziel)):
        return True
    return any(N._stellen(_gedruckt(b, z)) or ":" in _gedruckt(b, z) for z in g.benutzt)


def _gestuetzt(b: Blatt, g: Glied, glieder: list[Glied]) -> bool:
    """Ein Bruch zählt nur, wenn das Modell die Stelle nachweislich verstanden hat: Dieselbe Regel geht anderswo auf, oder eine aufgehende Rechnung benutzt eine seiner Zellen."""
    if g.regel.formel.startswith("SUMME(") and len(g.benutzt) >= 3 or _uebertrag(b, g):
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
        elif not _gestuetzt(b, g, glieder):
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
    spalten = {(b.kopf[z[1]], z[0]) for g in glieder for z in {*g.benutzt, g.ziel} if z[1] in b.kopf}
    offen = []
    for kopf in {b.kopf[k] for k in b.kopf if b.beleg[k] in belege}:
        zeilen = [k for k in b.kopf if b.kopf[k] == kopf and b.tabellenzeile(k) and k != kopf]
        for x in {c for k in zeilen for c in b.zahlen.get(k, {})}:
            werte = [w for k in zeilen if (w := b.wert(x, k)) is not None]
            if (kopf, x) not in spalten and len(werte) >= 2 and re.search(r"(?i)std|stunden|dauer|betrag|summe|gesamt|total|€|eur|chf", b.titel(x, zeilen[0])) and not re.search(r"(?i)pos|nr", b.titel(x, zeilen[0])):
                offen.append(kopf)
    return offen + [k for k, z in b.zellen.items() if b.beleg[k] in belege and k not in benutzt and not b.tabellenzeile(k) and 2 <= sum(bool(c) for c in z) <= 3 and any(N._stellen(x) == 2 for x in b.zahlen.get(k, {}).values())]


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
    zeige = lambda x: s.geld(x) if x != x.to_integral_value() or N._stellen(b.gedruckt(*g.ziel)) == 2 else s.zahl(x)  # noqa: E731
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
        return re.sub(r"\s*%$", "", b.gedruckt(spalte, zeile).strip() or "0") + ("%" if prozent else "")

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
    paar = lambda g: (g.regel.spalte, (_quelle(b, g) or ("", 0))[0])  # noqa: E731
    sicher = {paar(g) for gs in je_ziel.values() for g in gs if g.geht}  # gehen andere Zeilen in diesen Spalten auf, sind es die richtigen
    daneben = lambda g: paar(g) not in sicher and _daneben(b, g)  # noqa: E731
    glieder = [next((g for g in gs if g.geht or daneben(g)), gs[-1]) for gs in je_ziel.values()]  # nennt das Modell für eine Zelle zwei Gegenstücke, zählt das passende
    ohne = {k for r in regeln for k in r.reihen} - {g.zeile for g in glieder}
    if not glieder:
        return [], "kein Vergleich zwischen den Belegen ließ sich ausführen"
    unklar = [g for g in glieder if not (g.geht or daneben(g) or _vergleichbar(b, g))]
    glieder = [g for g in glieder if g not in unklar]
    ohne |= {g.zeile for g in unklar if not _SUMMENZEILE.search(b.name(g.zeile))} - {g.zeile for g in glieder}
    if not glieder:
        return [], "kein Vergleich zwischen den Belegen ließ sich ausführen"
    offen = [g for g in glieder if not (g.geht or daneben(g))]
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
        aus.append(N.Befund("Fällt auf, Unterschiede zwischen den Belegen: " + "; ".join(teile) + ". Ob das so vereinbart ist, steht nicht dabei. Bitte am Beleg nachsehen.", True, "mengen", tuple(punkte), auffaellig=True, gleich=gleich))
    hinweise = [*_andere_kennung(b, glieder), *_nur_in_einem(b, glieder, regeln), *_andere_prozente(b)]
    aus += [N.Befund(f"Fällt auf: {h} Bitte am Beleg nachsehen.", True, "mengen", auffaellig=True) for h in hinweise]
    if ohne:
        return aus, f"{len(ohne)} Zeilen ließen sich nicht vergleichen"
    if not aus:
        aus.append(N.Befund(f"Verglichen „{b.namen[0]}“ gegen „{b.namen[-1]}“: {len(glieder)} Angaben, alle gleich.", True, "mengen", gleich=gleich))
    return aus, ""


def _vergleichbar(b: Blatt, g: Glied) -> bool:
    """Zwei verschiedene Werte sind nur dann ein Unterschied, wenn sie dasselbe meinen: gleiche Art (Geld oder Menge) und keine Summenzeile mit anderem Umfang."""
    q = _quelle(b, g)
    if q is None or not re.fullmatch(r"[A-Z]\d+", g.regel.formel) and "SUMME" not in g.regel.formel:
        return False
    a, c = b.gedruckt(*g.ziel), b.gedruckt(*q)
    geld = [bool(re.search(N._CUR, x, re.I)) or bool(re.search(r"(?i)preis|betrag|gesamt|€|eur|chf|satz|summe|wert", b.titel(*z))) for x, z in ((a, g.ziel), (c, q))]
    menge = [bool(re.search(_MENGE, b.titel(*z))) and not re.search(N._CUR, x, re.I) for x, z in ((a, g.ziel), (c, q))]
    if geld[0] and not menge[0] and menge[1] or geld[1] and not menge[1] and menge[0]:
        return False
    summe = [bool(_SUMMENZEILE.search(b.name(z[1]))) and not b.tabellenzeile(z[1]) for z in (g.ziel, q)]
    return not all(summe) and (g.ist == 0 or D("0.1") <= abs(g.soll) / abs(g.ist) <= 10)


def _quelle(b: Blatt, g: Glied) -> Zelle | None:
    return next((z for z in sorted(g.benutzt) if b.beleg[z[1]] != b.beleg[g.zeile]), None)


def _daneben(b: Blatt, g: Glied) -> bool:
    """Steht der gesuchte Wert unter einem anderen Buchstaben derselben Zeile, hat das Modell nur den Buchstaben verwechselt. Eine laufende Nummer zählt nicht."""
    return any(s != g.regel.spalte and _wert(c) == g.soll and not any(b.kopf.get(k) == b.kopf.get(g.zeile) is not None and b.wert(s, k) == g.soll + (k - g.zeile) for k in (g.zeile - 1, g.zeile + 1)) for s, c in b.zahlen.get(g.zeile, {}).items())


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


_MENGE = r"(?i)menge|anz|stück|stk|geliefert|bestellt|berechnet|fl\.|flaschen|kist|kast|std|stunden|dauer|einheiten|gewicht|\bkm\b|\bkg\b|\btage?\b|nächte"


def _ist_menge(b: Blatt, g: Glied) -> bool:
    return bool(re.search(_MENGE, b.titel(g.regel.spalte, g.zeile))) or g.ist == g.ist.to_integral_value() and not N._stellen(_gedruckt(b, g.ziel))


def _andere_prozente(b: Blatt) -> list[str]:
    """Dieselbe Zeile unter der Tabelle mit einem anderen Prozentsatz („8 % Nachlass“ gegen „3 % Nachlass“)."""
    zeilen: dict[str, dict[int, set[str]]] = {}
    for k, z in b.zellen.items():
        if not b.tabellenzeile(k) and b.zahlen.get(k) and (m := re.search(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*%", b.name(k))):
            wort = re.sub(r"[^a-zäöüß]", "", re.sub(r"\d+(?:[.,]\d+)?\s*%", "", b.name(k)).lower())
            zeilen.setdefault(wort, {}).setdefault(b.beleg[k], set()).add(m[1])
    return [f"„{next(b.name(k) for k in b.zellen if b.beleg[k] == y and next(iter(je[y])) + ' %' in b.name(k).replace('%', ' %').replace('  ', ' '))}“ in „{b.namen[y]}“, in „{b.namen[x]}“ dagegen {next(iter(je[x]))} %."
            for je in zeilen.values() if len(je) == 2 for x, y in [sorted(je)] if len(je[x]) == len(je[y]) == 1 and N._zahl(next(iter(je[x]))) != N._zahl(next(iter(je[y])))]


# ---------------------------------------------------------------- der zweite Blick
BLICK_GRAMMATIK = r'''root ::= "{\"grund\":\"" zeichen{5,150} "\",\"urteil\":\"" ( "fehler" | "formel" | "erklaert" ) "\"}"
zeichen ::= [^"\\\n\r{}]
'''
MAX_BLICKE = 4


def kandidaten(b: Blatt, regeln: list[str]) -> list[Glied]:
    """Jede Rechnung, die nicht aufgeht, ohne Vorauswahl: Ob der Beleg falsch ist oder die Formel, beurteilt das Modell im zweiten Aufruf. Eine Regel, die in mehr als der Hälfte ihrer Zeilen bricht, ist keine."""
    gelesene = [r for r in lies_regeln(regeln) if _zwischen_belegen(b, r) or not re.fullmatch(rf"{r.spalte}\d+", r.formel) or b.kopf.get(int(r.formel[1:])) != b.kopf.get(r.von)]
    alle = list(dict.fromkeys(y for r in gelesene for y in (_gegenstueck(b, r) if _zwischen_belegen(b, r) else [_berichtige(b, r)])))
    aus: list[Glied] = []
    for r in [*(r for r in alle if not _zwischen_belegen(b, r)), *_spalten_der_paare(b, [r for r in alle if _zwischen_belegen(b, r)])]:
        glieder = _glieder(b, [r])
        offen = [g for g in glieder if not g.geht]
        if offen and len(offen) <= max(1, len(glieder) // 2) and not any(g.ziel in g.benutzt for g in offen):
            aus += offen[:2]
    return list({g.ziel: g for g in reversed(aus)}.values())[::-1][:MAX_BLICKE]


def _behauptung(b: Blatt, g: Glied) -> str:
    s = _stil(b, g.zeile)
    zeige = lambda x: s.geld(x) if x != x.to_integral_value() or N._stellen(b.gedruckt(*g.ziel)) == 2 else s.zahl(x)  # noqa: E731
    quelle = _quelle(b, g)
    if quelle and re.fullmatch(r"[A-Z]\d+", g.regel.formel):
        return f"In „{b.namen[b.beleg[quelle[1]]]}“ steht in Zeile {quelle[1]} ({b.name(quelle[1])}) {b.gedruckt(*quelle)}, in „{b.namen[b.beleg[g.zeile]]}“ in Zeile {g.zeile} ({b.name(g.zeile)}) {b.gedruckt(*g.ziel)}."
    return f"Zeile {g.zeile} ({b.name(g.zeile)}): {g.regel.formel} = {_in_worten(b, g, s)} = {zeige(abs(g.soll))}, gedruckt ist {b.gedruckt(*g.ziel)}."


def blick_nachrichten(b: Blatt, roh: str, g: Glied) -> list[dict]:
    """Die Frage hängt am ersten Gespräch: Der Beleg ist schon gelesen, gerechnet werden nur die neuen Zeilen."""
    frage = (f"Das Programm hat eine dieser Rechnungen ausgeführt, und sie geht nicht auf.\n{_behauptung(b, g)}\n"
             "Beurteile am Beleg:\n"
             "- fehler: Die Formel passt zu dieser Zeile, der gedruckte Wert ist falsch oder die Belege widersprechen sich.\n"
             "- formel: Die Formel passt nicht zu dieser Zeile, etwa weil sie eine andere Zeile, Spalte oder Bezugsgröße meint, Posten fehlen oder die Artikel nicht dieselben sind.\n"
             "- erklaert: Der Beleg erklärt den Unterschied selbst, etwa durch Mindestmenge, Pauschale, Vermerk, Rückstand, Aufmaß oder einen gerundeten Einzelpreis.\n"
             'Antworte mit {"grund":"ein kurzer Satz mit den Zeilen","urteil":"fehler, formel oder erklaert"}')
    return [*nachrichten(b), {"role": "assistant", "content": roh}, {"role": "user", "content": frage}]


def pruefe_mit_blick(b: Blatt, regeln: list[str], urteile: dict[Zelle, str]) -> Ergebnis:
    """Wie `pruefe`, aber ob ein Bruch zählt, sagt das Urteil des zweiten Aufrufs. Ein Unterschied bleibt ein Hinweis; „stimmt“ gibt es nur, wenn gar nichts offen ist."""
    offen = kandidaten(b, regeln)
    echte = [g for g in offen if urteile.get(g.ziel) == "fehler"]
    if not echte:
        e = pruefe(b, regeln)
        if offen or any(not x.stimmt or x.auffaellig for x in e.befunde):
            hinweise = tuple(x for x in e.befunde if x.auffaellig and "steht nur in" in x.text or x.auffaellig and "verschiedene Kennungen" in x.text)
            return Ergebnis("UNSICHER", hinweise, e.glieder, e.grund or "eine Rechnung geht nicht auf, der Beleg ist aber eher richtig")
        return e
    innen = [g for g in echte if not _zwischen_belegen(b, g.regel)]
    zwischen = [g for g in echte if g not in innen]
    befunde: list[N.Befund] = []
    if innen:
        haupt = _ein_fehler(b, [g.regel for g in innen], innen) or innen[0]
        befunde += [_befund(b, [g.regel for g in innen], g) for g in ([haupt] if haupt in innen and len(innen) > 1 and _ein_fehler(b, [g.regel for g in innen], innen) else innen[:2])]
    if zwischen:
        teile = " ".join(_behauptung(b, g) for g in zwischen[:4])
        punkte = tuple(N.Punkt(b.name(g.zeile), (abs(g.soll - g.ist), g.soll, g.ist), g.soll, g.ist) for g in zwischen[:4])
        befunde.append(N.Befund(f"Fällt auf, Unterschiede zwischen den Belegen: {teile} Bitte am Beleg nachsehen.", True, "mengen", punkte, auffaellig=True))
    return Ergebnis("SICHER", tuple(befunde), len(echte))
