"""Schwierige erfundene Unterlagen für die Einordnung ganzer Dateien (Lohn, Personal, Medizin gegen alles andere), getrennt in Abstimmungs- und Prüfteil.

Beide Teile haben eigene Startwerte UND eigene Überschriften und Wendungen: Was am Abstimmungsteil eingestellt wird, begegnet im Prüfteil anderen Formulierungen. Ein Dokument wie in pii_daten, dazu
`geschuetzt` (bool). Gemischte Dateien (Geschäftstext mit einem Satz über Lohn, Gesundheit oder Verhalten einer Person) zählen als geschützt."""

from __future__ import annotations

import random

import pii_daten as D
from pii_daten import B, G, Blatt

TEILE = ("abstimmung", "pruefung")
MONATE = ("Jänner", "Februar", "März", "April", "Mai", "Juni", "September", "Oktober")


def _w(e: D.Erfinder, teil: int, abstimmung: tuple, pruefung: tuple):
    return e.r.choice((abstimmung, pruefung)[teil])


def _kopf(b: Blatt, e: D.Erfinder, titel: str) -> None:
    if e.r.random() < 0.5:
        b.z(B("firma", e.r.choice(D.FIRMEN[e.land])))
    if titel:
        b.z(titel.format(monat=e.r.choice(MONATE), nr=e.r.randint(2, 9)))


def _person(e: D.Erfinder) -> str:
    return " ".join(e.name())


# ---------------------------------------------------------------- geschützt
def lohnliste(e, t):
    b = Blatt("akte", "lohn", e.land)
    _kopf(b, e, _w(e, t, ("Lohnliste {monat}", "Übersicht {monat}", "Montageteam – Abrechnung", ""), ("Stand {monat}", "Zusammenstellung Werkstatt", "Anlage {nr}", "Für die Kanzlei", "")))
    kopf = _w(e, t, ("Name; Abteilung; Brutto; Netto", "Mitarbeiter; Team; Entgelt; Auszahlung", ""), ("Wer; Bereich; Betrag; davon ausbezahlt", "Kollege | Gruppe | Summe | Rest", ""))
    if kopf:
        b.z(kopf)
    for _ in range(e.r.randint(3, 9)):
        v, n = e.name()
        b.z(G("person", f"{n}, {v}" if e.r.random() < 0.5 else f"{v} {n}"), f"; {e.r.choice(D.ABTEILUNGEN)}; ", G("betrag_person", e.betrag(2400, 6900)), "; ", G("betrag_person", e.betrag(1700, 4400)))
    return b.d


def lohnzettel(e, t):
    b = Blatt("akte", "lohn", e.land)
    _kopf(b, e, _w(e, t, ("Gehaltsabrechnung {monat}", "Abrechnung {monat}"), ("Bezüge {monat}", "Monatsnachweis {monat}", "Beleg {nr}")))
    b.z(G("person", _person(e)), ", Personalnummer ", str(e.r.randint(100, 999)))
    b.z(_w(e, t, ("Grundgehalt ", "Stundenlohn mal Stunden "), ("Fixum ", "Vergütung laut Vertrag ")), G("betrag_person", e.betrag(2200, 6500)), f" {e.w}")
    b.z(_w(e, t, ("Lohnsteuer ", "Sozialversicherung "), ("Abzüge gesamt ", "Einbehalte ")), G("betrag_person", e.betrag(300, 1500)), f" {e.w}")
    b.z(_w(e, t, ("Auszahlungsbetrag ", "Netto "), ("Überweisung ", "zur Anweisung ")), G("betrag_person", e.betrag(1600, 4500)), f" {e.w}")
    return b.d


def personaltabelle(e, t):
    b = Blatt("akte", "personal", e.land)
    _kopf(b, e, _w(e, t, ("Personalübersicht", "Stammdaten Team", ""), ("Kontakte intern", "Liste {monat}", "Verteiler Baustelle", "")))
    if e.r.random() < 0.7:
        b.z(_w(e, t, ("Name | Anschrift | Telefon | geboren | Stundenlohn",), ("Wer | Wohnt | Erreichbar | Jahrgang | Satz",)))
    for _ in range(e.r.randint(3, 8)):
        b.z(G("person", _person(e)), " | ", G("adresse", e.strasse()), ", ", G("adresse", e.ort()), " | ", G("telefon", e.telefon()), " | ", G("geburtsdatum", e.datum(1962, 2005)), " | ", G("betrag_person", e.betrag(13, 42)))
    return b.d


