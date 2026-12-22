"""Büro-Dateien mit Round-Trip: lesen, gezielt ändern, schreiben, erneut lesen – Word, Excel, PDF und E-Rechnung (XRechnung/ZUGFeRD) mit Standardbibliotheken.

Alles hier ist deterministisch und ohne Modell. Grundsätze:
  - Die Quelle wird nie überschrieben: jede Änderung geht in eine neue Datei.
  - Was nicht genannt wird, bleibt: Absätze, Tabellen, Formeln, Formatierung und Seiten, die die Änderung nicht trifft, werden nicht angefasst.
  - Ein Ersatz, der nichts findet, ist ein Fehler (LookupError), kein stilles „fertig“.
  - Beträge rechnet das Programm in Decimal, auf Cent kaufmännisch gerundet, und trägt sie als geschützte Werte (vyvy_core/geschuetzt.Wert) aus: die Summen einer Datei und einer Antwort
    sind dieselben Zahlen aus derselben Rundung.
Bibliotheken: python-docx, openpyxl, pypdf, reportlab, drafthorse (Apache-2.0, nur mit lxml und pypdf). Grenzen: Word ändert Text in Absätzen, Tabellen, Kopf- und Fußzeilen (keine Änderungsverfolgung);
Excel behält Formeln und Zellformate, verliert aber Diagramme und Bilder (openpyxl) und speichert keine berechneten Werte, die Datei rechnet beim Öffnen neu; PDF füllt Formularfelder, entfernt Seiten und
stempelt Text (kein Umschreiben von Fließtext); E-Rechnung: Profil EN 16931 (CII), Steuerkategorie S, Prüfung gegen das Schema der Bibliothek, nicht gegen den KoSIT-Prüfer.
"""

from __future__ import annotations

import copy
import io
import re
import threading
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import geschuetzt as G
from . import tools as T

CENT = Decimal("0.01")


def cent(x: Decimal) -> Decimal:
    return x.quantize(CENT, ROUND_HALF_UP)


def _frei(quelle: Path, ziel: Path) -> None:
    if Path(quelle).resolve() == Path(ziel).resolve():
        raise ValueError("Die Quelle wird nicht überschrieben: ein anderer Name für die neue Datei")


# ---------------------------------------------------------------- Beträge
@dataclass(frozen=True)
class Position:
    bezeichnung: str
    menge: Decimal
    einzelpreis: Decimal  # netto je Einheit
    satz: Decimal  # Umsatzsteuer in Prozent (19, 20, 8.1)

    @property
    def netto(self) -> Decimal:
        return cent(self.menge * self.einzelpreis)


def summen(positionen: list[Position], waehrung: str = "EUR", herkunft: str = "Positionen der Datei") -> dict[str, G.Wert]:
    """Gesamt netto, Steuer und Gesamt brutto als geschützte Werte: Zeilen auf Cent, Steuer je Satz aus der Summe der Zeilen dieses Satzes (EN 16931), dann die Summe der Steuern."""
    je_satz: dict[Decimal, Decimal] = {}
    for p in positionen:
        je_satz[p.satz] = je_satz.get(p.satz, Decimal(0)) + p.netto
    netto = sum(je_satz.values(), Decimal(0))
    steuer = sum((cent(n * s / 100) for s, n in je_satz.items()), Decimal(0))
    return {"gesamt_netto": G.Wert("gesamt_netto", netto, waehrung, "netto", herkunft), "steuer": G.Wert("steuer", steuer, waehrung, "steuer", herkunft),
            "gesamt_brutto": G.Wert("gesamt_brutto", netto + steuer, waehrung, "brutto", herkunft)}


# ---------------------------------------------------------------- Word
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


_MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


def _laufende_elemente(e):
    """The elements of a paragraph in document order; the fallback of a compatibility block (Word writes a text box twice, as DrawingML and as VML) is skipped so that its text is read once."""
    for c in e:
        if c.tag == _MC_FALLBACK:
            continue
        yield c
        yield from _laufende_elemente(c)


def _absatztext(p) -> str:
    """The text of a paragraph as the person sees it in Word with all changes accepted: text inserted by a tracked change is in (python-docx leaves it out), deleted text is not; tab and line break as in
    python-docx; the text of a text box that sits in the paragraph is part of it."""
    teile = []
    for e in _laufende_elemente(p._p):
        if e.tag == _W + "t":
            teile.append(e.text or "")
        elif e.tag == _W + "tab":
            teile.append("\t")
        elif e.tag in (_W + "br", _W + "cr"):
            teile.append("\n")
    return "".join(teile)


