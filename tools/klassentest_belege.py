#!/usr/bin/env python3
"""Klassentest zu Phase 1.1: Rechnet das Programm Belege, Tabellen und Mengen richtig nach, und schweigt es, wo nichts falsch ist?

Alles hier ist gewürfelt (fester Startwert): Betriebe, Artikel, Beträge, Aufbau. Nichts stammt aus einem der Fragensätze.

    python tools/klassentest_belege.py                     Zahlen je Klasse; Ende 1, wenn weniger als 95 % erkannt sind oder ein Gegenfall beanstandet wird
    python tools/klassentest_belege.py --zeige 5           dazu die ersten Fehlschläge mit Beleg und Befund
    python tools/klassentest_belege.py --start 7           andere Würfel

Ein Fehlerfall gilt als erkannt, wenn die Befunde ihn melden, als „passt nicht“ oder als „fällt auf“, und jede erwartete Angabe nennen (die richtige Zahl, die betroffene Zeile). Wie oft es nur „fällt auf“ heißt, steht dabei.
Ein Gegenfall gilt als bestanden, wenn weder eine Abweichung noch eine Auffälligkeit gemeldet wird."""

from __future__ import annotations

import argparse
import random
import sys
from collections import Counter
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

D = Decimal
WARE = [("Drehkippbeschlag", "Stk"), ("Zementsack 25 kg", "Sack"), ("Kabel 3x1,5 mm²", "Rolle"), ("Blumenerde 70 l", "Sack"), ("Latexhandschuhe Gr. 8", "Karton"), ("Aktenordner breit", "Stück"), ("Bremsscheibe vorn", "Stk"),
        ("Tischplatte Eiche", "Stück"), ("Servietten weiß", "Pack"), ("Druckerpatrone cyan", "Stk"), ("Espressobohnen", "kg"), ("Pflasterstein grau", "m²"), ("Schulheft liniert", "Pack"), ("Dachlatte 30x50", "m"),
        ("Reinigungskonzentrat 10 l", "Kanister"), ("Absperrband", "Rolle"), ("Netzteil 65 W", "Stk"), ("Verbandskasten", "Stück"), ("Sitzkissen", "Stück"), ("Türschließer", "Stk"), ("Folie stark", "Rolle"), ("Obstkiste", "Kiste")]
ARBEIT = [("Montagearbeiten", "Std"), ("Fliesen verlegen", "m²"), ("Beratung vor Ort", "Std"), ("Grundreinigung", "m²"), ("Schleifarbeiten", "Std"), ("Übersetzung", "Seite"), ("Heckenschnitt", "m"), ("Programmierung", "Std")]
PAUSCHAL = ["Anfahrt", "Entsorgung pauschal", "Einrichtung", "Versandkosten", "Kleinmaterial", "Baustellensicherung"]
FIRMA = ["Holzbau Rietmüller", "Praxisbedarf Vonderau", "Gartenhof Sellmaier", "Elektro Pischinger", "Druckerei Obexer", "Feinkost Tschudi", "Kanzlei Marwede", "Autohaus Grabner", "Verein Lindenhof", "Spedition Ohlrogge"]
STEUER = {"EUR": [("USt", 19), ("Umsatzsteuer", 19), ("MwSt", 7), ("USt", 20), ("Umsatzsteuer", 10)], "CHF": [("MWST", D("8.1")), ("MWST", D("2.6"))]}


def cent(x: D) -> D:
    return x.quantize(D("0.01"), ROUND_HALF_UP)


@dataclass
class Fall:
    klasse: str
    belege: list[tuple[str, str]]
    erwartet: list[str] = field(default_factory=list)  # leer: Gegenfall