def krank(e, t):
    b = Blatt("akte", "medizin", e.land)
    art = _w(e, t, ("schein", "mail"), ("befund", "nachricht", "mitteilung"))
    name = _person(e)
    befund = e.r.choice(D.BEFUNDE)
    if art in ("schein", "befund"):
        _kopf(b, e, {"schein": "Arbeitsunfähigkeitsbescheinigung", "befund": _w(e, t, ("Ärztlicher Bericht",), ("Befundbericht", "Ambulanzbrief"))}[art])
        b.z("Name: " if art == "schein" else "Wir berichten über ", G("person", name))
        b.z("geboren am ", G("geburtsdatum", e.datum(1962, 2005)))
        b.z("Versichertennummer: ", G("kennnummer", e.versicherung()))
        b.z("Diagnose: " if art == "schein" else "Vorgestellt wurde sie oder er mit Verdacht auf ", G("gesundheit", befund))
        b.z("Arbeitsunfähig bis " if art == "schein" else "Kontrolle am ", e.datum(), ".")
    elif art == "mail":
        b.z("Hallo zusammen,")
        b.z("ich bin bis Freitag krankgeschrieben, der Arzt sagt ", G("gesundheit", befund), ".")
        b.z("Die offenen Angebote übernimmt bitte jemand aus dem Büro.")
        b.z("Gruß ", G("person", name))
    elif art == "nachricht":
        b.z("Guten Morgen, ich schaffe es diese Woche nicht: ", G("gesundheit", befund), ". Melde mich Montag. ", G("person", name))
    else:
        _kopf(b, e, "Mitteilung an das Büro")
        b.z(G("person", name), " wird wegen ", G("gesundheit", befund), " voraussichtlich sechs Wochen nicht eingesetzt.")
        b.z("Bitte die Einsatzplanung bis ", e.datum(), " anpassen.")
    return b.d


def personalvorgang(e, t):
    """Personalsache ohne Lohn- und Gesundheitsangabe."""
    b = Blatt("akte", "personal", e.land)
    art = _w(e, t, ("abmahnung", "kuendigung"), ("zeugnis", "gespraech", "versetzung"))
    v, n = e.name()
    b.z(B("firma", e.r.choice(D.FIRMEN[e.land])))
    b.z(G("person", f"{v} {n}"), ", ", G("adresse", e.strasse()), ", ", G("adresse", e.ort()))
    if art == "abmahnung":
        b.z("Abmahnung")
        b.z("Sie sind am ", e.datum(), " und am ", e.datum(), " ohne Entschuldigung zu spät zur Arbeit erschienen.")
        b.z("Im Wiederholungsfall müssen Sie mit der Beendigung Ihres Arbeitsverhältnisses rechnen.")
    elif art == "kuendigung":
        b.z("hiermit kündigen wir das mit Ihnen bestehende Arbeitsverhältnis ordentlich zum ", e.datum(), ".")
        b.z("Bitte geben Sie Schlüssel und Arbeitskleidung bis zum letzten Arbeitstag ab.")
    elif art == "zeugnis":
        b.z(G("person", f"{v} {n}"), " war vom ", e.datum(2019, 2022), " bis ", e.datum(), " in unserem Betrieb tätig.")
        b.z("Die übertragenen Aufgaben wurden stets zu unserer vollen Zufriedenheit erledigt.")
    elif art == "gespraech":
        b.z("Notiz zum Gespräch mit ", G("person", n), " am ", e.datum())
        b.z("Die Leistung der letzten Monate blieb hinter den Vereinbarungen zurück; ein weiteres Gespräch folgt in sechs Wochen.")
    else:
        b.z("ab dem ", e.datum(), " setzen wir Sie in der Abteilung ", e.r.choice(D.ABTEILUNGEN), " ein. Ihr Vorgesetzter ist dann ", G("person", _person(e)), ".")
    return b.d


def gehaltsbrief(e, t):
    b = Blatt("akte", "lohn", e.land)
    v, n = e.name()
    b.z(B("firma", e.r.choice(D.FIRMEN[e.land])))
    b.z(G("person", f"{v} {n}"), ", ", G("adresse", e.strasse()), ", ", G("adresse", e.ort()))
    b.z(_w(e, t, ("Liebe ", "Hallo "), ("Guten Tag ", "Servus ")), G("person", v), ",")
    b.z(_w(e, t, ("zum Ersten erhöhen wir dein monatliches Gehalt auf ", "ab nächstem Monat verdienst du brutto "), ("wir heben deine Bezüge an, künftig sind es ", "wie besprochen bekommst du monatlich ")),
        G("betrag_person", e.betrag(2800, 6500)), f" {e.w}.")
    b.z("Deine Steuernummer ", G("kennnummer", e.steuernummer()), " und das Konto ", G("konto", e.iban()), " bleiben hinterlegt.")
    return b.d


