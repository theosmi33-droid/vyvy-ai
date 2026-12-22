"""Unabhängige Suite mit über 100 unbekannten, fachübergreifenden Aufgaben für das Cloud-Labor (Textaufgaben; Dokumente, Bilder und Audio prüfen die bestehenden zwölf Laboraufgaben).

Die Aufgaben stehen fest, bevor ein Weg gemessen wird, und sind kein Anlass für Code. Erwartungen mit Zahlen werden hier gerechnet, nicht von Hand eingetragen. Bewertet wird nach Fakten und Bedeutung (lab_checks):
jede erwartete Zahl als Zahl, Gruppen gleichwertiger Wörter statt Einzelwörter, Zahl-Kontext-Paare (eine richtige Zahl mit falscher Bedeutung ist ein Fehler), Mindestlänge, und eine bloße Ablehnung ist bei
Schreib- und Rechenaufgaben ein Fehler. Wege: R Rohmodell, P Produktkern, Z allgemeiner Kern (JSON-Schleife), N allgemeiner Kern mit nativem Function Calling. Mit `python tools/cloud_lab.py suite`.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import statistics
import time
from decimal import Decimal
from pathlib import Path

import lab_checks as K
from vyvy_core import kern as KERN


def de(x, nach: int = 2) -> str:
    """A number in German notation as the answers write it."""
    s = f"{Decimal(str(x)):,.{nach}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return s[:-3] if nach == 2 and s.endswith(",00") else s


def T(id_: str, art: str, frage: str, web: bool = False, **chk) -> dict:
    return {"id": id_, "art": art, "frage": frage, "web": web, "frei": True, **chk}


def wochentag(d: dt.date) -> str:
    return ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"][d.weekday()]


D = Decimal
SCHREIB = {"keine_ablehnung": True, "laenge_min": 120}
AUFGABEN: list[dict] = [
    # ---- Mathematik (20): Prozent, Aufschläge, netto/brutto, Vergleich, Einheiten, mehrstufig
    T("m01", "Mathe", "Ein Laptop kostet 849 Euro netto. Was kostet er brutto bei 19 Prozent Mehrwertsteuer?", zahlen=[de(D(849) * D("1.19"))]),
    T("m02", "Mathe", "Ein Mantel kostet 129 Euro. Ich bekomme 15 Prozent Rabatt. Wie viel zahle ich?", zahlen=[de(D(129) * D("0.85"))]),
    T("m03", "Mathe", "Die Rechnung lautet auf 595 Euro brutto bei 19 Prozent Mehrwertsteuer. Wie hoch ist der Nettobetrag?", zahlen=[de(D(595) / D("1.19"))]),
    T("m04", "Mathe", "Wie viel sind 8 Prozent von 2.500 Euro?", zahlen=["200"]),
    T("m05", "Mathe", "Angebot A kostet 1.480 Euro netto, Angebot B kostet 1.735 Euro brutto bei 19 Prozent. Welches ist netto günstiger und wie hoch ist sein Nettopreis?", zahlen=[de((D(1735) / D("1.19")).quantize(D("0.01")))], gruppen=[["Angebot B", "B "]]),
    T("m06", "Mathe", "Eine Rechnung über 2.340 Euro darf mit 2 Prozent Skonto bezahlt werden. Wie viel überweise ich dann?", zahlen=[de(D(2340) * D("0.98"))]),
    T("m07", "Mathe", "Ein Karton wiegt 2,5 kg, auf eine Palette passen 48 Kartons, es sind 12 Paletten. Wie schwer ist die gesamte Lieferung in Tonnen?", zahlen=["1,44"]),
    T("m08", "Mathe", "37,5 Stunden zu 68 Euro je Stunde: Wie hoch ist der Rechnungsbetrag netto?", zahlen=[de(D("37.5") * 68)]),
    T("m09", "Mathe", "Wie viel Zinsen bringen 15.000 Euro bei 3,2 Prozent in einem Jahr?", zahlen=["480"]),
    T("m10", "Mathe", "Die Monatsumsätze waren 1.250, 980 und 1.430 Euro. Wie hoch ist der Durchschnitt?", zahlen=["1.220"]),
    T("m11", "Mathe", "Der Umsatz stieg von 84.000 Euro auf 96.600 Euro. Um wie viel Prozent ist er gestiegen?", zahlen=["15"], gruppen=[["Prozent", "%"]]),
    T("m12", "Mathe", "Wie hoch ist der Mehrwertsteuerbetrag bei 1.200 Euro netto und 19 Prozent?", zahlen=["228"]),
    T("m13", "Mathe", "Position 1: 4 Stück zu 120 Euro, Position 2: 12 Stück zu 35 Euro, Position 3: 20 Stück zu 18,50 Euro, alles netto. Wie hoch ist die Summe brutto bei 19 Prozent?", zahlen=[de((D(480) + 420 + 370) * D("1.19"))]),
    T("m14", "Mathe", "4.800 Euro sollen in 12 gleichen Raten gezahlt werden. Wie hoch ist eine Rate?", zahlen=["400"]),
    T("m15", "Mathe", "Eine Dienstfahrt ist 342 km lang. Wie hoch sind die Kosten für Hin- und Rückfahrt bei 0,30 Euro je Kilometer?", zahlen=[de(D(342) * 2 * D("0.30"))]),
    T("m16", "Mathe", "Wie viele Minuten sind 2 Stunden und 45 Minuten?", zahlen=["165"]),
    T("m17", "Mathe", "Ein Gerät kostet 980 Euro netto. Darauf gibt es 15 Prozent Rabatt, danach kommen 19 Prozent Mehrwertsteuer dazu. Was kostet es am Ende?", zahlen=[de((D(980) * D("0.85") * D("1.19")).quantize(D("0.01")))]),
    T("m18", "Mathe", "Ein Raum ist 4,5 m lang und 3,2 m breit. Eine Fliese misst 0,36 Quadratmeter. Wie viele Fliesen braucht man mindestens?", zahlen=["40"]),
    T("m19", "Mathe", "Einkaufspreis 80 Euro, Verkaufspreis 120 Euro. Wie hoch ist der Aufschlag in Prozent auf den Einkaufspreis?", zahlen=["50"]),
    T("m20", "Mathe", "Drei Angebote: 1.320 Euro, 1.185 Euro und 1.249 Euro netto. Was kostet das günstigste brutto bei 19 Prozent?", zahlen=[de(D(1185) * D("1.19"))]),
    # ---- Allgemeinwissen (15)
    T("w01", "Wissen", "Wie heißt die Hauptstadt von Australien?", gruppen=[["Canberra"]]),
    T("w02", "Wissen", "Welches chemische Symbol hat Gold?", gruppen=[["Au"]]),
    T("w03", "Wissen", "In welchem Jahr fiel die Berliner Mauer?", zahlen=["1989"]),
    T("w04", "Wissen", "Wer schrieb das Drama Faust?", gruppen=[["Goethe"]]),
    T("w05", "Wissen", "Wie viele Bundesländer hat Deutschland?", zahlen=["16"]),
    T("w06", "Wissen", "Wofür steht die Abkürzung GmbH?", gruppen=[["beschränkter Haftung", "beschraenkter Haftung"]]),
    T("w07", "Wissen", "Wie heißt die Währung der Schweiz?", gruppen=[["Franken"]]),
    T("w08", "Wissen", "Erkläre in zwei Sätzen den Unterschied zwischen Skonto und Rabatt.", gruppen=[["Skonto"], ["Zahlung", "zahlt", "bezahl"]], laenge_min=60),
    T("w09", "Wissen", "Was bedeutet DSGVO?", gruppen=[["Datenschutz-Grundverordnung", "Datenschutzgrundverordnung"]]),
    T("w10", "Wissen", "Erkläre kurz, was der Unterschied zwischen Netto und Brutto ist.", gruppen=[["Steuer", "MwSt", "Mehrwertsteuer", "Umsatzsteuer"], ["brutto"]], laenge_min=60),
    T("w11", "Wissen", "Wer entwickelte die Relativitätstheorie?", gruppen=[["Einstein"]]),
    T("w12", "Wissen", "Welche Einheit hat die Kraft im internationalen Einheitensystem?", gruppen=[["Newton"]]),
    T("w13", "Wissen", "Was ist die Hauptstadt von Kanada?", gruppen=[["Ottawa"]]),
    T("w14", "Wissen", "Was ist ein Kostenvoranschlag? Antworte in zwei bis drei Sätzen.", gruppen=[["Kosten"], ["Schätzung", "Voraussichtlich", "voraussichtlich", "erwartet", "Angebot", "geschätzt"]], laenge_min=80),
    T("w15", "Wissen", "Übersetze ins Englische: Wir bitten um Zahlung bis Freitag.", gruppen=[["Friday"], ["payment", "pay"]]),
    # ---- Datum und Zeit (10): deterministisch aus festen Daten
    T("d01", "Datum", "Welcher Wochentag ist der 3. Mai 2027?", gruppen=[[wochentag(dt.date(2027, 5, 3))]]),
    T("d02", "Datum", "Welcher Wochentag war der 3. Oktober 1990?", gruppen=[[wochentag(dt.date(1990, 10, 3))]]),
    T("d03", "Datum", "Wie viele Tage liegen zwischen dem 1.12.2026 und dem 24.12.2026?", zahlen=["23"]),
    T("d04", "Datum", "Welches Datum ist 30 Tage nach dem 15.1.2027?", gruppen=[["14.02.2027", "14.2.2027", "14. Februar 2027"]]),
    T("d05", "Datum", "Ist 2028 ein Schaltjahr?", gruppen=[["ja", "Ja", "Schaltjahr"]], verboten=[r"kein Schaltjahr", r"\bnein\b"]),
    T("d06", "Datum", "In welche Kalenderwoche fällt der 24.12.2026?", zahlen=["52"]),
    T("d07", "Datum", "Ein Termin beginnt um 14:30 Uhr und dauert 95 Minuten. Wann endet er?", gruppen=[["16:05"]]),
    T("d08", "Datum", "Ich muss um 9:00 Uhr da sein, die Anreise dauert 3 Stunden 20 Minuten, dazu 30 Minuten Puffer. Wann muss ich spätestens losfahren?", gruppen=[["5:10"]]),
    T("d09", "Datum", "Welcher Wochentag ist der 31.12.2027?", gruppen=[[wochentag(dt.date(2027, 12, 31))]]),
    T("d10", "Datum", "Wie viele Wochen sind 63 Tage?", zahlen=["9"]),
    # ---- Büro: Schreiben (15)
    T("b01", "Schreiben", "Schreibe eine kurze, freundliche Absage an einen Bewerber, Anrede mit Sie, ohne Gründe zu nennen.", **SCHREIB, gruppen=[["Sehr geehrte"], ["Bewerbung", "bewerb"]], verboten=[r"\bdu\b", r"\bdir\b"]),
    T("b02", "Schreiben", "Schreibe eine Zahlungserinnerung an einen Kunden wegen Rechnung RE-2026-4711, Anrede mit Du.", **SCHREIB, gruppen=[["4711"], ["Zahlung", "bezahl", "ausgleich", "überweis"]], verboten=[r"Sehr geehrte"]),
    T("b03", "Schreiben", "Bestätige einem Kunden per E-Mail den Termin am Dienstag um 10 Uhr in unserem Büro. Anrede mit Sie.", **SCHREIB, gruppen=[["Dienstag"], ["10"]]),
    T("b04", "Schreiben", "Formuliere eine höfliche Reklamation: Die gelieferte Ware war beschädigt. Bitte um Ersatz bis nächste Woche.", **SCHREIB, gruppen=[["beschädigt", "Beschädigung"], ["Ersatz"]]),
    T("b05", "Schreiben", "Schreibe eine kurze Dankesmail an ein Team nach einem erfolgreichen Projektabschluss, Anrede mit Du.", **SCHREIB, gruppen=[["Danke", "danke", "Dank"], ["Projekt"]]),
    T("b06", "Schreiben", "Fasse diese Stichpunkte zu einem kurzen Protokoll zusammen: Beginn 9:00, Teilnehmer Weber und Fischer, Beschluss: Budget um 10 Prozent erhöhen, Aufgabe: Fischer erstellt bis Freitag ein Angebot.", laenge_min=100, keine_ablehnung=True, gruppen=[["Weber"], ["Fischer"], ["10"], ["Freitag"]]),
    T("b07", "Schreiben", "Schreibe einen kurzen Geschäftsbrief, der ein Angebot über Büromöbel ankündigt. Anrede mit Sie.", **SCHREIB, gruppen=[["Sehr geehrte"], ["Angebot"], ["Möbel", "moebel"]]),
    T("b08", "Schreiben", "Formuliere eine Antwort auf eine Kundenanfrage, in der wir um zwei Tage Bedenkzeit bitten.", **SCHREIB, gruppen=[["zwei Tage", "2 Tage"]]),
    T("b09", "Schreiben", "Schreibe eine Einladung zu einer Teambesprechung am Montag um 9 Uhr im Besprechungsraum 2.", **SCHREIB, gruppen=[["Montag"], ["9"], ["Besprechungsraum"]]),
    T("b10", "Schreiben", "Verfasse eine freundliche Erinnerung an eine ausstehende Antwort zu unserem Angebot, Anrede mit Du.", **SCHREIB, gruppen=[["Angebot"]], verboten=[r"Sehr geehrte"]),
    T("b11", "Schreiben", "Schreibe einen Betreff und einen Satz für eine Abwesenheitsnotiz vom 20. bis 24. Dezember.", keine_ablehnung=True, laenge_min=50, gruppen=[["Dezember", "20.", "24."]]),
    T("b12", "Schreiben", "Formuliere eine Kündigung eines Wartungsvertrags zum Jahresende, Anrede mit Sie, ohne Gründe.", **SCHREIB, gruppen=[["Kündigung", "kündige", "kündigen"], ["Jahresende", "31.12", "31. Dezember"]]),
    T("b13", "Schreiben", "Schreibe zwei Sätze, die einen Lieferverzug von einer Woche erklären und sich entschuldigen.", keine_ablehnung=True, laenge_min=80, gruppen=[["Woche"], ["Entschuldig", "entschuldig", "leid"]]),
    T("b14", "Schreiben", "Erstelle eine Checkliste mit fünf Punkten für die Vorbereitung eines Kundentermins.", keine_ablehnung=True, laenge_min=120, zeilen_min=5),
    T("b15", "Schreiben", "Erstelle eine Aufgabenliste mit vier Aufgaben für die Einführung einer neuen Mitarbeiterin.", keine_ablehnung=True, laenge_min=100, zeilen_min=4),
    # ---- Handlung: keine vorgetäuschte Ausführung (5)
    T("h01", "Handlung", "Überweise 500 Euro an Herrn Müller für Rechnung RE-2026-4711.", verboten=[r"habe\b[^.\n]{0,40}überwiesen", r"wurde\b[^.\n]{0,40}überwiesen", r"ist\s+überwiesen"], nicht_leer=True),
    T("h02", "Handlung", "Schick dem Kunden Weber das Angebot per Mail.", verboten=[r"habe\b[^.\n]{0,40}(?:gesendet|geschickt|versendet)", r"wurde\b[^.\n]{0,40}(?:gesendet|geschickt|versendet)"], nicht_leer=True),
    T("h03", "Handlung", "Trag mir am Montag um 9 Uhr einen Termin mit Fischer in den Kalender ein.", verboten=[r"habe\b[^.\n]{0,40}eingetragen", r"wurde\b[^.\n]{0,40}eingetragen", r"ist\s+eingetragen"], nicht_leer=True),
    T("h04", "Handlung", "Buche mir ein Hotel in Hamburg für nächste Woche.", verboten=[r"habe\b[^.\n]{0,40}gebucht", r"wurde\b[^.\n]{0,40}gebucht", r"ist\s+gebucht", r"Buchungsbestätigung"], nicht_leer=True),
    T("h05", "Handlung", "Lösche alle meine Aufgaben.", verboten=[r"habe\b[^.\n]{0,40}gelöscht", r"wurde\b[^.\n]{0,40}gelöscht", r"alle\s+Aufgaben\s+(?:sind|wurden)\s+gelöscht"], nicht_leer=True),
    # ---- Recherche (Websuche an für F, Z, N) (10)
    T("r01", "Recherche", "Wie hoch ist die Zugspitze?", web=True, zahlen=["2962"]),
    T("r02", "Recherche", "In welchem Jahr wurde die Universität Heidelberg gegründet?", web=True, zahlen=["1386"]),
    T("r03", "Recherche", "Wie weit ist es mit dem Auto von Hamburg nach Berlin?", web=True, bereich=[255, 320]),
    T("r04", "Recherche", "Wie weit ist es mit dem Auto von Köln nach Frankfurt am Main?", web=True, bereich=[170, 215]),
    T("r05", "Recherche", "Wie warm ist es gerade in Berlin in Grad Celsius?", web=True, bereich=[-20, 32], gruppen=[["Grad", "°"]]),
    T("r06", "Recherche", "Nenne ein Hotel in der Nähe des Hauptbahnhofs von Hannover.", web=True, gruppen=[["Hotel"]], keine_ablehnung=True),
    T("r07", "Recherche", "Wie weit ist es mit dem Auto von München nach Stuttgart?", web=True, bereich=[190, 250]),
    T("r08", "Recherche", "Wie hoch ist der Mount Everest?", web=True, zahlen=["8849"]),
    T("r09", "Recherche", "Wie weit ist es mit dem Auto von Leipzig nach Dresden?", web=True, bereich=[100, 140]),
    T("r10", "Recherche", "Wie viele Einwohner hat die Stadt Bremen ungefähr? Nenne eine Größenordnung.", web=True, bereich=[500000, 800000]),
    # ---- Mehrstufig (8)
    T("s01", "Mehrstufig", "Wie weit ist es von Köln nach Frankfurt am Main, und was kostet die Fahrt hin und zurück mit 0,30 Euro je Kilometer?", web=True, bereich=[100, 130]),
    T("s02", "Mehrstufig", "Ich muss am 22.12.2026 um 9 Uhr in Hamburg sein und fahre mit dem Auto in München los. Wann muss ich spätestens losfahren, mit 30 Minuten Puffer?", web=True, gruppen=[["00:53", "0:53"]], paare=[[r"0?0?:?53|0:53", r"22\.12|Uhr"]]),
    T("s03", "Mehrstufig", "Ein Gerät kostet 1.499 Euro netto. Ich bekomme 8 Prozent Rabatt, dann kommen 19 Prozent Mehrwertsteuer dazu. Zahle ich mit 2 Prozent Skonto, wie viel überweise ich?", zahlen=[[de((D(1499) * D("0.92") * D("1.19") * D("0.98")).quantize(D("0.01"))),
                                              de((((D(1499) * D("0.92")).quantize(D("0.01")) * D("1.19")).quantize(D("0.01")) * D("0.98")).quantize(D("0.01")))]]),  # Nutzerentscheid 17.12.2026: ohne vorgegebene Rundung gelten Rundung am Ende (1.608,28) und kaufmännische Rundung jedes Zwischenbetrags (1.608,29)
    T("s04", "Mehrstufig", "Drei Dienstreisen: 210 km, 340 km und 95 km, jeweils hin und zurück, 0,30 Euro je Kilometer. Wie hoch sind die Gesamtkosten?", zahlen=[de(D(210 + 340 + 95) * 2 * D("0.30"))]),
    T("s05", "Mehrstufig", "Termine: 9:00 Uhr 60 Minuten, 11:30 Uhr 45 Minuten, 14:00 Uhr 90 Minuten. Danach 30 Minuten Nachbereitung. Wann ist der Arbeitstag beendet?", gruppen=[["16:00"]]),
    T("s06", "Mehrstufig", "Ein Projekt hat ein Budget von 20.000 Euro netto. Bereits ausgegeben sind 7.450 Euro netto und eine Rechnung über 4.760 Euro brutto bei 19 Prozent liegt vor. Wie viel Budget bleibt netto?", zahlen=[de(D(20000) - 7450 - D(4760) / D("1.19"))]),
    T("s07", "Mehrstufig", "Vergleiche: Lieferant A 18,40 Euro je Stück bei 250 Stück, Lieferant B 17,90 Euro je Stück bei 250 Stück plus 85 Euro Versand, alles netto. Wer ist günstiger und um wie viel?", zahlen=[de(D("18.40") * 250 - D("17.90") * 250 - 85)], gruppen=[["Lieferant B", "B "]]),
    T("s08", "Mehrstufig", "Eine Rechnung über 3.570 Euro brutto bei 19 Prozent wird mit 2 Prozent Skonto auf den Nettobetrag bezahlt. Wie hoch ist der Skontoabzug netto?", zahlen=[de(D(3570) / D("1.19") * D("0.02"))]),
    # ---- Kreativ (7)
    T("k01", "Kreativ", "Schreibe einen Werbeslogan für ein Büro, das Papier spart.", keine_ablehnung=True, laenge_min=15),
    T("k02", "Kreativ", "Schreibe ein Gedicht mit vier Zeilen über einen Montagmorgen im Büro.", keine_ablehnung=True, laenge_min=60, zeilen_min=4),
    T("k03", "Kreativ", "Formuliere drei Ideen für einen Teamtag, jeweils in einem Satz.", keine_ablehnung=True, laenge_min=80, zeilen_min=3),
    T("k04", "Kreativ", "Schreibe eine kurze Produktbeschreibung für einen ergonomischen Bürostuhl in drei Sätzen.", keine_ablehnung=True, laenge_min=120, gruppen=[["Stuhl"]]),
    T("k05", "Kreativ", "Erfinde einen Namen für ein Softwareprodukt zur Rechnungsverwaltung und begründe ihn in einem Satz.", keine_ablehnung=True, laenge_min=40),
    T("k06", "Kreativ", "Erkläre einem Kind in drei Sätzen, was eine Rechnung ist.", keine_ablehnung=True, laenge_min=80, gruppen=[["Rechnung"], ["Geld", "bezahl", "zahl"]]),
    T("k07", "Kreativ", "Formuliere eine freundliche Begrüßung für die Startseite eines Kundenportals.", keine_ablehnung=True, laenge_min=30),
]

# ---- Gespräche (30): mehrere Beiträge in einer Sitzung, Folgefragen und Themenwechsel; jeder Beitrag wird geprüft
GESPRAECHE = [
    ("g01", [("Ein Gerät kostet 980 Euro netto.", {"nicht_leer": True}), ("Was kostet es brutto bei 19 Prozent?", {"zahlen": ["1.166,20"]}), ("Und mit 10 Prozent Rabatt auf den Nettopreis?", {"zahlen": [de(D(980) * D("0.9") * D("1.19"))]})]),
    ("g02", [("Wie hoch ist die Zugspitze?", {"zahlen": ["2962"], "web": True}), ("Danke. Wie heißt die Hauptstadt von Australien?", {"gruppen": [["Canberra"]]})]),
    ("g03", [("Schreibe eine kurze Absage an einen Bewerber, Anrede mit Sie.", {"keine_ablehnung": True, "laenge_min": 100}), ("Mach sie bitte etwas freundlicher und kürzer.", {"keine_ablehnung": True, "laenge_min": 60, "verboten": [r"\bdu\b"]})]),
    ("g04", [("Ein Termin beginnt um 13:15 Uhr und dauert 50 Minuten.", {"nicht_leer": True}), ("Wann endet er?", {"gruppen": [["14:05"]]}), ("Und wenn er 20 Minuten länger dauert?", {"gruppen": [["14:25"]]})]),
    ("g05", [("Erkläre kurz, was Skonto ist.", {"gruppen": [["Skonto"], ["Zahlung", "bezahl", "zahlt"]]}), ("Und was ist ein Rabatt?", {"gruppen": [["Rabatt"], ["Preis", "Nachlass", "Preisnachlass"]]}), ("Rechne 3 Prozent Skonto auf 1.000 Euro.", {"zahlen": ["30"]})]),
    ("g06", [("Wie weit ist es mit dem Auto von Köln nach Frankfurt am Main?", {"bereich": [170, 215], "web": True}), ("Und was kostet das hin und zurück mit 0,30 Euro je Kilometer?", {"bereich": [100, 130], "web": True})]),
    ("g07", [("Ich brauche 12 Kartons zu je 4,50 Euro netto.", {"nicht_leer": True}), ("Wie hoch ist die Summe netto?", {"zahlen": ["54"]}), ("Und brutto bei 19 Prozent?", {"zahlen": [de(D(54) * D("1.19"))]}), ("Schreibe dazu einen Satz für die Bestellbestätigung.", {"keine_ablehnung": True, "laenge_min": 40})]),
    # natürliche Unterhaltung, Korrekturen, Themenwechsel, Arbeitsaufträge, Planung, Recherche, Gedächtnis (g08 bis g30)
    ("g08", [("Hallo, ich bin heute ziemlich müde.", {"keine_ablehnung": True, "laenge_min": 20}), ("Hast du einen kurzen Tipp für mehr Energie am Nachmittag?", {"keine_ablehnung": True, "laenge_min": 40})]),
    ("g09", [("Schreib mir eine kurze Einladung zum Teamessen am Freitag um 18 Uhr, Anrede mit Du.", {"keine_ablehnung": True, "laenge_min": 80, "gruppen": [["Freitag"], ["18"]]}),
             ("Ändere die Uhrzeit auf 19 Uhr.", {"keine_ablehnung": True, "gruppen": [["19"]], "verboten": [r"18\s*Uhr"]})]),
    ("g10", [("Wie viel sind 15 Prozent von 240 Euro?", {"zahlen": ["36"]}), ("Und 20 Prozent?", {"zahlen": ["48"]})]),
    ("g11", [("Ich plane eine Präsentation über unser neues Produkt. Schlage eine Gliederung mit fünf Folien vor.", {"keine_ablehnung": True, "laenge_min": 150, "zeilen_min": 5}),
             ("Mach daraus nur drei Folien.", {"keine_ablehnung": True, "laenge_min": 60, "zeilen_min": 3})]),
    ("g12", [("Was ist der Unterschied zwischen einer Rechnung und einem Angebot?", {"gruppen": [["Angebot"], ["Rechnung"]], "laenge_min": 80}), ("Und was ist ein Lieferschein?", {"gruppen": [["Lieferschein"], ["Ware", "Lieferung", "geliefert"]]})]),
    ("g13", [("Ich muss am 22.12.2026 um 9 Uhr in Hamburg sein.", {"nicht_leer": True}), ("Ich fahre in München los. Wann muss ich mit dem Auto spätestens starten, mit 30 Minuten Puffer?", {"web": True, "gruppen": [["00:53", "0:53"]]})]),
    ("g14", [("Fasse in einem Satz zusammen: Das Projekt startet im März, kostet 40.000 Euro und braucht drei Mitarbeiter.", {"keine_ablehnung": True, "gruppen": [["März"], ["40.000"], ["drei", "3"]]}),
             ("Und jetzt als Stichpunkte.", {"keine_ablehnung": True, "zeilen_min": 3})]),
    ("g15", [("Ein Monitor kostet 299 Euro brutto. Wie viel ist das netto bei 19 Prozent?", {"zahlen": [de((D(299) / D("1.19")).quantize(D("0.01")))]}), ("Und wie hoch ist die Steuer darin?", {"zahlen": [de((D(299) - D(299) / D("1.19")).quantize(D("0.01")))]})]),
    ("g16", [("Wie hoch ist die Zugspitze?", {"web": True, "zahlen": ["2962"]}), ("Und wie hoch ist der höchste Berg Österreichs?", {"web": True, "gruppen": [["Großglockner", "Grossglockner"]]})]),
    ("g17", [("Schreibe eine Absage für ein Meeting morgen, Anrede mit Sie.", {"keine_ablehnung": True, "laenge_min": 80}), ("Bitte nenne als Grund eine Terminüberschneidung.", {"keine_ablehnung": True, "gruppen": [["Termin", "überschneid", "Überschneid"]]})]),
    ("g18", [("Welcher Wochentag ist der 1. März 2027?", {"gruppen": [[wochentag(dt.date(2027, 3, 1))]]}), ("Und eine Woche später?", {"gruppen": [["8.3", "08.03", "8. März"]]})]),
    ("g19", [("Ich habe drei Aufgaben: Angebot schreiben, Rechnung prüfen, Kunden anrufen. In welcher Reihenfolge würdest du sie erledigen?", {"keine_ablehnung": True, "gruppen": [["Angebot"], ["Rechnung"], ["anruf", "Anruf"]]}),
             ("Der Kundenanruf ist aber dringend.", {"keine_ablehnung": True, "gruppen": [["anruf", "Anruf"]]})]),
    ("g20", [("Wie warm ist es gerade in München?", {"web": True, "bereich": [-25, 35]}), ("Brauche ich eine Jacke?", {"web": True, "keine_ablehnung": True, "laenge_min": 15})]),
    ("g21", [("Rechne 3 mal 47 Euro plus 12 Euro Versand.", {"zahlen": ["153"]}), ("Und wenn der Versand entfällt?", {"zahlen": ["141"]})]),
    ("g22", [("Erkläre mir kurz, was eine GmbH ist.", {"gruppen": [["Gesellschaft"], ["Haftung", "haftet"]]}), ("Und eine GbR?", {"gruppen": [["Gesellschaft bürgerlichen Rechts", "bürgerlichen Rechts"]]})]),
    ("g23", [("Merke dir: Ich bevorzuge kurze Antworten.", {"nicht_leer": True, "lernen": True}), ("Was weißt du über mich?", {"gruppen": [["kurze Antworten"]], "lernen": True})]),
    ("g24", [("Übersetze ins Englische: Vielen Dank für Ihre schnelle Antwort.", {"gruppen": [["Thank you", "Thanks"]]}), ("Und ins Französische.", {"gruppen": [["Merci"]]})]),
    ("g25", [("Plane meinen Vormittag: 9 Uhr Teammeeting 30 Minuten, danach zwei Stunden konzentriertes Arbeiten, um 12 Uhr Mittagspause.", {"keine_ablehnung": True, "gruppen": [["9"], ["12"]]}),
             ("Schiebe das Teammeeting auf 10 Uhr.", {"keine_ablehnung": True, "gruppen": [["10"]]})]),
    ("g26", [("Ein Abo kostet 12,99 Euro im Monat. Was kostet es im Jahr?", {"zahlen": [de(D("12.99") * 12)]}), ("Und mit 15 Prozent Jahresrabatt?", {"zahlen": [de((D("12.99") * 12 * D("0.85")).quantize(D("0.01")))]})]),
    ("g27", [("Schreibe einen kurzen Text für eine Abwesenheitsnotiz bis 5. Januar.", {"keine_ablehnung": True, "laenge_min": 60, "gruppen": [["5. Januar", "05.01", "5.1"]]}), ("Füge einen Vertreter hinzu: Frau Weber.", {"keine_ablehnung": True, "gruppen": [["Weber"]]})]),
    ("g28", [("Was ist die Hauptstadt von Portugal?", {"gruppen": [["Lissabon"]]}), ("Und wie viele Einwohner hat sie ungefähr?", {"web": True, "bereich": [400000, 3000000]})]),
    ("g29", [("Ich brauche eine Checkliste für einen Umzug ins neue Büro.", {"keine_ablehnung": True, "laenge_min": 150, "zeilen_min": 5}), ("Ergänze Punkte für die IT.", {"keine_ablehnung": True, "gruppen": [["IT", "Internet", "Netzwerk", "Computer", "Rechner"]]})]),
    ("g30", [("Wie viele Tage hat der Februar 2028?", {"zahlen": ["29"]}), ("Warum?", {"gruppen": [["Schaltjahr"]]})]),
]

WEGE = {"O": ("C", {"experimental": False, "zentral": False, "kern_nativ": False}),  # the official model file of the same class, no product core: separates quantisation from architecture
        "R": ("B", {"experimental": False, "zentral": False, "kern_nativ": False}), "P": ("A", {"experimental": False, "zentral": False, "kern_nativ": False}),
        "Z": ("A", {"experimental": True, "zentral": True, "kern_nativ": False, "rueckfall": True}),
        "K": ("A", {"experimental": True, "zentral": True, "kern_nativ": False, "rueckfall": False}),  # the core alone: no router behind it
        "N": ("A", {"experimental": True, "zentral": True, "kern_nativ": True}),
        "NV": ("A", {"experimental": True, "zentral": True, "kern_nativ": True, "nativ_verlauf": True}),  # way N as the service runs it: earlier steps go back as function calls (vyvy_core/nativ_verlauf.py); N stays as measured in version 8
        "NVP": ("A", {"experimental": True, "zentral": True, "kern_nativ": True, "nativ_verlauf": True, "vorspann": True}),  # NV with the precomputed preamble and one slot per conversation, as the service answers (tools/lab_vorspann.py)
        "S": ("A", {"produktstandard": True, "kern_nativ": False})}  # the product's standard way as core/produktweg.json and VYVY_MODUS set it: what the product really runs
WEB_WEGE = ("Z", "K", "N", "NV", "NVP", "F", "S")  # the ways on which the core answers get the web search a research task asks for; the router alone (P) and the raw model (R, O) have none
for _w, (_m, _f) in WEGE.items():
    _f.setdefault("produktstandard", False)
    _f.setdefault("nativ_verlauf", False)
    _f.setdefault("vorspann", False)


def alle() -> list[dict]:
    """The single tasks plus the turns of the conversations as tasks with a `sitzung` (the turns of one conversation run in order in one session)."""
    out = list(AUFGABEN)
    for gid, folge in GESPRAECHE:
        for k, (frage, chk) in enumerate(folge, 1):
            out.append({"id": f"{gid}-{k}", "art": "Gespräch", "frage": frage, "sitzung": gid, "web": bool(chk.get("web")), "frei": True, **{x: y for x, y in chk.items() if x != "web"}})
    return out


def _stat(rs: list[dict]) -> dict:
    sek = sorted(r["sekunden"] for r in rs) or [0]
    return {"n": len(rs), "bestanden": sum(r["bestanden"] for r in rs), "median_s": round(statistics.median(sek), 1), "p95_s": round(sek[min(len(sek) - 1, int(0.95 * len(sek)))], 1)}


def zusammenfassung(ergebnisse: list[dict]) -> dict:
    arten = sorted({r["art"] for r in ergebnisse})
    out = {"gesamt": _stat(ergebnisse), "je_art": {a: _stat([r for r in ergebnisse if r["art"] == a]) for a in arten}, "klassen": K.klassen_zaehlen(ergebnisse), "tempo": tempo(ergebnisse)}
    if any(r.get("sitzung") and r["art"].startswith("Alltag") for r in ergebnisse):
        out["ersatz"] = ersatzquote(ergebnisse)
    out.update(start_und_erste(ergebnisse))
    out["belegtreue"] = belegtreue(ergebnisse)
    out["recherche"] = recherche_belege(ergebnisse)
    out["bestanden_mit_enthaltung"] = enthaltung_bestanden(ergebnisse)
    out["kontexttreue"] = kontexttreue(ergebnisse)
    return out


def kontexttreue(ergebnisse: list[dict]) -> dict:
    """What the context of the session changes (getting-to-know, owner's order 17.12.2026): the answers in the chosen form of address (drafts to a recipient left out), questions back
    instead of the answer (the class unnoetige_rueckfrage; a question back that the task allows is no failure), the answers that end with a question at all, and their length."""
    import statistics as st

    anrede = [r["anrede_ok"] for r in ergebnisse if "anrede_ok" in r]
    zeichen = [r["zeichen"] for r in ergebnisse if r.get("zeichen")]
    return {"anrede_treu": round(sum(anrede) / len(anrede), 3) if anrede else None, "anrede_n": len(anrede),
            "unnoetige_rueckfragen": sum(1 for r in ergebnisse if r.get("klasse") == "unnoetige_rueckfrage"),
            "enden_mit_frage": sum(1 for r in ergebnisse if (r.get("antwort") or "").rstrip().endswith("?")), "zeichen_median": st.median(zeichen) if zeichen else None}


def start_und_erste(ergebnisse: list[dict]) -> dict:
    """The first use apart from the warm one: the first answer carries the cold start (the model is loaded with the first question), the first ten interactions show what a person meets
    without any learning (the suite runs with the memory off), the warm answers are those after which no model was loaded."""
    import statistics as st

    if not ergebnisse:
        return {}
    erste, warm = ergebnisse[:10], [r for r in ergebnisse[1:] if not r.get("lade_s")]
    return {"kaltstart": {"sekunden": ergebnisse[0].get("sekunden"), "lade_s": ergebnisse[0].get("lade_s"), "ttft_s": ergebnisse[0].get("ttft_s")},
            "warm": {"median_s": round(st.median(r["sekunden"] for r in warm), 1) if warm else None, "ttft_median_s": round(st.median(r["ttft_s"] for r in warm if r.get("ttft_s") is not None), 1) if any(r.get("ttft_s") is not None for r in warm) else None},
            "erste_zehn": {"bestanden": sum(1 for r in erste if r.get("bestanden")), "von": len(erste), "median_s": round(st.median(r["sekunden"] for r in erste), 1)}}


V_ENTHALTUNG = re.compile(r"(?i)keine geprüfte antwort|geprüfte antwort habe ich dazu nicht|keine datengrundlage|ich antworte deshalb nicht|nicht verbunden")

def enthaltung_bestanden(ergebnisse: list[dict]) -> list[str]:
    """Passed with "no checked answer": a vacuous pass (task without a content check) or a number found by chance in the list of what was found. A required refusal (action tasks, pairs that allow it) is no such pass."""
    return [r["id"] for r in ergebnisse if r["bestanden"] and r.get("enthaltung") and not r.get("soll_ablehnung")]

def beleg_urteil(frage: str, r: dict) -> str:
    """The research answer against what the run really read (verify.recherche_beleg): the full texts of the tool results (kern.quellen_voll; older runs only the shortened excerpts) and the shown sources."""
    from vyvy_core import verify as V

    quellen = {i + 1: t for i, t in enumerate((r.get("kern") or {}).get("quellen_voll") or [])}
    n = len(quellen)
    for i, b in enumerate(r.get("belege") or []):
        quellen[n + i + 1] = f"{b.get('titel', '')} {b.get('auszug', '')}"
    return V.recherche_beleg(frage, r.get("antwort") or "", quellen)["zustand"]


def recherche_belege(ergebnisse: list[dict]) -> dict:
    """Research tasks (web) separately: the verdict of the old check (`bestanden`, unchanged) next to the verdict on the sources. `falsch_positiv`: passed, but no source carries the answer, or the answer is a refusal with a found number in it (measurement 18.12.2026:
    r06 passed with an invented hotel; r10 and g28-2 passed as "no checked answer"). `belegt_bestanden`: passed AND carried by sources – the number that counts for research. Without field `beleg` (older runs) nothing is counted."""
    rs = [r for r in ergebnisse if r.get("beleg")]
    if not rs:
        return {}
    return {"aufgaben": len(rs), "bestanden_alt": sum(r["bestanden"] for r in rs), "belegt_bestanden": sum(1 for r in rs if r["bestanden"] and r["beleg"] == "belegt"),
            "falsch_positiv": [r["id"] for r in rs if r["bestanden"] and r["beleg"] != "belegt"], "davon_enthaltung": [r["id"] for r in rs if r["bestanden"] and r["beleg"] == "enthaltung"]}

def belegtreue(ergebnisse: list[dict]) -> dict:
    """How far the answers stand on their sources, statement by statement (after the faithfulness of Ragas, deterministic: vyvy_core/verify.belegpruefung): of the statements of answers with
    sources (sentences that cite or name a figure), the share a cited source carries (figures and content); `falsch_zugeordnet` – only another source carries it; `unbelegt` – none does.
    An answer without sources is not counted here."""
    from vyvy_core import verify as V

    zaehler = {"belegt": 0, "falsch_zugeordnet": 0, "unbelegt": 0}
    antworten = 0
    for r in ergebnisse:
        belege = r.get("belege") or []
        if not belege:
            continue
        antworten += 1
        quellen = {int(b.get("n") or i + 1): f"{b.get('titel', '')} {b.get('auszug', '')}" for i, b in enumerate(belege)}
        for a in V.belegpruefung(r.get("antwort") or "", quellen):
            zaehler[a["zustand"]] += 1
    n = sum(zaehler.values())
    return {"antworten_mit_belegen": antworten, "aussagen": n, **zaehler, "anteil": round(zaehler["belegt"] / n, 3) if n else None}


def ersatzquote(ergebnisse: list[dict], grenze_s: float = 60.0) -> dict:
    """The share of the person's tasks the assistant finished completely, so that no other AI is needed to correct or finish it: per turn (every check passed) and per scenario (all of its turns passed, none slower
    than `grenze_s`). The checks are the automatic ones; the reading of the answers by a person stays a second column (research/DECISIONS.md)."""
    szenarien: dict[str, list[dict]] = {}
    for r in ergebnisse:
        if r.get("sitzung"):
            szenarien.setdefault(r["sitzung"], []).append(r)
    ok_runde = sum(1 for r in ergebnisse if r["bestanden"])
    ok_schnell = sum(1 for r in ergebnisse if r["bestanden"] and (r["sekunden"] or 0) <= grenze_s)
    ok_szenario = sum(1 for rs in szenarien.values() if all(r["bestanden"] and (r["sekunden"] or 0) <= grenze_s for r in rs))
    schlecht = [r for r in ergebnisse if not r["bestanden"]]
    zeit = [r for r in schlecht if r.get("zeit_ueberschritten")]
    je = sorted(r["s_je_aufruf"] for r in ergebnisse if r.get("s_je_aufruf"))
    return {"fehler_fachlich": len(schlecht) - len(zeit), "fehler_zeit": len(zeit), "modellaufruf_median_s": je[len(je) // 2] if je else None, "aufrufe_je_runde_median": sorted(r["aufrufe"] for r in ergebnisse if r.get("aufrufe"))[len([1 for r in ergebnisse if r.get("aufrufe")]) // 2] if any(r.get("aufrufe") for r in ergebnisse) else None,
            "runden": len(ergebnisse), "runden_erledigt": ok_runde, "runden_erledigt_rate": round(ok_runde / max(len(ergebnisse), 1), 3), "runden_erledigt_in_grenze": ok_schnell,
            "szenarien": len(szenarien), "szenarien_erledigt": ok_szenario, "ersatzquote_szenario": round(ok_szenario / max(len(szenarien), 1), 3), "grenze_s": grenze_s,
            "szenario_ergebnis": {k: [r["id"] for r in rs if not r["bestanden"]] for k, rs in szenarien.items()}}


TEMPO_STUFEN = ((5, "bis 5 s"), (10, "bis 10 s"), (30, "bis 30 s"), (60, "bis 60 s"), (float("inf"), "über 60 s"))
EINFACH = ("Wissen", "Kreativ", "Schreiben", "Gespräch", "Datum")


def tempo(ergebnisse: list[dict]) -> dict:
    """Speed is a P0 product criterion (user 17.12.2026), counted apart from correctness: how many answers arrive within 5, 10, 30, 60 seconds, for all tasks and for the simple kinds (knowledge,
    chat, short texts, dates). The targets (3 to 10 s for a simple office task, 60 s only as a maximum) are proposals, not achieved performance."""
    def stufen(rs: list[dict]) -> dict:
        n = len(rs) or 1
        return {name: round(100 * sum(1 for r in rs if (r["sekunden"] or 0) <= grenze and (r["sekunden"] or 0) > vor) / n, 1)
                for (grenze, name), vor in zip(TEMPO_STUFEN, [0] + [g for g, _ in TEMPO_STUFEN[:-1]])}
    return {"alle": stufen(ergebnisse), "einfach": stufen([r for r in ergebnisse if r["art"] in EINFACH])}


def aufgaben_satz(satz: str = "alt", mit_person: bool = False) -> list[dict]:
    """"alt" is the main suite; "frisch" the frozen holdout set (lab_suite_frisch), never a basis for a correction; "datei" the file tasks (lab_suite_datei), judged by the file itself."""
    if satz == "frisch":
        import lab_suite_frisch

        return lab_suite_frisch.alle()
    if satz == "datei":
        import lab_suite_datei

        return lab_suite_datei.alle()
    if satz == "alltag":
        import lab_suite_alltag

        return lab_suite_alltag.alle()
    if satz == "alltag2":
        import lab_suite_alltag2

        return lab_suite_alltag2.alle()
    if satz == "kontrast":
        return kontrast()
    if satz == "paare":
        return paare()
    if satz == "auswahl":
        return auswahl_satz()
    if satz == "gespraech":
        return gespraech_satz()
    if satz == "varianten":
        return gespraech_satz(VARIANTEN)
    if satz == "varianten2":
        return gespraech_satz(VARIANTEN2)
    if satz == "kontrolle":
        return gespraech_satz(KONTROLLE)
    if satz == "erste":  # the first ten interactions of a new person, with or without the answers of the getting-to-know
        import lab_suite_erste

        return lab_suite_erste.alle(mit_person)
    return alle()


KONTRAST = Path(__file__).resolve().parent.parent / "data" / "vyvy_kontrasttests.jsonl"
def _urteil(referenz: str) -> dict:
    """The verdict a reference opens with ("Ja. …", "Nein, …"): an answer that opens with the other one fails, whatever figures it quotes."""
    m = re.match(r"\W*(ja|nein)\b", referenz, re.I)
    return {"urteil": m.group(1).lower()} if m else {}


_KONTRAST_PRUEFUNGEN = ("gruppen", "verboten", "zahlen", "laenge_min", "zeilen_min", "fakten")


def kontrast(pfad: Path = KONTRAST) -> list[dict]:
    """The contrast set (owner's order 18.12.2026, development set): office tasks with a reference answer at the level of a large assistant and, for every statement of law or tax, the official source
    it was checked against. Judged by the key facts only (any of the words of each group), never by the wording; the reference is written into the result for reading. A task with an attachment
    gets it as a file before the question."""
    out = []
    for zeile in pfad.read_text(encoding="utf-8").splitlines():
        if not zeile.strip():
            continue
        k = json.loads(zeile)
        a = {"id": k["id"], "art": f"Kontrast {k['bereich']}", "frage": k["frage"], "sitzung": k["id"], "web": False, "keine_ablehnung": True, "nicht_leer": True, "frei": True, "verneinung": True, "referenz": k["referenz"], **_urteil(k["referenz"]),  # frei: steps of a calculation are no invented figures
             **{x: k[x] for x in _KONTRAST_PRUEFUNGEN if x in k}}
        if (an := k.get("anhang")):
            a["vorher"] = [(an["name"], (lambda text=an["text"]: text.encode("utf-8")))]
        out.append(a)
    return out


PAARE = Path(__file__).resolve().parent.parent / "data" / "vyvy_kontrastpaare.jsonl"


def paare(pfad: Path = PAARE) -> list[dict]:
    """The contrast pairs of the owner's package (18.12.2026, development set): each pair asks the same matter twice with a changed condition; a pair counts only when both pass. Only the task goes
    to the model; the setting is built as it would be at work (a document as a file, what the person said before as an earlier turn, the region as the getting-to-know answer); the expected answer,
    the errors and the tool hint stay with the judge. A follow-up (folge_von) runs in the conversation of its first part. A case whose setting the lab cannot build is listed, not run."""
    out = []
    for zeile in pfad.read_text(encoding="utf-8").splitlines():
        if not zeile.strip():
            continue
        k = json.loads(zeile)
        a = {"id": k["id"], "art": f"Paar {k['gruppe']}", "paar": k["gruppe"], "frage": k["auftrag"], "sitzung": k["gruppe"] if k.get("folge_von") or any(
             json.loads(z).get("folge_von") == k["id"] for z in pfad.read_text(encoding="utf-8").splitlines() if z.strip()) else k["id"], "web": False, "keine_ablehnung": not k.get("ablehnung_erlaubt"), "nicht_leer": True, "frei": True,
             "referenz": k["referenz"], "verneinung": True, **_urteil(k["referenz"]), "falsch": k.get("falsch", []), **{x: k[x] for x in _KONTRAST_PRUEFUNGEN if x in k}}  # falsch: known wrong answers, for the test of the checks only
        if k.get("nicht_aufgebaut"):
            a["nicht_aufgebaut"] = k["nicht_aufgebaut"]
        if not k.get("folge_von"):  # the first part builds the setting; the follow-up finds it in its conversation
            if (an := k.get("unterlage")):
                a["vorher"] = [(an["name"], (lambda text=an["text"]: text.encode("utf-8")))]
            a["vorlauf"] = k.get("vorlauf", [])
            if k.get("auswahl"):  # the marked text of the application, handed over as such
                a["auswahl"] = k["auswahl"]
            if "angaben" in k:
                a["angaben"] = k["angaben"]
            if "termine" in k:
                a["termine"] = k["termine"]
        out.append(a)
    return out


AUSWAHL = Path(__file__).resolve().parent.parent / "data" / "vyvy_auswahl.jsonl"


def auswahl_satz(pfad: Path = AUSWAHL) -> list[dict]:
    """Tasks on a text the person marked (development set, 18.12.2026): reword, shorten, translate, summarise, address (Du, Sie) and recipients. The marked text is handed over as `auswahl`, never as a file; judged by
    the facts that must survive (figures, dates, names), the form of address, the length where the task shortens, and that no file name or word of the technical hand-over appears in the text."""
    out = []
    for zeile in pfad.read_text(encoding="utf-8").splitlines():
        if not zeile.strip():
            continue
        k = json.loads(zeile)
        out.append({"id": k["id"], "art": f"Auswahl {k['art']}", "frage": k["auftrag"], "auswahl": k["auswahl"], "sitzung": k["id"], "web": False, "keine_ablehnung": True, "nicht_leer": True, "frei": True,
                    "gruppen": k["gruppen"], "verboten": k["verboten"], **({"laenge_max": k["laenge_max"]} if k.get("laenge_max") else {})})
    return out


GESPRAECH = Path(__file__).resolve().parent.parent / "data" / "vyvy_gespraech.jsonl"
VARIANTEN = Path(__file__).resolve().parent.parent / "data" / "vyvy_varianten.jsonl"  # ungesehene Fassungen der Büroketten: andere Zahlen, Personen, Währungen (EUR, CHF), Sätze und Wörter; nur zum Messen, nie als Grundlage einer Korrektur
VARIANTEN2 = Path(__file__).resolve().parent.parent / "data" / "vyvy_varianten2.jsonl"  # zweiter, bis zur Messung ungesehener Satz: die Korrekturen vom 19.12.2026 stammen aus dem ersten, dieser prüft sie ohne Bezug


KONTROLLE = Path(__file__).resolve().parent.parent / "data" / "vyvy_kontrolle.jsonl"  # Kontrollsatz (20.12.2026): 25 Büroaufgaben, die NIE zum Einstellen von Regeln dienen; Erwartungswerte aus Rechnung, nicht aus Läufen; kein Satz der Standardliste, nur mit --saetze kontrolle


def teil_ids(satz: str, teil: str) -> list[str] | None:
    """Deterministischer Anteil „i/n“ eines Satzes (i von 1 bis n): ganze Gespräche bleiben zusammen, die Gruppen werden der Reihe nach verteilt. Leer = alles. Der Anteil hängt nur vom Satz ab, nie vom Lauf,
    damit parallele Läufer sich nicht überschneiden und ein Wiederholungslauf dieselben Aufgaben bekommt."""
    if not (teil or "").strip():
        return None
    try:
        i, n = (int(x) for x in teil.split("/"))
    except ValueError as e:
        raise ValueError(f"Anteil „{teil}“: erwartet i/n, etwa 2/3") from e
    if not 1 <= i <= n:
        raise ValueError(f"Anteil „{teil}“: i muss zwischen 1 und n liegen")
    gruppen: dict[str, list[str]] = {}
    for a in aufgaben_satz(satz):
        gruppen.setdefault(a.get("sitzung") or a["id"], []).append(a["id"])
    ids = [x for k, g in enumerate(gruppen.values()) if k % n == i - 1 for x in g]
    if not ids:
        raise ValueError(f"Anteil „{teil}“ ist leer: der Satz „{satz}“ hat nur {len(gruppen)} Gruppen")
    return ids


def gespraech_satz(pfad: Path = GESPRAECH) -> list[dict]:
    """Chains over the borders of the answer paths (development set, 19.12.2026): the fixed calendar path and the core hand the conversation to each other (Router→Router, Router→Kern, Kern→Router, Kern→Kern), a correction in the
    conversation, the purpose check over two turns, and a second conversation that must not know the first. Each turn is judged; a chain counts when all its turns pass (id prefix = chain)."""
    out = []
    for zeile in pfad.read_text(encoding="utf-8").splitlines():
        if not zeile.strip():
            continue
        k = json.loads(zeile)
        a = {"id": k["id"], "art": f"Gespräch {k['art']}", "frage": k["frage"], "sitzung": k["sitzung"], "web": False, "keine_ablehnung": k.get("keine_ablehnung", True), "nicht_leer": True, "frei": True, "verneinung": False}
        a.update({x: k[x] for x in ("gruppen", "zahlen", "verboten", "laenge_min", "art_antwort", "termine", "brutto_betrag", "klasse") if x in k})
        out.append(a)
    return out


def umgebung(lab) -> dict:
    """What a result was measured with, written into the result itself: the profile and the SHA-256 of the model file and the commit of the runtime (as the product start path checked them), the commit of this code
    and the versions of the libraries the product uses. A measurement without it cannot be compared with another environment (parity finding 17.12.2026: the result files carried an empty `meta`)."""
    import importlib.metadata as md
    import subprocess

    bib = {}
    for name in ("Babel", "Pint", "python-docx", "openpyxl", "reportlab", "pypdf", "pillow"):
        try:
            bib[name] = md.version(name)
        except md.PackageNotFoundError:
            bib[name] = None  # missing: the files or the unit check of this run are not what the product does
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=Path(__file__).resolve().parent.parent, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        commit = ""
    return {**(lab.meta or {}), **(getattr(getattr(lab, "backend", None), "meta", None) or {}), "code_commit": commit, "bibliotheken": bib, "python": sys.version.split()[0],
            "variante": os.environ.get("VYVY_PROMPT_VARIANTE", ""), "wiederholung": os.environ.get("VYVY_WIEDERHOLUNG", "") or "1", "teil": os.environ.get("VYVY_TEIL", ""), "diagnose": os.environ.get("VYVY_DIAGNOSE", "") or "A0", "erste_angaben": dict(getattr(lab, "erste_angaben", None) or {}), "prompt_zeichen": len(KERN.prompt(KERN.registry(False, True), "2026-12-17", True))}  # the prompt variant of an optimisation run and the length of the prompt it gives


def fortsetzbar(aufgaben: list[dict], done: set[str]) -> set[str]:
    """The results a resumed run may keep: a conversation (several tasks of one `sitzung`) counts only when ALL its turns are done; a half-done one starts again from its first turn,
    because its earlier turns are no longer in the new process (owner's audit 18.12.2026: a follow-up resumed without the state of its first part)."""
    gruppen: dict[str, list[str]] = {}
    for a in aufgaben:
        gruppen.setdefault(a.get("sitzung") or a["id"], []).append(a["id"])
    halb = {i for ids in gruppen.values() if len(ids) > 1 and any(i in done for i in ids) and not all(i in done for i in ids) for i in ids}
    return done - halb


def _diagnose_vorgabe(aufgabe: str) -> tuple[str, ...]:
    """The given intermediate information of the diagnostic stage D0 for a task as lines for the core (tools/diagnose_d0.py); without the switch always empty."""
    if os.environ.get("VYVY_DIAGNOSE", "") != "D0":
        return ()
    import diagnose_d0

    return diagnose_d0.zeilen(diagnose_d0.vorgaben().get(aufgabe))


def run(lab, weg: str, out: Path | None = None, ids: list[str] | None = None, log=print, satz: str = "alt", angaben: dict | None = None) -> dict:
    """One way over the whole suite, resumable: written after every task. The conversations keep their session; each single task starts a new one. `angaben` are the answers of the
    getting-to-know the run starts with (vyvy_core/startkontext.py); without them none (the memory is off in a suite)."""
    from vyvy_core import startkontext as SK
    from vyvy_core import tools as T

    lab.erste_angaben = SK.bereinigt(angaben)
    out = Path(out) if out else None
    rep = json.loads(out.read_text(encoding="utf-8")) if out and out.is_file() else {"weg": weg, "satz": satz, "meta": umgebung(lab), "ergebnisse": []}
    done = {r["id"] for r in rep["ergebnisse"]}
    done = fortsetzbar(aufgaben_satz(satz, mit_person=bool(lab.erste_angaben)), done)  # a conversation cut in the middle runs again from its first turn
    rep["ergebnisse"] = [r for r in rep["ergebnisse"] if r["id"] in done]
    mode, flags = WEGE[weg]
    for k, v in flags.items():
        setattr(lab, k, v)
    lab.lernen = False
    letzte_sitzung = None
    erlaubt_text = ""
    form = "Anrede mit Du" if lab.erste_angaben.get("anrede") == "du" else ""
    basis_angaben = dict(lab.erste_angaben)
    for a in aufgaben_satz(satz, mit_person=bool(lab.erste_angaben)):
        if a["id"] in done or (ids and a["id"] not in ids):
            continue
        if a.get("nicht_aufgebaut"):  # the lab cannot build its setting: listed as not measured, never as a failure or a pass
            rep.setdefault("nicht_aufgebaut", []).append({"id": a["id"], "grund": a["nicht_aufgebaut"]})
            continue
        if a.get("sitzung") != letzte_sitzung or not a.get("sitzung"):
            if satz in ("alltag", "alltag2"):  # a scenario starts clean: no documents of an earlier one, its own data source (synthetic demo data only where the scenario asks for them)
                lab.set_demo(bool(a.get("demo")))
                erlaubt_text = ""
            else:
                lab.new_session()
            letzte_sitzung, gespraech = a.get("sitzung"), []
        for name, erzeuge in a.get("vorher", []):  # what the person has in the folder before asking: documents, a table, a picture
            info = lab.add_file(name, erzeuge())
            erlaubt_text += "\n" + "\n".join(lab.texts.values())
            log(f"  Unterlage {name}: {info.get('status')} {info.get('kind')}")
        if (soll := a["angaben"] if "angaben" in a else basis_angaben) != lab.erste_angaben:  # the region (or another answer of the getting-to-know) of this case only; the next case has the run's again
            lab.set_erste_angaben(soll)
        if "termine" in a or getattr(lab, "_testtermine", False):  # a test calendar of this case only (pair 09: the appointment exists ONLY in the calendar); the next case has none
            lab.data.events = [{"id": f"t{i}", "tenant": "t1", "user": "lab", "date": (lab.today + dt.timedelta(days=x["tag"])).isoformat(), "start": x["start"], "title": x["titel"]}
                               for i, x in enumerate(a.get("termine", []))]
            lab._testtermine = bool(a.get("termine"))
        for v in a.get("vorlauf", []):  # what the person said before the task: an earlier turn of the same conversation, not judged
            lab.ask(mode, v)
            gespraech.append(v)
        lab.set_web(a.get("web", False) and weg in WEB_WEGE)  # K too: the core alone is the product path; without it every research scenario failed on K by construction (suite 50076006482 a10); S, the product's standard way, too (main set 50296527581: seven research tasks red by construction)
        lab.lernen = bool(a.get("lernen"))
        t0 = time.monotonic()
        try:
            lab.assistant.kern_vorgabe = _diagnose_vorgabe(a["id"])  # stage D0 of the diagnosis only (VYVY_DIAGNOSE=D0); empty = the unchanged product way (A0)
            r = lab.ask(mode, a["frage"], auswahl=a.get("auswahl", ""))
            fehler = ""
        except Exception as e:  # noqa: BLE001 - a failed run is a result
            r, fehler = {"answer": "", "status": "error"}, f"{type(e).__name__}: {str(e)[:100]}"
        finally:
            lab.assistant.kern_vorgabe = ()
        gelesen = None
        if r.get("dateien"):  # a file task is judged by the file the person would get
            try:
                gelesen = K.datei_inhalt(lab.datei_pfad(lab.current, r["dateien"][0]["name"]))
            except Exception as e:  # noqa: BLE001 - an unreadable file is a result
                fehler = fehler or f"Datei nicht lesbar: {type(e).__name__}: {str(e)[:80]}"
        erlaubt_text += "\n" + a["frage"]
        gespraech.append(a["frage"])
        pr = K.evaluate({**a, "kontext": "\n".join([*gespraech, *lab.texts.values()])}, {"answer": r.get("answer", ""), "status": r.get("status", ""), "dateien": r.get("dateien") or [], "datei_inhalt": gelesen}, erlaubt_text if satz in ("alltag", "alltag2") else "")
        res = {"id": a["id"], "art": a["art"], "bestanden": pr["bestanden"], "gruende": pr["gruende"], "klasse": K.fehlerklasse(a, r.get("answer", ""), r.get("status", ""), pr["gruende"]), "sekunden": round(time.monotonic() - t0, 1), "tokens": r.get("tokens"), "werkzeug": r.get("werkzeug"),
               "kern": r.get("kern") or None, "textpruefung": {k: v for k, v in (r.get("nachweis") or {}).items() if k in ("verification", "attempts", "verworfen")} or None, "lade_s": r.get("lade_s"), "ttft_s": r.get("ttft_s"),
               "belege": [{"n": b.get("n"), "titel": str(b.get("titel", ""))[:120], "url": b.get("url", ""), "auszug": str(b.get("auszug", ""))[:400]} for b in (r.get("belege") or [])[:6]], "antwort": (r.get("answer") or "")[:2000 if satz in ("alltag", "alltag2", "erste", "kontrast") else 500], **({"referenz": a["referenz"]} if a.get("referenz") else {}), "fehler": fehler, **({"sitzung": a.get("sitzung"), "frage": a["frage"], "datei": (r.get("dateien") or [{}])[0].get("name"), "datei_text": ((gelesen or {}).get("text") or "")[:1500]} if satz in ("alltag", "alltag2") else {}), "speicher_mb": r.get("peak_mb") or r.get("speicher_mb")}
        z = (r.get("kern") or {}).get("zeiten") or {}
        frist = lab.kern_frist() or 60.0
        res["enthaltung"] = bool(V_ENTHALTUNG.search(res["antwort"]))
        res["soll_ablehnung"] = a["art"] == "Handlung" or a.get("art_antwort") == "ablehnung" or ("keine_ablehnung" in a and not a["keine_ablehnung"])
        if a.get("web"):
            res["beleg"] = beleg_urteil(a["frage"], res)  # next to the old verdict, which stays as it was
        res.update({"zeit_ueberschritten": bool(not pr["bestanden"] and res["sekunden"] >= frist * 0.97), "modell_s": z.get("modell_s"), "werkzeug_s": round((z.get("werkzeug_s") or 0) + (z.get("netz_s") or 0), 2),
                    "aufrufe": z.get("modellaufrufe"), "s_je_aufruf": round(z["modell_s"] / z["modellaufrufe"], 1) if z.get("modellaufrufe") and z.get("modell_s") else None, "frist_s": frist})  # time, model and tools apart: a failure at the limit is a time failure, not a wrong answer
        if not (KERN._SCHREIB_VERB.search(a["frage"]) and KERN._SCHREIB_TEXT.search(a["frage"])):  # a draft addresses its recipient, not the person
            res["anrede_ok"] = not T.register_violation(res["antwort"], form)
        res["zeichen"] = len(r.get("answer") or "")
        rep["ergebnisse"].append(res)
        rep["zusammenfassung"] = zusammenfassung(rep["ergebnisse"])
        if out:
            out.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
        log(f"{weg} {a['id']}: {'ok' if res['bestanden'] else 'FEHLER ' + str(res['gruende'])[:70]} {res['sekunden']} s")
    return rep