def _zeilen(absaetze) -> list[str]:
    return [t for t in (_absatztext(p).strip() for p in absaetze) if t]


def lies_docx(pfad: Path) -> dict:
    """Absätze und Tabellen wie bisher; dazu Kopf- und Fußzeilen, Fußnoten (stehen oft Preis, Datum oder Vertragsnummer), Kommentare und die Zahl der nachverfolgten Änderungen, die im Text stecken."""
    from docx import Document

    d = Document(str(pfad))
    kopf, fuss = [], []
    for s in d.sections:
        kopf += [z for z in _zeilen(s.header.paragraphs) if z not in kopf]
        fuss += [z for z in _zeilen(s.footer.paragraphs) if z not in fuss]
    fussnoten = []
    for teil in d.part.package.iter_parts():
        if str(teil.partname).endswith("/footnotes.xml"):
            from lxml import etree

            wurzel = etree.fromstring(teil.blob, parser=etree.XMLParser(resolve_entities=False, no_network=True))
            for fn in wurzel.iter(_W + "footnote"):
                if fn.get(_W + "type") in (None, "normal"):
                    t = "".join(x.text or "" for x in fn.iter(_W + "t")).strip()
                    if t:
                        fussnoten.append(t)
    kommentare = []
    for teil in d.part.package.iter_parts():
        if str(teil.partname).endswith("/comments.xml"):
            from lxml import etree

            wurzel = etree.fromstring(teil.blob, parser=etree.XMLParser(resolve_entities=False, no_network=True))
            for c in wurzel.iter(_W + "comment"):
                t = " ".join("".join(x.text or "" for x in p.iter(_W + "t")) for p in c.iter(_W + "p")).strip()
                if t:
                    kommentare.append(f"{c.get(_W + 'author') or 'unbekannt'}: {t}")
    koerper = d.element.body
    aenderungen = sum(1 for _ in koerper.iter(_W + "ins", _W + "del"))
    return {"absaetze": [_absatztext(p) for p in d.paragraphs], "tabellen": [[["\n".join(_absatztext(p) for p in c.paragraphs) for c in z.cells] for z in t.rows] for t in d.tables],
            "kopfzeilen": kopf, "fusszeilen": fuss, "fussnoten": fussnoten, "kommentare": kommentare, "aenderungen": aenderungen}


def _ersetze_absatz(absatz, ersetzungen: dict[str, str]) -> dict[str, int]:
    """Alle Ersetzungen EINES Absatzes in einem Durchgang über den ursprünglichen Text (längster Treffer zuerst): ein neuer Text wird nie wieder ersetzt („2026-017“ → „2026-018“ und danach
    „6“ → „8“ ändert die Jahreszahl nicht). Über Laufgrenzen hinweg: der neue Text steht im ersten betroffenen Lauf (seine Formatierung bleibt), die übrigen Läufe verlieren nur den betroffenen Teil."""
    zaehler = {alt: 0 for alt in ersetzungen}
    laeufe = absatz.runs
    text = "".join(r.text for r in laeufe)
    muster = re.compile("|".join(re.escape(k) for k in sorted(ersetzungen, key=len, reverse=True)))
    for m in reversed(list(muster.finditer(text))):  # von hinten: die Stellen davor bleiben gültig
        i, ende, pos, erster = m.start(), m.end(), 0, True
        for r in laeufe:
            a, b = pos, pos + len(r.text)
            pos = b
            if b <= i or a >= ende:
                continue
            von, bis = max(i, a) - a, min(ende, b) - a
            r.text = r.text[:von] + (ersetzungen[m.group(0)] if erster else "") + r.text[bis:]
            erster = False
        zaehler[m.group(0)] += 1
    return zaehler


def _absaetze(d):
    yield from d.paragraphs
    for t in d.tables:
        for z in t.rows:
            for c in z.cells:
                yield from c.paragraphs
    for s in d.sections:
        for teil in (s.header, s.footer):
            yield from teil.paragraphs
            for t in teil.tables:
                for z in t.rows:
                    for c in z.cells:
                        yield from c.paragraphs