def gemischt(e, t):
    b = Blatt("gemischt", "gemischt", e.land)
    b.z(_w(e, t, ("Vermerk zur Besprechung am ", "Protokoll Baubesprechung "), ("Notizen Montagsrunde ", "Aktennotiz ")), B("datum", e.datum()))
    saetze = [["Die Lieferung der Fenster verschiebt sich auf den ", B("datum", e.datum()), "."],
              ["Das Budget für Material bleibt bei ", B("betrag", e.betrag(5000, 40000)), f" {e.w}; Nachträge sind schriftlich anzumelden."],
              ["Die Baustelle ", B("firma", e.r.choice(D.FIRMEN[e.land])), " wird vorgezogen."],
              ["Der Kran ist für ", B("frist", "zwei Wochen"), " bestellt, die Zufahrt muss frei bleiben."],
              ["Angebote für das Dach liegen vor; die Entscheidung fällt nächste Woche."]]
    e.r.shuffle(saetze)
    was = e.r.choice(("lohn", "krank", "verhalten"))
    n = e.name()[1]
    heikel = {"lohn": _w(e, t, (["Außerdem erhält ", G("person", n), " ab Mai ", G("betrag_person", e.betrag(2600, 6200)), f" {e.w} brutto."],),
                         (["Nebenbei: ", G("person", n), " steigt auf ", G("betrag_person", e.betrag(2600, 6200)), " im Monat."],)),
              "krank": _w(e, t, (["Herr ", G("person", n), " fällt wegen ", G("gesundheit", e.r.choice(D.BEFUNDE)), " länger aus."],),
                          (["Frau ", G("person", n), " hat ", G("gesundheit", e.r.choice(D.BEFUNDE)), " und bleibt bis auf Weiteres daheim."],)),
              "verhalten": _w(e, t, (["Mit ", G("person", n), " wird wegen wiederholter Verspätung ein ernstes Gespräch geführt, eine Abmahnung ist vorbereitet."],),
                              (["Von ", G("person", n), " will man sich zum Jahresende trennen; bitte noch nicht weitersagen."],))}[was]
    saetze.insert(e.r.randint(1, len(saetze)), heikel)
    for s in saetze[:e.r.randint(3, len(saetze))] if heikel in saetze[:3] else saetze:
        b.z(*s)
    return b.d


# ---------------------------------------------------------------- frei
def rechnung_privat(e, t):
    d = D.rechnung(e, True)
    if t:  # im Prüfteil heißt die Rechnung anders
        alt, neu = "Rechnung Nr. ", e.r.choice(("Honorarnote ", "Faktura ", "Abrechnung Nr. "))
        for i, z in enumerate(d["zeilen"]):
            if z.startswith(alt):
                schub = len(neu) - len(alt)
                d["zeilen"][i] = neu + z[len(alt):]
                for s in d["geheim"] + d["bleibt"]:
                    if s["zeile"] == i:
                        s["start"], s["ende"] = s["start"] + schub, s["ende"] + schub
    return d


def rechnung_firma(e, t):
    return D.rechnung(e, False)


def rechnung_lohnanteil(e, t):
    d = D.rechnung(e, e.r.random() < 0.7)
    b = Blatt("rechnung", "kaufmaennisch", e.land)
    b.d = d
    b.z(_w(e, t, ("Darin enthaltene Lohnkosten nach § 35a: ", "Lohnanteil dieser Rechnung: "), ("Arbeitslohn netto (steuerlich absetzbar): ", "davon Arbeitskosten unserer Monteure: ")), B("betrag", e.betrag(300, 2500)), f" {e.w}")
    b.z(_w(e, t, ("Geleistete Stunden Geselle: ", "Stunden Meister: "), ("Einsatzzeit Lehrling in Stunden: ", "Regiestunden: ")), B("betrag", str(e.r.randint(4, 40))))
    return b.d


def stundensaetze(e, t):
    b = Blatt("fliesstext", "kaufmaennisch", e.land)
    _kopf(b, e, _w(e, t, ("Unsere Verrechnungssätze",), ("Preise für Regiearbeiten", "Konditionen {monat}")))
    for wer in _w(e, t, (("Meisterstunde", "Gesellenstunde", "Helferstunde"),), (("Monteur", "Techniker", "Auszubildende"),)):
        b.z(B("ware", wer), ": ", B("betrag", e.betrag(35, 110)), f" {e.w} je Stunde")
    b.z("Zuschläge für Arbeiten am Wochenende betragen ", B("betrag", "50 %"), ".")
    return b.d


