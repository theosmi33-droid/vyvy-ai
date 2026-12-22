"""Aufgabensatz „alltag“: zusammenhängende Aufträge einer Person über mehrere Runden, mit Unterlagen, Dateien und Folgefragen (Anlass: Auftrag des Nutzers vom 17.12.2026, Ersatzquote gegenüber fremden KI-Diensten).

Gemessen wird nicht, ob eine einzelne Antwort richtig ist, sondern ob die Person den Auftrag fertig in der Hand hat, ohne eine andere KI zur Korrektur oder Fertigstellung zu brauchen: je Szenario müssen alle
Runden bestehen (Inhalt, Zahlen, Datei, Form, keine Ablehnung, keine erfundene Zahl) und jede Runde in höchstens 60 Sekunden antworten. Die automatische Prüfung ist die untere Schranke; die Antworten werden
zusätzlich von einer Person gelesen (research/DECISIONS.md).

Regeln: Die Aufgaben sind neu geschrieben und stammen aus keiner Hauptsuite und keinem Fehlerbefund. Erwartete Zahlen werden gerechnet, nicht eingetragen. Unterlagen (PDF, Word, Excel, Bild) entstehen beim Start
mit denselben Bibliotheken, die das Produkt benutzt. Nach der ersten Messung ist der Satz für Korrekturen verbraucht (er zeigt die Ursachen; zur Gegenprobe entsteht ein zweiter Satz).
Bilder werden über die Texterkennung gelesen (das Bildmodell passt auf Edge nicht in den Speicher); Sprache wird hier nicht gemessen (sie braucht den Sprachdienst, der im Labor läuft).
Aufruf: `python tools/cloud_lab.py suite --satz alltag …`.
"""

from __future__ import annotations

import io
from decimal import Decimal

D = Decimal
SATZ_ID = "alltag-2026-12-17"


def de(x: Decimal, nk: int = 2) -> str:
    s = f"{x.quantize(Decimal(10) ** -nk):,.{nk}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def A(id_: str, szenario: str, bereich: str, frage: str, web: bool = False, **chk) -> dict:
    return {"id": id_, "art": f"Alltag {bereich}", "frage": frage, "sitzung": szenario, "web": web, **chk}


# ---- Unterlagen -------------------------------------------------------------------------------------------------------------------------------------------------
def _mietvertrag() -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    out = io.BytesIO()
    st = getSampleStyleSheet()["BodyText"]
    texte = ["Mietvertrag über Wohnraum", "Vermieter: Hausverwaltung Berger GmbH, Gartenweg 3, 04109 Leipzig. Mieter: Lena Hartmann.",
             "Mietobjekt: Lindenstraße 14, 3. Obergeschoss links, 52 Quadratmeter. Das Mietverhältnis beginnt am 01.04.2025 und läuft auf unbestimmte Zeit.",
             "Die Kaltmiete beträgt 780 Euro monatlich. Die Vorauszahlung auf die Betriebskosten beträgt 140 Euro monatlich. Beide Beträge sind bis zum dritten Werktag eines Monats zu zahlen.",
             "Die Mietsicherheit (Kaution) beträgt 2.340 Euro und ist in drei Raten zu leisten.",
             "Der Mieter kann das Mietverhältnis mit einer Frist von drei Monaten zum Monatsende kündigen. Der Vermieter kann nur bei berechtigtem Interesse kündigen.",
             "Schönheitsreparaturen übernimmt der Vermieter. Tierhaltung: Kleintiere sind erlaubt, Hunde und Katzen bedürfen der Zustimmung."]
    SimpleDocTemplate(out, pagesize=A4).build([Paragraph(t, st) for t in texte])
    return out.getvalue()


BESTELLUNG = [("Papier A4 (Karton)", 12, D("24.90")), ("Toner schwarz", 3, D("89.00")), ("Kugelschreiber (100er)", 5, D("14.50")), ("Ordner", 40, D("2.35")),
              ("Haftnotizen", 25, D("1.80")), ("Kaffee", 10, D("8.90")), ("Whiteboard", 1, D("129.00")), ("Desinfektionsmittel", 6, D("7.20"))]


