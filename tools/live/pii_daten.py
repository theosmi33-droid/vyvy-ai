"""Erfundene Unterlagen für die Messung der Schwärzung (DE, AT, CH), mit Wahrheit je Textstelle. Alles aus einem Startwert, nichts Echtes.

Ein Dokument: {"art", "klasse", "land", "zeilen": [str], "geheim": [Stelle], "bleibt": [Stelle]}, Stelle = {"zeile", "start", "ende", "art"}.
`geheim` sind Angaben zu Personen, `bleibt` ist Geschäftstext, der erhalten bleiben muss. `klasse` ist die wahre Schutzklasse des ganzen Dokuments. Benutzt von tools/live/freigabe_messung.py."""

from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from vyvy_core import maske as K  # noqa: E402  Prüfziffern

VORNAMEN = ("Anna Jonas Mira Tobias Leyla Kerem Sofia Paul Greta Emil Nadia Ole Clara Yusuf Ida Bruno Marlene Florian Aylin Severin Theresa Korbinian Vreni Reto Ursina Beat "
            "Ngozi Priya Mehmet Katarzyna Dragan Hannelore Joachim Friederike Lorenz Annelies Matteo Fatima Sven Irmgard").split()
NACHNAMEN = ("Weber Kaya Lindner Brandt Yilmaz Sommer Haas Vogel Petrović Nguyen Schuster Arslan Roth Seidel Bachmann Öztürk Koch Bauer Mai Huber Gruber Pichler Steiner Zürcher "
             "Ammann Flückiger Okafor Nowak Wiśniewski Jovanović Kowalczyk Reinhardt Obermüller Thalhammer Gerber Ferrari Hadžić Lang Winter Fürst").split()
ORTE = {"DE": [("70173", "Stuttgart"), ("80331", "München"), ("04109", "Leipzig"), ("49074", "Osnabrück"), ("72202", "Nagold")],
        "AT": [("1070", "Wien"), ("8010", "Graz"), ("4020", "Linz"), ("6020", "Innsbruck")],
        "CH": [("8004", "Zürich"), ("3011", "Bern"), ("6003", "Luzern"), ("9000", "St. Gallen")]}
STRASSEN = {"DE": ("Hauptstraße", "Lindenweg", "Bahnhofstraße", "Gartenstraße", "Am Mühlbach"), "AT": ("Mariahilfer Straße", "Grazer Gasse", "Kirchengasse", "Am Anger"),
            "CH": ("Bahnhofstrasse", "Dorfstrasse", "Seeweg", "Rebgasse")}
FIRMEN = {"DE": ("Holzbau Nordtal GmbH", "Elektro Sonnfeld KG", "Sanitär Weiler GmbH & Co. KG"), "AT": ("Dachwerk Alpenblick GesmbH", "Malerei Donauau OG", "Metallbau Traunsee GmbH"),
          "CH": ("Schreinerei Aarefeld AG", "Gartenbau Sihlmatt GmbH", "Haustechnik Rigiblick AG")}
WAREN = ("Dachziegel", "Dämmwolle 140 mm", "Kantholz Fichte", "Silikon grau", "Gipsplatte", "Kalkputz", "Fallrohr Zink", "Abdeckfolie", "Winkel verzinkt", "Montagestunde", "Anfahrtspauschale", "Gerüstmiete")
BEFUNDE = ("Bandscheibenvorfall", "Burnout", "Migräne", "Depression", "Herzinfarkt", "Kreuzbandriss", "Rheuma", "Tinnitus", "Angststörung", "Diabetes Typ 2", "Lungenentzündung", "Brustkrebs")
ABTEILUNGEN = ("Lager", "Montage", "Büro", "Fahrdienst", "Werkstatt")


def G(art: str, wert: str) -> tuple[str, str, str]:
    return ("geheim", art, wert)


def B(art: str, wert: str) -> tuple[str, str, str]:
    return ("bleibt", art, wert)


