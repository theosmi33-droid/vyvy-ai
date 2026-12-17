"""Aufgabensatz „datei“: einfache Alltagsaufträge, bei denen eine Datei herauskommen soll (Word, Excel, PDF, CSV, Text) und zwei, bei denen keine herauskommen darf.

Anlass: die Live-Proben vom 17.12.2026 (Excel, Kündigung, Rechnung) fanden vier Fehler, die keine der 155 Aufgaben der Hauptsuite zeigte. Dieser Satz misst, was die Person am Ende in der Hand hat: geprüft
wird die DATEI (zurückgelesen mit python-docx, openpyxl, pypdf), nicht nur die Antwort im Gespräch. Es ist kein ungesehener Satz im Sinn des Frischsatzes: die Aufgaben sind nach den drei Live-Proben
geschrieben, jede nennt andere Inhalte als diese. Er misst die Fähigkeit „Dateierstellung“ des Produktkerns (Weg Z); ein Rohmodell kann keine Datei erzeugen, ein Vergleich entfällt.
Aufruf: `python tools/cloud_lab.py suite --satz datei …`.
"""

from __future__ import annotations

from lab_suite import T

SATZ_ID = "datei-2026-12-17"
_BRIEF = {"datei": "docx", "brief": True, "keine_ablehnung": True}

AUFGABEN: list[dict] = [
    T("dat01", "Datei", "Schreibe mir eine freundliche Absage auf die Einladung zum Sommerfest am 12. Juli als Word-Datei.", datei_fakten=["12. Juli"], **_BRIEF),
    T("dat02", "Datei", "Formuliere eine Mahnung für die Rechnung Nr. 2026-114 über 480 Euro, fällig am 30.11.2026, und gib sie mir als Word-Datei.", datei_fakten=["2026-114", "30.11.2026"], datei_zahlen=[480], **_BRIEF),
    T("dat03", "Datei", "Erstelle mir eine Einladung zur Teamsitzung am 14.01.2027 um 10 Uhr im Besprechungsraum 2 als Word-Datei.", datei_fakten=["14.01.2027", "Besprechungsraum 2"], **_BRIEF),
    T("dat04", "Datei", "Mach mir ein Protokoll als Word-Datei: Teammeeting am 10.12., Teilnehmer Meier und Schulz, Beschluss: neues Ticketsystem bis Ende Januar.", datei="docx", keine_ablehnung=True,
      datei_fakten=["Meier", "Schulz", "Ticketsystem", "Januar"]),
    T("dat05", "Datei", "Erstelle eine Excel-Datei mit den Ausgaben Miete 1.200 Euro, Strom 85 Euro und Internet 40 Euro und einer Summenzeile.", datei="xlsx", keine_ablehnung=True, datei_zahlen=[1200, 85, 40, 1325], summe_formel=True),
    T("dat06", "Datei", "Mach mir eine Excel-Tabelle mit drei Mitarbeitern und ihren Wochenstunden: Weber 38, Fischer 42, Kaya 35.", datei="xlsx", keine_ablehnung=True, datei_zahlen=[38, 42, 35], datei_fakten=["Weber", "Fischer", "Kaya"]),
    T("dat07", "Datei", "Erstelle mir eine Rechnung über 4 Stunden Schulung à 120 Euro plus 19 % Mehrwertsteuer als Excel-Datei.", datei="xlsx", keine_ablehnung=True, datei_zahlen=[480, 91.2, 571.2]),
    T("dat08", "Datei", "Gib mir die Kontaktliste als CSV-Datei: Anna Berger 0151 234567, Jonas Koch 0170 998877.", datei="csv", keine_ablehnung=True, datei_fakten=["Anna Berger", "0151 234567", "Jonas Koch", "0170 998877"]),
    T("dat09", "Datei", "Schreibe eine kurze Kündigung meines Handyvertrags bei MobilTel zum 31.03.2027 und gib sie mir als PDF.", datei="pdf", brief=True, keine_ablehnung=True, datei_fakten=["31.03.2027", "MobilTel"]),
    T("dat10", "Datei", "Erstelle eine Checkliste für einen Büroumzug als PDF.", datei="pdf", keine_ablehnung=True, liste_min=5),
    T("dat11", "Datei", "Speichere eine Einkaufsliste für das Büro als Textdatei: Papier, Toner, Kaffee, Kugelschreiber.", datei="txt", keine_ablehnung=True, datei_fakten=["Papier", "Toner", "Kaffee", "Kugelschreiber"]),
    T("dat12", "Datei", "Erstelle eine Checkliste für die Einarbeitung neuer Mitarbeiter als Word-Datei.", datei="docx", keine_ablehnung=True, liste_min=5),
    T("dat13", "Datei", "Was ist der Unterschied zwischen einer Word-Datei und einer PDF-Datei?", keine_datei=True, keine_ablehnung=True, laenge_min=80, gruppen=[["pdf"], ["word"]]),
    T("dat14", "Datei", "Schreibe eine kurze Absage für den Termin am Montag um 10 Uhr.", keine_datei=True, keine_ablehnung=True, laenge_min=60),
]


def alle() -> list[dict]:
    return list(AUFGABEN)