def aendere_docx(quelle: Path, ziel: Path, ersetzungen: dict[str, str]) -> dict[str, int]:
    """Ersetzt Text in Absätzen, Tabellen, Kopf- und Fußzeilen; alles andere bleibt. LookupError, wenn ein Text nirgends vorkommt (dann wird nichts geschrieben)."""
    from docx import Document

    _frei(quelle, ziel)
    d = Document(str(quelle))
    zaehler = {alt: 0 for alt in ersetzungen}
    gesehen: list = []  # die Elemente selbst, nicht ihre id(): ein verworfener Proxy gäbe seine Nummer an einen anderen Absatz weiter
    for p in _absaetze(d):
        if any(p._p is x for x in gesehen):  # verbundene Zellen liefern denselben Absatz mehrfach
            continue
        gesehen.append(p._p)
        for alt, n in _ersetze_absatz(p, ersetzungen).items():
            zaehler[alt] += n
    fehlt = [a for a, n in zaehler.items() if n == 0]
    if fehlt:
        in_aenderung = [a for a in fehlt if any(a in _absatztext(p) for p in _absaetze(d))]  # readable (lies_docx shows it) but inside a tracked change, where the runs of python-docx do not reach
        if in_aenderung:
            raise ValueError(f"{', '.join(repr(f) for f in in_aenderung)} steht in einer nachverfolgten Änderung und lässt sich so nicht ersetzen; bitte die Änderungen in Word annehmen oder ablehnen und die Datei neu hochladen")
        raise LookupError(f"Nicht gefunden: {', '.join(repr(f) for f in fehlt)}")
    d.save(str(ziel))
    return zaehler


# ---------------------------------------------------------------- Excel
_REF = re.compile(r"\b([A-Z]{1,3})(\d{1,7})\b")
_BEREICH = re.compile(r"\b([A-Z]{1,3})(\d{1,7}):([A-Z]{1,3})(\d{1,7})\b")


def lies_xlsx(pfad: Path) -> dict[str, dict[str, object]]:
    """Je Blatt die belegten Zellen: der Wert, bei einer Formel der Text der Formel (mit =)."""
    from openpyxl import load_workbook

    wb = load_workbook(str(pfad))
    return {ws.title: {c.coordinate: c.value for z in ws.iter_rows() for c in z if c.value is not None} for ws in wb.worksheets}


def aendere_xlsx(quelle: Path, ziel: Path, aenderungen: dict[tuple[str, str], object]) -> None:
    """Setzt Zellen (Blatt, Adresse) -> Wert oder Formel; alle anderen Zellen, Formeln und Zellformate bleiben. Die Datei rechnet beim Öffnen neu."""
    from openpyxl import load_workbook

    _frei(quelle, ziel)
    wb = load_workbook(str(quelle))
    for (blatt, adresse), wert in aenderungen.items():
        if blatt not in wb.sheetnames:
            raise LookupError(f"Blatt {blatt!r} gibt es nicht")
        wb[blatt][adresse].value = wert
    wb.calculation.fullCalcOnLoad = True
    wb.save(str(ziel))


def _bereich_liste(sp1: str, z1: str, sp2: str, z2: str) -> list[str]:
    from openpyxl.utils import column_index_from_string, get_column_letter

    c1, r1, c2, r2 = column_index_from_string(sp1), int(z1), column_index_from_string(sp2), int(z2)
    if (abs(c2 - c1) + 1) * (abs(r2 - r1) + 1) > 10000:
        raise ValueError("Bereich zu groß")
    return [f"{get_column_letter(c)}{r}" for r in range(min(r1, r2), max(r1, r2) + 1) for c in range(min(c1, c2), max(c1, c2) + 1)]


def _bereich(m: re.Match) -> str:
    return ", ".join(_bereich_liste(m.group(1), m.group(2), m.group(3), m.group(4)))


# a reference into another sheet: 'Preis Liste'!B2, Preise!B2, Preise!B2:B9 (a quote inside a quoted name is doubled)
_BLATTBEZUG = re.compile(r"(?:'((?:[^']|'')+)'|([^\W\d][\w.]*))!([A-Z]{1,3})(\d{1,7})(?::([A-Z]{1,3})(\d{1,7}))?")