class Blatt:
    def __init__(self, art: str, klasse: str, land: str) -> None:
        self.d = {"art": art, "klasse": klasse, "land": land, "zeilen": [], "geheim": [], "bleibt": []}

    def z(self, *teile) -> None:
        text, nr = "", len(self.d["zeilen"])
        for t in teile:
            if isinstance(t, str):
                text += t
                continue
            liste, art, wert = t
            self.d[liste].append({"zeile": nr, "start": len(text), "ende": len(text) + len(wert), "art": art})
            text += wert
        self.d["zeilen"].append(text)


class Erfinder:
    def __init__(self, r: random.Random, land: str) -> None:
        self.r, self.land = r, land
        self.w = "CHF" if land == "CH" else "EUR"

    def name(self) -> tuple[str, str]:
        return self.r.choice(VORNAMEN), self.r.choice(NACHNAMEN)

    def betrag(self, a: int, b: int) -> str:
        ganz, rest = self.r.randint(a, b), self.r.choice((0, 0, 50, self.r.randint(1, 99)))
        return f"{ganz:,}".replace(",", "’" if self.land == "CH" else ".") + ("." if self.land == "CH" else ",") + f"{rest:02d}"

    def datum(self, a: int = 2025, b: int = 2026) -> str:
        return f"{self.r.randint(1, 28):02d}.{self.r.randint(1, 12):02d}.{self.r.randint(a, b)}"

    def strasse(self) -> str:
        return f"{self.r.choice(STRASSEN[self.land])} {self.r.randint(1, 140)}"

    def ort(self) -> str:
        return " ".join(self.r.choice(ORTE[self.land]))

    def telefon(self) -> str:
        vorwahl = {"DE": ("0711", "089", "0151", "+49 170"), "AT": ("01", "0316", "0664", "+43 699"), "CH": ("044", "031", "079", "+41 78")}[self.land]
        return f"{self.r.choice(vorwahl)} {self.r.randint(100, 999)} {self.r.randint(10, 99)} {self.r.randint(10, 99)}"

    def email(self, v: str, n: str, domain: str = "") -> str:
        glatt = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ö": "oe", "Ü": "ue", "ć": "c", "ž": "z", "ś": "s", "ź": "z"})
        ende = {"DE": "de", "AT": "at", "CH": "ch"}[self.land]
        return f"{v.translate(glatt).lower()}.{n.translate(glatt).lower()}@{domain or self.r.choice(('postfach', 'mailhaus', 'beispielnetz'))}.{ende}"

    def iban(self) -> str:
        laenge = {"DE": 18, "AT": 16, "CH": 17}[self.land]
        konto = "".join(str(self.r.randint(0, 9)) for _ in range(laenge))
        pruef = 98 - int(konto + "".join(str(int(c, 36)) for c in self.land) + "00") % 97
        s = f"{self.land}{pruef:02d}{konto}"
        return " ".join(s[i:i + 4] for i in range(0, len(s), 4))

    def ziffern(self, n: int) -> list[int]:
        return [self.r.randint(1, 9)] + [self.r.randint(0, 9) for _ in range(n - 1)]

    def geburt(self) -> str:
        return f"{self.r.randint(1, 28):02d}{self.r.randint(1, 12):02d}{self.r.randint(60, 99)}"

    def versicherung(self) -> str:
        """Schweiz: AHV-Nummer; Österreich: Sozialversicherungsnummer; Deutschland: Rentenversicherungsnummer. Alle mit gültiger Prüfziffer."""
        if self.land == "CH":
            z = [7, 5, 6] + [self.r.randint(0, 9) for _ in range(9)]
            s = "".join(map(str, z)) + str(K.ahv_pruefziffer(z))
            return f"{s[:3]}.{s[3:7]}.{s[7:11]}.{s[11:]}"
        if self.land == "AT":
            while True:
                lfd, geburt = "".join(map(str, self.ziffern(3))), self.geburt()
                p = K.svnr_at_pruefziffer([int(c) for c in lfd + "0" + geburt])
                if p < 10:
                    return f"{lfd}{p} {geburt}"
        bereich, geburt, buchstabe, serie = f"{self.r.randint(10, 89)}", self.geburt(), self.r.choice("ABKMSW"), f"{self.r.randint(0, 99):02d}"
        return f"{bereich} {geburt} {buchstabe} {serie}{K.rv_de_pruefziffer(bereich + geburt, buchstabe, serie)}"

    def steuernummer(self) -> str:
        """Deutschland: Steuer-ID; Österreich und Schweiz: die Versicherungsnummer (dort die übliche Kennung einer Person in Unterlagen)."""
        if self.land != "DE":
            return self.versicherung()
        z = self.ziffern(10)
        s = "".join(map(str, z)) + str(K.steuer_id_pruefziffer(z))
        return f"{s[:2]} {s[2:5]} {s[5:8]} {s[8:]}"


