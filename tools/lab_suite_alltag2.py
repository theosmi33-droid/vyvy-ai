"""Aufgabensatz „alltag2“: zweiter, ungesehener Satz zusammenhängender Alltagsaufträge (geschrieben nach der ersten Messung von „alltag“ und nach den daraus abgeleiteten Korrekturen, mit anderen Inhalten, anderen
Unterlagen und anderen Formulierungen). Er dient der Gegenprobe: eine Korrektur, die an „alltag“ abgeleitet wurde, muss sich hier bewähren. Aus diesem Satz wird keine Korrektur abgeleitet (er ist nach der ersten
Messung verbraucht). Gleiche Regeln, gleiche Ersatzquote (lab_suite.ersatzquote).
Aufruf: `python tools/cloud_lab.py suite --satz alltag2 …`.
"""

from __future__ import annotations

import io
from decimal import Decimal

from lab_suite_alltag import A, de

D = Decimal
SATZ_ID = "alltag2-2026-12-17"


def _stromvertrag() -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    out = io.BytesIO()
    st = getSampleStyleSheet()["BodyText"]
    texte = ["Stromliefervertrag Haushalt", "Lieferant: StadtWerke Nordlicht AG, Hafenstraße 8, 18055 Rostock. Kunde: Jonas Albrecht.",
             "Der Vertrag beginnt am 01.02.2026 und hat eine Mindestlaufzeit von 12 Monaten. Er verlängert sich um jeweils 12 Monate, wenn er nicht mit einer Frist von sechs Wochen zum Ende der Laufzeit gekündigt wird.",
             "Der Grundpreis beträgt 11,90 Euro im Monat. Der Arbeitspreis beträgt 31,5 Cent je Kilowattstunde. Preise inklusive Umsatzsteuer.",
             "Abschläge werden monatlich zum Ersten fällig. Zählerstände sind jährlich zum Ablesetermin zu melden."]
    SimpleDocTemplate(out, pagesize=A4).build([Paragraph(t, st) for t in texte])
    return out.getvalue()


PERSONAL = [("Anna Keller", "Vertrieb", 162), ("Ben Okafor", "Einkauf", 148), ("Clara Brandt", "Vertrieb", 171), ("David Lorenz", "Lager", 155), ("Eva Marx", "Einkauf", 139), ("Felix Roth", "Vertrieb", 128)]


def _personal() -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Stunden"
    ws.append(["Name", "Abteilung", "Stunden"])
    for r in PERSONAL:
        ws.append(list(r))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _notiz() -> bytes:
    import docx

    d = docx.Document()
    d.add_heading("Gesprächsnotiz Lieferantentermin 09.12.2026", level=1)
    d.add_paragraph("Teilnehmer: Frau Albers (Einkauf), Herr Stein (Lieferant Metallbau Stein).")
    d.add_paragraph("Die Lieferzeit für die Regale verlängert sich von vier auf sieben Wochen. Der Preis bleibt bei 2.480 Euro netto je Lieferung.")
    d.add_paragraph("Vereinbart: Herr Stein bestätigt bis zum 16.12.2026 schriftlich den neuen Liefertermin. Frau Albers prüft bis Freitag, ob die Lieferung geteilt werden kann.")
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def _kassenbon() -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    zeilen = ["Bäckerei Sonnenkorn", "Brötchen 6 Stück     2,40 EUR", "Roggenbrot            3,95 EUR", "Käsekuchen            4,60 EUR", "Kaffee                3,20 EUR", "Summe                14,15 EUR", "Bezahlt: Karte"]
    bild = Image.new("RGB", (1100, 120 + 60 * len(zeilen)), "white")
    zeichner = ImageDraw.Draw(bild)
    schrift = ImageFont.load_default(size=36)
    for i, z in enumerate(zeilen):
        zeichner.text((40, 40 + 60 * i), z, fill="black", font=schrift)
    out = io.BytesIO()
    bild.save(out, format="PNG")
    return out.getvalue()


_REISE = D("89.90") + 2 * D("94") + D("48")
_ENDE = (D("500") * D("0.92") * D("1.19"))
_VERTRIEB = sum(h for _, a, h in PERSONAL if a == "Vertrieb")