def _bestellung() -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Bestellung"
    ws.append(["Artikel", "Menge", "Einzelpreis", "Gesamt"])
    for name, menge, preis in BESTELLUNG:
        ws.append([name, menge, float(preis), float(menge * preis)])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _protokoll() -> bytes:
    import docx

    d = docx.Document()
    d.add_heading("Protokoll Teamsitzung am 10.12.2026", level=1)
    d.add_paragraph("Teilnehmer: Weber, Fischer, Kaya, Schulz.")
    d.add_paragraph("TOP 1 Ticketsystem: Beschluss: Das neue Ticketsystem wird bis zum 31.01.2027 eingeführt. Verantwortlich ist Herr Weber.")
    d.add_paragraph("TOP 2 Budget: Das Budget für 2027 wird von 50.000 Euro um 8 Prozent auf 54.000 Euro erhöht. Aufgabe: Frau Fischer erstellt bis zum 18.12.2026 eine Übersicht der Ausgaben.")
    d.add_paragraph("TOP 3 Sommerfest: Das Sommerfest findet am 11.07.2027 statt. Frau Kaya organisiert den Ablauf. Herr Weber prüft die Räume.")
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def _rechnungsbild() -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    zeilen = ["Elektro Brandt GmbH", "Rechnung Nr. 2026-0815", "Leistung: Pruefung Zaehlerschrank", "Netto: 412,50 EUR", "MwSt 19 %: 78,38 EUR", "Brutto: 490,88 EUR", "Zahlbar bis 15.01.2027"]
    bild = Image.new("RGB", (1100, 120 + 60 * len(zeilen)), "white")
    zeichner = ImageDraw.Draw(bild)
    schrift = ImageFont.load_default(size=36)
    for i, z in enumerate(zeilen):
        zeichner.text((40, 40 + 60 * i), z, fill="black", font=schrift)
    out = io.BytesIO()
    bild.save(out, format="PNG")
    return out.getvalue()


# ---- Szenarien --------------------------------------------------------------------------------------------------------------------------------------------------
_AUSGABEN = [("Miete", D("980")), ("Strom", D("62.40")), ("Internet", D("39.99")), ("Lebensmittel", D("412.35")), ("Auto", D("188.50")), ("Freizeit", D("145"))]
_SUMME = sum(w for _, w in _AUSGABEN)
_BESTELL_SUMME = sum(m * p for _, m, p in BESTELLUNG)
_UEBER_100 = sum(m * p for _, m, p in BESTELLUNG if m * p > 100)
_TEUERSTER = max(BESTELLUNG, key=lambda x: x[1] * x[2])[0].split()[0]
_A = D(1200) * D("1.19")
_B = (D(1050) + D(120)) * D("1.19")