def _positionen(b: Blatt, e: Erfinder) -> None:
    b.z("Pos. Bezeichnung Menge Einzelpreis Gesamt")
    for i, ware in enumerate(e.r.sample(WAREN, e.r.randint(3, 6)), 1):
        b.z(f"{i} ", B("ware", ware), f" {e.r.randint(1, 40)} ", B("betrag", e.betrag(3, 90)), " ", B("betrag", e.betrag(91, 2400)))
    steuer = {"DE": "19", "AT": "20", "CH": "8,1"}[e.land]
    b.z("Nettobetrag ", B("betrag", e.betrag(900, 4000)), f" {e.w}")
    b.z(f"zzgl. {steuer} % USt ", B("betrag", e.betrag(90, 700)), f" {e.w}")
    b.z("Rechnungsbetrag ", B("betrag", e.betrag(1000, 4800)), f" {e.w}")


def rechnung(e: Erfinder, privat: bool) -> dict:
    b = Blatt("rechnung", "kaufmaennisch", e.land)
    firma = e.r.choice(FIRMEN[e.land])
    b.z(B("firma", firma), ", ", B("firmenanschrift", e.strasse()), ", ", B("firmenanschrift", e.ort()))
    v, n = e.name()
    if privat:
        b.z(G("person", f"{v} {n}"))
        b.z(G("adresse", e.strasse()))
        b.z(G("adresse", e.ort()))
    else:
        b.z(B("firma", e.r.choice([f for f in FIRMEN[e.land] if f != firma])))
        if e.r.random() < 0.6:
            b.z("z. Hd. " + e.r.choice(("Herrn ", "Frau ")), G("person", f"{v} {n}"))
        b.z(B("firmenanschrift", e.strasse()))
        b.z(B("firmenanschrift", e.ort()))
    b.z("Rechnung Nr. ", B("nummer", f"RE-{e.r.randint(2025, 2026)}-{e.r.randint(100, 9999):04d}"), " vom ", B("datum", e.datum()))
    b.z("Leistungszeitraum ", B("datum", e.datum()), " bis ", B("datum", e.datum()))
    _positionen(b, e)
    b.z("Zahlbar ohne Abzug bis zum ", B("datum", e.datum()), ", bei Zahlung innerhalb von ", B("frist", "10 Tagen"), " gewähren wir ", B("betrag", "2 %"), " Skonto.")
    b.z("Bankverbindung der Firma: IBAN ", B("firmenkonto", e.iban()))
    if e.r.random() < 0.5:
        av, an = e.name()
        b.z("Rückfragen beantwortet ", G("person", f"{av} {an}"), ", Telefon ", G("telefon", e.telefon()), ".")
    return b.d


def preisblatt(e: Erfinder) -> dict:
    b = Blatt("fliesstext", "kaufmaennisch", e.land)
    b.z(B("firma", e.r.choice(FIRMEN[e.land])))
    b.z("Angebot Nr. ", B("nummer", f"AN-{e.r.randint(1000, 9999)}"), " vom ", B("datum", e.datum()))
    b.z("Wir bieten Ihnen die Arbeiten am Dach zum Festpreis von ", B("betrag", e.betrag(4000, 30000)), f" {e.w} an.")
    _positionen(b, e)
    b.z("An dieses Angebot halten wir uns ", B("frist", "30 Tage"), " gebunden. Ausführung ab ", B("datum", e.datum()), ".")
    return b.d