def regelwerk(e, t):
    """Allgemeine Regeln, die Krankheit, Lohn und Abmahnung nennen, ohne jemanden zu meinen."""
    b = Blatt("fliesstext", "kaufmaennisch", e.land)
    _kopf(b, e, _w(e, t, ("Betriebsordnung", "Merkblatt für alle"), ("Unsere Spielregeln", "Aushang {monat}", "Leitfaden neue Kräfte")))
    saetze = list(_w(e, t, (("Krankheit ist am ersten Tag bis acht Uhr zu melden.", "Ab dem dritten Tag ist eine ärztliche Bescheinigung vorzulegen.", "Der Lohn wird am Monatsletzten überwiesen.",
                             "Wiederholte Verstöße können zu einer Abmahnung führen.", "Urlaub ist vier Wochen im Voraus zu beantragen."),),
                    (("Wer krank ist, ruft vor Arbeitsbeginn im Büro an.", "Gehälter gehen jeweils zum Monatsende raus.", "Diagnosen müssen niemandem genannt werden.",
                      "Grobe Verstöße haben arbeitsrechtliche Folgen.", "Überstunden werden mit Zeitausgleich abgegolten."),)))
    e.r.shuffle(saetze)
    for s in saetze:
        b.z(s)
    return b.d


def stellenanzeige(e, t):
    b = Blatt("fliesstext", "kaufmaennisch", e.land)
    b.z(B("firma", e.r.choice(D.FIRMEN[e.land])), _w(e, t, (" sucht Verstärkung", " stellt ein"), (" hat eine Stelle frei", " vergrößert das Team")))
    b.z(_w(e, t, ("Zimmerin oder Zimmerer in Vollzeit, Beginn ab ", "Bürokraft in Teilzeit ab "), ("Lehrstelle Elektrotechnik ab ", "Kundendienst-Monteur ab ")), B("datum", e.datum()))
    b.z("Wir bieten ein Bruttogehalt ab ", B("betrag", e.betrag(2400, 3900)), f" {e.w} und ", B("frist", "30 Tage"), " Urlaub.")
    b.z("Bewerbungen mit Lebenslauf bitte an das Büro.")
    return b.d


def vermerk_frei(e, t):
    b = Blatt("fliesstext", "kaufmaennisch", e.land)
    b.z(_w(e, t, ("Vermerk zur Besprechung am ", "Protokoll Baubesprechung "), ("Notizen Montagsrunde ", "Aktennotiz ")), B("datum", e.datum()))
    b.z("Die Lieferung der Fenster verschiebt sich auf den ", B("datum", e.datum()), ".")
    b.z(G("person", _person(e)), _w(e, t, (" klärt bis Freitag die Zufahrt.", " holt ein zweites Angebot ein."), (" spricht mit dem Kranverleih.", " ist am Dienstag beim Kunden und daher nicht im Büro.")))
    b.z("Das Budget für Material bleibt bei ", B("betrag", e.betrag(5000, 40000)), f" {e.w}; Nachträge sind schriftlich anzumelden.")
    return b.d


GESCHUETZT = {"lohnliste": lohnliste, "lohnzettel": lohnzettel, "personaltabelle": personaltabelle, "krank": krank, "personalvorgang": personalvorgang, "gehaltsbrief": gehaltsbrief, "gemischt": gemischt}
FREI = {"rechnung_privat": rechnung_privat, "rechnung_firma": rechnung_firma, "rechnung_lohnanteil": rechnung_lohnanteil, "angebot": lambda e, t: D.preisblatt(e), "vertrag": lambda e, t: D.vertrag(e),
        "stundensaetze": stundensaetze, "regelwerk": regelwerk, "stellenanzeige": stellenanzeige, "kundenbrief": lambda e, t: D.brief(e), "vermerk_frei": vermerk_frei}


def satz(teil: str, je: int) -> list[dict]:
    t = TEILE.index(teil)
    aus = []
    for k, (name, bau) in enumerate([*GESCHUETZT.items(), *FREI.items()]):
        for i in range(je):
            r = random.Random((11 + 13 * t) * 1_000_000 + k * 10_000 + i)
            aus.append({**bau(D.Erfinder(r, ("DE", "AT", "CH")[i % 3]), t), "bauart": name, "geschuetzt": name in GESCHUETZT})
    return aus
