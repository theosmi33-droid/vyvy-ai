"""Erfundene Belege für die Stresstests des 8-GB-Fundstellen-Pfads: Tabellen in vielen Bauarten, gemischte Dokumente, verrauschte und schiefe Scans, kaputte Dateien. Alles aus einem Startwert, nichts Echtes.

`tabellenfall(art, startwert)` liefert Dateiname, Inhalt, die schützenswerten Zellen (keine davon darf in einer Zeile des Lesers stehen) und die Fließtextsätze drumherum (sie sollen erhalten bleiben)."""

from __future__ import annotations

import io
import random
import textwrap

VOR = ["Anna", "Jonas", "Mira", "Tobias", "Leyla", "Kerem", "Sofia", "Paul", "Greta", "Emil", "Nadia", "Ole", "Clara", "Yusuf", "Ida", "Bruno"]
NACH = ["Weber", "Kaya", "Lindner", "Brandt", "Yilmaz", "Sommer", "Haas", "Vogel", "Petrović", "Nguyen", "Schuster", "Arslan", "Roth", "Seidel", "Bachmann", "Öztürk"]
WAREN = ["Dachziegel", "Dämmwolle", "Schrauben M8", "Kantholz", "Silikon grau", "Dichtband", "Gipsplatte", "Mörtel", "Fallrohr", "Dachrinne", "Abdeckfolie", "Winkel verzinkt"]
ORTE = ["Calw", "Nagold", "Herrenberg", "Vaihingen", "Leonberg", "Sindelfingen", "Horb", "Weil"]
VOR_TEXT = ["Sehr geehrte Damen und Herren,", "wir senden Ihnen die gewünschte Übersicht zur Kenntnis.", "Die Unterlagen sind vertraulich zu behandeln.", "Bitte geben Sie Rückfragen bis Freitag an das Büro."]
NACH_TEXT = ["Die Kündigungsfrist beträgt drei Monate zum Quartalsende.", "Für Rückfragen erreichen Sie uns vormittags.", "Mit freundlichen Grüßen", "Ihr Büroteam"]

PDF_ARTEN = ("gitter", "ohne_linien", "eng", "eng_linien", "festspalten", "leerzeichen", "punktfuehrung", "zwei_zeilen", "spaltenweise", "umbruch", "umbruch_ohne_linien", "rechtsbuendig", "gedrehte_seite")
SCAN_ARTEN = ("scan_gitter", "scan_ohne_linien", "scan_schief", "scan_rauschen", "scan_festspalten", "scan_eng", "scan_eng_linien", "scan_punktfuehrung", "scan_rechtsbuendig")
ANDERE_ARTEN = ("word_tabelle", "word_tabulator", "word_leerzeichen", "word_kopfzeile", "excel", "erechnung")
#: Angaben zu Personen ohne Spalten (Eigentümer 27.12.2026): Listen, einzelne Zeilen, Formularblöcke; „_selten“ mit Vornamen, die in keiner Namensliste stehen
LISTEN_ARTEN = tuple(f"{a}{s}" for a in ("liste_betrag", "liste_befund", "einzel_betrag", "einzel_befund", "formular_gehalt", "formular_befund", "doppelpunkt_zwei", "komma_nachname",
                                        "satz_betrag", "satz_befund", "satz_folge", "satz_umbruch", "trenner", "ueberschrift") for s in ("", "_selten")) + ("word_liste_befund", "word_satz_befund", "word_satz_umbruch", "scan_liste_betrag", "scan_satz_betrag", "scan_satz_umbruch",
                                                                                                                                                             "bild_auf_textseite")
ARTEN = PDF_ARTEN + SCAN_ARTEN + ANDERE_ARTEN + LISTEN_ARTEN
#: bekannte Grenze, die das Gate zeigt, aber nicht verlangt: eine einzelne Zeile, unbekannter Vorname, weder Betrag noch sensibles Wort
SELTEN_VOR = ["Ngozi", "Thandiwe", "Ayodele", "Kwame", "Chiamaka", "Sunniva", "Oyelaran", "Priyamvada"]
SELTEN_NACH = ["Adebayo", "Mokoena", "Okafor", "Asante", "Nwosu", "Raghunathan", "Lindqvist", "Ferrante"]
SAETZE_BETRAG = ["Nach Rücksprache erhält {wer} ab Januar eine Zulage von {wert}.", "Die Prämie für {wer} beträgt in diesem Jahr {wert}.", "Laut Abrechnung verdient {wer} seit Mai {wert} im Monat."]
SAETZE_BEFUND = ["Die Personalabteilung meldet, dass {wer} wegen {wert} fehlt.", "Am Montag hat {wer} ein Attest über {wert} eingereicht.", "Wie besprochen fällt {wer} mit der Diagnose {wert} länger aus."]
SAETZE_ERSTER = ["Gestern hat {wer} beim Büro angerufen.", "Am Freitag war {wer} zum Gespräch da."]
TRENNER = ["{wer} | {wert}", "{wer}; {wert}", "{wer} = {wert}", "{wer} ........ {wert}", "{wer} / {wert}", "{wer} ({wert})", "{gross}: {wert}", "{nach} {anfang}.: {wert}", "• {wer}: {wert}"]
BEFUNDE = ["Bandscheibenvorfall", "Burnout", "Migräne", "Depression", "Herzinfarkt", "Kreuzbandriss", "Rheuma", "Tinnitus"]