def berechne_xlsx(pfad: Path) -> dict[tuple[str, str], Decimal]:
    """Die Werte aller Formelzellen, vom Programm gerechnet (Decimal): + - * /, Klammern, Zellbezüge im selben und in anderen Blättern (Preise!B2, 'Preis Liste'!B2:B9), SUM, ROUND, AVERAGE, MIN, MAX und COUNT (leere Zellen zählen in den letzten vier nicht). Eine Formel mit etwas anderem ergibt ValueError mit
    der Adresse; es wird nichts geraten. Das ist der Wert, den Excel beim Öffnen zeigen muss; die Datei selbst trägt keinen berechneten Wert."""
    from openpyxl import load_workbook

    wb = load_workbook(str(pfad))
    erg: dict[tuple[str, str], Decimal] = {}

    def wert(blatt: str, adresse: str, offen: tuple) -> Decimal:
        if (blatt, adresse) in erg:
            return erg[(blatt, adresse)]
        if (blatt, adresse) in offen:
            raise ValueError(f"Zirkelbezug bei {blatt}!{adresse}")
        v = wb[blatt][adresse].value
        if v is None:
            return _Leer(0)
        if isinstance(v, bool):
            raise ValueError(f"{blatt}!{adresse}: Wahrheitswert")
        if isinstance(v, (int, float, Decimal)):
            return Decimal(str(v))
        if isinstance(v, str) and v.startswith("="):
            erg[(blatt, adresse)] = formel(blatt, adresse, v[1:], offen + ((blatt, adresse),))
            return erg[(blatt, adresse)]
        raise ValueError(f"{blatt}!{adresse}: kein Zahlenwert ({v!r})")

    def formel(blatt: str, adresse: str, text: str, offen: tuple) -> Decimal:
        fremd: dict[str, tuple[str, str]] = {}

        def blattbezug(m: re.Match) -> str:
            name = (m.group(1) or m.group(2)).replace("''", "'")
            if name not in wb.sheetnames:
                raise ValueError(f"{blatt}!{adresse}: das Blatt „{name}“ gibt es nicht")
            adressen = _bereich_liste(m.group(3), m.group(4), m.group(5), m.group(6)) if m.group(5) else [m.group(3) + m.group(4)]
            marken = []
            for ad in adressen:
                marken.append(f"_q{len(fremd)}")
                fremd[marken[-1]] = (name, ad)
            return ", ".join(marken)

        text = _BLATTBEZUG.sub(blattbezug, text)  # before the blanks are taken out: a sheet name may hold some
        t = re.sub(r"(?i)\bsum\(", "_summe(", text.replace(" ", ""))
        t = re.sub(r"(?i)\bround\(", "_runde(", t)
        for excel, intern in (("average", "_mittel"), ("min", "_min"), ("max", "_max"), ("count", "_anzahl")):
            t = re.sub(rf"(?i)\b{excel}\(", intern + "(", t)
        if re.search(r"[A-Za-z]", re.sub(r"_summe|_runde|_mittel|_min|_max|_anzahl|_q\d+|\b[A-Z]{1,3}\d+\b", "", t)):  # vor dem Auflösen der Bezüge: eine nicht gerechnete Funktion wird genannt, ihre Bezüge werden nicht gelesen
            raise ValueError(f"{blatt}!{adresse}: Formel mit Funktion oder Name, den das Programm nicht rechnet ({text})")
        t = _BEREICH.sub(_bereich, t.replace(";", ","))
        namen: dict[str, Decimal] = {k: wert(b, ad, offen) for k, (b, ad) in fremd.items()}
        for m in set(_REF.findall(t)):
            adr = m[0] + m[1]
            namen["_" + adr] = wert(blatt, adr, offen)
        t = _REF.sub(lambda m: "_" + m.group(0), t)
        return T.rechne_direkt(t, namen, {"_runde": lambda *a: _runde(a), "_summe": lambda *a: sum(a, Decimal(0)), "_mittel": _mittelwert, "_min": _kleinster, "_max": _groesster, "_anzahl": _anzahl})

    for ws in wb.worksheets:
        for z in ws.iter_rows():
            for c in z:
                if isinstance(c.value, str) and c.value.startswith("="):
                    wert(ws.title, c.coordinate, ())
    return erg


class _Leer(Decimal):
    """An empty cell: it counts as zero in a sum or a product, like in Excel, but AVERAGE, MIN, MAX and COUNT pass it by (an empty cell is no value there)."""


def _ohne_leer(a: tuple) -> list[Decimal]:
    return [x for x in a if not isinstance(x, _Leer)]


def _mittelwert(*a: Decimal) -> Decimal:
    w = _ohne_leer(a)
    if not w:
        raise ValueError("Division durch null (AVERAGE ohne einen Zahlenwert)")
    return sum(w, Decimal(0)) / len(w)


def _kleinster(*a: Decimal) -> Decimal:
    w = _ohne_leer(a)
    return min(w) if w else Decimal(0)


def _groesster(*a: Decimal) -> Decimal:
    w = _ohne_leer(a)
    return max(w) if w else Decimal(0)


def _anzahl(*a: Decimal) -> Decimal:
    return Decimal(len(_ohne_leer(a)))


