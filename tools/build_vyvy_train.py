#!/usr/bin/env python3
"""Trainingsdialoge für den Vyvy-Adapter (Edge), erzeugt und geprüft durch den echten Kern.

Jedes Beispiel ist ein Modellaufruf des Kerns: die Nachrichten, die `kern.loese` dem Modell schickt (Systemprompt, Verlauf, Anfrage, Werkzeugergebnisse), und der Schritt, den das Modell
liefern soll. Der Schritt stammt aus einer Vorlage mit unabhängig gerechneten Sollwerten; er gilt nur, wenn ihn der echte Kern ohne Korrektur annimmt (Status beantwortet, keine Prüfprobleme,
kein Korrekturversuch, Sollzahlen in der Antwort). Was der Kern ablehnt, kommt nicht in den Bestand und wird gezählt.

Aufteilung: nach Vorlage (Familie und Formulierung), nie nach Zeile; Varianten und alle Züge eines Vorgangs bleiben in einer Menge. Kein Satz der Entwicklungs- und Abnahmesätze darf
mit einem Satz eines Trainingsbeispiels acht Wörter in Folge teilen (Leckprüfung unten, bricht ab).

    python tools/build_vyvy_train.py --out data/train_vyvy --per-template 6 --seed 42
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vyvy_core import kern as K  # noqa: E402
from vyvy_core import tools as T  # noqa: E402

HEUTE = "2026-12-18"
D = Decimal
SPLITS = (("train", 70), ("val", 15), ("test", 15))

DINGE = [("Ein Laptop", "er"), ("Eine Bürolampe", "sie"), ("Ein Aktenschrank", "er"), ("Ein Drucker", "er"), ("Ein Konferenztisch", "er"), ("Eine Kaffeemaschine", "sie"),
         ("Ein Monitor", "er"), ("Ein Tablet", "es"), ("Ein Beamer", "er"), ("Eine Tastatur", "sie"), ("Ein Scanner", "er"), ("Ein Headset", "es"), ("Ein Rollcontainer", "er"),
         ("Eine Dockingstation", "sie"), ("Ein Besprechungsstuhl", "er"), ("Ein Whiteboard", "es"), ("Ein Aktenvernichter", "er"), ("Eine Webcam", "sie")]
LEUTE = ["Frau Brandt", "Herr Keller", "Frau Özdemir", "Herr Novak", "Frau Steiner", "Herr Aebi", "Frau Gruber", "Herr Hoffmann", "Frau Wagner", "Herr Lehner", "Frau Moser", "Herr Baumann"]
FIRMEN = ["Müller Haustechnik", "Stadtwerke Lindau", "Bäckerei Hartmann", "Kanzlei Sommer", "Gartenbau Vogel", "Autohaus Kern", "Praxis Dr. Bauer", "Elektro Zimmermann", "Druckerei Maurer"]
SAETZE = [7, 19, 20, 8, 10, 5, 12, 15, 25]
STEUER = [7, 19, 20, 8.1, 10, 13]


def de(x: Decimal | int | float | str, nachkomma: int | None = None) -> str:
    """Zahl so, wie eine Person sie schreibt: Punkt als Tausender, Komma als Dezimal."""
    v = D(str(x))
    if nachkomma is not None:
        v = v.quantize(D(1).scaleb(-nachkomma), ROUND_HALF_UP)
    s = format(v, "f")
    ganz, _, rest = s.partition(".")
    ganz = f"{int(ganz):,}".replace(",", ".")
    return ganz + ("," + rest if rest else "")


def arg(x: Decimal | int | str) -> str:
    """Zahl als Argument des Werkzeugs: Punkt als Dezimaltrenner, ohne Tausenderzeichen."""
    return format(D(str(x)).normalize(), "f")


def runde(x: Decimal) -> Decimal:
    return x.quantize(D("0.01"), ROUND_HALF_UP)


def schritt_werkzeug(name: str, args: list[str]) -> str:
    return json.dumps({"aktion": name, "args": args}, ensure_ascii=False, separators=(",", ":"))


def schritt_antwort(text: str, art: str = "daten") -> str:
    return json.dumps({"aktion": "antwort", "art": art, "text": text}, ensure_ascii=False, separators=(",", ":"))


def betrag(r: random.Random, lo: int, hi: int, cent: float = 0.4) -> Decimal:
    v = D(r.randint(lo, hi))
    if r.random() < cent:
        v += D(r.choice([".50", ".90", ".99", ".25", ".80", ".40"]))
    return v


# Vorlage: (Familie, Kennung, Funktion(r) -> Vorgang). Ein Vorgang: Liste von Zügen {user, schritte, soll} und optional der Kontext.
# `soll` sind die Zahlen (als Text), die in der Antwort des Zuges stehen müssen, unabhängig gerechnet.

def f_brutto(variante: int):
    form = [
        lambda d, b, s: f"{d} kostet {de(b)} Euro netto. Was kostet {{p}} brutto bei {s} Prozent?",
        lambda d, b, s: f"Netto liegt der Preis bei {de(b)} Euro, Umsatzsteuer {s} Prozent. Wie hoch ist der Bruttopreis für {d.lower()}?",
        lambda d, b, s: f"Wir bieten {d.lower()} für {de(b)} Euro netto an. Wie viel ist das mit {s} Prozent Steuer?",
        lambda d, b, s: f"Bitte den Bruttobetrag: {de(b)} Euro netto plus {s} % Umsatzsteuer ({d.lower()}).",
        lambda d, b, s: f"Rechne {de(b)} Euro netto auf brutto um, Steuersatz {s} Prozent.",
        lambda d, b, s: f"Der Nettopreis von {d.lower()} beträgt {de(b)} Euro. Bruttopreis bei {s} % bitte.",
    ][variante]

    def bauen(r: random.Random):
        d, p = r.choice(DINGE)
        b, s = betrag(r, 40, 3200), r.choice(STEUER)
        name = re.sub(r"^(Ein|Eine)\s+", "", d).lower()
        wert = runde(b * (1 + D(str(s)) / 100))
        user = form(d, b, de(D(str(s)).normalize())).replace("{p}", p)
        return {"zuege": [{"user": user, "schritte": [schritt_werkzeug("prozent", ["aufschlag", arg(b), arg(D(str(s))), name]), schritt_antwort(f"{d} kostet brutto {{{name}}} Euro.")], "soll": [de(wert, 2)]}]}
    return bauen


def f_netto(variante: int):
    form = [
        lambda d, b, s: f"{d} kostet {de(b)} Euro brutto inklusive {s} Prozent Umsatzsteuer. Wie hoch ist der Nettopreis?",
        lambda d, b, s: f"Im Beleg stehen {de(b)} Euro brutto ({s} % Steuer enthalten) für {d.lower()}. Was ist der Nettobetrag?",
        lambda d, b, s: f"Den Bruttopreis von {de(b)} Euro für {d.lower()} bitte auf netto herunterrechnen, Satz {s} Prozent.",
        lambda d, b, s: f"{de(b)} Euro brutto, davon {s} % Umsatzsteuer, was bleibt netto für {d.lower()}?",
        lambda d, b, s: f"Wie viel Euro netto sind {de(b)} Euro brutto bei {s} Prozent Steuer?",
    ][variante]

    def bauen(r: random.Random):
        d, _ = r.choice(DINGE)
        b, s = betrag(r, 60, 4800), r.choice(STEUER)
        name = re.sub(r"^(Ein|Eine)\s+", "", d).lower()
        wert = runde(b / (1 + D(str(s)) / 100))
        user = form(d, b, de(D(str(s)).normalize()))
        return {"zuege": [{"user": user, "schritte": [schritt_werkzeug("prozent", ["ohne_aufschlag", arg(b), arg(D(str(s))), name]), schritt_antwort(f"Der Nettopreis beträgt {{{name}}} Euro.")], "soll": [de(wert, 2)]}]}
    return bauen


def f_rabatt(variante: int):
    form = [
        lambda f, b, s: f"{f} gibt uns {s} Prozent Rabatt auf eine Bestellung über {de(b)} Euro. Was bleibt zu zahlen?",
        lambda f, b, s: f"Bestellwert {de(b)} Euro, Skonto {s} Prozent bei Zahlung in zehn Tagen ({f}). Zahlbetrag?",
        lambda f, b, s: f"Von {de(b)} Euro gehen {s} % Nachlass ab. Wie hoch ist der Rechnungsbetrag bei {f}?",
        lambda f, b, s: f"Wie viel Euro spare ich bei {f}, wenn {s} Prozent von {de(b)} Euro abgezogen werden, und was bleibt übrig?",
    ][variante]

    def bauen(r: random.Random):
        f = r.choice(FIRMEN)
        b, s = betrag(r, 150, 9500, 0.3), r.choice([2, 3, 5, 8, 10, 12, 15, 20])
        wert = runde(b * (1 - D(s) / 100))
        user = form(f, b, s)
        return {"zuege": [{"user": user, "schritte": [schritt_werkzeug("prozent", ["abzug", arg(b), str(s), "zahlbetrag"]), schritt_antwort("Zu zahlen sind {zahlbetrag} Euro.")], "soll": [de(wert, 2)]}]}
    return bauen


def f_anteil(variante: int):
    form = [
        lambda b, s: f"Wie viel sind {s} Prozent von {de(b)} Euro?",
        lambda b, s: f"{s} % Provision auf einen Umsatz von {de(b)} Euro: wie hoch ist die Provision?",
        lambda b, s: f"Die Anzahlung beträgt {s} Prozent der Auftragssumme von {de(b)} Euro. Welcher Betrag ist das?",
    ][variante]

    def bauen(r: random.Random):
        b, s = betrag(r, 300, 40000, 0.2), r.choice([2, 3, 4, 5, 6, 8, 12, 15, 18, 25, 30])
        wert = runde(b * D(s) / 100)
        return {"zuege": [{"user": form(b, s), "schritte": [schritt_werkzeug("prozent", ["anteil", arg(b), str(s), "anteil"]), schritt_antwort("Das sind {anteil} Euro.")], "soll": [de(wert, 2)]}]}
    return bauen


def f_veraenderung(variante: int):
    form = [
        lambda a, n, w: f"Der Umsatz {w} von {de(a)} Euro auf {de(n)} Euro. Um wie viel Prozent hat er sich verändert?",
        lambda a, n, w: f"Die Miete {w} von {de(a)} auf {de(n)} Euro im Monat. Wie viel Prozent sind das?",
        lambda a, n, w: f"Unsere Kosten {w} von {de(a)} Euro auf {de(n)} Euro. Prozentuale Veränderung?",
    ][variante]

    def bauen(r: random.Random):
        a = betrag(r, 800, 90000, 0.1)
        n = runde(a * (1 + D(r.choice([-30, -22, -15, -8, -5, 4, 7, 12, 18, 25, 35])) / 100))
        n = n.quantize(D("1")) if r.random() < 0.7 else n
        if n == a:
            n = a + 100
        w = "stieg" if n > a else "sank"
        wert = ((n - a) / a * 100)
        return {"zuege": [{"user": form(a, n, w), "schritte": [schritt_werkzeug("prozent", ["veraenderung", arg(a), arg(n), "veraenderung"]), schritt_antwort("Die Veränderung beträgt {veraenderung} Prozent.")], "soll": [de(wert, 2).lstrip("-")]}]}
    return bauen


def f_positionen(variante: int):
    form = [
        lambda p, s: "Position 1: " + p[0] + ". Position 2: " + p[1] + ". Position 3: " + p[2] + ". Alle Preise netto. Wie hoch ist die Summe brutto bei " + s + " Prozent?",
        lambda p, s: "Die Rechnung hat drei Zeilen netto: " + "; ".join(p) + ". Mit " + s + " % Steuer, was ist der Gesamtbetrag?",
        lambda p, s: "Bitte den Bruttogesamtbetrag (" + s + " Prozent): " + ", ".join(p) + " – jeweils netto.",
    ][variante]

    def bauen(r: random.Random):
        teile, summe, zeilen = [], D(0), []
        for dinge in r.sample(["Kabel", "Ordner", "Toner", "Schrauben", "Etiketten", "Kugelschreiber", "Notizblöcke", "Batterien", "Heftklammern", "Schutzhüllen"], 3):
            m, e = r.randint(2, 40), betrag(r, 2, 90, 0.6)
            teile.append(f"{m} Stück {dinge} zu {de(e)} Euro")
            zeilen.append((m, e))
            summe += m * e
        s = r.choice([7, 19, 20])
        wert = runde(summe * (1 + D(s) / 100))
        ausdruck = "(" + " + ".join(f"{m} * {arg(e)}" for m, e in zeilen) + f") * (1 + {s}/100)"
        return {"zuege": [{"user": form(teile, str(s)), "schritte": [schritt_werkzeug("rechne", ["summe", ausdruck]), schritt_antwort("Die Summe brutto beträgt {summe} Euro.")], "soll": [de(wert, 2)]}]}
    return bauen


def f_korrektur(variante: int):
    erste = "{d} kostet {b} Euro netto. Was kostet {p} brutto bei {s} Prozent?"
    korr = [
        "Korrektur: es sind {n} Euro netto.",
        "Moment, der Nettopreis ist doch {n} Euro.",
        "Ich habe mich vertan, richtig sind {n} Euro netto.",
        "Stattdessen {n} Euro netto, bitte neu rechnen.",
    ][variante]

    def bauen(r: random.Random):
        d, p = r.choice(DINGE)
        b, n, s = D(r.randint(120, 900)), D(r.randint(120, 900)), r.choice([7, 19, 20])
        if b == n:
            n += 10
        name = re.sub(r"^(Ein|Eine)\s+", "", d).lower()
        w1, w2 = runde(b * (1 + D(s) / 100)), runde(n * (1 + D(s) / 100))
        u1 = erste.format(d=d, b=de(b), p=p, s=s)
        u2 = korr.format(n=de(n))
        return {"zuege": [
            {"user": u1, "schritte": [schritt_werkzeug("prozent", ["aufschlag", arg(b), str(s), name]), schritt_antwort(f"{d} kostet brutto {{{name}}} Euro.")], "soll": [de(w1, 2)]},
            {"user": u2, "schritte": [schritt_antwort(f"Mit {de(n)} Euro netto kostet {p} brutto {de(w2, 2)} Euro (vorher {de(w1, 2)} Euro).")], "soll": [de(w2, 2)]}]}
    return bauen


def f_vorher(variante: int):
    frage = ["Und welcher Bruttobetrag war es vorher?", "Wie hoch war der Betrag davor?", "Was kam bei der ersten Rechnung heraus?", "Nenn mir bitte nochmal das erste Ergebnis."][variante]

    def bauen(r: random.Random):
        d, p = r.choice(DINGE)
        b, n, s = D(r.randint(120, 900)), D(r.randint(120, 900)), r.choice([7, 19, 20])
        if b == n:
            n += 10
        name = re.sub(r"^(Ein|Eine)\s+", "", d).lower()
        w1, w2 = runde(b * (1 + D(s) / 100)), runde(n * (1 + D(s) / 100))
        return {"zuege": [
            {"user": f"{d} kostet {de(b)} Euro netto. Was kostet {p} brutto bei {s} Prozent?", "schritte": [schritt_werkzeug("prozent", ["aufschlag", arg(b), str(s), name]), schritt_antwort(f"{d} kostet brutto {{{name}}} Euro.")], "soll": [de(w1, 2)]},
            {"user": f"Korrektur: es sind {de(n)} Euro netto.", "schritte": [schritt_antwort(f"Mit {de(n)} Euro netto kostet {p} brutto {de(w2, 2)} Euro (vorher {de(w1, 2)} Euro).")], "soll": [de(w2, 2)]},
            {"user": frage, "schritte": [schritt_antwort(f"Vorher waren es {de(w1, 2)} Euro brutto, jetzt {de(w2, 2)} Euro.")], "soll": [de(w1, 2), de(w2, 2)]}]}
    return bauen


def f_anderer_satz(variante: int):
    frage = ["Und bei {s2} Prozent?", "Wie sieht es mit {s2} % Steuer aus?", "Und wenn der Satz {s2} Prozent beträgt?"][variante]

    def bauen(r: random.Random):
        d, p = r.choice(DINGE)
        b = D(r.randint(150, 2500))
        s1, s2 = r.sample([7, 19, 20, 10, 8], 2)
        name = re.sub(r"^(Ein|Eine)\s+", "", d).lower()
        w1, w2 = runde(b * (1 + D(s1) / 100)), runde(b * (1 + D(s2) / 100))
        return {"zuege": [
            {"user": f"{d} kostet {de(b)} Euro netto. Was kostet {p} brutto bei {s1} Prozent?", "schritte": [schritt_werkzeug("prozent", ["aufschlag", arg(b), str(s1), name]), schritt_antwort(f"{d} kostet brutto {{{name}}} Euro.")], "soll": [de(w1, 2)]},
            {"user": frage.format(s2=s2), "schritte": [schritt_werkzeug("prozent", ["aufschlag", arg(b), str(s2), name + "2"]), schritt_antwort(f"Bei {s2} Prozent sind es brutto {de(w2, 2)} Euro (vorher {de(w1, 2)} Euro bei {s1} Prozent).")], "soll": [de(w2, 2)]}]}
    return bauen


def f_pro_person(variante: int):
    frage = ["Wie viel ist das pro Person bei {k} Personen?", "Und aufgeteilt auf {k} Leute?", "Das teilen sich {k} Kollegen. Wie viel zahlt jeder?"][variante]

    def bauen(r: random.Random):
        f = r.choice(FIRMEN)
        b, s, k = D(r.randint(200, 3000)), r.choice([7, 19, 20]), r.randint(2, 8)
        w1 = runde(b * (1 + D(s) / 100))
        w2 = runde(w1 / k)
        return {"zuege": [
            {"user": f"Die Rechnung von {f} lautet auf {de(b)} Euro netto. Was ist das brutto bei {s} Prozent?", "schritte": [schritt_werkzeug("prozent", ["aufschlag", arg(b), str(s), "rechnung"]), schritt_antwort("Brutto sind es {rechnung} Euro.")], "soll": [de(w1, 2)]},
            {"user": frage.format(k=k), "schritte": [schritt_werkzeug("rechne", ["properson", f"{arg(w1)} / {k}"]), schritt_antwort(f"Pro Person sind es {{properson}} Euro.")], "soll": [de(w2, 2)]}]}
    return bauen


def f_mitteilung(variante: int):
    sachen = [
        "Frau {n} hat sich für Donnerstag krankgemeldet, ihre Termine liegen bei {m}.",
        "Der Lieferant {f} hat angekündigt, dass die Ware erst nächste Woche kommt.",
        "{n} aus dem Einkauf ist ab Montag im Urlaub und {m} übernimmt die Bestellungen.",
        "Wir haben heute den Mietvertrag für das neue Lager unterschrieben, Übergabe ist am Monatsersten.",
        "Die Kundin {n} hat das Angebot gelesen und meldet sich nach dem Wochenende.",
    ]
    antw = [
        "Verstanden, das ist notiert. Soll ich daraus eine kurze Information an das Team schreiben?",
        "Danke für die Info. Soll ich dazu etwas vorbereiten, etwa eine Nachricht oder einen Kalendereintrag?",
        "Okay, das ist festgehalten. Soll ich einen Entwurf oder eine Erinnerung dazu anlegen?",
    ]

    def bauen(r: random.Random):
        t = sachen[(variante + r.randint(0, 4)) % len(sachen)].format(n=r.choice(LEUTE), m=r.choice(LEUTE), f=r.choice(FIRMEN))
        return {"zuege": [{"user": t, "schritte": [schritt_antwort(antw[(variante + r.randint(0, 2)) % len(antw)], "wissen")], "soll": []}]}
    return bauen


FAMILIEN = [("brutto", f_brutto, 6, "A"), ("netto", f_netto, 5, "A"), ("rabatt", f_rabatt, 4, "A"), ("anteil", f_anteil, 3, "A"), ("veraenderung", f_veraenderung, 3, "A"), ("positionen", f_positionen, 3, "A"),
            ("korrektur", f_korrektur, 4, "B"), ("vorher", f_vorher, 4, "B"), ("anderer_satz", f_anderer_satz, 3, "B"), ("pro_person", f_pro_person, 3, "B"), ("mitteilung", f_mitteilung, 3, "E")]


def rauschen(text: str, r: random.Random) -> str:
    """Wie Menschen tippen: meist sauber, manchmal klein geschrieben, ohne Satzzeichen am Ende, mit Anrede oder Bitte davor, mit ae/oe/ue statt Umlauten. Zahlen und Namen bleiben unberührt."""
    x = r.random()
    if x < 0.62:
        return text
    if x < 0.72:
        return text[0].lower() + text[1:]
    if x < 0.80:
        return text.rstrip("?.!")
    if x < 0.88:
        return r.choice(["Hallo, ", "Kurze Frage: ", "Bitte: ", "Moment, "]) + text[0].lower() + text[1:]
    if x < 0.94:
        return text.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("Ä", "Ae").replace("Ö", "Oe").replace("Ü", "Ue")
    return text + r.choice([" Danke!", " Bitte kurz.", " Danke dir."])


def menge(familie: str, variante: int) -> str:
    h = int(hashlib.sha256(f"vyvy-train-2026|{familie}|{variante}".encode()).hexdigest(), 16) % 100
    lauf = 0
    for name, anteil in SPLITS:
        lauf += anteil
        if h < lauf:
            return name
    return "train"


def spiele(vorgang: dict) -> tuple[list[dict], str]:
    """Der Vorgang durch den echten Kern. Rückgabe: die Modellaufrufe als Beispiele, oder ein Ablehnungsgrund. Nennt das Werkzeug beide Richtungen eines Satzes (Erhöhung und Minderung), gibt es
    keinen Namen zum Einsetzen: dann steht die Zahl des Befundes in der Antwort, und dieser Vorgang wird so wiederholt."""
    beispiele, grund = _spiele(vorgang)
    if grund and "Platzhalter" in grund:
        zuege = []
        for z in vorgang["zuege"]:
            schritte = list(z["schritte"])
            if z["soll"] and re.search(r"\{\w+\}", schritte[-1]):
                schritte[-1] = re.sub(r"\{\w+\}", z["soll"][0], schritte[-1])
            zuege.append({**z, "schritte": schritte})
        beispiele, grund = _spiele({**vorgang, "zuege": zuege})
    return beispiele, grund


def _spiele(vorgang: dict) -> tuple[list[dict], str]:
    verlauf: list[dict] = []
    beispiele: list[dict] = []
    for nr, zug in enumerate(vorgang["zuege"], 1):
        offen = list(zug["schritte"])
        aufrufe: list[tuple[list[dict], str]] = []

        def chat(msgs, schema, max_tokens, timeout=None, tools=None, _offen=offen, _auf=aufrufe):
            if not _offen:
                raise ValueError("mehr Modellaufrufe als Schritte")
            raw = _offen.pop(0)
            _auf.append(([dict(m) for m in msgs], raw))
            return raw

        try:
            erg = K.loese(chat, zug["user"], HEUTE, verlauf=[dict(m) for m in verlauf])
        except ValueError as e:
            return [], f"Zug {nr}: {e}"
        z = erg["zeiten"]
        if offen:
            return [], f"Zug {nr}: Schritte übrig"
        if erg["status"] != "answered" or erg["probleme"] or z.get("korrekturen"):
            return [], f"Zug {nr}: {erg['probleme'] or erg['status']}"
        if any(not _steht(s, erg["text"]) for s in zug["soll"]):
            return [], f"Zug {nr}: Sollzahl fehlt in „{erg['text'][:60]}“"
        for msgs, raw in aufrufe:
            beispiele.append({"messages": msgs + [{"role": "assistant", "content": raw}]})
        verlauf += [{"role": "user", "content": zug["user"]}, {"role": "assistant", "content": erg["text"][:800], **({"rechenlog": erg["rechenlog"]} if erg.get("rechenlog") else {})}]
    return beispiele, ""


def _steht(zahl: str, text: str) -> bool:
    """Die Sollzahl steht in der Antwort; das Werkzeug schreibt ganze Beträge ohne ,00."""
    return any(re.search(rf"(?<![\d.,]){re.escape(z)}(?![\d])", text) for z in {zahl, zahl[:-3] if zahl.endswith(",00") else zahl})


def woerter(text: str) -> list[str]:
    return re.findall(r"[a-zäöüß0-9]+", text.lower())


def gramme(text: str, n: int = 8) -> set[tuple[str, ...]]:
    w = woerter(text)
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def fremde_saetze() -> set[tuple[str, ...]]:
    """Alle Sätze der Entwicklungs- und Abnahmesätze (Quellen der Lab-Suite), als Wort-Achtgramme."""
    quellen = [ROOT / "data" / n for n in ("vyvy_kontrasttests.jsonl", "vyvy_kontrastpaare.jsonl", "vyvy_auswahl.jsonl", "vyvy_gespraech.jsonl")]
    texte: list[str] = []
    for q in quellen:
        for zeile in q.read_text(encoding="utf-8").splitlines():
            if zeile.strip():
                texte += [str(v) for v in json.loads(zeile).values() if isinstance(v, str)]
    texte += re.findall(r'"((?:[^"\\\n]|\\.){30,})"', (ROOT / "tools" / "lab_suite.py").read_text(encoding="utf-8"))
    out: set[tuple[str, ...]] = set()
    for t in texte:
        out |= gramme(t)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/train_vyvy")
    ap.add_argument("--per-template", type=int, default=6)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    fremd = fremde_saetze()
    out: dict[str, list[dict]] = {n: [] for n, _ in SPLITS}
    bericht = {"abgelehnt": {}, "vorgaenge": {n: 0 for n, _ in SPLITS}, "leck_verworfen": 0}
    gesehen: set[str] = set()
    for familie, fabrik, varianten, klasse in FAMILIEN:
        for v in range(varianten):
            m = menge(familie, v)
            bauen = fabrik(v)
            r = random.Random(f"{a.seed}|{familie}|{v}")
            versuche = 0
            gut = 0
            while gut < a.per_template and versuche < a.per_template * 8:
                versuche += 1
                vorgang = bauen(r)
                for z in vorgang["zuege"]:
                    z["user"] = rauschen(z["user"], r)
                nutzer = " ".join(z["user"] for z in vorgang["zuege"])
                if nutzer in gesehen:
                    continue
                if gramme(nutzer) & fremd:
                    bericht["leck_verworfen"] += 1
                    continue
                beispiele, grund = spiele(vorgang)
                if grund:
                    bericht["abgelehnt"][grund[:90]] = bericht["abgelehnt"].get(grund[:90], 0) + 1
                    continue
                gesehen.add(nutzer)
                gut += 1
                vid = hashlib.sha256(nutzer.encode()).hexdigest()[:12]
                for i, b in enumerate(beispiele):
                    out[m].append({"id": f"{familie}-{v}-{vid}-{i}", "familie": familie, "klasse": klasse, "vorlage": f"{familie}-{v}", "vorgang": vid, **b})
                bericht["vorgaenge"][m] += 1
    zielordner = ROOT / a.out
    zielordner.mkdir(parents=True, exist_ok=True)
    manifest = {"seed": a.seed, "pro_vorlage": a.per_template, "dateien": {}, "bericht": bericht, "prompt_hash": hashlib.sha256(json.dumps(K.PROMPT_TEILE, sort_keys=True, ensure_ascii=False).encode()).hexdigest()}
    for name, zeilen in out.items():
        pfad = zielordner / f"{name}.jsonl"
        pfad.write_text("".join(json.dumps(z, ensure_ascii=False) + "\n" for z in zeilen), encoding="utf-8")
        manifest["dateien"][name] = {"beispiele": len(zeilen), "sha256": hashlib.sha256(pfad.read_bytes()).hexdigest(), "vorlagen": sorted({z["vorlage"] for z in zeilen})}
    # Trennung nach Vorlage: keine Vorlage in zwei Mengen.
    belegt = [set(manifest["dateien"][n]["vorlagen"]) for n, _ in SPLITS]
    assert not (belegt[0] & belegt[1] or belegt[0] & belegt[2] or belegt[1] & belegt[2]), "Vorlage in zwei Mengen"
    (zielordner / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"beispiele": {n: len(z) for n, z in out.items()}, "vorgaenge": bericht["vorgaenge"], "abgelehnt": bericht["abgelehnt"], "leck_verworfen": bericht["leck_verworfen"]}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