class Wuerfel:
    def __init__(self, start: int) -> None:
        self.r = random.Random(start)

    def zahl(self, x: D, waehrung: str = "EUR", stellen: int = 2) -> str:
        s = f"{x:,.{stellen}f}"
        return s.replace(",", "'") if waehrung == "CHF" else s.replace(",", "X").replace(".", ",").replace("X", ".")

    def menge(self, x: D) -> str:
        return f"{x.normalize():f}".replace(".", ",")

    def posten(self, n: int, arbeit: bool = True) -> list[list]:
        """[Name, Einheit, Menge, Preis, Betrag]"""
        aus = []
        for name, einheit in self.r.sample(WARE + (ARBEIT if arbeit else []), n):
            m = D(self.r.randint(2, 60)) if einheit != "Std" else D(self.r.randint(4, 60)) / 2
            p = D(self.r.choice([self.r.randint(150, 9900), self.r.randint(20, 400) * 25, self.r.randint(3, 90) * 100])) / 100
            aus.append([name, einheit, m, p, cent(m * p)])
        return aus

    def anders(self, x: D, minimum: str = "0.5") -> D:
        """Ein falscher Betrag, wie er vorkommt: Zahlendreher, Tippfehler, vergessene Stelle."""
        while True:
            z = list(f"{x:.2f}".replace(".", ""))
            art = self.r.choice("dtz")
            if art == "d" and len(z) > 3:
                i = self.r.randrange(len(z) - 3)
                z[i], z[i + 1] = z[i + 1], z[i]
            elif art == "t":
                z[self.r.randrange(max(1, len(z) - 2))] = str(self.r.randint(1, 9))
            else:
                z = list(str(int("".join(z)) + self.r.choice([-1, 1]) * self.r.choice([500, 1000, 6000, 10000])))
            y = D("".join(z)) / 100 if "".join(z).isdigit() else x
            if y > 0 and abs(y - x) >= D(minimum):
                return y

    # ---------------------------------------------------------------- Rechnungen
    def rechnung(self, fehler: str = "", aufbau: str = "", waehrung: str = "", sonder: str = "") -> Fall:
        r, w = self.r, waehrung or self.r.choice(["EUR", "EUR", "EUR", "CHF"])
        z = lambda x: self.zahl(x, w)  # noqa: E731
        pos = self.posten(r.randint(2, 6))
        pausch = [[n, D(r.randint(15, 400))] for n in r.sample(PAUSCHAL, r.randint(0, 2))]
        name, satz = r.choice(STEUER[w])
        rabatt = D(0)
        if sonder == "zeilenrabatt":
            for p in pos[:1]:
                p.append(r.choice([5, 10, 15]))
                p[4] = cent(p[2] * p[3] * (100 - p[5]) / 100)
        if sonder == "je_hundert":
            pos[0][2], pos[0][3] = D(r.randint(3, 40) * 100), D(r.randint(200, 4000)) / 100
            pos[0][4] = cent(pos[0][2] * pos[0][3] / 100)
        if sonder == "gerundeter_preis":  # der Preis hat in Wahrheit vier Stellen
            pos[0][2], genau = D(r.randint(500, 5000)), D(r.randint(100, 900)) / 10000
            pos[0][3], pos[0][4] = cent(genau), cent(pos[0][2] * genau)
        if sonder == "gerundete_menge":
            pos[0][2], pos[0][3], pos[0][4] = D("1.33"), D(90), D("120.00")
        echt = {i: p[4] for i, p in enumerate(pos)}
        betroffen = None
        if fehler == "position":
            betroffen = r.randrange(len(pos))
            pos[betroffen][4] = self.anders(echt[betroffen])
        summe = sum((p[4] for p in pos), D(0)) + sum((p[1] for p in pausch), D(0))
        if sonder == "nachlass":
            rabatt = cent(summe * 5 / 100)
        netto = summe - rabatt
        if fehler == "summe":
            netto_richtig, netto = netto, self.anders(netto, "1")
        ust = cent(netto * D(satz) / 100)
        ust_richtig = ust
        if fehler == "steuer":
            ust = self.anders(ust, "0.10")
        brutto = netto + ust
        if fehler == "brutto":
            brutto = self.anders(brutto, "1")
        if sonder == "rappen" or (w == "CHF" and not fehler and r.random() < 0.3):
            brutto = (brutto * 20).quantize(D(1), ROUND_HALF_UP) / 20
        erwartet = []
        if fehler == "position":
            richtig = netto - pos[betroffen][4] + echt[betroffen]
            erwartet = [pos[betroffen][0], z(echt[betroffen]), z(richtig), z(richtig + cent(richtig * D(satz) / 100))]
        elif fehler == "summe":
            erwartet = [z(netto_richtig)]
        elif fehler == "steuer":
            erwartet = [z(ust_richtig)]
        elif fehler == "brutto":
            erwartet = [z(netto + ust)]
        # --- Aufbau
        aufbau = aufbau or r.choice(["a", "x", "spalten", "vorn", "word", "excel"])
        firma, kunde = r.sample(FIRMA, 2)
        nr, tag = f"{r.choice(['R-', 'RE ', '2026/', ''])}{r.randint(1000, 99999)}", f"{r.randint(1, 22):02d}.12.2026"
        kopf = [f"{firma}, Musterweg {r.randint(1, 90)}", f"An: {kunde}", f"Rechnung {nr} vom {tag}"]
        e = lambda p: p[1]  # noqa: E731
        zusatz = lambda p: f" abzüglich {p[5]} %" if len(p) > 5 else ""  # noqa: E731
        je = " je 100" if sonder == "je_hundert" else ""
        cur = r.choice(["", f" {w}"])
        if aufbau in ("word", "excel"):
            trenn = r.choice([("Leistung", "Menge", "Einheit", "Einzelpreis", "Betrag"), ("Artikel", "Anzahl", "Einheit", "Preis je Einheit", "Gesamt")])
            reihen = [list(trenn)] + [[p[0] + zusatz(p) + (" (Preis je 100)" if je and i == 0 else ""), self.menge(p[2]), e(p), z(p[3]), z(p[4])] for i, p in enumerate(pos)] + [[n, "", "", "", z(b)] for n, b in pausch]
            if rabatt:
                reihen.append(["Nachlass 5 %", "", "", "", "-" + z(rabatt)])
            reihen += [["Netto", "", "", "", z(netto)], [f"{name} {self.menge(D(satz))} %", "", "", "", z(ust)], ["Gesamtbetrag", "", "", "", z(brutto)]]
            if aufbau == "word":
                text = "\n".join([*kopf, "Tabellen:", *(" | ".join(x).strip(" |") for x in reihen)])
            else:
                text = "\n".join(["[Rechnung]", "| Zeile | A | B | C | D | E |", *(f"| {i} | " + " | ".join(x) + " |" for i, x in enumerate(reihen, 1))])
        else:
            zeilen = []
            if aufbau == "spalten":
                zeilen.append(r.choice(["Pos  Bezeichnung                    Menge     Einzelpreis   Gesamt", "Pos Leistung Anzahl Preis Betrag"]))
            for i, p in enumerate(pos, 1):
                m = self.menge(p[2])
                hundert = je if i == 1 else ""
                zeilen.append({"a": f"{p[0]:<30} {m} {e(p)} à {z(p[3])}{hundert}{zusatz(p)}   {z(p[4])}{cur}", "x": f"{p[0]:<30} {m} x {z(p[3])}{hundert}{zusatz(p)}   {z(p[4])}{cur}",
                               "spalten": f"{i}  {p[0]:<30} {m} {e(p)}   {z(p[3])}{hundert}{zusatz(p)}   {z(p[4])}", "vorn": f"{m} {e(p)} {p[0]} {r.choice(['à', 'zu je', 'je'])} {z(p[3])}{hundert}{zusatz(p)}   {z(p[4])}{cur}"}[aufbau])
            zeilen += [f"{n:<44} {z(b)}{cur}" for n, b in pausch]
            if rabatt:
                zeilen.append(f"Nachlass 5 %   -{z(rabatt)}{cur}")
            zeilen += [f"{r.choice(['Netto', 'Summe netto', 'Zwischensumme netto', 'Nettobetrag'])}   {z(netto)}{cur}", f"{name} {self.menge(D(satz))} %   {z(ust)}{cur}", f"{r.choice(['Gesamtbetrag', 'Rechnungsbetrag', 'Brutto', f'Gesamt {w}'])}   {z(brutto)}{cur}"]
            if sonder == "anzahlung":
                zeilen += [f"abzüglich Anzahlung vom 01.12.2026   {z(D(100))}{cur}", f"Restbetrag   {z(brutto - 100)}{cur}"]
            schluss = r.choice([[], ["Zahlbar innerhalb von 14 Tagen ohne Abzug."], ["Zahlbar binnen 30 Tagen netto, bei Zahlung innerhalb von 10 Tagen ab Rechnungsdatum 2 % Skonto."]])
            text = "[Seite 1] " + "\n".join([*kopf, *zeilen, *schluss])
        return Fall(f"rechnung {fehler or 'stimmt'}{' ' + sonder if sonder else ''}", [("rechnung.pdf", text)], erwartet)

    # ---------------------------------------------------------------- Tabellen mit Beziehung zwischen Spalten
    def beziehung(self, art: str, fehler: bool) -> Fall:
        r, n = self.r, self.r.randint(4, 9)
        zeilen, falsch, erwartet = [], r.randrange(n) if fehler else -1, []
        if art == "stand":
            was = r.choice([("Zähler alt", "Zähler neu", "Verbrauch kWh"), ("Stand Anfang", "Stand Ende", "Differenz"), ("km Start", "km Ziel", "Strecke km"), ("Abfahrt km", "Ankunft km", "gefahrene km")])
            kopf, stand = ["Datum", "Ort", *was], r.randint(1200, 90000)
            for i in range(n):
                d = r.randint(12, 480)
                g = d if i != falsch else int(self.anders(D(d), "3"))
                zeilen.append([f"{i + 2:02d}.12.2026", f"Ort {r.choice('ABCDEFGH')}{i}", str(stand), str(stand + d), str(g)])
                if i == falsch:
                    erwartet = [zeilen[-1][0], str(d)]
                stand += d
        elif art == "saldo":
            kopf = ["Beleg", "Kunde", *r.choice([("Betrag", "Bezahlt", "Offen"), ("Umsatz", "Kosten", "Ergebnis"), ("Budget", "Ausgaben", "Rest")])]
            for i in range(n):
                a = D(r.randint(200, 9000))
                b = D(r.randint(20, int(a) - 50))
                c = a - b if i != falsch else self.anders(a - b, "2").quantize(D(1))
                zeilen.append([f"B-{100 + i}", r.choice(FIRMA), self.zahl(a), self.zahl(b), self.zahl(c)])
                if i == falsch:
                    erwartet = [f"B-{100 + i}", self.zahl(a - b)]
        elif art == "produkt":
            kopf = ["Material", *r.choice([("Menge", "Preis", "Wert"), ("Stück", "Stückpreis", "Summe"), ("Stunden", "Stundensatz", "Lohn")])]
            for i, p in enumerate(self.posten(n, False)):
                c = p[4] if i != falsch else self.anders(p[4])
                zeilen.append([p[0], self.menge(p[2]), self.zahl(p[3]), self.zahl(c)])
                if i == falsch:
                    erwartet = [p[0], self.zahl(p[4])]
        else:  # Zeiten: Beginn, Ende, Pause in Minuten, Stunden
            kopf = ["Tag", "Beginn", "Ende", "Pause (Min.)", "Stunden"]
            for i in range(n):
                a, dauer, pause = r.randint(24, 36) * 15, r.randint(16, 40) * 15, r.choice([0, 30, 45, 60])
                std = D(dauer - pause) / 60
                g = std if i != falsch else std + r.choice([-1, 1, D("0.5"), 2])
                zeilen.append([f"{i + 1:02d}.12.2026", f"{a // 60:02d}:{a % 60:02d}", f"{(a + dauer) // 60:02d}:{(a + dauer) % 60:02d}", str(pause), self.menge(g)])
                if i == falsch:
                    erwartet = [zeilen[-1][0], self.menge(std)]
        return Fall(f"tabelle {art} {'fehler' if fehler else 'stimmt'}", [("liste.xlsx", self.blatt("Liste", [kopf, *zeilen]))], erwartet)

    def blatt(self, name: str, reihen: list[list[str]]) -> str:
        buchst = " | ".join("ABCDEFGHIJ"[i] for i in range(len(reihen[0])))
        return "\n".join([f"[{name}]", f"| Zeile | {buchst} |", *(f"| {i} | " + " | ".join(x) + " |" for i, x in enumerate(reihen, 1))])

    def spaltensumme(self, fehler: bool) -> Fall:
        r = self.r
        werte = [D(r.randint(1000, 90000)) / 100 for _ in range(r.randint(3, 8))]
        s = sum(werte, D(0))
        g = self.anders(s, "1") if fehler else s
        reihen = [["Monat", "Betrag"], *([f"Posten {i}", self.zahl(x)] for i, x in enumerate(werte, 1)), [r.choice(["Summe", "Gesamt", "Total"]), self.zahl(g)]]
        text = self.blatt("Kosten", reihen) if r.random() < 0.5 else "\n".join(["Kostenaufstellung", "Tabellen:", *(" | ".join(x) for x in reihen)])
        return Fall(f"tabelle summe {'fehler' if fehler else 'stimmt'}", [("kosten.xlsx", text)], [self.zahl(s)] if fehler else [])

    # ---------------------------------------------------------------- Mengen in zwei Belegen
    def liste(self, titel: str, posten: list[list], form: str) -> str:
        r = self.r
        kopf = [r.choice(FIRMA), f"{titel} {r.randint(100, 9999)} vom {r.randint(1, 22):02d}.12.2026"]
        if form == "tabelle":
            return self.blatt(titel, [["Artikel", "Einheit", "Menge"], *([p[0], p[1], self.menge(p[2])] for p in posten)])
        if form == "vorn":
            return "[Seite 1] " + "\n".join([*kopf, *(f"{self.menge(p[2])} {p[1]} {p[0]}" for p in posten), "Bitte Ware prüfen."])
        if form == "hinten":
            return "[Seite 1] " + "\n".join([*kopf, "Artikel Menge", *(f"{p[0]:<30} {self.menge(p[2])} {p[1]}" for p in posten)])
        return "\n".join([*kopf, "Tabellen:", "Bezeichnung | Menge", *(f"{p[0]} | {self.menge(p[2])} {p[1]}" for p in posten)])

    def mengen(self, fehler: str) -> Fall:
        r = self.r
        soll = self.posten(r.randint(3, 7), False)
        ist = [list(p) for p in soll]
        r.shuffle(ist)
        erwartet = []
        if fehler == "weniger":
            i = r.randrange(len(ist))
            alt = ist[i][2]
            ist[i][2] = D(r.randint(1, int(alt) - 1))
            erwartet = [ist[i][0], self.menge(alt), self.menge(ist[i][2]), self.menge(alt - ist[i][2])]
        elif fehler == "mehr":
            i = r.randrange(len(ist))
            alt = ist[i][2]
            ist[i][2] = alt + r.randint(1, 9)
            erwartet = [ist[i][0], self.menge(alt), self.menge(ist[i][2])]
        elif fehler == "fehlt":
            weg = ist.pop(r.randrange(len(ist)))
            erwartet = [weg[0], self.menge(weg[2])]
        elif fehler == "zusatz":
            neu = next(p for p in self.posten(12, False) if p[0] not in {q[0] for q in soll})
            ist.append(neu)
            erwartet = [neu[0]]
        a, b = r.choice(["tabelle", "vorn", "hinten", "word"]), r.choice(["tabelle", "vorn", "hinten", "word"])
        return Fall(f"mengen {fehler or 'stimmt'}", [("bestellung.xlsx", self.liste("Bestellung", soll, a)), ("lieferschein.pdf", self.liste("Lieferschein", ist, b))], erwartet)

    def bestand(self) -> Fall:
        r = self.r
        kopf, reihen, erwartet = ["Artikel", *r.choice([("Bestand", "Mindestbestand", "Sollbestand"), ("Ist", "Minimum", "Maximum"), ("Lagerbestand", "Meldebestand", "Zielbestand")])], [], []
        for p in self.posten(r.randint(4, 8), False):
            mind = r.randint(3, 20)
            soll, ist = mind + r.randint(3, 40), r.randint(0, mind * 2)
            reihen.append([p[0], str(ist), str(mind), str(soll)])
            if ist < mind:
                erwartet += [p[0], str(soll - ist)]
        if not erwartet:
            return self.bestand()
        return Fall("bestand auffüllen", [("lager.xlsx", self.blatt("Lager", [kopf, *reihen]))], erwartet)

    def stunden(self, fehler: bool) -> Fall:
        r = self.r
        tage = [D(r.randint(4, 18)) / 2 for _ in range(r.randint(3, 7))]
        s, preis = sum(tage, D(0)), D(r.randint(38, 120))
        g = s + (r.choice([1, D("1.5"), 2, 3, 4]) if fehler else 0)
        zettel = self.blatt("Stunden", [["Datum", "Tätigkeit", "Stunden"], *([f"{i + 1:02d}.12.2026", r.choice(ARBEIT)[0], self.menge(x)] for i, x in enumerate(tage)), ["Summe", "", self.menge(s)]])
        netto = cent(g * preis)
        ust = cent(netto * D("0.19"))
        rechnung = "[Seite 1] " + "\n".join([r.choice(FIRMA), f"Rechnung {r.randint(100, 999)} vom 20.12.2026", f"{r.choice(['Arbeitszeit', 'Facharbeiter', 'Monteurstunden'])}   {self.menge(g)} Std à {self.zahl(preis)}   {self.zahl(netto)}",
                                             f"Netto   {self.zahl(netto)}", f"USt 19 %   {self.zahl(ust)}", f"Gesamtbetrag   {self.zahl(netto + ust)}"])
        zuviel = cent((g - s) * preis)
        return Fall(f"stunden {'fehler' if fehler else 'stimmt'}", [("rechnung.pdf", rechnung), ("stundenzettel.xlsx", zettel)], [self.menge(s), self.menge(g), self.zahl(zuviel), self.zahl(cent(zuviel * D("1.19")))] if fehler else [])

    def preise(self, fehler: bool) -> Fall:
        r = self.r
        pos = self.posten(r.randint(2, 5), False)
        liste = [[p[0], p[3]] for p in pos] + [[p[0], p[3]] for p in self.posten(14, False) if p[0] not in {q[0] for q in pos}][:3]
        r.shuffle(liste)
        erwartet = []
        if fehler:
            i = r.randrange(len(pos))
            alt = pos[i][3]
            pos[i][3] = alt + D(r.randint(20, 900)) / 100
            pos[i][4] = cent(pos[i][2] * pos[i][3])
            erwartet = [pos[i][0], self.zahl(alt), self.zahl(pos[i][3]), self.zahl(cent(pos[i][2] * (pos[i][3] - alt)))]
        netto = sum((p[4] for p in pos), D(0))
        ust = cent(netto * D("0.19"))
        rechnung = "[Seite 1] " + "\n".join([r.choice(FIRMA), "Rechnung 771 vom 11.12.2026", *(f"{p[0]:<30} {self.menge(p[2])} x {self.zahl(p[3])}   {self.zahl(p[4])}" for p in pos), f"Netto   {self.zahl(netto)}", f"USt 19 %   {self.zahl(ust)}", f"Gesamtbetrag   {self.zahl(netto + ust)}"])
        return Fall(f"preise {'fehler' if fehler else 'stimmt'}", [("rechnung.pdf", rechnung), ("preisliste.xlsx", self.blatt("Preise", [["Artikel", r.choice(["Vereinbarter Preis netto", "Einzelpreis", "Preis"])], *([n, self.zahl(p)] for n, p in liste)]))], erwartet)

    # ---------------------------------------------------------------- was erlaubt ist und trotzdem seltsam aussieht
    def harmlos(self) -> Fall:
        r, w = self.r, self.r.randrange(8)
        if w == 0:
            text = "\n".join(["Mietvertrag über Lagerräume", f"Die Miete beträgt {r.randint(300, 900)},00 EUR im Monat, die Nebenkosten {r.randint(40, 200)},00 EUR.", f"Die Kaution beträgt {r.randint(900, 2700)},00 EUR.", "Auf alle Beträge kommen 19 % Umsatzsteuer."])
        elif w == 1:  # zufällige Zahlen ohne Beziehung
            text = self.blatt("Kennzahlen", [["Filiale", "Fläche", "Personal", "Besucher"], *([f"Filiale {i}", str(r.randint(80, 900)), str(r.randint(2, 30)), str(r.randint(100, 9000))] for i in range(6))])
        elif w == 2:  # Zählerwechsel: die Differenz ist mit Grund eine andere
            s = r.randint(1000, 5000)
            text = self.blatt("Strom", [["Monat", "Stand alt", "Stand neu", "Verbrauch", "Bemerkung"], ["Oktober", str(s), str(s + 200), "200", ""], ["November", str(s + 200), "35", "210", "Zählerwechsel"], ["Dezember", "35", "240", "205", ""]])
        elif w == 3:
            a, b = D(r.randint(100, 900)), D(r.randint(100, 900))
            text = "[Seite 1] " + "\n".join([r.choice(FIRMA), "Angebot 551 vom 03.12.2026", f"Regal aufbauen   {self.zahl(a)}", f"Alternativ mit Schiebetür   {self.zahl(a + 85)}", f"Schrank liefern   {self.zahl(b)}", f"Netto   {self.zahl(a + b)}", f"USt 19 %   {self.zahl(cent((a + b) * D('0.19')))}", f"Gesamtbetrag   {self.zahl(cent((a + b) * D('1.19')))}"])
        elif w == 4:  # zwei Steuersätze
            a, b = D(r.randint(100, 900)), D(r.randint(20, 200))
            u, v = cent(a * D("0.19")), cent(b * D("0.07"))
            text = "[Seite 1] " + "\n".join([r.choice(FIRMA), "Rechnung 90-12 vom 08.12.2026", f"Büromöbel   2 Stk à {self.zahl(a / 2)}   {self.zahl(a)}", f"Fachbücher   4 Stk à {self.zahl(b / 4)}   {self.zahl(b)}", f"Netto   {self.zahl(a + b)}", f"USt 19 % auf {self.zahl(a)}   {self.zahl(u)}", f"USt 7 % auf {self.zahl(b)}   {self.zahl(v)}", f"Gesamtbetrag   {self.zahl(a + b + u + v)}"])
        elif w == 5:  # Kassenbon mit Bruttopreisen
            p = self.posten(3, False)
            s = sum((x[4] for x in p), D(0))
            text = "[Seite 1] " + "\n".join([r.choice(FIRMA), "Barverkauf", *(f"{self.menge(x[2])}x {x[0]} a {self.zahl(x[3])} {self.zahl(x[4])}" for x in p), f"Summe EUR {self.zahl(s)}", f"darin 19 % MwSt {self.zahl(cent(s * 19 / 119))}"])
        elif w == 6:  # Teillieferung, die der Lieferschein selbst erklärt; im selben Beleg bestellt und geliefert
            text = "[Seite 1] " + "\n".join([r.choice(FIRMA), "Lieferschein 4410", "Artikel bestellt geliefert", *(f"{p[0]} {self.menge(p[2])} {self.menge(p[2])}" for p in self.posten(4, False))])
        else:  # Übertrag über zwei Seiten
            p = self.posten(4)
            s, h = sum((x[4] for x in p), D(0)), p[0][4] + p[1][4]
            zeile = lambda x: f"{x[0]:<30} {self.menge(x[2])} {x[1]} à {self.zahl(x[3])}   {self.zahl(x[4])}"  # noqa: E731
            u = cent(s * D("0.19"))
            text = "[Seite 1] " + "\n".join([r.choice(FIRMA), "Rechnung 7123 vom 02.12.2026", zeile(p[0]), zeile(p[1]), f"Übertrag   {self.zahl(h)}", "[Seite 2] " + f"Übertrag   {self.zahl(h)}", zeile(p[2]), zeile(p[3]), f"Netto   {self.zahl(s)}", f"USt 19 %   {self.zahl(u)}", f"Gesamtbetrag   {self.zahl(s + u)}"])
        return Fall(f"harmlos {w}", [("unterlage.pdf", text)])