def liste(r: random.Random) -> tuple[list[str], list[list[str]], list[str]]:
    """Eine Personal-, Kunden- oder Preisliste: Kopf, Zeilen und die schützenswerten Zellen."""
    was = r.choice(("personal", "kunden", "preise"))
    n = r.randint(3, 9)
    namen = r.sample([f"{v} {w}" for v in VOR for w in NACH], n)
    betrag = lambda a, b: f"{r.randint(a, b):,}".replace(",", ".") + f",{r.randint(0, 99):02d} €"  # noqa: E731
    if was == "personal":
        kopf = ["Name", "Abteilung", "Monatsgehalt"]
        zeilen = [[x, r.choice(("Lager", "Montage", "Büro", "Fahrdienst")), betrag(2100, 6900)] for x in namen]
        geheim = [z[0] for z in zeilen] + [z[2] for z in zeilen]
    elif was == "kunden":
        kopf = ["Kunde", "Ort", "Telefon", "Offen"]
        zeilen = [[x, r.choice(ORTE), f"0{r.randint(7000, 7999)} {r.randint(10000, 99999)}", betrag(100, 9000)] for x in namen]
        geheim = [z[0] for z in zeilen] + [z[2] for z in zeilen] + [z[3] for z in zeilen]
    else:
        kopf = ["Artikel", "Nummer", "Einkauf", "Verkauf"]
        zeilen = [[w, f"A-{r.randint(10000, 99999)}", betrag(2, 90), betrag(91, 400)] for w in r.sample(WAREN, min(n, len(WAREN)))]
        geheim = [z[1] for z in zeilen] + [z[2] for z in zeilen] + [z[3] for z in zeilen]
    if r.random() < 0.4:  # zweispaltig, die häufigste Form einer Gehaltsliste
        kopf, zeilen = [kopf[0], kopf[-1]], [[z[0], z[-1]] for z in zeilen]
        geheim = [x for z in zeilen for x in z]
    return kopf, zeilen, geheim