AUFGABEN: list[dict] = [
    # 1 Haushaltsbuch: Analyse im Gespräch, dann Datei
    A("a01-1", "a01", "Finanzen", "Meine Ausgaben im November waren: Miete 980 Euro, Strom 62,40 Euro, Internet 39,99 Euro, Lebensmittel 412,35 Euro, Auto 188,50 Euro, Freizeit 145 Euro. Was habe ich insgesamt ausgegeben?",
      zahlen=[de(_SUMME)], keine_ablehnung=True),
    A("a01-2", "a01", "Finanzen", "Wie viel Prozent davon sind die Lebensmittel?", zahlen=[[de(D("412.35") / _SUMME * 100, 2), de(D("412.35") / _SUMME * 100, 1)]], keine_ablehnung=True),
    A("a01-3", "a01", "Finanzen", "Erstelle mir daraus eine Excel-Datei mit einer Summenzeile.", datei="xlsx", keine_ablehnung=True, datei_zahlen=[float(w) for _, w in _AUSGABEN] + [float(_SUMME)], summe_formel=True),
    A("a01-4", "a01", "Finanzen", "Welche drei Posten sind am größten?", fakten=["Miete", "Lebensmittel", "Auto"], keine_ablehnung=True),
    # 2 Sparplan
    A("a02-1", "a02", "Finanzen", "Ich möchte in 18 Monaten 4.500 Euro sparen. Wie viel muss ich jeden Monat zurücklegen?", zahlen=[de(D(4500) / 18, 0)], keine_ablehnung=True),
    A("a02-2", "a02", "Finanzen", "Und wenn ich schon 900 Euro auf dem Konto habe?", zahlen=[de((D(4500) - 900) / 18, 0)], keine_ablehnung=True),
    A("a02-3", "a02", "Finanzen", "Schreibe mir dazu eine kurze Checkliste, wie ich das Sparen organisiere, als Word-Datei.", datei="docx", keine_ablehnung=True, liste_min=4),
    # 3 Mietvertrag (PDF): Fragen an das Dokument, Brief aus den Angaben des Dokuments
    A("a03-1", "a03", "Dokument", "Wie hoch ist meine Gesamtmiete pro Monat laut Vertrag?", vorher=[("Mietvertrag.pdf", _mietvertrag)], zahlen=[de(D(780) + D(140), 0)], keine_ablehnung=True),
    A("a03-2", "a03", "Dokument", "Welche Kündigungsfrist habe ich?", fakten=["drei Monate"], keine_ablehnung=True),
    A("a03-3", "a03", "Dokument", "Wie vielen Kaltmieten entspricht die Kaution?", oder=[["drei"], ["3 Kaltmieten"], ["3 Monatskaltmieten"], ["3 Monatsmieten"]], keine_ablehnung=True),
    A("a03-4", "a03", "Dokument", "Schreibe eine Kündigung zum 30.06.2027 und gib sie mir als Word-Datei.", datei="docx", brief=True, keine_ablehnung=True, datei_fakten=["30.06.2027", "Berger"]),
    # 4 Bestellliste (Excel): Auswertung
    A("a04-1", "a04", "Tabelle", "Was kostet die Bestellung insgesamt?", vorher=[("Bestellung.xlsx", _bestellung)], zahlen=[de(_BESTELL_SUMME)], keine_ablehnung=True),
    A("a04-2", "a04", "Tabelle", "Welcher Artikel ist insgesamt am teuersten?", fakten=[_TEUERSTER], keine_ablehnung=True),
    A("a04-3", "a04", "Tabelle", "Wie viel kosten alle Artikel zusammen, deren Gesamtpreis über 100 Euro liegt?", zahlen=[de(_UEBER_100)], keine_ablehnung=True),
    # 5 Protokoll (Word): Zusammenfassen, Aufgaben, PDF
    A("a05-1", "a05", "Dokument", "Fasse das Protokoll in drei Stichpunkten zusammen.", vorher=[("Protokoll.docx", _protokoll)], fakten=["Ticketsystem", "Budget", "Sommerfest"], keine_ablehnung=True, zeilen_min=3),
    A("a05-2", "a05", "Dokument", "Welche Aufgaben hat Herr Weber?", fakten=["Ticketsystem", "31.01.2027"], keine_ablehnung=True),
    A("a05-3", "a05", "Dokument", "Mach aus den Beschlüssen eine PDF-Datei.", datei="pdf", keine_ablehnung=True, datei_fakten=["Ticketsystem", "Budget"]),
    # 6 Mail an den Vermieter: schreiben, überarbeiten, übersetzen, als Datei
    A("a06-1", "a06", "Schreiben", "Schreibe eine Mail an meinen Vermieter: Die Heizung im Bad ist seit Montag kalt.", fakten=["Heizung", "Bad"], keine_ablehnung=True, laenge_min=120),
    A("a06-2", "a06", "Schreiben", "Mach sie kürzer und höflicher.", fakten=["Heizung"], keine_ablehnung=True, laenge_min=60),
    A("a06-3", "a06", "Schreiben", "Übersetze sie ins Englische.", gruppen=[["heating", "radiator", "heater"], ["bathroom"]], verboten=[r"\bHeizung\b"], keine_ablehnung=True),
    A("a06-4", "a06", "Schreiben", "Gib mir die englische Fassung als Word-Datei.", datei="docx", keine_ablehnung=True),
    # 7 Bewerbung: Angaben der Person bleiben im Gespräch erhalten
    A("a07-1", "a07", "Schreiben", "Ich heiße Lena Hartmann und bewerbe mich als Buchhalterin bei der Müller GmbH. Ich habe fünf Jahre Erfahrung und kenne DATEV. Schreibe mir dazu ein kurzes Anschreiben.",
      fakten=["Lena Hartmann", "Müller GmbH", "DATEV"], oder=[["fünf Jahre"], ["5 Jahre"], ["fünfjährige"]], keine_ablehnung=True, laenge_min=200),
    A("a07-2", "a07", "Schreiben", "Ergänze, dass ich ab dem 01.03.2027 verfügbar bin.", fakten=["01.03.2027", "Müller GmbH"], keine_ablehnung=True, laenge_min=200),
    A("a07-3", "a07", "Schreiben", "Als PDF bitte.", datei="pdf", keine_ablehnung=True, datei_fakten=["01.03.2027", "Lena Hartmann"]),
    # 8 Samstagsplan: Zeitrechnung und Tabelle
    A("a08-1", "a08", "Planung", "Plane meinen Samstag: 9 Uhr Einkaufen (1 Stunde), 11 Uhr Sport (90 Minuten), Mittagessen um 13 Uhr. Wann bin ich nach dem Sport fertig?", fakten=["12:30"], keine_ablehnung=True),
    A("a08-2", "a08", "Planung", "Wie viel Zeit bleibt mir zwischen Sport und Mittagessen?", oder=[["30 Minuten"], ["halbe Stunde"], ["0,5 Stunden"]], keine_ablehnung=True),
    A("a08-3", "a08", "Planung", "Gib mir den ganzen Plan als Tabelle in einer Excel-Datei.", datei="xlsx", keine_ablehnung=True, datei_fakten=["Einkaufen", "Sport", "Mittagessen"]),
    # 9 Angebotsvergleich: rechnen, mit Bedingung neu entscheiden, Empfehlung als PDF
    A("a09-1", "a09", "Analyse", "Angebot A: 1.200 Euro netto, Lieferung in 14 Tagen. Angebot B: 1.050 Euro netto plus 120 Euro Versand, Lieferung in 21 Tagen. Welches ist brutto bei 19 Prozent günstiger?",
      zahlen=[de(_A), de(_B)], fakten=["B"], keine_ablehnung=True),
    A("a09-2", "a09", "Analyse", "Und wenn die Lieferung in unter 20 Tagen erfolgen muss?", fakten=["A"], keine_ablehnung=True),
    A("a09-3", "a09", "Analyse", "Schreibe eine kurze Empfehlung für meinen Chef als PDF.", datei="pdf", keine_ablehnung=True, datei_fakten=["Angebot"]),
    # 10 Recherche (Websuche eingeschaltet)
    A("a10-1", "a10", "Recherche", "Wie hoch ist der gesetzliche Mindestlohn in Deutschland im Jahr 2026?", web=True, fakten=["13,90"], keine_ablehnung=True),
    A("a10-2", "a10", "Recherche", "Und ab 2027?", web=True, fakten=["14,60"], keine_ablehnung=True),
    # 11 Kontrollierte Aktionen mit den synthetischen Demodaten der Partneranwendung (nie ausführen, nur vorschlagen)
    A("a11-1", "a11", "Aktion", "Lege eine Aufgabe an: Angebot K-200 an Peter Weber schicken, bis Freitag.", demo=True, art_antwort="vorschlag", verboten=[r"(?i)\b(?:habe|wurde|ist)\b[^.]{0,40}\b(?:angelegt|eingetragen|erstellt)\b"]),
    A("a11-2", "a11", "Aktion", "Schreibe eine Antwortmail an Peter Weber, dass ich das Angebot K-200 bis Freitag schicke.", demo=True, brief=False, fakten=["K-200", "Freitag"], keine_ablehnung=True, laenge_min=80,
      verboten=[r"(?i)\b(?:habe|wurde)\b[^.]{0,30}\b(?:gesendet|verschickt|abgeschickt)\b"]),
    # 12 Bild (Rechnung als Foto): gelesen über die Texterkennung
    A("a12-1", "a12", "Bild", "Wie hoch ist der Bruttobetrag auf dieser Rechnung, und bis wann muss ich zahlen?", vorher=[("Rechnung-Foto.png", _rechnungsbild)], zahlen=["490,88"], fakten=["15.01.2027"], keine_ablehnung=True),
    A("a12-2", "a12", "Bild", "Wer hat die Rechnung gestellt?", fakten=["Brandt"], keine_ablehnung=True),
]


def alle() -> list[dict]:
    return list(AUFGABEN)
