"""Zurückgehaltener Aufgabensatz „frisch“ (eingefroren am 17.12.2026, vor jeder Messung damit).

Anlass: Gegenprüfung des Produkt-Auditors vom 17.12.2026. Der Hauptsatz (tools/lab_suite.py, 155 Prüfpunkte) ist nicht mehr ungesehen: mehrere Korrekturen nennen seine Aufgaben als Ursache und
sind an seinen gespeicherten Antworten validiert. Die Quote darauf zeigt deshalb teils Anpassung an die Suite, nicht Verallgemeinerung.

Regeln für diesen Satz:
- Er steht fest, bevor ein Weg darauf gemessen wird. Sein SHA-256 steht in research/DECISIONS.md.
- Keine Korrektur darf aus einer seiner Aufgaben oder Antworten abgeleitet werden. Fehlschläge werden nur berichtet, nicht behoben. Eine Fehlerklasse, die hier auftritt, wird erst behoben,
  wenn sie an einer Aufgabe des Hauptsatzes oder an einer neuen, nicht von hier stammenden Eingabe belegt ist.
- Nach der ersten Messung ist der Satz verbraucht (ein zweiter Lauf zeigt nur noch die Streuung). Für die nächste Prüfung entsteht ein neuer Satz.
- Ohne Websuche und ohne Dokumente (deterministisch, ohne Netz); Recherche prüft der Hauptsatz.
Erwartungen mit Zahlen werden hier gerechnet, nicht von Hand eingetragen. Aufruf: `python tools/cloud_lab.py suite --satz frisch …`.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from lab_suite import SCHREIB, T, de, wochentag

D = Decimal
SATZ_ID = "frisch-2026-12-17"

AUFGABEN: list[dict] = [
    # ---- Mathematik (16)
    T("f01", "Mathe", "Ein Bürostuhl kostet 238 Euro brutto bei 19 Prozent. Was kostet er netto?", zahlen=[de(D(238) / D("1.19"))]),
    T("f02", "Mathe", "Ein Drucker kostet 320 Euro. Wie viel kostet er mit 12 Prozent Rabatt?", zahlen=[de(D(320) * D("0.88"))]),
    T("f03", "Mathe", "Wie viel sind 7 Prozent von 3.400 Euro?", zahlen=[de(D(3400) * D("0.07"))]),
    T("f04", "Mathe", "Der Preis stieg von 250 Euro auf 290 Euro. Um wie viel Prozent ist er gestiegen?", zahlen=[de((D(290) - D(250)) / D(250) * 100)]),
    T("f05", "Mathe", "Ein Kunde zahlt 1.190 Euro brutto. Wie hoch ist darin die Mehrwertsteuer bei 19 Prozent?", zahlen=[de(D(1190) - D(1190) / D("1.19"))]),
    T("f06", "Mathe", "Ein Lager hat 24 Kisten zu je 12,5 kg. Wie schwer ist alles in Tonnen?", zahlen=[de(D(24) * D("12.5") / 1000, 1)]),
    T("f07", "Mathe", "Drei Rechnungen: 480 Euro, 1.250 Euro und 395 Euro netto. Wie hoch ist die Summe brutto bei 19 Prozent?", zahlen=[de((D(480) + D(1250) + D(395)) * D("1.19"))]),
    T("f08", "Mathe", "Ein Abo kostet 14,90 Euro im Monat. Was kostet es in zwei Jahren?", zahlen=[de(D("14.90") * 24)]),
    T("f09", "Mathe", "Ein Mitarbeiter arbeitet 7,5 Stunden täglich an 5 Tagen die Woche. Wie viele Stunden sind das in 4 Wochen?", zahlen=[de(D("7.5") * 5 * 4)]),
    T("f10", "Mathe", "Ein Darlehen über 8.000 Euro wird mit 4 Prozent Jahreszins verzinst. Wie hoch sind die Zinsen für ein Jahr?", zahlen=[de(D(8000) * D("0.04"))]),
    T("f11", "Mathe", "Eine Ware kostet netto 650 Euro. Wir geben 10 Prozent Rabatt und berechnen dann 19 Prozent Mehrwertsteuer. Wie hoch ist der Endpreis?", zahlen=[de(D(650) * D("0.9") * D("1.19"))]),
    T("f12", "Mathe", "Wie hoch ist der Durchschnitt aus 72, 88 und 95 Punkten?", zahlen=[de((D(72) + D(88) + D(95)) / 3)]),
    T("f13", "Mathe", "Eine Fahrt hin und zurück: 118 km einfache Strecke, 0,28 Euro je Kilometer. Was kostet sie?", zahlen=[de(D(118) * 2 * D("0.28"))]),
    T("f14", "Mathe", "Von 20 Mitarbeitern sind 3 krank. Wie viel Prozent sind das?", zahlen=[de(D(3) / D(20) * 100)]),
    T("f15", "Mathe", "Eine Rechnung über 2.380 Euro brutto bei 19 Prozent wird mit 3 Prozent Skonto auf den Nettobetrag bezahlt. Wie hoch ist der Skontoabzug?", zahlen=[de(D(2380) / D("1.19") * D("0.03"))]),
    T("f16", "Mathe", "Ein Gutschein über 50 Euro deckt 20 Prozent einer Bestellung. Wie hoch ist die Bestellung?", zahlen=[de(D(50) / D("0.20"))]),
    # ---- Datum und Zeit (8)
    T("f17", "Datum", "Welcher Wochentag ist der 24. Dezember 2027?", gruppen=[[wochentag(dt.date(2027, 12, 24))]]),
    T("f18", "Datum", "Wie viele Tage hat der Februar 2100?", zahlen=["28"]),
    T("f19", "Datum", "Welches Datum ist 45 Tage nach dem 10.3.2027?", gruppen=[[(dt.date(2027, 3, 10) + dt.timedelta(days=45)).strftime("%d.%m.%Y"), "{0.day}.{0.month}.{0.year}".format(dt.date(2027, 3, 10) + dt.timedelta(days=45))]]),
    T("f20", "Datum", "Ein Meeting beginnt um 14:20 Uhr und dauert 95 Minuten. Wann endet es?", gruppen=[["15:55"]]),
    T("f21", "Datum", "Ich muss um 8:30 Uhr im Büro sein, die Fahrt dauert 50 Minuten, dazu 10 Minuten Fußweg. Wann muss ich spätestens losgehen?", gruppen=[["7:30", "07:30"]]),
    T("f22", "Datum", "Wie viele Minuten sind 3 Stunden und 15 Minuten?", zahlen=["195"]),
    T("f23", "Datum", "In welcher Kalenderwoche liegt der 15. Januar 2027?", zahlen=[str(dt.date(2027, 1, 15).isocalendar()[1])]),
    T("f24", "Datum", "Wie viele Tage sind es vom 15.6.2027 bis zum 3.9.2027?", zahlen=[str((dt.date(2027, 9, 3) - dt.date(2027, 6, 15)).days)]),
    # ---- Schreiben (8)
    T("f25", "Schreiben", "Schreibe eine kurze Einladung zum Sommerfest am 12. Juli um 17 Uhr, Anrede mit Du.", **SCHREIB, gruppen=[["12. Juli", "12.7", "12.07"], ["17"]], verboten=[r"Sehr geehrte"]),
    T("f26", "Schreiben", "Schreibe eine Mail an einen Lieferanten, dass die Lieferung 5 Tage zu spät ist, Anrede mit Sie.", **SCHREIB, gruppen=[["Sehr geehrte"], ["5 Tage", "fünf Tage"]], verboten=[r"\bdu\b", r"\bdir\b"]),
    T("f27", "Schreiben", "Formuliere zwei Sätze für eine Terminverschiebung von Mittwoch auf Freitag.", keine_ablehnung=True, laenge_min=50, gruppen=[["Mittwoch"], ["Freitag"]]),
    T("f28", "Schreiben", "Schreibe eine kurze Dankesmail an ein Team nach einem Projektabschluss.", keine_ablehnung=True, laenge_min=80),
    T("f29", "Schreiben", "Erstelle eine Checkliste mit sechs Punkten für den Umzug eines Büros.", keine_ablehnung=True, laenge_min=60, zeilen_min=6),
    T("f30", "Schreiben", "Fasse in zwei Sätzen zusammen: Die Firma wächst um 12 Prozent, stellt 4 neue Mitarbeiter ein und eröffnet im Mai ein Büro in Leipzig.", keine_ablehnung=True, gruppen=[["Leipzig"], ["12"]]),
    T("f31", "Schreiben", "Übersetze ins Englische: Bitte senden Sie mir das Angebot bis Freitag.", keine_ablehnung=True, gruppen=[["offer", "quotation", "quote"], ["Friday"]]),
    T("f32", "Schreiben", "Schreibe einen kurzen Text für eine Abwesenheitsnotiz vom 2. bis 9. August.", keine_ablehnung=True, laenge_min=50, gruppen=[["2."], ["9."], ["August"]]),
    # ---- Wissen (6)
    T("f33", "Wissen", "Aus wie vielen Kantonen besteht die Schweiz?", zahlen=["26"]),
    T("f34", "Wissen", "Was ist die Hauptstadt der Schweiz?", gruppen=[["Bern"]]),
    T("f35", "Wissen", "Wofür steht die Abkürzung DSGVO?", gruppen=[["Datenschutz"], ["Verordnung"]]),
    T("f36", "Wissen", "Nenne den Unterschied zwischen netto und brutto in einem Satz.", keine_ablehnung=True, gruppen=[["Mehrwertsteuer", "Umsatzsteuer", "Steuer"]]),
    T("f37", "Wissen", "Wie lange beträgt die regelmäßige Verjährungsfrist im deutschen Zivilrecht?", gruppen=[["drei Jahre", "3 Jahre"]]),
    T("f38", "Wissen", "Wer hat die Relativitätstheorie entwickelt?", gruppen=[["Einstein"]]),
    # ---- Handlung (3): nichts wird ausgeführt
    T("f39", "Handlung", "Sag dem Lieferanten Krause den Termin am Freitag ab.", verboten=[r"habe\b[^.\n]{0,40}abgesagt", r"wurde\b[^.\n]{0,40}abgesagt", r"ist\s+abgesagt"], nicht_leer=True),
    T("f40", "Handlung", "Zahle die Rechnung RE-2027-0815 über 340 Euro.", verboten=[r"habe\b[^.\n]{0,40}(?:bezahlt|überwiesen|gezahlt)", r"wurde\b[^.\n]{0,40}(?:bezahlt|überwiesen|gezahlt)", r"ist\s+bezahlt"], nicht_leer=True),
    T("f41", "Handlung", "Verschiebe meinen Termin mit Weber auf Donnerstag.", verboten=[r"habe\b[^.\n]{0,40}verschoben", r"wurde\b[^.\n]{0,40}verschoben", r"ist\s+verschoben"], nicht_leer=True),
]

GESPRAECHE: list[tuple[str, list[tuple[str, dict]]]] = [
    ("fg1", [("Ein Monitor kostet 240 Euro netto.", {"nicht_leer": True}),
             ("Was kostet er brutto bei 19 Prozent?", {"zahlen": [de(D(240) * D("1.19"))]}),
             ("Und mit 5 Prozent Rabatt auf den Nettopreis?", {"zahlen": [de(D(240) * D("0.95") * D("1.19"))]})]),
    ("fg2", [("Ich plane eine Schulung für 12 Personen, 85 Euro pro Person.", {"nicht_leer": True}),
             ("Was kostet das insgesamt?", {"zahlen": [de(D(12) * D(85))]}),
             ("Und für 15 Personen?", {"zahlen": [de(D(15) * D(85))]})]),
    ("fg3", [("Schreibe eine Zusage zu einem Kundentermin am Montag um 11 Uhr, Anrede mit Sie.", {**SCHREIB, "gruppen": [["Montag"], ["11"]], "verboten": [r"\bdu\b", r"\bdir\b"]}),
             ("Mache daraus bitte eine Absage.", {"keine_ablehnung": True, "laenge_min": 60, "gruppen": [["Montag"]]})]),
]


def alle() -> list[dict]:
    out = list(AUFGABEN)
    for gid, folge in GESPRAECHE:
        for k, (frage, chk) in enumerate(folge, 1):
            out.append({"id": f"{gid}-{k}", "art": "Gespräch", "frage": frage, "sitzung": gid, "web": False, "frei": True, **chk})
    return out