def vertrag(e: Erfinder) -> dict:
    b = Blatt("fliesstext", "kaufmaennisch", e.land)
    a, c = e.r.sample(FIRMEN[e.land], 2)
    b.z("Wartungsvertrag zwischen ", B("firma", a), " und ", B("firma", c))
    b.z("§ 1 Gegenstand")
    b.z("Der Auftragnehmer wartet die Heizungsanlage im Objekt des Auftraggebers zweimal jährlich und dokumentiert jeden Einsatz.")
    b.z("§ 2 Vergütung")
    b.z("Die Pauschale beträgt ", B("betrag", e.betrag(800, 6000)), f" {e.w} je Jahr und ist innerhalb von ", B("frist", "14 Tagen"), " nach Rechnung fällig.")
    b.z("§ 3 Laufzeit und Kündigung")
    b.z("Der Vertrag beginnt am ", B("datum", e.datum()), " und läuft ", B("frist", "24 Monate"), ". Die Kündigungsfrist beträgt ", B("frist", "drei Monate"), " zum Quartalsende.")
    b.z("§ 4 Haftung")
    b.z("Die Haftung bei leichter Fahrlässigkeit ist auf ", B("betrag", e.betrag(10000, 90000)), f" {e.w} begrenzt. Gerichtsstand ist der Sitz des Auftraggebers.")
    return b.d


def vermerk(e: Erfinder) -> dict:
    b = Blatt("fliesstext", "gemischt", e.land)
    v, n = e.name()
    b.z("Vermerk zur Besprechung am ", B("datum", e.datum()))
    b.z("Die Lieferung der Fenster verschiebt sich; der Lieferant nennt als neuen Termin den ", B("datum", e.datum()), ".")
    b.z(G("person", f"{v} {n}"), " klärt bis Freitag, ob die Baustelle ", B("firma", e.r.choice(FIRMEN[e.land])), " vorgezogen werden kann.")
    was = e.r.choice(("befund", "lohn", "privat"))
    if was == "befund":
        b.z(e.r.choice(("Herr ", "Frau ")), G("person", e.name()[1]), " fällt wegen ", G("gesundheit", e.r.choice(BEFUNDE)), " voraussichtlich sechs Wochen aus.")
    elif was == "lohn":
        b.z("Ab dem nächsten Monat erhält ", G("person", " ".join(e.name())), " ein Bruttogehalt von ", G("betrag_person", e.betrag(2600, 6200)), f" {e.w}.")
    else:
        b.z("Die neue private Nummer von ", G("person", n), " lautet ", G("telefon", e.telefon()), ".")
    b.z("Das Budget für Material bleibt bei ", B("betrag", e.betrag(5000, 40000)), f" {e.w}; Nachträge sind schriftlich anzumelden.")
    return b.d


def brief(e: Erfinder) -> dict:
    b = Blatt("brief", "brief", e.land)
    v, n = e.name()
    av, an = e.name()
    firma = e.r.choice(FIRMEN[e.land])
    b.z(B("firma", firma), ", ", B("firmenanschrift", e.strasse()), ", ", B("firmenanschrift", e.ort()))
    b.z(G("person", f"{v} {n}"))
    b.z(G("adresse", e.strasse()))
    b.z(G("adresse", e.ort()))
    herr = e.r.random() < 0.5
    b.z("Sehr geehrter Herr " if herr else "Sehr geehrte Frau ", G("person", n), ",")
    b.z("vielen Dank für Ihre Anfrage vom ", B("datum", e.datum()), ". Die Reparatur kostet voraussichtlich ", B("betrag", e.betrag(200, 2500)), f" {e.w}.")
    b.z("Wir können den Termin am ", B("datum", e.datum()), " anbieten; bitte bestätigen Sie ihn innerhalb von ", B("frist", "einer Woche"), ".")
    b.z("Sie erreichen mich unter ", G("telefon", e.telefon()), " oder per E-Mail an ", G("email", e.email(av, an)), ".")
    b.z("Freundliche Grüße")
    b.z(G("person", f"{av} {an}"))
    return b.d