def fehlerfaelle(w: Wuerfel, je: int = 25) -> list[Fall]:
    aus = [w.rechnung(f) for f in ("position", "summe", "steuer", "brutto") for _ in range(je)]
    aus += [w.beziehung(a, True) for a in ("stand", "saldo", "produkt", "zeit") for _ in range(je)]
    aus += [w.spaltensumme(True) for _ in range(je)] + [w.mengen(f) for f in ("weniger", "mehr", "fehlt", "zusatz") for _ in range(je)]
    return aus + [w.bestand() for _ in range(je)] + [w.stunden(True) for _ in range(je)] + [w.preise(True) for _ in range(je)]


def gegenfaelle(w: Wuerfel, n: int = 300) -> list[Fall]:
    sonder = ["zeilenrabatt", "je_hundert", "gerundeter_preis", "gerundete_menge", "nachlass", "anzahlung", "rappen"]
    bau = [lambda: w.rechnung(), lambda: w.rechnung(), lambda: w.rechnung(sonder=w.r.choice(sonder), aufbau=w.r.choice(["a", "x", "spalten", "vorn"])), lambda: w.rechnung(sonder=w.r.choice(sonder[:5])),
           lambda: w.beziehung(w.r.choice(["stand", "saldo", "produkt", "zeit"]), False), lambda: w.spaltensumme(False), lambda: w.mengen(""), lambda: w.stunden(False), lambda: w.preise(False), lambda: w.harmlos()]
    return [bau[i % len(bau)]() for i in range(n)]