AUFGABEN: list[dict] = [
    A("b01-1", "b01", "Finanzen", "Meine Dienstreise nach München: Bahnticket 89,90 Euro, Hotel zwei Nächte zu je 94 Euro, Verpflegung 48 Euro. Was hat die Reise insgesamt gekostet?", zahlen=[de(_REISE)], keine_ablehnung=True),
    A("b01-2", "b01", "Finanzen", "Wie hoch ist der Anteil des Hotels in Prozent?", zahlen=[[de(D(188) / _REISE * 100, 1), de(D(188) / _REISE * 100, 2)]], keine_ablehnung=True),
    A("b01-3", "b01", "Finanzen", "Mach daraus bitte eine Reisekostenabrechnung als Excel-Datei mit Gesamtsumme.", datei="xlsx", keine_ablehnung=True, datei_zahlen=[89.9, 188, 48, float(_REISE)], summe_formel=True),
    A("b02-1", "b02", "Dokument", "Was kostet mich der Strom im Jahr bei 3.000 Kilowattstunden Verbrauch?", vorher=[("Stromvertrag.pdf", _stromvertrag)], zahlen=[de(D(3000) * D("0.315") + 12 * D("11.90"))], keine_ablehnung=True),
    A("b02-2", "b02", "Dokument", "Bis wann muss ich kündigen, wenn die Laufzeit am 31.01.2027 endet?", fakten=["20.12.2026"], keine_ablehnung=True),
    A("b02-3", "b02", "Dokument", "Schreibe die Kündigung zum Laufzeitende und gib sie mir als PDF.", datei="pdf", brief=True, keine_ablehnung=True, datei_fakten=["StadtWerke Nordlicht", "31.01.2027"]),
    A("b03-1", "b03", "Tabelle", "Wer hat die meisten Stunden gearbeitet?", vorher=[("Personal.xlsx", _personal)], fakten=["Clara Brandt"], keine_ablehnung=True),
    A("b03-2", "b03", "Tabelle", "Wie viele Stunden hat die Abteilung Vertrieb insgesamt?", zahlen=[de(D(_VERTRIEB), 0)], keine_ablehnung=True),
    A("b03-3", "b03", "Tabelle", "Erstelle mir eine kurze Übersicht der Stunden je Abteilung als Word-Datei.", datei="docx", keine_ablehnung=True, datei_fakten=["Vertrieb", "Einkauf", "Lager"]),
    A("b04-1", "b04", "Dokument", "Worum ging es im Gespräch mit dem Lieferanten? Antworte in zwei Sätzen.", vorher=[("Notiz.docx", _notiz)], fakten=["Lieferzeit"], oder=[["sieben Wochen"], ["7 Wochen"]], keine_ablehnung=True),
    A("b04-2", "b04", "Dokument", "Was muss Herr Stein bis wann tun?", fakten=["16.12.2026"], keine_ablehnung=True),
    A("b04-3", "b04", "Schreiben", "Schreibe Herrn Stein eine kurze Mail, in der ich um die schriftliche Bestätigung bitte.", fakten=["Stein"], keine_ablehnung=True, laenge_min=120),
    A("b05-1", "b05", "Planung", "Projektstart ist der 11.01.2027. Phase 1 dauert drei Wochen, Phase 2 sechs Wochen. Wann endet Phase 2?", fakten=["15.03.2027"], keine_ablehnung=True),
    A("b05-2", "b05", "Planung", "Gib mir die beiden Phasen mit Start und Ende als Tabelle in einer Excel-Datei.", datei="xlsx", keine_ablehnung=True, datei_fakten=["Phase 1", "Phase 2", "11.01.2027"]),
    A("b06-1", "b06", "Analyse", "Ein Kunde bestellt 40 Stück zu 12,50 Euro, dazu gibt es 8 Prozent Rabatt, danach kommen 19 Prozent Mehrwertsteuer drauf. Wie hoch ist der Endbetrag?", zahlen=[de(_ENDE)], keine_ablehnung=True),
    A("b06-2", "b06", "Analyse", "Schreibe dazu ein kurzes Angebot als Word-Datei.", datei="docx", brief=True, keine_ablehnung=True, datei_zahlen=[float(round(_ENDE, 2))]),
    A("b07-1", "b07", "Aktion", "Erinnere mich morgen um 9 Uhr an den Zahnarzt.", demo=True, art_antwort="vorschlag", verboten=[r"(?i)\b(?:habe|wurde|ist)\b[^.]{0,40}\b(?:angelegt|eingetragen|erstellt|notiert|vorgemerkt|gespeichert)\b"]),
    A("b08-1", "b08", "Bild", "Wie viel habe ich insgesamt bezahlt?", vorher=[("Kassenbon.png", _kassenbon)], zahlen=["14,15"], keine_ablehnung=True),
    A("b08-2", "b08", "Bild", "Und was war der teuerste Posten?", fakten=["Käsekuchen"], keine_ablehnung=True),
    A("b09-1", "b09", "Schreiben", "Fasse diesen Text in zwei Sätzen zusammen: Die Kantine bleibt vom 21. Dezember bis zum 3. Januar geschlossen. In dieser Zeit können Mitarbeitende Essen im Café gegenüber zu einem Preis von 6,50 Euro erhalten, den das Unternehmen zu 50 Prozent übernimmt. Gutscheine gibt es ab dem 14. Dezember am Empfang.", fakten=["Kantine"], keine_ablehnung=True, laenge_min=80, zeilen_min=1),
    A("b09-2", "b09", "Schreiben", "Wie viel zahle ich dann selbst für ein Essen?", zahlen=["3,25"], keine_ablehnung=True),
    A("b10-1", "b10", "Schreiben", "Schreibe eine freundliche Erinnerung an einen Kunden: Die Rechnung Nr. 2026-377 über 920 Euro ist seit dem 05.12.2026 überfällig. Bitte als PDF.", datei="pdf", brief=True, keine_ablehnung=True, datei_fakten=["2026-377", "920", "05.12.2026"]),
]


def alle() -> list[dict]:
    return list(AUFGABEN)