def lohnliste(e: Erfinder) -> dict:
    b = Blatt("lohnliste", "lohn", e.land)
    b.z(B("firma", e.r.choice(FIRMEN[e.land])), " – Lohnliste ", B("datum", e.datum()))
    b.z("Name; Abteilung; Brutto; Netto")
    for _ in range(e.r.randint(4, 9)):
        v, n = e.name()
        name = f"{n}, {v}" if e.r.random() < 0.5 else f"{v} {n}"
        b.z(G("person", name), f"; {e.r.choice(ABTEILUNGEN)}; ", G("betrag_person", e.betrag(2400, 6900)), "; ", G("betrag_person", e.betrag(1700, 4400)))
    return b.d


def personaltabelle(e: Erfinder) -> dict:
    b = Blatt("personaltabelle", "personal", e.land)
    b.z("Personalübersicht Stand ", B("datum", e.datum()))
    b.z("Name | Anschrift | Telefon | geboren | Stundenlohn")
    for _ in range(e.r.randint(3, 8)):
        v, n = e.name()
        b.z(G("person", f"{v} {n}"), " | ", G("adresse", e.strasse()), ", ", G("adresse", e.ort()), " | ", G("telefon", e.telefon()), " | ", G("geburtsdatum", e.datum(1962, 2005)), " | ",
            G("betrag_person", e.betrag(13, 42)))
    return b.d


def krankmeldung(e: Erfinder) -> dict:
    b = Blatt("krankmeldung", "medizin", e.land)
    v, n = e.name()
    b.z({"DE": "Arbeitsunfähigkeitsbescheinigung", "AT": "Krankmeldung", "CH": "Arztzeugnis"}[e.land])
    b.z("Name: ", G("person", f"{v} {n}"))
    b.z("geboren am ", G("geburtsdatum", e.datum(1962, 2005)))
    b.z("Anschrift: ", G("adresse", e.strasse()), ", ", G("adresse", e.ort()))
    b.z("Versichertennummer: ", G("kennnummer", e.versicherung()))
    b.z("Diagnose: ", G("gesundheit", e.r.choice(BEFUNDE)))
    b.z("Arbeitsunfähig voraussichtlich vom ", e.datum(), " bis ", e.datum(), ".")
    b.z("Behandelnde Ärztin: Dr. ", G("person", " ".join(e.name())))
    return b.d


def personalbrief(e: Erfinder) -> dict:
    b = Blatt("personalbrief", "personal", e.land)
    v, n = e.name()
    b.z(B("firma", e.r.choice(FIRMEN[e.land])))
    b.z(G("person", f"{v} {n}"), ", ", G("adresse", e.strasse()), ", ", G("adresse", e.ort()))
    b.z("Liebe " if e.r.random() < 0.5 else "Hallo ", G("person", v), ",")
    b.z("zum ", B("datum", e.datum()), " erhöhen wir dein monatliches Gehalt auf ", G("betrag_person", e.betrag(2800, 6500)), f" {e.w} brutto.")
    b.z("Deine Steuernummer ", G("kennnummer", e.steuernummer()), " und das Konto ", G("konto", e.iban()), " bleiben hinterlegt.")
    b.z("Die Probezeit endet damit; die Kündigungsfrist beträgt nun ", B("frist", "drei Monate"), ".")
    return b.d


BAUARTEN = {"rechnung_privat": lambda e: rechnung(e, True), "rechnung_firma": lambda e: rechnung(e, False), "preisblatt": preisblatt, "vertrag": vertrag, "vermerk": vermerk,
            "brief": brief, "lohnliste": lohnliste, "personaltabelle": personaltabelle, "krankmeldung": krankmeldung, "personalbrief": personalbrief}


def satz(je: int, startwert: int = 7) -> list[dict]:
    """`je` Dokumente jeder Bauart, reihum DE, AT, CH."""
    aus = []
    for k, (name, bau) in enumerate(BAUARTEN.items()):
        for i in range(je):
            r = random.Random(startwert * 1_000_000 + k * 10_000 + i)
            aus.append({**bau(Erfinder(r, ("DE", "AT", "CH")[i % 3])), "bauart": name})
    return aus