def pruefe(fall: Fall) -> tuple[bool, list[str]]:
    from vyvy_core import nachrechnung as N

    befunde = [b for name, text in fall.belege for b in N.pruefe(name, text)] + (N.vergleiche(fall.belege) if len(fall.belege) > 1 else [])
    texte = [b.text for b in befunde if not b.stimmt or b.auffaellig]
    if not fall.erwartet:
        return not texte, texte
    return bool(texte) and all(any(x in t for t in texte) for x in fall.erwartet), texte


def nur_auffaellig(fall: Fall) -> bool:
    from vyvy_core import nachrechnung as N

    return all(b.stimmt for b in [b for name, text in fall.belege for b in N.pruefe(name, text)] + (N.vergleiche(fall.belege) if len(fall.belege) > 1 else []))


def messe(start: int, je: int = 25, gegen: int = 300) -> tuple[Counter, Counter, list[tuple[Fall, list[str]]]]:
    w, gesamt, gut, schlecht = Wuerfel(start), Counter(), Counter(), []
    for f in [*fehlerfaelle(w, je), *gegenfaelle(w, gegen)]:
        k = f.klasse if f.erwartet else "GEGENFALL"
        gesamt[k] += 1
        ok, texte = pruefe(f)
        gut[k] += ok
        gut["nur auffällig"] += bool(ok and f.erwartet and nur_auffaellig(f))
        if not ok:
            schlecht.append((f, texte))
    return gesamt, gut, schlecht


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--start", type=int, default=20261223)
    ap.add_argument("--zeige", type=int, default=0)
    ap.add_argument("--klasse", default="", help="nur Fehlschläge dieser Klasse zeigen")
    a = ap.parse_args(argv)
    gesamt, gut, schlecht = messe(a.start)
    for k in gesamt:
        print(f"{gut[k]:>4} von {gesamt[k]:<4} {k}")
    f = sum(v for k, v in gesamt.items() if k != "GEGENFALL")
    g = sum(gut[k] for k in gesamt if k != "GEGENFALL")
    print(f"Fehler erkannt: {g} von {f} ({100 * g / f:.1f} %), davon {gut['nur auffällig']} nur als auffällig; falsche Befunde: {gesamt['GEGENFALL'] - gut['GEGENFALL']} in {gesamt['GEGENFALL']} Gegenfällen")
    for fall, texte in [x for x in schlecht if a.klasse in x[0].klasse][: a.zeige]:
        print(f"\n--- {fall.klasse}, erwartet {fall.erwartet}\n" + "\n".join(f"[{n}]\n{t}" for n, t in fall.belege) + "\n=> " + ("\n   ".join(texte) or "kein Befund"))
    return 0 if g >= 0.95 * f and gesamt["GEGENFALL"] == gut["GEGENFALL"] else 1


if __name__ == "__main__":
    sys.exit(main())
