"""Files for the person: a Word document, a spreadsheet, a text file – written with python-docx and openpyxl (reuse before build, decision 17.12.2026).

What the model hands over is content, never code: lines of text for a document ("# " heading, "- " list item, a blank line starts a new paragraph), rows of cells for a spreadsheet (cells separated by
";" or a tab). The file lands in a folder the host names, under a name without a path, never over an existing file, at most 1 MB of content. A spreadsheet cell that starts with "=" is kept as a
formula only for plain sums, averages, minimums, maximums, counts and arithmetic over cells; anything else (links, other sheets, DDE, macros) is written as text. The package opens no network
connection and starts no program.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import zahlformat as Z

MAX_ZEICHEN = 1_000_000
ARTEN = ("docx", "xlsx", "txt", "csv")
_FORMEL_OK = re.compile(r"^=(?:(?:SUM|SUMME|AVERAGE|MITTELWERT|MIN|MAX|COUNT|ANZAHL|ROUND|RUNDEN)\([A-Z]{1,2}\d{1,4}(?::[A-Z]{1,2}\d{1,4})?(?:[;,]\s*\d+)?\)|[A-Z]{1,2}\d{1,4}|\d+(?:[.,]\d+)?|[-+*/() ])+$", re.I)
_ENGLISCH = {"SUMME": "SUM", "MITTELWERT": "AVERAGE", "ANZAHL": "COUNT", "RUNDEN": "ROUND"}


def dateiname(name: str, art: str) -> str:
    """A safe file name: no path, no leading dot, only letters, digits, space, dot, dash, underscore; the extension of the kind."""
    stamm = Path(str(name).replace("\\", "/")).name
    stamm = re.sub(r"\.(docx|xlsx|txt|csv)$", "", stamm, flags=re.I)
    stamm = re.sub(r"[^\wÄÖÜäöüß .\-]", "_", stamm).strip(" .-_")[:80] or "Datei"
    return f"{stamm}.{art}"


class _Text(str):
    """Marks a cell that must stay text even if it looks like a formula."""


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
    rest = re.sub(r"\s*(?:€|euro|eur)\s*$", "", t.lstrip("+-"), flags=re.I).strip()
    if Z.ZAHL.fullmatch(rest):  # a plain figure, with or without a euro sign: a number in the cell ("CHF 1'250" and other labels stay text)
        v = Z.parse(rest) * vorzeichen
        return float(v) if v != v.to_integral_value() else int(v)
    return t


_LABEL_ZAHL = re.compile(r"^(?P<label>.*?\S)[\s:]+(?P<zahl>[-+]?\d[\d.,’' ]*\d|[-+]?\d)\s*(?P<einheit>€|euro|eur|chf|fr\.|%|prozent)?\s*$", re.I)


def tabellenzeilen(inhalt: str) -> list[list[str]]:
    """The rows of a table as the person means them, also when the model wrote a list: a list sign or numbering in front goes, "Wartung 250 Euro" becomes the two cells "Wartung" and "250",
    and "=SUMME(oben)" becomes the sum of the cells above in that column (live 17.12.2026: the model wrote "- Wartung 250 Euro" lines and no sum, the file had one text column)."""
    zeilen = []
    for roh in inhalt.strip().split("\n"):
        zeile = re.sub(r"^\s*(?:[-*•]\s+|\d{1,2}[.)]\s+)", "", roh).rstrip()
        if not zeile.strip():
            continue
        zellen = re.split(r"\t|;", zeile)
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
    for r, zeile in enumerate(zeilen, 1):
        for c, zelle in enumerate(zeile, 1):
            if re.fullmatch(r"=\s*(?:SUM|SUMME)\(\s*(?:oben|above)\s*\)", zelle, re.I) and r > 1:
                spalte = openpyxl_spalte(c)
                zeile[c - 1] = f"=SUM({spalte}1:{spalte}{r - 1})"
    return zeilen


def openpyxl_spalte(c: int) -> str:
    """Column number to letters (1 = A)."""
    out = ""
    while c:
        c, rest = divmod(c - 1, 26)
        out = chr(65 + rest) + out
    return out


def vorschlag_name(art: str, zeilen: list[str]) -> str:
    """A file name from the content when the person gave none: the heading or first words of a document, "Tabelle" for a spreadsheet."""
    art = str(art).strip().lower()
    if art in ("xlsx", "excel", "tabelle", "csv"):
        return "Tabelle"
    erste = next((z.strip() for z in zeilen if z.strip()), "")
    erste = re.sub(r"^(?:#+\s*|[-*]\s+)", "", erste)
    worte = re.findall(r"[\wÄÖÜäöüß]+", erste)[:4]
    return " ".join(worte) or "Dokument"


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
    if art == "docx":
        try:
            import docx
        except ImportError:
            raise ValueError("Word-Dateien sind in dieser Umgebung nicht eingerichtet (python-docx fehlt)") from None
        d = docx.Document()
        for block in re.split(r"\n\s*\n", inhalt.strip()):
            zeilen = block.split("\n")
            if len(zeilen) == 1 and zeilen[0].startswith("# "):
                d.add_heading(zeilen[0][2:].strip(), level=1)
            elif len(zeilen) == 1 and zeilen[0].startswith("## "):
                d.add_heading(zeilen[0][3:].strip(), level=2)
            elif all(z.lstrip().startswith(("- ", "* ")) for z in zeilen):
                for z in zeilen:
                    d.add_paragraph(z.lstrip()[2:].strip(), style="List Bullet")
            else:
                d.add_paragraph("\n".join(z.rstrip() for z in zeilen))
        d.save(ziel)
    elif art == "xlsx":
        try:
            import openpyxl
        except ImportError:
            raise ValueError("Excel-Dateien sind in dieser Umgebung nicht eingerichtet (openpyxl fehlt)") from None
        wb = openpyxl.Workbook()
        ws = wb.active
        for r, zeile in enumerate(tabellenzeilen(inhalt), 1):
            for c, zelle in enumerate(zeile, 1):
                w = _zelle(zelle)
                z = ws.cell(row=r, column=c, value=str(w) if isinstance(w, _Text) else w)
                if isinstance(w, _Text):
                    z.data_type = "s"  # a text that starts with "=" is not evaluated
        for spalte in ws.columns:
            ws.column_dimensions[spalte[0].column_letter].width = min(60, max(10, max(len(str(c.value or "")) for c in spalte) + 2))
        wb.save(ziel)
    elif art == "csv":
        ziel.write_text("\n".join(inhalt.strip().split("\n")) + "\n", encoding="utf-8-sig")  # with the mark Excel needs for umlauts
    else:
        ziel.write_text(inhalt.strip() + "\n", encoding="utf-8")
    return {"name": ziel.name, "pfad": str(ziel), "art": art, "groesse": ziel.stat().st_size}