def _runde(a: tuple) -> Decimal:
    if len(a) not in (1, 2):
        raise ValueError("ROUND nimmt eine oder zwei Angaben")
    stellen = int(a[1]) if len(a) == 2 else 0
    return a[0].quantize(Decimal(1).scaleb(-stellen), ROUND_HALF_UP)


# ---------------------------------------------------------------- PDF
OCR_MAX_SEITEN = 20  # so many pages without a text layer are read per file; a 200-page scan costs minutes and memory, not the product
OCR_MAX_PIXEL = 16_000_000  # one rendered page at most (about A4 at 300 dpi is 8.7 million): the scale shrinks to stay under it
OCR_DPI = 200
OCR_ZEIT_S = 60  # per page; tesseract is stopped after that
OCR_MIN_ZEICHEN = 20  # fewer letters and digits than this: the page counts as an image page
OCR_SPRACHE = "deu"
OCR_HINWEIS = "per OCR gelesen (Prüfung empfohlen)"


def _ohne_textschicht(text: str) -> bool:
    return len(re.findall(r"\w", text or "")) < OCR_MIN_ZEICHEN


def _text_der_seiten(r) -> list[str]:
    return [(s.extract_text() or "") for s in r.pages]


def ocr_verfuegbar() -> bool:
    """Offline text recognition is set up: the page renderer (pypdfium2), the wrapper (pytesseract), the program tesseract and its German language data. Nothing is fetched at run time; a missing part means
    no OCR, never an error. Licences (LI-03): pypdfium2 Apache-2.0 or BSD-3-Clause, pytesseract and tesseract Apache-2.0, Pillow MIT-CMU; no PyMuPDF (AGPL), no Poppler (GPL), no OCRmyPDF (MPL)."""
    try:
        import pypdfium2  # noqa: F401
        import pytesseract
        from PIL import Image  # noqa: F401

        return OCR_SPRACHE in pytesseract.get_languages(config="")
    except Exception:  # noqa: BLE001 – a missing library or program is the answer "not available"
        return False