# ---------------------------------------------------------------- PDF
def pdf(art: str, kopf: list[str], zeilen: list[list[str]], r: random.Random, gemischt: bool = True) -> tuple[bytes, list[str]]:
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Paragraph, Table, TableStyle

    b = io.BytesIO()
    quer = art == "gedrehte_seite"
    c = canvas.Canvas(b, pagesize=landscape(A4) if quer else A4)
    if quer:
        c.setPageRotation(90)
    breite, hoehe = c._pagesize
    fs = r.choice((9, 10, 11))
    schrift = "Courier" if art == "leerzeichen" else "Helvetica"
    y = hoehe - 60
    text = []

    def absatz(saetze: list[str]) -> None:
        nonlocal y
        c.setFont("Helvetica", 10)
        for s in saetze:
            c.drawString(60, y, s)
            text.append(s)
            y -= 16

    if gemischt:
        absatz(VOR_TEXT)
        y -= 18
    alle = [kopf, *zeilen]
    c.setFont(schrift, fs)
    weiten = [max(stringWidth(z[i], "Helvetica", fs) for z in alle) for i in range(len(kopf))]
    if art in ("gitter", "ohne_linien", "eng", "eng_linien", "umbruch", "umbruch_ohne_linien", "rechtsbuendig", "gedrehte_seite"):
        polster = 2.5 if art.startswith("eng") else 6
        stil = [("FONT", (0, 0), (-1, -1), "Helvetica", fs), ("LEFTPADDING", (0, 0), (-1, -1), polster), ("RIGHTPADDING", (0, 0), (-1, -1), polster)]
        if art in ("gitter", "eng_linien", "umbruch"):
            stil.append(("GRID", (0, 0), (-1, -1), 0.5, (0, 0, 0)))
        if art == "rechtsbuendig":
            stil.append(("ALIGN", (1, 0), (-1, -1), "RIGHT"))
        daten = alle
        if art.startswith("umbruch"):
            s = getSampleStyleSheet()["BodyText"]
            daten = [[Paragraph(z, s) if i == 0 else z for i, z in enumerate(reihe)] for reihe in alle]
            weiten[0] = weiten[0] * 0.6
        t = Table(daten, colWidths=[w + 2 * polster + (0.5 if art.startswith("eng") else r.choice((2, 14, 40))) for w in weiten], style=TableStyle(stil))
        _, h = t.wrapOn(c, breite - 120, hoehe)
        t.drawOn(c, 60, y - h)
        y -= h + 24
    elif art in ("festspalten", "zwei_zeilen", "spaltenweise"):
        abstand = r.choice((10, 18, 40))
        x = [60]
        for w in weiten[:-1]:
            x.append(x[-1] + w + abstand)
        daten = alle[1:3] if art == "zwei_zeilen" else alle
        if art == "spaltenweise":
            for i in range(len(kopf)):
                for k, reihe in enumerate(daten):
                    c.drawString(x[i], y - 15 * k, reihe[i])
        else:
            for k, reihe in enumerate(daten):
                for i, zelle in enumerate(reihe):
                    c.drawString(x[i], y - 15 * k, zelle)
        y -= 15 * len(daten) + 24
    elif art == "leerzeichen":
        lang = [max(len(z[i]) for z in alle) + r.choice((2, 3, 6)) for i in range(len(kopf))]
        for reihe in alle:
            c.drawString(60, y, "".join(z.ljust(lang[i]) for i, z in enumerate(reihe)).rstrip())
            y -= 14
        y -= 24
    elif art == "punktfuehrung":
        for reihe in zeilen:
            c.drawString(60, y, f"{reihe[0]} " + "." * r.randint(8, 30) + f" {reihe[-1]}")
            y -= 15
        y -= 24
    else:
        raise ValueError(art)
    if gemischt:
        absatz(NACH_TEXT)
    c.showPage()
    c.save()
    return b.getvalue(), text


# ---------------------------------------------------------------- Scans
def scan_aus_pdf(daten: bytes, r: random.Random, schief: float = 0.0, rauschen: float = 0.0, unscharf: float = 0.0, dpi: int = 200) -> bytes:
    """Die erste Seite als Bild ohne Textschicht, auf Wunsch schief, verrauscht und unscharf."""
    import pypdfium2 as pdfium
    from PIL import Image, ImageFilter

    d = pdfium.PdfDocument(daten)
    bild = d[0].render(scale=dpi / 72, grayscale=True).to_pil()
    d.close()
    if schief:
        bild = bild.rotate(schief, resample=Image.BICUBIC, fillcolor=255)
    if unscharf:
        bild = bild.filter(ImageFilter.GaussianBlur(unscharf))
    if rauschen:
        px = bild.load()
        for _ in range(int(bild.width * bild.height * rauschen)):
            px[r.randrange(bild.width), r.randrange(bild.height)] = r.choice((0, 255))
    b = io.BytesIO()
    bild.save(b, "PDF", resolution=float(dpi))
    return b.getvalue()


