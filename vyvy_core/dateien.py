"""Files for the person: a Word document, a spreadsheet, a PDF, a text file – written with python-docx, openpyxl and reportlab (reuse before build, decision 17.12.2026).

The file is the answer, written out: the model writes the content as it always writes (a letter with salutation and closing, a table as a Markdown table), the answer is checked like any answer,
and this module renders exactly that text. So what the person reads in the conversation is what the file contains, and no tool arguments can go wrong.

Rendering follows what an office expects in the DACH region: Word on DIN A4 with 2,5 cm margins, language German, a plain font, black headings, spacing between paragraphs, no technical
document properties; Excel with a bold header row, frozen under it, readable column widths, numbers as numbers and a sum row as a real formula. A spreadsheet cell that starts with "=" is kept as a
formula only for plain sums, averages, minimums, maximums, counts and arithmetic over cells. The package opens no network connection and starts no program. A file is written under a name without a
path, never over an existing file, at most 1 MB of content.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import zahlformat as Z

MAX_ZEICHEN = 1_000_000
ARTEN = ("docx", "xlsx", "pdf", "txt", "csv")
_FORMEL_OK = re.compile(r"^=(?:(?:SUM|SUMME|AVERAGE|MITTELWERT|MIN|MAX|COUNT|ANZAHL|ROUND|RUNDEN)\([A-Z]{1,2}\d{1,4}(?::[A-Z]{1,2}\d{1,4})?(?:[;,]\s*\d+)?\)|[A-Z]{1,2}\d{1,4}|\d+(?:[.,]\d+)?|[-+*/() ])+$", re.I)
_ENGLISCH = {"SUMME": "SUM", "MITTELWERT": "AVERAGE", "ANZAHL": "COUNT", "RUNDEN": "ROUND"}

_VERB = re.compile(r"(?i)\b(?:erstell\w*|schreib\w*|mach\w*|erzeug\w*|speicher\w*|abspeicher\w*|exportier\w*|gib|gebe|formulier\w*|verfass\w*|liefer\w*|bereit\w*|sende|schick\w*)\b|\bals\b|\bzum\s+herunterladen\b")
_FORMAT = (("docx", re.compile(r"(?i)\b(?:word\w*|docx)\b")), ("xlsx", re.compile(r"(?i)\b(?:excel\w*|xlsx|tabellendatei)\b")), ("csv", re.compile(r"(?i)\bcsv\b")),
           ("pdf", re.compile(r"(?i)\bals\s+pdf\b|\b(?:ein|eine|einen)\s+pdf\b|\bpdf-?(?:datei|dokument)?\s+(?:erstell|erzeug|exportier|speicher)\w*")),  # a PDF to READ ("die PDF-Datei", "dieses PDF") asks for no file
           ("txt", re.compile(r"(?i)\b(?:textdatei|txt|text-datei)\b")))
_FRAGE = re.compile(r"(?i)^\W*(?:was|wie|wer|wo|wann|warum|wieso|welche\w*|kann\s+ich|gibt\s+es|ist|sind)\b")


def dateiart(anfrage: str) -> str | None:
    """The kind of file the request asks for ("als Word-Datei", "eine Excel-Datei", "als CSV"), or None. A question about a format ("Was ist Excel?") asks for no file; neither does a request that
    only names the program."""
    if _FRAGE.search(anfrage) or not _VERB.search(anfrage):
        return None
    for art, rx in _FORMAT:
        if rx.search(anfrage) and (art == "pdf" or re.search(r"(?i)\b(?:\w*datei|dokument|tabelle|brief|liste|vorlage)\w*\b|\bals\s+(?:word|excel|csv|txt|docx|xlsx)\b|\b(?:word|excel)\b", anfrage)):
            return art
    return None


_ART_WOERTER = (("Absage", r"absag\w*"), ("Zusage", r"zusag\w*"), ("Einladung", r"einlad\w*"), ("Kündigung", r"kündig\w*|kuendig\w*"), ("Mahnung", r"mahn\w*|zahlungserinnerung\w*"),
                ("Reklamation", r"reklamat\w*|beschwerde\w*"), ("Bestätigung", r"bestätig\w*|bestaetig\w*"), ("Angebot", r"angebot\w*"), ("Protokoll", r"protokoll\w*"),
                ("Checkliste", r"checkliste\w*"), ("Brief", r"brief\w*|anschreiben\w*"), ("E-Mail", r"e-?mail\w*|mail\w*"), ("Bericht", r"bericht\w*"), ("Vertrag", r"vertrag\w*"))


HINWEIS = {
    "docx": "Hinweis: Aus deiner Antwort entsteht automatisch eine Word-Datei. Schreibe nur den fertigen Text des Dokuments (ein Brief mit Anrede, ganzen Sätzen in Absätzen und Grußformel), ohne Einleitung und ohne Hinweis auf die Datei.",
    "pdf": "Hinweis: Aus deiner Antwort entsteht automatisch eine PDF-Datei. Schreibe nur den fertigen Text des Dokuments (ein Brief mit Anrede, ganzen Sätzen in Absätzen und Grußformel; eine Rechnung oder Liste als Markdown-Tabelle), ohne Einleitung und ohne Hinweis auf die Datei.",
    "xlsx": "Hinweis: Aus deiner Antwort entsteht automatisch eine Excel-Datei. Schreibe nur die Tabelle als Markdown-Tabelle (erste Zeile Überschriften, dann eine Zeile je Position, wenn verlangt eine Summenzeile), ohne Einleitung und ohne Hinweis auf die Datei.",
    "csv": "Hinweis: Aus deiner Antwort entsteht automatisch eine CSV-Datei. Schreibe nur die Tabelle als Markdown-Tabelle (erste Zeile Überschriften), ohne Einleitung und ohne Hinweis auf die Datei.",
    "txt": "Hinweis: Aus deiner Antwort entsteht automatisch eine Textdatei. Schreibe nur den fertigen Text, ohne Einleitung und ohne Hinweis auf die Datei.",
}


_RUECKBEZUG = re.compile(r"(?i)\b(?:daraus|davon|das|dies\w*|es|sie|ihn|den\s+text|die\s+(?:antwort|tabelle|liste|einladung|mail|nachricht|absage|kündigung|rechnung)|obige\w*|letzte\w*|vorherige\w*)\b")
_AENDERUNG = re.compile(r"(?i)\b(?:und|aber|nur|kürz\w*|ändere\w*|aender\w*|ergänze\w*|erweitere\w*|füge\w*|ohne|mit|anders\w*|neu\w*|korrigiere\w*|übersetz\w*|formell\w*|förmlich\w*|locker\w*|kürzer|länger)\b")
_KEIN_TEXT = re.compile(r"(?i)keine\s+geprüfte\s+antwort|geprüfte\s+antwort\s+(?:habe\s+ich\s+)?dazu\s+nicht|ich\s+antworte\s+deshalb\s+nicht|konnte\s+ich\s+nicht|kein\s+passender\s+eintrag|keine\s+datengrundlage")


def umwandlung(anfrage: str, verlauf: list) -> str | None:
    """A request that only asks to put the answer of the turn before into a file ("Mach daraus bitte eine Word-Datei."): that answer, unchanged (what is read is what is given, no new writing that
    could add a weekday nobody gave). None for anything else – a change ("… und kürze es"), no earlier answer, an earlier refusal – then the model writes."""
    nur_format = re.fullmatch(r"(?i)\W*(?:(?:bitte|und|jetzt|nun|noch|das|es|auch)\s+)*als\s+(?:word|excel|pdf|csv|docx|xlsx)(?:-?(?:datei|dokument|tabelle))?(?:\s+(?:bitte|speichern|ausgeben))?\W*", anfrage.strip())
    if not dateiart(anfrage) or len(anfrage.split()) > 9 or not (nur_format or (_RUECKBEZUG.search(anfrage) and not _AENDERUNG.search(anfrage))):  # "Als PDF bitte.": the format alone names no earlier text, but there is nothing else it can mean
        return None
    if not verlauf or verlauf[-1].get("role") != "assistant" or verlauf[-1].get("karte"):  # what the program read from an uploaded file is no answer: "daraus" means the file itself
        return None
    text = re.sub(r"(?s)\n\n_[^_\n].*_\s*$", "", str(verlauf[-1].get("content") or "").strip()).strip()  # without the note line of the product ("_Allgemeinwissen, ohne Quellenprüfung._")
    return text if len(text) >= 20 and not _KEIN_TEXT.search(text) else None


def ist_tabelle(text: str) -> bool:
    """At least a header and one row with at least two cells: what a spreadsheet needs."""
    zeilen = tabellenzeilen(text)
    return len(zeilen) >= 2 and max(len(z) for z in zeilen) >= 2


def dateiname_aus(anfrage: str, text: str, art: str, fruehere: str = "") -> str:
    """A name for the file from what it is: the kind of text the request names ("Absage", "Einladung"), else the one the person asked for earlier in the conversation ("Mach daraus eine Word-Datei"
    after "Schreibe mir eine Einladung"), else the heading or the first words of the text, a table is "Tabelle"."""
    if art in ("xlsx", "csv"):
        return "Tabelle"
    for quelle in (anfrage, fruehere):
        for name, rx in _ART_WOERTER:
            if re.search(rf"(?i)\b(?:{rx})", quelle):
                return name
    erste = next((z.strip() for z in text.split("\n") if z.strip()), "")
    erste = re.sub(r"^(?:#+\s*|[-*]\s+|\*\*|Betreff:\s*)", "", erste).replace("**", "")
    return " ".join(re.findall(r"[\wÄÖÜäöüß]+", erste)[:4]) or "Dokument"


def dateiname(name: str, art: str) -> str:
    """A safe file name: no path, no leading dot, only letters, digits, space, dot, dash, underscore; the extension of the kind."""
    stamm = Path(str(name).replace("\\", "/")).name
    stamm = re.sub(r"\.(docx|xlsx|pdf|txt|csv)$", "", stamm, flags=re.I)
    stamm = re.sub(r"[^\wÄÖÜäöüß .\-]", "_", stamm).strip(" .-_")[:80] or "Datei"
    return f"{stamm}.{art}"


class _Text(str):
    """Marks a cell that must stay text even if it looks like a formula."""


def _ohne_einheit(t: str) -> str:
    return re.sub(r"\s*(?:€|euro|eur)\s*$", "", t.strip(), flags=re.I).strip()


def _zelle(text: str):
    """A cell as the person reads it: a number in German, Austrian or Swiss notation becomes a number, a harmless formula stays one, everything else is text (never a formula by accident)."""
    t = text.strip()
    if t.startswith("="):
        if _FORMEL_OK.match(t):
            f = re.sub(r"[A-ZÄÖÜ]+(?=\()", lambda m: _ENGLISCH.get(m.group(0).upper(), m.group(0).upper()), t, flags=re.I)
            return f.replace(";", ",")
        return _Text(t)  # not a formula: written as text
    if t[:1] in "+-@" and not re.fullmatch(r"[-+]?[\d.,’' ]+%?", t):
        return _Text(t)
    vorzeichen = -1 if t.startswith("-") else 1
    rest = _ohne_einheit(t.lstrip("+-"))
    if re.match(r"0\d", rest):
        return t  # "0151234567", "007": a phone or an identification number, no amount (a leading zero would be lost)
    if Z.ZAHL.fullmatch(rest):  # a plain figure, with or without a euro sign: a number in the cell ("CHF 1'250" and other labels stay text)
        v = Z.parse(rest) * vorzeichen
        return float(v) if v != v.to_integral_value() else int(v)
    return t


_LABEL_ZAHL = re.compile(r"^(?P<label>.*?\S)[\s:]+(?P<zahl>[-+]?\d[\d.,’' ]*\d|[-+]?\d)\s*(?P<einheit>€|euro|eur|chf|fr\.|%|prozent)?\s*$", re.I)


def tabellenzeilen(inhalt: str) -> list[list[str]]:
    """The rows of a table from what the model wrote: a Markdown table ("| Position | Betrag |", the separator row goes), lines with cells separated by ";" or a tab, or a list ("- Wartung
    250 Euro" becomes "Wartung" and "250"). A row that only names the sum ("Summe", "Gesamt") or says "=SUMME(oben)" is the sum of the column above; a sum the model calculated itself is kept as
    a value unless it equals the sum of the cells above – then it becomes the formula."""
    zeilen: list[list[str]] = []
    alle = inhalt.strip().split("\n")
    tabelle = [z for z in alle if z.strip().startswith("|")]
    if len(tabelle) >= 2:  # a Markdown table inside prose ("Die Tabelle lautet: | … |"): only the table is the sheet (live 17.12.2026: the sentence before it became row 1)
        alle = tabelle
    prosa = [z.strip() for z in alle if z.strip() and not z.strip().startswith("|")]
    trenner = r"\t|;"
    if len(prosa) >= 2 and not any(re.search(r"\t|;|\d,\d", z) for z in prosa) and len({z.count(",") for z in prosa}) == 1 and prosa[0].count(",") >= 1:
        trenner = r"\t|;|,"  # "Name,Telefon / Anna Berger,0151 234567": the same number of commas in every line, no German decimal comma: a CSV the model wrote with commas (suite datei d08)
    for roh in alle:
        zeile = roh.strip()
        if not zeile or re.fullmatch(r"\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?", zeile):
            continue  # an empty line, or the separator row of a Markdown table
        if zeile.startswith("|"):
            zellen = [z.strip().replace("**", "") for z in zeile.strip("|").split("|")]
        else:
            zeile = re.sub(r"^\s*(?:[-*•]\s+|\d{1,2}[.)]\s+)", "", roh).rstrip().replace("**", "")
            zellen = re.split(trenner, zeile)
            if len(zellen) == 1 and (m := _LABEL_ZAHL.match(zeile)) and not zeile.lstrip().startswith("="):
                zellen = [m.group("label").strip(" :"), m.group("zahl").strip()]
            if len(zellen) == 1 and (m := re.match(r"^(?P<label>.*?\S)\s+(?P<f>=\s*(?:SUM|SUMME)\(\s*(?:oben|above)\s*\))\s*$", zeile, re.I)):
                zellen = [m.group("label"), m.group("f")]
            elif len(zellen) == 1 and re.match(r"(?i)^(?:summe|summenzeile|gesamt|gesamtsumme|total)\b[\s:]*$", zeile) and zeilen:
                zellen = [zeile.strip(" :"), "=SUMME(oben)"]  # a row that only names the sum is the sum of the column above
        zellen = [z.strip() for z in zellen]
        summe = None
        if len(zellen) >= 5 and len(zellen) % 2 == 1 and zellen[-1].startswith("="):  # "...;Ersatzteile;1.599;=SUMME(B2:B3)": the sum belongs in a row of its own
            zellen, summe = zellen[:-1], ["Summe", zellen[-1]]
        if len(zellen) >= 4 and len(zellen) % 2 == 0 and all(not Z.ZAHL.fullmatch(zellen[i]) for i in range(0, len(zellen), 2)) and all(Z.ZAHL.fullmatch(zellen[i]) for i in range(1, len(zellen), 2)):
            zeilen.extend([zellen[i:i + 2] for i in range(0, len(zellen), 2)])  # "Wartung;250;Ersatzteile;1.599" in one line: label and figure, pair by pair (live 17.12.2026, Edge)
            if summe:
                zeilen.append(summe)
            continue
        if summe:
            zellen = [*zellen, summe[1]]
        zeilen.append(zellen)
    if sum(1 for z in zeilen if len(z) >= 2) >= 2:  # a title or a closing remark of ONE cell around a table is no row of it ("Rechnung", "Zahlbar innerhalb von 14 Tagen"; live 17.12.2026: the title became the header)
        while zeilen and len(zeilen[0]) == 1:
            zeilen.pop(0)
        while zeilen and len(zeilen[-1]) == 1:
            zeilen.pop()
    kopf = _hat_kopfzeile(zeilen)
    for r, zeile in enumerate(zeilen, 1):
        for c, zelle in enumerate(zeile, 1):
            if re.fullmatch(r"=\s*(?:SUM|SUMME)\(\s*(?:oben|above)\s*\)", zelle, re.I) and r > 1:
                spalte = openpyxl_spalte(c)
                zeile[c - 1] = f"=SUM({spalte}{2 if kopf else 1}:{spalte}{r - 1})"
    _summe_als_formel(zeilen)
    return zeilen


def _hat_kopfzeile(zeilen: list[list[str]]) -> bool:
    """The first row is a header when none of its cells is a number and a later row has one."""
    return bool(zeilen) and not any(Z.ZAHL.fullmatch(_ohne_einheit(c)) for c in zeilen[0]) and any(Z.ZAHL.fullmatch(_ohne_einheit(c)) for r in zeilen[1:] for c in r)


def _summe_als_formel(zeilen: list[list[str]]) -> None:
    """A last row "Summe | 1.849" that equals the sum of the numbers above in its column becomes the formula; a value that does not equal it is left as the model wrote it."""
    if len(zeilen) < 3:
        return
    letzte = zeilen[-1]
    if not re.match(r"(?i)^(?:summe|gesamt|total|insgesamt)\w*", letzte[0] if letzte else ""):
        return
    kopf = 1 if _hat_kopfzeile(zeilen) else 0
    for c in range(1, len(letzte)):
        if letzte[c].startswith("=") or not Z.ZAHL.fullmatch(_ohne_einheit(letzte[c])):
            continue
        werte = [Z.parse(_ohne_einheit(r[c])) for r in zeilen[kopf:-1] if c < len(r) and Z.ZAHL.fullmatch(_ohne_einheit(r[c]))]
        genannt = Z.parse(_ohne_einheit(letzte[c]))
        if werte and genannt is not None and abs(sum(werte) - genannt) < 0.005:
            spalte = openpyxl_spalte(c + 1)
            letzte[c] = f"=SUM({spalte}{kopf + 1}:{spalte}{len(zeilen) - 1})"


def openpyxl_spalte(c: int) -> str:
    """Column number to letters (1 = A)."""
    out = ""
    while c:
        c, rest = divmod(c - 1, 26)
        out = chr(65 + rest) + out
    return out


def _inline(absatz, text: str) -> None:
    """A run per piece: **bold** of the Markdown the model wrote."""
    for teil in re.split(r"(\*\*[^*]+\*\*)", text):
        if teil.startswith("**") and teil.endswith("**") and len(teil) > 4:
            absatz.add_run(teil[2:-2]).bold = True
        elif teil:
            absatz.add_run(teil.replace("**", ""))


_LISTE = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+")


def _word(inhalt: str, ziel: Path, titel: str) -> None:
    try:
        import docx
        from docx.enum.text import WD_LINE_SPACING
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Cm, Pt, RGBColor
    except ImportError:
        raise ValueError("Word-Dateien sind in dieser Umgebung nicht eingerichtet (python-docx fehlt)") from None
    d = docx.Document()
    abschnitt = d.sections[0]
    abschnitt.page_width, abschnitt.page_height = Cm(21.0), Cm(29.7)  # DIN A4, not the US letter of the template
    abschnitt.left_margin = abschnitt.right_margin = Cm(2.5)
    abschnitt.top_margin, abschnitt.bottom_margin = Cm(2.5), Cm(2.0)
    normal = d.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(11)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    sprache = OxmlElement("w:lang")
    sprache.set(qn("w:val"), "de-DE")
    sprache.set(qn("w:eastAsia"), "de-DE")
    normal.element.rPr.append(sprache)
    normal.paragraph_format.space_after = Pt(8)
    normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    normal.paragraph_format.line_spacing = 1.15
    for stufe, groesse in ((1, 16), (2, 13), (3, 11)):
        s = d.styles[f"Heading {stufe}"]
        s.font.name, s.font.size, s.font.bold = "Calibri", Pt(groesse), True
        s.font.color.rgb = RGBColor(0, 0, 0)
        s.paragraph_format.space_before, s.paragraph_format.space_after = Pt(12), Pt(6)
    eigenschaften = d.core_properties  # the template carries "python-docx" as author and comment
    eigenschaften.author = eigenschaften.last_modified_by = eigenschaften.comments = eigenschaften.keywords = eigenschaften.subject = eigenschaften.category = ""
    eigenschaften.title = titel
    zeilen = inhalt.strip().split("\n")
    i = 0
    while i < len(zeilen):
        z = zeilen[i].rstrip()
        if not z.strip():
            i += 1
            continue
        if z.lstrip().startswith("|"):  # a Markdown table becomes a Word table
            block = []
            while i < len(zeilen) and zeilen[i].strip().startswith("|"):
                block.append(zeilen[i])
                i += 1
            reihen = tabellenzeilen("\n".join(block))
            if reihen:
                spalten = max(len(r) for r in reihen)
                tabelle = d.add_table(rows=len(reihen), cols=spalten)
                tabelle.style = "Table Grid"
                for r, reihe in enumerate(reihen):
                    for c in range(spalten):
                        zelle = tabelle.cell(r, c)
                        zelle.text = ""
                        zelle.paragraphs[0].add_run(reihe[c] if c < len(reihe) else "").bold = r == 0
                d.add_paragraph()
            continue
        m = re.match(r"^(#{1,3})\s+(.*)$", z)
        if m:
            d.add_heading(m.group(2).replace("**", "").strip(), level=min(len(m.group(1)), 2))
            i += 1
            continue
        if _LISTE.match(z):
            while i < len(zeilen) and _LISTE.match(zeilen[i]):
                _inline(d.add_paragraph(style="List Number" if re.match(r"^\s*\d", zeilen[i]) else "List Bullet"), _LISTE.sub("", zeilen[i]).strip())
                i += 1
            continue
        absatz = [z]
        i += 1
        while i < len(zeilen) and zeilen[i].strip() and not zeilen[i].lstrip().startswith(("|", "#")) and not _LISTE.match(zeilen[i]):
            absatz.append(zeilen[i].rstrip())
            i += 1
        p = d.add_paragraph()
        for n, teil in enumerate(absatz):
            if n:
                p.add_run().add_break()
            _inline(p, teil.strip())
    d.save(ziel)


_ZAHLZELLE = re.compile(r"(?i)^[-+]?\d[\d.,'’ ]*\s*(?:€|euro|eur|chf|fr\.|%|prozent)?$")


def _pdf(inhalt: str, ziel: Path, titel: str) -> None:
    """The same blocks as the Word file (headings, paragraphs, lists, tables, bold) on DIN A4. The font is Bitstream Vera, which ships with reportlab and is embedded (all German letters, „“, – and €;
    the standard fonts of a PDF are not embedded and are drawn by the viewer)."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_RIGHT
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError:
        raise ValueError("PDF-Dateien sind in dieser Umgebung nicht eingerichtet (reportlab fehlt)") from None
    import os

    import reportlab
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from xml.sax.saxutils import escape

    schriften = Path(os.path.dirname(reportlab.__file__)) / "fonts"
    for name, datei in (("Vera", "Vera.ttf"), ("VeraBd", "VeraBd.ttf"), ("VeraIt", "VeraIt.ttf"), ("VeraBI", "VeraBI.ttf")):
        pdfmetrics.registerFont(TTFont(name, str(schriften / datei)))
    pdfmetrics.registerFontFamily("Vera", normal="Vera", bold="VeraBd", italic="VeraIt", boldItalic="VeraBI")
    normal = ParagraphStyle("normal", fontName="Vera", fontSize=10, leading=14.5, spaceAfter=8)
    kopf = {1: ParagraphStyle("h1", parent=normal, fontName="VeraBd", fontSize=15, leading=19, spaceBefore=12, spaceAfter=6),
            2: ParagraphStyle("h2", parent=normal, fontName="VeraBd", fontSize=12, leading=16, spaceBefore=12, spaceAfter=6)}
    liste = ParagraphStyle("liste", parent=normal, leftIndent=16, bulletIndent=2, spaceAfter=3)
    zelle = ParagraphStyle("zelle", parent=normal, fontSize=9, leading=12, spaceAfter=0)
    zelle_rechts = ParagraphStyle("zelle_rechts", parent=zelle, alignment=TA_RIGHT)

    def fett(t: str) -> str:
        return re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", escape(t)).replace("**", "")

    teile: list = []
    zeilen = inhalt.strip().split("\n")
    i = 0
    while i < len(zeilen):
        z = zeilen[i].rstrip()
        if not z.strip():
            i += 1
            continue
        if z.lstrip().startswith("|"):
            block = []
            while i < len(zeilen) and zeilen[i].strip().startswith("|"):
                block.append(zeilen[i])
                i += 1
            reihen = tabellenzeilen("\n".join(block))
            if reihen:
                spalten = max(len(r) for r in reihen)
                daten = [[Paragraph(fett(f"**{x}**" if r == 0 else x), zelle_rechts if r and _ZAHLZELLE.match(x) else zelle) for x in (reihe + [""] * (spalten - len(reihe)))] for r, reihe in enumerate(reihen)]
                tabelle = Table(daten, colWidths=[(A4[0] - 5 * cm) / spalten] * spalten, repeatRows=1)
                tabelle.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")),
                                             ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
                teile += [tabelle, Spacer(1, 10)]
            continue
        m = re.match(r"^(#{1,3})\s+(.*)$", z)
        if m:
            teile.append(Paragraph(fett(m.group(2).replace("**", "").strip()), kopf[min(len(m.group(1)), 2)]))
            i += 1
            continue
        if _LISTE.match(z):
            n = 0
            while i < len(zeilen) and _LISTE.match(zeilen[i]):
                n += 1
                nummer = bool(re.match(r"^\s*\d", zeilen[i]))
                teile.append(Paragraph(fett(_LISTE.sub("", zeilen[i]).strip()), liste, bulletText=f"{n}." if nummer else "•"))
                i += 1
            teile.append(Spacer(1, 6))
            continue
        absatz = [z]
        i += 1
        while i < len(zeilen) and zeilen[i].strip() and not zeilen[i].lstrip().startswith(("|", "#")) and not _LISTE.match(zeilen[i]):
            absatz.append(zeilen[i].rstrip())
            i += 1
        teile.append(Paragraph("<br/>".join(fett(x.strip()) for x in absatz), normal))
    SimpleDocTemplate(str(ziel), pagesize=A4, leftMargin=2.5 * cm, rightMargin=2.5 * cm, topMargin=2.5 * cm, bottomMargin=2.0 * cm,
                      title=titel, author="", subject="", creator="", producer="", lang="de-DE").build(teile)


def _excel(inhalt: str, ziel: Path, titel: str) -> None:
    try:
        import openpyxl
        from openpyxl.styles import Font
    except ImportError:
        raise ValueError("Excel-Dateien sind in dieser Umgebung nicht eingerichtet (openpyxl fehlt)") from None
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = (titel or "Tabelle")[:31]
    wb.properties.creator = wb.properties.lastModifiedBy = ""
    wb.properties.title = titel
    zeilen = tabellenzeilen(inhalt)
    for r, zeile in enumerate(zeilen, 1):
        for c, zelle in enumerate(zeile, 1):
            w = _zelle(zelle)
            z = ws.cell(row=r, column=c, value=str(w) if isinstance(w, _Text) else w)
            if isinstance(w, _Text):
                z.data_type = "s"  # a text that starts with "=" is not evaluated
            elif isinstance(w, float) or (isinstance(w, str) and w.startswith("=")):
                z.number_format = "#,##0.00"
    if _hat_kopfzeile(zeilen):
        for z in ws[1]:
            z.font = Font(bold=True)
        ws.freeze_panes = "A2"
    for spalte in ws.columns:
        ws.column_dimensions[spalte[0].column_letter].width = min(60, max(10, max(len(str(c.value or "")) for c in spalte) + 2))
    wb.save(ziel)


def erzeuge(art: str, name: str, inhalt: str, ordner: Path) -> dict:
    """Write one file; returns {"name", "pfad", "art", "groesse"}. Raises ValueError for a refused request."""
    art = str(art).strip().lower().lstrip(".")
    art = {"word": "docx", "excel": "xlsx", "tabelle": "xlsx", "text": "txt"}.get(art, art)
    if art not in ARTEN:
        raise ValueError(f"Art: {', '.join(ARTEN)}")
    inhalt = str(inhalt or "")
    if not inhalt.strip():
        raise ValueError("Inhalt fehlt: Text des Dokuments oder Zeilen der Tabelle")
    if len(inhalt) > MAX_ZEICHEN:
        raise ValueError("Inhalt zu lang (höchstens 1 MB)")
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    ziel = ordner / dateiname(name, art)
    n = 2
    while ziel.exists():  # never over an existing file
        ziel = ordner / f"{ziel.stem.rsplit(' (', 1)[0]} ({n}).{art}"
        n += 1
    titel = Path(name).stem if name else ""
    if art == "docx":
        _word(inhalt, ziel, titel)
    elif art == "xlsx":
        _excel(inhalt, ziel, titel)
    elif art == "pdf":
        _pdf(inhalt, ziel, titel)
    elif art == "csv":
        zeilen = tabellenzeilen(inhalt)
        ziel.write_text("\n".join(";".join(z) for z in zeilen) + "\n", encoding="utf-8-sig")  # with the mark Excel needs for umlauts
    else:
        ziel.write_text(re.sub(r"\*\*", "", inhalt.strip()) + "\n", encoding="utf-8")
    return {"name": ziel.name, "pfad": str(ziel), "art": art, "groesse": ziel.stat().st_size}