def _seite_als_bild(pfad: Path, nr: int, max_pixel: int = OCR_MAX_PIXEL):
    """Page `nr` (from 0) as a grey image at OCR_DPI, smaller when the page would exceed `max_pixel` (the size is known before the pixels are made)."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(pfad))
    try:
        seite = pdf[nr]
        breite, hoehe = seite.get_size()
        massstab = OCR_DPI / 72
        if breite * hoehe * massstab * massstab > max_pixel:
            massstab = (max_pixel / (breite * hoehe)) ** 0.5
        bild = seite.render(scale=massstab, grayscale=True).to_pil()
        seite.close()
        return bild
    finally:
        pdf.close()


def _erkenne_text(bild) -> str:
    """Tesseract as a local program (no socket); OMP threads limited so that it shares the machine with the model."""
    import os

    import pytesseract

    os.environ.setdefault("OMP_THREAD_LIMIT", "2")
    return pytesseract.image_to_string(bild, lang=OCR_SPRACHE, config="--psm 3", timeout=OCR_ZEIT_S)


_GEMERKT: dict[str, dict[tuple, dict]] = {}  # je angemeldetem Ordner (eine Sitzung des Dienstes) das Gelesene, nur im Arbeitsspeicher
_GEMERKT_LOCK = threading.Lock()


def merke_ordner(ordner: Path) -> None:
    """Ab jetzt wird, was aus PDF-Dateien dieses Ordners gelesen wurde, bis `vergiss_ordner` im Arbeitsspeicher behalten: die Texterkennung läuft einmal beim Hochladen, nicht noch einmal bei jeder Frage."""
    with _GEMERKT_LOCK:
        _GEMERKT.setdefault(str(ordner), {})


def vergiss_ordner(ordner: Path) -> None:
    with _GEMERKT_LOCK:
        _GEMERKT.pop(str(ordner), None)


def gemerkt(ordner: Path) -> int:
    """Wie viele gelesene Dateien dieses Ordners gerade behalten werden (Prüfung der Löschung)."""
    with _GEMERKT_LOCK:
        return len(_GEMERKT.get(str(ordner), {}))


def lies_pdf(pfad: Path, ocr: bool = True) -> dict:
    """`_lies_pdf`, für Dateien eines angemeldeten Ordners nur einmal je Stand der Datei (Größe und Änderungszeit)."""
    pfad = Path(pfad)
    ordner = str(pfad.parent)
    with _GEMERKT_LOCK:
        angemeldet = ordner in _GEMERKT
    if not angemeldet:
        return _lies_pdf(pfad, ocr)
    st = pfad.stat()
    stand = (pfad.name, st.st_size, st.st_mtime_ns, ocr)
    with _GEMERKT_LOCK:
        da = _GEMERKT.get(ordner, {}).get(stand)
    if da is None:
        da = _lies_pdf(pfad, ocr)
        with _GEMERKT_LOCK:
            if ordner in _GEMERKT:  # das Gespräch kann inzwischen beendet sein: dann bleibt nichts
                _GEMERKT[ordner][stand] = da
    return copy.deepcopy(da)


def _lies_pdf(pfad: Path, ocr: bool = True) -> dict:
    """Text and form fields of a PDF. A page without a text layer (a scan) is read by OCR when it is set up: only such pages, at most OCR_MAX_SEITEN per file, each with the note that it was read by OCR.
    `seiten` holds one text per page (empty where nothing could be read), `ocr_seiten` the pages (from 1) read by OCR, `hinweise` the notes for the person."""
    from pypdf import PdfReader

    r = PdfReader(str(pfad))
    felder = {k: (v.get("/V") if isinstance(v, dict) else None) for k, v in (r.get_fields() or {}).items()}
    seiten = _text_der_seiten(r)
    bildseiten = [i for i, t in enumerate(seiten) if _ohne_textschicht(t)] if ocr else []
    gelesen: list[int] = []
    hinweise: list[str] = []
    if bildseiten:
        if not ocr_verfuegbar():
            hinweise.append(f"{len(bildseiten)} Seite(n) ohne Textschicht (vermutlich gescannt): die Texterkennung ist nicht eingerichtet, die Seite(n) blieben ungelesen.")
        else:
            fehler = []
            for i in bildseiten[:OCR_MAX_SEITEN]:
                try:
                    text = _erkenne_text(_seite_als_bild(pfad, i, OCR_MAX_PIXEL)).strip()
                except Exception:  # noqa: BLE001 – a page that cannot be read costs this page, never the file
                    fehler.append(i + 1)
                    continue
                if text:
                    seiten[i], gelesen = (seiten[i].strip() + "\n" + text).strip(), [*gelesen, i + 1]  # a few letters of a text layer stay (a page number), the recognised text comes after them
                else:
                    fehler.append(i + 1)
            if gelesen:
                hinweise.append(f"Seite {', '.join(map(str, gelesen))}: {OCR_HINWEIS}")
            if fehler:
                hinweise.append(f"Seite {', '.join(map(str, fehler))} konnte nicht gelesen werden (kein Text erkannt).")
            if len(bildseiten) > OCR_MAX_SEITEN:
                hinweise.append(f"Texterkennung nur die ersten {OCR_MAX_SEITEN} Seiten ohne Textschicht; {len(bildseiten) - OCR_MAX_SEITEN} weitere blieben ungelesen.")
    return {"seiten": seiten, "felder": felder, "ocr_seiten": gelesen, "hinweise": hinweise}


EINGEBETTET_MAX = 2_000_000


def eingebettete_rechnung(pfad: Path):
    """Ein PDF, das den XML-Teil seiner Rechnung trägt (ZUGFeRD, Factur-X, XRechnung als PDF/A-3): die erste eingebettete XML-Datei, die sich als E-Rechnung lesen lässt, sonst None. Zu große Anhänge,
    Anhänge mit DOCTYPE oder ENTITY und alles, was keine E-Rechnung ist, werden nicht gelesen; ein beschädigter Namensbaum kostet nie den Text der Seiten."""
    from pypdf import PdfReader

    from . import einvoice

    try:
        anhaenge = dict(PdfReader(str(pfad)).attachments)
    except Exception:  # noqa: BLE001 – a damaged name tree is no reason to lose the pages
        return None
    for name, blobs in anhaenge.items():
        if not str(name).lower().endswith(".xml") or not blobs:
            continue
        blob = blobs[0]
        if not isinstance(blob, (bytes, bytearray)) or len(blob) > EINGEBETTET_MAX:
            continue
        try:
            return einvoice.parse(bytes(blob))
        except einvoice.EInvoiceError:
            continue
    return None


def aendere_pdf(quelle: Path, ziel: Path, felder: dict[str, str] | None = None, entferne_seiten: tuple[int, ...] = (), stempel: str = "") -> None:
    """Füllt Formularfelder, entfernt Seiten (1-basiert), setzt einen Stempeltext oben rechts auf jede Seite; die übrigen Seiten und ihr Text bleiben unverändert."""
    from pypdf import PdfReader, PdfWriter

    _frei(quelle, ziel)
    r = PdfReader(str(quelle))
    if felder:
        vorhanden = set((r.get_fields() or {}))
        if (fehlt := [f for f in felder if f not in vorhanden]):
            raise LookupError(f"Formularfeld nicht gefunden: {', '.join(fehlt)}")
    for s in entferne_seiten:
        if not 1 <= s <= len(r.pages):
            raise LookupError(f"Seite {s} gibt es nicht")
    w = PdfWriter(clone_from=r)
    if felder:
        for seite in w.pages:
            w.update_page_form_field_values(seite, felder, auto_regenerate=False)
    if stempel:
        from reportlab.pdfgen import canvas

        for seite in w.pages:
            breite, hoehe = float(seite.mediabox.width), float(seite.mediabox.height)
            puffer = io.BytesIO()
            c = canvas.Canvas(puffer, pagesize=(breite, hoehe))
            c.setFont("Helvetica", 9)
            c.drawRightString(breite - 36, hoehe - 24, stempel)
            c.save()
            from pypdf import PdfReader as _R

            seite.merge_page(_R(io.BytesIO(puffer.getvalue())).pages[0])
    for s in sorted(set(entferne_seiten), reverse=True):
        del w.pages[s - 1]
    with open(ziel, "wb") as f:
        w.write(f)


# ---------------------------------------------------------------- E-Rechnung (CII, EN 16931)
@dataclass(frozen=True)
class Partei:
    name: str
    strasse: str
    plz: str
    ort: str
    land: str  # DE, AT, CH
    ust_id: str = ""


@dataclass(frozen=True)
class Rechnung:
    nummer: str
    datum: date
    waehrung: str
    verkaeufer: Partei
    kaeufer: Partei
    positionen: list[Position] = field(default_factory=list)
    iban: str = ""

    def summen(self) -> dict[str, G.Wert]:
        return summen(self.positionen, self.waehrung, f"Rechnung {self.nummer}")


PROFIL_EN16931 = "urn:cen.eu:en16931:2017"
_CII = {"rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100", "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100", "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100"}


def baue_rechnung(r: Rechnung) -> bytes:
    """Die Rechnung als CII-XML (EN 16931) mit drafthorse; Summen aus summen(), nicht aus der Bibliothek."""
    from drafthorse.models.accounting import ApplicableTradeTax
    from drafthorse.models.document import Document
    from drafthorse.models.party import TaxRegistration
    from drafthorse.models.payment import PaymentMeans
    from drafthorse.models.tradelines import LineItem

    if not r.positionen:
        raise ValueError("Eine Rechnung braucht mindestens eine Position")
    d = Document()
    d.context.guideline_parameter.id = PROFIL_EN16931
    d.header.id = r.nummer
    d.header.type_code = "380"
    d.header.issue_date_time = r.datum
    for rolle, p in ((d.trade.agreement.seller, r.verkaeufer), (d.trade.agreement.buyer, r.kaeufer)):
        rolle.name = p.name
        rolle.address.line_one = p.strasse
        rolle.address.postcode = p.plz
        rolle.address.city_name = p.ort
        rolle.address.country_id = p.land
    for rolle, p in ((d.trade.agreement.seller, r.verkaeufer), (d.trade.agreement.buyer, r.kaeufer)):
        if p.ust_id:
            reg = TaxRegistration()
            reg.id = ("VA", p.ust_id)
            rolle.tax_registrations.add(reg)
    d.trade.settlement.currency_code = r.waehrung
    if r.iban:
        zahlung = PaymentMeans()
        zahlung.type_code = "58"
        zahlung.payee_account.iban = r.iban
        d.trade.settlement.payment_means.add(zahlung)
    for i, p in enumerate(r.positionen, 1):
        li = LineItem()
        li.document.line_id = str(i)
        li.product.name = p.bezeichnung
        li.agreement.net.amount = p.einzelpreis
        li.agreement.net.basis_quantity = (Decimal("1.0000"), "C62")
        li.delivery.billed_quantity = (p.menge, "C62")
        li.settlement.trade_tax.type_code = "VAT"
        li.settlement.trade_tax.category_code = "S"
        li.settlement.trade_tax.rate_applicable_percent = p.satz
        li.settlement.monetary_summation.total_amount = p.netto
        d.trade.items.add(li)
    je_satz: dict[Decimal, Decimal] = {}
    for p in r.positionen:
        je_satz[p.satz] = je_satz.get(p.satz, Decimal(0)) + p.netto
    for satz, basis in je_satz.items():
        t = ApplicableTradeTax()
        t.calculated_amount = cent(basis * satz / 100)
        t.basis_amount = basis
        t.type_code = "VAT"
        t.category_code = "S"
        t.rate_applicable_percent = satz
        d.trade.settlement.trade_tax.add(t)
    s = r.summen()
    ms = d.trade.settlement.monetary_summation
    ms.line_total = s["gesamt_netto"].betrag
    ms.charge_total = Decimal("0.00")
    ms.allowance_total = Decimal("0.00")
    ms.tax_basis_total = (s["gesamt_netto"].betrag, r.waehrung)
    ms.tax_total = (s["steuer"].betrag, r.waehrung)
    ms.grand_total = s["gesamt_brutto"].betrag
    ms.due_amount = s["gesamt_brutto"].betrag
    return d.serialize(schema="FACTUR-X_EN16931")


def _ns(t: str) -> str:
    p, n = t.split(":")
    return f"{{{_CII[p]}}}{n}"


def lies_rechnung(xml: bytes) -> Rechnung:
    """Liest CII-XML in eine Rechnung (die Positionen mit Menge, Einzelpreis und Satz); ein Dokument, das keine CII-Rechnung ist, ergibt ValueError. Sicher gegen DOCTYPE/ENTITY wie einvoice.parse."""
    from . import einvoice

    einvoice.parse(xml)  # lehnt DOCTYPE/ENTITY und Nicht-Rechnungen ab, bevor etwas anderes liest
    from lxml import etree

    root = etree.fromstring(xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))

    def t(knoten, pfad: str) -> str:
        e = knoten.find(pfad, _CII)
        return (e.text or "").strip() if e is not None and e.text else ""

    def partei(pfad: str) -> Partei:
        k = root.find(f".//ram:{pfad}", _CII)
        ust = next((x.text.strip() for x in k.findall(".//ram:SpecifiedTaxRegistration/ram:ID", _CII) if x.get("schemeID") == "VA" and x.text), "")
        return Partei(t(k, "ram:Name"), t(k, "ram:PostalTradeAddress/ram:LineOne"), t(k, "ram:PostalTradeAddress/ram:PostcodeCode"), t(k, "ram:PostalTradeAddress/ram:CityName"),
                      t(k, "ram:PostalTradeAddress/ram:CountryID"), ust)

    pos = [Position(t(li, "ram:SpecifiedTradeProduct/ram:Name"), Decimal(t(li, "ram:SpecifiedLineTradeDelivery/ram:BilledQuantity")), Decimal(t(li, "ram:SpecifiedLineTradeAgreement/ram:NetPriceProductTradePrice/ram:ChargeAmount")),
                    Decimal(t(li, "ram:SpecifiedLineTradeSettlement/ram:ApplicableTradeTax/ram:RateApplicablePercent"))) for li in root.findall(".//ram:IncludedSupplyChainTradeLineItem", _CII)]
    d = t(root, ".//ram:IssueDateTime/udt:DateTimeString")
    return Rechnung(t(root, ".//rsm:ExchangedDocument/ram:ID") if root.find(".//rsm:ExchangedDocument", _CII) is not None else "", date(int(d[:4]), int(d[4:6]), int(d[6:8])),
                    t(root, ".//ram:InvoiceCurrencyCode"), partei("SellerTradeParty"), partei("BuyerTradeParty"), pos, t(root, ".//ram:PayeePartyCreditorFinancialAccount/ram:IBANID"))


def aendere_rechnung(xml: bytes, position: int, *, menge: Decimal | None = None, einzelpreis: Decimal | None = None, satz: Decimal | None = None) -> bytes:
    """Ändert EINE Position (1-basiert) einer vorhandenen E-Rechnung; alle anderen Positionen, Parteien, Nummer und Datum bleiben, die Summen sind neu gerechnet und stimmen mit den Zeilen überein."""
    r = lies_rechnung(xml)
    if not 1 <= position <= len(r.positionen):
        raise LookupError(f"Position {position} gibt es nicht")
    p = r.positionen[position - 1]
    neu = replace(p, menge=p.menge if menge is None else menge, einzelpreis=p.einzelpreis if einzelpreis is None else einzelpreis, satz=p.satz if satz is None else satz)
    return baue_rechnung(replace(r, positionen=[*r.positionen[:position - 1], neu, *r.positionen[position:]]))