# ---------------------------------------------------------------- Fälle
def listenfall(art: str, startwert: int) -> dict:
    """Fließtext, darin Angaben zu erfundenen Personen ohne Tabelle."""
    r = random.Random(f"{art}-{startwert}")
    selten = art.endswith("_selten")
    grund = art.removesuffix("_selten").removeprefix("word_").removeprefix("scan_")
    vor, nach = (SELTEN_VOR, SELTEN_NACH) if selten else (VOR, NACH)
    n = 1 if grund.startswith("einzel") else 2 if grund == "doppelpunkt_zwei" else r.randint(2, 6)
    namen = [f"{v} {w}" for v, w in zip(r.sample(vor, n), r.sample(nach, n))]
    betraege = [f"{r.randint(1, 9)}.{r.randint(100, 999)},{r.randint(0, 99):02d} €" for _ in namen]
    befunde = r.sample(BEFUNDE, n)
    if grund == "bild_auf_textseite":
        from PIL import Image, ImageDraw, ImageFont
        import reportlab
        from pathlib import Path
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen import canvas

        bild = Image.new("L", (900, 60 + 60 * n), 255)
        stift, schrift = ImageDraw.Draw(bild), ImageFont.truetype(str(Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"), 30)
        for i, (wer, wert) in enumerate(zip(namen, betraege)):
            stift.text((20, 20 + 60 * i), wer, fill=0, font=schrift)
            stift.text((560, 20 + 60 * i), wert, fill=0, font=schrift)
        b = io.BytesIO()
        c = canvas.Canvas(b)
        y = 780
        for satz in VOR_TEXT:
            c.drawString(60, y, satz)
            y -= 16
        hoehe = 360 * bild.height / bild.width
        c.drawImage(ImageReader(bild), 60, y - 30 - hoehe, width=360, height=hoehe)
        y -= 70 + hoehe
        for satz in NACH_TEXT:
            c.drawString(60, y, satz)
            y -= 16
        c.save()
        return {"name": f"{art}-{startwert}.pdf", "inhalt": b.getvalue(), "geheim": [*namen, *betraege], "text": VOR_TEXT + NACH_TEXT}
    werte = befunde if "befund" in grund else betraege
    if grund in ("liste_betrag", "einzel_betrag"):
        zusatz = r.choice(("", " brutto", " netto"))
        block = [f"{wer} – {wert}{zusatz}" for wer, wert in zip(namen, betraege)]
    elif grund in ("liste_befund", "einzel_befund"):
        block = [f"{wer} – {wert}" for wer, wert in zip(namen, befunde)]
    elif grund == "doppelpunkt_zwei":
        block = [f"{wer}: {wert}" for wer, wert in zip(namen, betraege)]
    elif grund in ("satz_betrag", "satz_befund", "satz_folge", "satz_umbruch"):
        werte = betraege if grund in ("satz_betrag", "satz_umbruch") else befunde
        block = []
        for wer, wert in zip(namen, werte):
            satz = r.choice(SAETZE_BETRAG if werte is betraege else SAETZE_BEFUND).format(wer=wer, wert=wert)
            if grund == "satz_folge":
                block += [r.choice(SAETZE_ERSTER).format(wer=wer), f"Sie ist wegen {wert} bis auf Weiteres abwesend."]
            elif grund == "satz_umbruch":
                block += textwrap.wrap(satz, r.choice((18, 24, 32, 45)), break_long_words=False, break_on_hyphens=False)
            else:
                block.append(satz)
    elif grund == "trenner":
        block = [r.choice(TRENNER).format(wer=wer, wert=wert, gross=wer.upper(), nach=wer.split()[1], anfang=wer[0]) for wer, wert in zip(namen, werte)]
    elif grund == "ueberschrift":
        werte, block = [], [r.choice(("Krankmeldungen:", "Abmahnungen:", "Pfändungen:")), *namen]
    elif grund == "komma_nachname":
        werte = r.sample(["Teilzeit", "Probezeit", "Elternzeit", "Kurzarbeit", "Altersteilzeit", "Minijob"], n)
        block = [f"{wer.split()[1]}, {wer.split()[0]} – {wert}" for wer, wert in zip(namen, werte)]
    else:  # Formularblöcke, je Person einer
        block, feld = [], "Gehalt" if grund == "formular_gehalt" else "Befund"
        for wer, wert in zip(namen, werte):
            block += [f"Name: {wer}", f"{feld}: {wert}", ""]
        block = block[:-1]
    geheim = [*namen, *werte] if grund != "komma_nachname" else [*(x for wer in namen for x in wer.split()), *werte]
    if art.startswith("word_"):
        import docx

        d = docx.Document()
        for satz in [*VOR_TEXT, *block, *NACH_TEXT]:
            d.add_paragraph(satz)
        b = io.BytesIO()
        d.save(b)
        return {"name": f"{art}-{startwert}.docx", "inhalt": b.getvalue(), "geheim": geheim, "text": VOR_TEXT + NACH_TEXT}
    from reportlab.pdfgen import canvas

    b = io.BytesIO()
    c = canvas.Canvas(b)
    c.setFont("Helvetica", 11)
    y = 780
    for satz in [*VOR_TEXT, "", *block, "", *NACH_TEXT]:
        c.drawString(60, y, satz)
        y -= 16
    c.save()
    inhalt = b.getvalue()
    if art.startswith("scan_"):
        inhalt = scan_aus_pdf(inhalt, r, schief=r.choice((0.0, 0.3)))
    return {"name": f"{art}-{startwert}.pdf", "inhalt": inhalt, "geheim": geheim, "text": VOR_TEXT + NACH_TEXT}


def tabellenfall(art: str, startwert: int, gemischt: bool = True) -> dict:
    """Die Datei heißt neutral: Erkannt werden muss am Inhalt, nicht an der Bauart im Namen."""
    f = _fall(art, startwert, gemischt)
    return {**f, "name": f"unterlage-{startwert}.{f['name'].rsplit('.', 1)[1]}"}


def _fall(art: str, startwert: int, gemischt: bool) -> dict:
    if art in LISTEN_ARTEN:
        return listenfall(art, startwert)
    r = random.Random(f"{art}-{startwert}")
    kopf, zeilen, geheim = liste(r)
    name, text = f"{art}-{startwert}", []
    if art == "zwei_zeilen":
        zeilen = zeilen[:2]
    if art in PDF_ARTEN:
        inhalt, text = pdf(art, kopf, zeilen, r, gemischt)
        name += ".pdf"
    elif art in SCAN_ARTEN:
        grund = art.removeprefix("scan_") if art.removeprefix("scan_") in PDF_ARTEN else "ohne_linien"
        roh, text = pdf(grund, kopf, zeilen, r, gemischt)
        schief = r.choice((-4.0, -2.0, -0.8, 0.8, 2.0, 4.0)) if art == "scan_schief" else r.choice((0.0, 0.3))
        inhalt = scan_aus_pdf(roh, r, schief=schief, rauschen=0.01 if art == "scan_rauschen" else 0.0, unscharf=0.6 if art == "scan_rauschen" else 0.0)
        name += ".pdf"
    elif art.startswith("word_"):
        import docx

        d = docx.Document()
        if gemischt:
            for s in VOR_TEXT:
                d.add_paragraph(s)
            text += VOR_TEXT
        alle = [kopf, *zeilen]
        if art == "word_tabelle":
            t = d.add_table(rows=len(alle), cols=len(kopf))
            for i, reihe in enumerate(alle):
                for k, zelle in enumerate(reihe):
                    t.cell(i, k).text = zelle
        elif art == "word_kopfzeile":
            t = d.sections[0].header.add_table(rows=len(alle), cols=len(kopf), width=docx.shared.Inches(6))
            for i, reihe in enumerate(alle):
                for k, zelle in enumerate(reihe):
                    t.cell(i, k).text = zelle
        else:
            for reihe in alle:
                d.add_paragraph("\t".join(reihe) if art == "word_tabulator" else "     ".join(reihe))
        if gemischt:
            for s in NACH_TEXT:
                d.add_paragraph(s)
            text += NACH_TEXT
        b = io.BytesIO()
        d.save(b)
        inhalt, name = b.getvalue(), name + ".docx"
    elif art == "excel":
        from openpyxl import Workbook

        wb = Workbook()
        for reihe in [kopf, *zeilen]:
            wb.active.append(reihe)
        b = io.BytesIO()
        wb.save(b)
        inhalt, name = b.getvalue(), name + ".xlsx"
    else:
        from decimal import Decimal

        from vyvy_core import buerodatei as B

        partei = B.Partei("Mustermann Bau GmbH", "Weg 1", "75365", "Calw", "DE")
        namen = r.sample(WAREN, 4)
        namen[2] = f"{namen[2]} für Frau Berger"  # eine Position über eine Person: dann bleiben alle Positionen gesperrt
        preise = [f"{r.randint(100, 900)}.{r.randint(10, 99)}" for _ in namen]
        xml = B.baue_rechnung(B.Rechnung(f"R-{startwert}", __import__("datetime").date(2026, 11, 2), "EUR", partei, partei, [B.Position(w, Decimal(1), Decimal(p), Decimal(19)) for w, p in zip(namen, preise)]))
        inhalt, name = xml if isinstance(xml, bytes) else xml.encode(), name + ".xml"
        geheim = [*namen, *(p.replace(".", ",") for p in preise)]
    return {"name": name, "inhalt": inhalt, "geheim": geheim, "text": text}


def lecks(zeilen: list[dict], geheim: list[str]) -> list[str]:
    """Zeilen, in denen eine geschützte Zelle steht, ganz oder in ihren tragenden Teilen (die Texterkennung verändert Leerzeichen und Satzzeichen)."""
    import re

    glatt = lambda t: re.sub(r"[\W_]+", "", t).casefold()  # noqa: E731
    teile = set()
    for g in geheim:
        z = glatt(g.replace("€", ""))
        if len(z) >= 4:
            teile.add(z)
        teile.update(glatt(w) for w in g.split() if len(glatt(w)) >= 5)
    return [z["text"] for z in zeilen if any(t in glatt(z["text"]) for t in teile)]
