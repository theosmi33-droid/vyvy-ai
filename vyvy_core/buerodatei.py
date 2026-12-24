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
import posixpath
import re
import threading
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import geschuetzt as G
from . import tabellenlage
from . import tools as T
from . import verify as V

CENT = Decimal("0.01")


def cent(x: Decimal) -> Decimal:
    return x.quantize(CENT, ROUND_HALF_UP)


_ZEICHEN_IN_ZAHLEN = (  # Schreibweisen desselben Betrags: 1’000.00, 1´000.00, 1 000,00 mit schmalem Leerzeichen, − als Minuszeichen
    (re.compile(r"(?<=\d)[\u2018\u2019\u00b4\u0060\u2032\u02bc](?=\d{3})"), "'"),
    (re.compile(r"(?<=\d)[\u00a0\u202f\u2009\u2007](?=\d{3}(?!\d))"), " "),
    (re.compile(r"\u2212(?=\s?\d)"), "-"))


def einheitlich(text: str) -> str:
    """Der Text mit einheitlichen Tausender- und Minuszeichen in Zahlen. Ein fremder Apostroph trennte sonst die Zahl: Aus 1’000.00 wurde 000.00, also null Franken."""
    for muster, ersatz in _ZEICHEN_IN_ZAHLEN:
        text = muster.sub(ersatz, text)
    return text


def lies_zahl(text: str) -> Decimal | None:
    """`tools.parse_amount`, nur dass der Punkt in „0.500“ und „.5“ das Dezimalzeichen ist: Eine Tausendergruppe beginnt nie mit null."""
    if isinstance(text, (int, float, Decimal)) and not isinstance(text, bool):
        return Decimal(str(text))
    s = str(text).strip()
    return Decimal(s) if re.fullmatch(r"[-+]?0?\.\d+", s) else T.parse_amount(s)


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
    je: Decimal = Decimal(1)  # Preisbasis: 12,50 je 100 Stück

    @property
    def netto(self) -> Decimal:
        return cent(self.menge * self.einzelpreis / self.je)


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


_TEXTFELD = _W + "txbxContent"


def _laufende_elemente(e):
    """The elements of a paragraph in document order; the fallback of a compatibility block (Word writes a text box twice, as DrawingML and as VML) is skipped so that its text is read once, and so is text that
    was moved away (it stands where it was moved to). A paragraph inside a text box comes twice, at its start and at its end: both are line breaks."""
    for c in e:
        if c.tag in (_MC_FALLBACK, _W + "moveFrom"):
            continue
        yield c
        yield from _laufende_elemente(c)
        if c.tag == _TEXTFELD:
            yield c


def _absatztext(p, sicht: _Sicht | None = None) -> str:
    """The text of a paragraph as the person sees it in Word with all changes accepted: text inserted by a tracked change is in (python-docx leaves it out), deleted text is not; tab and line break as in
    python-docx; the text of a text box that sits in the paragraph is part of it."""
    teile = []
    for e in _laufende_elemente(p._p):
        if e.tag == _W + "t":
            teile.append((e.text or "", e))
        elif e.tag in (_W + "tab", _W + "ptab"):
            teile.append(("\t", e))
        elif e.tag == _W + "noBreakHyphen":  # „-1.190,00“: Ohne ihn stünde aus einer Gutschrift eine Forderung da
            teile.append(("-", e))
        elif e.tag in (_W + "br", _W + "cr") or (e.tag in (_W + "p", _TEXTFELD) and teile and teile[-1][0] != "\n"):
            teile.append(("\n", e))
    return sicht.text(p._p, teile) if sicht else "".join(t for t, _ in teile)


# Was Word beim Öffnen nicht zeigt: ausgeblendete Schrift und weiße Schrift ohne Farbe dahinter, am Textlauf selbst oder über Absatz- und Zeichenvorlage.
AUSGEBLENDET, WEISS = "ausgeblendete Schrift", "weiße Schrift"
_WEISSER_WERT = re.compile(r"(?i)(?:F[A-F]){3}")
_EIGENSCHAFTEN = {_W + "p": "pPr", _W + "tc": "tcPr", _W + "tbl": "tblPr"}
_ANKER = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}anchor"
_SATZ = re.compile(r"\S.*?(?:(?<=[.!?])(?=\s)|$)", re.M)  # dieselben Grenzen wie in verify.neutralise


def _erstes(knoten, *pfad: str):
    for name in pfad:
        if knoten is not None:
            knoten = knoten.find(_W + name)
    return knoten


def _ausgeblendet(rpr) -> bool | None:
    schalter = _erstes(rpr, "vanish")
    return None if schalter is None else schalter.get(_W + "val") not in ("0", "false", "off")


def _weiss(rpr) -> bool | None:
    farbe = _erstes(rpr, "color")
    return None if farbe is None else _WEISSER_WERT.fullmatch(farbe.get(_W + "val") or "") is not None


def _schattiert(knoten, *pfad: str) -> bool:
    """Eine Schattierung (w:shd), vor der weiße Schrift zu lesen ist."""
    if (shd := _erstes(knoten, *pfad, "shd")) is None:
        return False
    fuellung = shd.get(_W + "fill") or "auto"
    return shd.get(_W + "val") not in (None, "clear", "nil") or not (fuellung == "auto" or _WEISSER_WERT.fullmatch(fuellung))


class _Sicht:
    """Findet den Text eines Word-Dokuments, der nicht zu sehen ist. `fuer` prüft je Teil (Text, Kopfzeile, …) zuerst, ob es dort überhaupt etwas geben kann; das trifft auf fast keine Datei zu, und nur dann wird
    jeder Lauf angesehen."""

    def __init__(self, vorlagen, kennzeichnen: bool):
        self.kennzeichnen = kennzeichnen
        self.funde: dict = {}  # Absatz (das Element selbst: verbundene Zellen liefern ihn mehrfach) -> seine Stellen
        self.bunt: dict = {}  # Wurzel eines Teils -> dort liegt hinter allem Text eine Farbe oder ein Bild
        self.vorlagen = {v.get(_W + "styleId"): v for v in vorlagen.iterchildren(_W + "style")}
        self.gelesen: dict = {}
        self.standard = {v.get(_W + "type"): k for k, v in self.vorlagen.items() if v.get(_W + "default") in ("1", "true", "on")}
        self.grund = _erstes(vorlagen, "docDefaults", "rPrDefault", "rPr")
        eigene = any((v := next(e.iterancestors(_W + "style"), None)) is not None and v.get(_W + "type") != "table" for e in self._stellen(vorlagen))
        self.auffaellig = {k for k in self.vorlagen if any(self._vorlage(k)[:2])} if eigene else set()
        self.immer = bool(_ausgeblendet(self.grund) or _weiss(self.grund) or self.auffaellig & {self.standard.get("paragraph"), self.standard.get("character")})

    @staticmethod
    def _stellen(wurzel):
        return (e for e in wurzel.iter(_W + "vanish", _W + "color") if e.tag == _W + "vanish" or _WEISSER_WERT.fullmatch(e.get(_W + "val") or ""))

    def _kette(self, name: str | None) -> list:
        """Die Vorlage und die, auf denen sie beruht."""
        kette: list = []
        while (v := self.vorlagen.get(name)) is not None and v not in kette:
            kette.append(v)
            basis = _erstes(v, "basedOn")
            name = basis.get(_W + "val") if basis is not None else None
        return kette

    def _vorlage(self, name: str | None) -> tuple[bool | None, bool | None, bool]:
        """Ausgeblendet, weiß (None: die Vorlage sagt dazu nichts), mit Farbe dahinter."""
        if name not in self.gelesen:
            kette = self._kette(name)
            schrift = [_erstes(v, "rPr") for v in kette]
            self.gelesen[name] = (*(next((w for r in schrift if (w := lies(r)) is not None), None) for lies in (_ausgeblendet, _weiss)), any(_schattiert(r) for r in schrift) or any(_schattiert(v, "pPr") for v in kette))
        return self.gelesen[name]

    def fuer(self, wurzel) -> _Sicht | None:
        ja = self.immer or next(self._stellen(wurzel), None) is not None or (self.auffaellig and any(e.get(_W + "val") in self.auffaellig for e in wurzel.iter(_W + "pStyle", _W + "rStyle")))
        return self if ja else None

    def _warum(self, lauf) -> str:
        """Warum dieser Lauf nicht zu sehen ist; leer, wenn er es ist."""
        rpr, ppr = _erstes(lauf, "rPr"), _erstes(next(lauf.iterancestors(_W + "p"), None), "pPr")
        zeichen, absatz = (self._vorlage(e.get(_W + "val") if (e := _erstes(k, name)) is not None else self.standard.get(art)) for k, name, art in ((rpr, "rStyle", "character"), (ppr, "pStyle", "paragraph")))
        aus = _ausgeblendet(rpr)
        if aus is None:  # setzen Absatz- und Zeichenvorlage den Schalter beide, hebt er sich auf (ISO/IEC 29500-1, 17.7.3)
            aus = _ausgeblendet(self.grund) or bool(zeichen[0]) != bool(absatz[0])
        if aus:
            return AUSGEBLENDET
        if not next((w for w in (_weiss(rpr), zeichen[1], absatz[1], _weiss(self.grund)) if w is not None), False):
            return ""
        marker = _erstes(rpr, "highlight")
        davor = zeichen[2] or absatz[2] or _schattiert(rpr) or (marker is not None and marker.get(_W + "val") not in ("none", "white")) or self._farbe_dahinter(lauf)
        return "" if davor else WEISS

    def _farbe_dahinter(self, lauf) -> bool:
        """Absatz, Zelle oder Tabelle mit Farbe, ein Textfeld (seine Füllung steht in der Zeichnung), ein Bild hinter dem Text oder eine Seitenfarbe. Im Zweifel ist die Schrift zu sehen: eine weiße Überschrift auf
        dunklem Grund ist üblich, und ein falscher Hinweis ist schlimmer als ein fehlender."""
        for e in lauf.iterancestors():
            if e.tag == _W + "txbxContent" or (e.tag in _EIGENSCHAFTEN and _schattiert(e, _EIGENSCHAFTEN[e.tag])):
                return True
            if e.tag == _W + "tbl" and (vorlage := _erstes(e, "tblPr", "tblStyle")) is not None and any(_schattiert(s.getparent()) for v in self._kette(vorlage.get(_W + "val")) for s in v.iter(_W + "shd")):
                return True
        wurzel = lauf.getroottree().getroot()
        if wurzel not in self.bunt:
            seite = _erstes(wurzel, "background")
            self.bunt[wurzel] = (seite is not None and not _WEISSER_WERT.fullmatch(seite.get(_W + "color") or "FFFFFF")) or any(a.get("behindDoc") in ("1", "true") for a in wurzel.iter(_ANKER))
        return self.bunt[wurzel]

    def text(self, absatz, teile: list[tuple[str, object]]) -> str:
        """Der Text aus `teile` (Text und sein Element); mit `kennzeichnen` ist jede Stelle markiert, die nicht zu sehen ist."""
        roh = "".join(t for t, _ in teile)
        stellen: list[list] = []  # [Anfang, Ende, Grund]
        pos, warum, letzter = 0, "", None
        for t, e in teile:
            if t.strip() and (lauf := e.getparent()) is not letzter:  # Leerraum gehört zu dem, was davor steht: er trennt keine Stelle in zwei
                letzter, warum = lauf, self._warum(lauf)
            if warum and stellen and stellen[-1][1:] == [pos, warum]:
                stellen[-1][1] += len(t)
            elif warum:
                stellen.append([pos, pos + len(t), warum])
            pos += len(t)
        if not stellen:
            return roh
        for s in stellen:
            s[:2] = s[0] + len(roh[s[0]:s[1]]) - len(roh[s[0]:s[1]].lstrip()), s[0] + len(roh[s[0]:s[1]].rstrip())
        self.funde[absatz] = [{"art": warum, "text": roh[a:b]} for a, b, warum in stellen]
        if not self.kennzeichnen:
            return roh
        marken = []  # (Anfang, Ende, davor, dahinter)
        if V.angesprochen(roh):  # der Kern nimmt Sätze an ein KI-Programm heraus (verify.neutralise); die Marke steht deshalb vor dem ganzen Satz und ändert seinen Wortlaut nicht
            for satz in _SATZ.finditer(roh):
                n = sum(len(roh[max(a, satz.start()):min(b, satz.end())]) for a, b, _ in stellen)
                if n:
                    marken.append((satz.start(), satz.end(), "[nicht sichtbar] " if n >= len(satz.group().rstrip()) else "[teilweise nicht sichtbar] ", ""))
        else:
            marken = [(a, b, "[nicht sichtbar: ", "]") for a, b, _ in stellen]
        for a, b, davor, dahinter in reversed(marken):
            roh = roh[:a] + davor + roh[a:b] + dahinter + roh[b:]
        return roh


def _zeilen(absaetze, sicht: _Sicht | None = None) -> list[str]:
    return [t for t in (_absatztext(p, sicht).strip() for p in absaetze) if t]


def _ausgepackt(wurzel) -> None:
    """Inhaltssteuerelemente und eigene XML-Klammern (w:sdt, w:customXml) weichen im Speicher ihrem Inhalt: python-docx übergeht sonst ganze Absätze und Tabellenzeilen darin, auch den Rechnungsbetrag einer Vorlage."""
    for huelle in list(wurzel.iter(_W + "sdt", _W + "customXml")):
        eltern = huelle.getparent()
        inhalt = huelle.find(_W + "sdtContent") if huelle.tag == _W + "sdt" else huelle
        if eltern is None:
            continue
        stelle = eltern.index(huelle)
        for i, kind in enumerate(k for k in list(inhalt if inhalt is not None else ()) if k.tag != _W + "customXmlPr"):
            eltern.insert(stelle + i, kind)
        eltern.remove(huelle)


def _tabellenzeilen(t, sicht) -> list[str]:
    return [z for r in t.rows if (z := " | ".join(_zellentext(c, sicht) for c in r.cells).strip(" |"))]


def _zellentext(c, sicht) -> str:
    """Der Text einer Zelle mit dem ihrer inneren Tabellen."""
    return "\n".join([*(_absatztext(p, sicht) for p in c.paragraphs), *(z for t in c.tables for z in _tabellenzeilen(t, sicht))]).strip("\n")


def lies_docx(pfad: Path, kennzeichnen: bool = False) -> dict:
    """Absätze und Tabellen wie bisher; dazu Kopf- und Fußzeilen, Fußnoten (stehen oft Preis, Datum oder Vertragsnummer), Kommentare und die Zahl der nachverfolgten Änderungen, die im Text stecken. `verborgen`
    nennt die Stellen, die Word beim Öffnen nicht zeigt; mit `kennzeichnen` steht das auch im Text an der Stelle."""
    from docx import Document

    d = Document(str(pfad))
    _ausgepackt(d.element.body)
    sicht = _Sicht(d.styles.element, kennzeichnen)
    kopf, fuss = [], []
    gerade = d.settings.odd_and_even_pages_header_footer
    for s in d.sections:
        erste = s.different_first_page_header_footer
        for ziel, teile in ((kopf, (s.header, *((s.first_page_header,) if erste else ()), *((s.even_page_header,) if gerade else ()))), (fuss, (s.footer, *((s.first_page_footer,) if erste else ()), *((s.even_page_footer,) if gerade else ())))):
            for teil in teile:
                if teil is not teile[0] and teil.is_linked_to_previous:
                    continue
                _ausgepackt(teil._element)
                dort = sicht.fuer(teil._element)
                zeilen = [*_zeilen(teil.paragraphs, dort), *(z for t in teil.tables for z in _tabellenzeilen(t, dort))]
                ziel += [z for z in zeilen if z not in ziel]
    fussnoten = []
    for teil in d.part.package.iter_parts():
        if str(teil.partname).endswith("/footnotes.xml"):
            from lxml import etree

            wurzel = etree.fromstring(teil.blob, parser=etree.XMLParser(resolve_entities=False, no_network=True))
            in_noten = sicht.fuer(wurzel)
            for fn in wurzel.iter(_W + "footnote"):
                if fn.get(_W + "type") in (None, "normal"):
                    teile = [(x.text or "", x) for x in fn.iter(_W + "t")]
                    t = (in_noten.text(fn, teile) if in_noten else "".join(x for x, _ in teile)).strip()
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
    im_text = sicht.fuer(koerper)
    return {"absaetze": [_absatztext(p, im_text) for p in d.paragraphs], "tabellen": [[[_zellentext(c, im_text) for c in z.cells] for z in t.rows] for t in d.tables],
            "kopfzeilen": kopf, "fusszeilen": fuss, "fussnoten": fussnoten, "kommentare": kommentare, "aenderungen": aenderungen, "verborgen": [f for stelle in sicht.funde.values() for f in stelle]}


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


class Mappe(dict):
    """Je Blatt die belegten Zellen; `verborgen` nennt je Blatt, was Excel davon nicht zeigt (nur Blätter, bei denen es etwas zu nennen gibt)."""

    verborgen: dict[str, str] = {}


def lies_xlsx(pfad: Path) -> Mappe:
    """Je Blatt die belegten Zellen: der Wert, bei einer Formel der Text der Formel (mit =)."""
    from openpyxl import load_workbook

    wb = load_workbook(str(pfad))
    m, belegt = Mappe(), {}
    for ws in wb.worksheets:
        zellen = [c for z in ws.iter_rows() for c in z if c.value is not None]
        m[ws.title], belegt[ws.title] = {c.coordinate: c.value for c in zellen}, [(c.row, c.column) for c in zellen]
    m.verborgen = verborgen_xlsx(pfad, belegt)
    return m


def ergebnisse_xlsx(pfad: Path) -> dict[tuple[str, str], tuple[object, str]]:
    """(Blatt, Adresse) → (Wert, Zahlenformat) wie Excel ihn zeigt: bei einer Formel das gespeicherte Ergebnis, sonst das vom Programm gerechnete; fehlt beides, fehlt die Zelle."""
    from openpyxl import load_workbook

    wb = load_workbook(str(pfad), data_only=True)
    aus = {(ws.title, c.coordinate): (c.value, c.number_format or "") for ws in wb.worksheets for z in ws.iter_rows() for c in z if c.value is not None}
    try:
        for ort, wert in berechne_xlsx(pfad).items():
            aus.setdefault(ort, (wert, ""))
    except Exception:  # noqa: BLE001 – eine Formel, die das Programm nicht rechnet: dann steht dort die Formel
        pass
    return aus


_VERBORGENE_ZEILE = re.compile(rb"""<(?:\w+:)?(row|col)\s([^<>]*\bhidden\s*=\s*["'](?:1|true)["'][^<>]*)""")
_GRENZE = re.compile(rb"""(?<!\S)(r|min|max)\s*=\s*["'](\d{1,7})["']""")
BLATT_WEG = "ausgeblendetes Blatt"
MAX_SPANNEN = 5


def _spannen(nummern: set[int], einzahl: str, mehrzahl: str, name=str) -> str:
    """„Zeile 5“, „Zeilen 3, 5 bis 7“; bei vielen einzelnen Stücken (ein Filter) nur die Zahl."""
    n = sorted(nummern)
    anfaenge = [x for x in n if x - 1 not in nummern]
    if len(anfaenge) > MAX_SPANNEN:
        return f"{len(n)} {mehrzahl} ab {einzahl} {name(n[0])}"
    enden = [x for x in n if x + 1 not in nummern]
    return f"{einzahl if len(n) == 1 else mehrzahl} " + ", ".join(name(a) if a == b else f"{name(a)} bis {name(b)}" for a, b in zip(anfaenge, enden))


def verborgen_xlsx(pfad: Path, belegt: dict[str, Iterable[tuple[int, int]]]) -> dict[str, str]:
    """Je Blatt, was von den belegten Zellen (Zeile, Spalte) nicht zu sehen ist: das ganze Blatt oder einzelne Zeilen und Spalten. Gelesen wird das XML selbst, Block für Block: openpyxl nennt Zeilen und Spalten nur
    beim vollständigen Laden der Mappe, und das kostet bei der Faktenkarte ein Vielfaches."""
    from lxml import etree
    from openpyxl.utils import get_column_letter

    aus: dict[str, str] = {}
    sicher = etree.XMLParser(resolve_entities=False, no_network=True)
    with zipfile.ZipFile(pfad) as z:
        teile = set(z.namelist())
        if not {"xl/workbook.xml", "xl/_rels/workbook.xml.rels"} <= teile:
            return aus
        ziele = {e.get("Id"): posixpath.normpath(posixpath.join("/xl", e.get("Target", ""))).lstrip("/") for e in etree.fromstring(z.read("xl/_rels/workbook.xml.rels"), sicher)}
        for blatt in etree.fromstring(z.read("xl/workbook.xml"), sicher).iter("{*}sheet"):
            name, zellen = blatt.get("name"), belegt.get(blatt.get("name"))
            if not zellen:
                continue
            if blatt.get("state", "visible") != "visible":
                aus[name] = BLATT_WEG
                continue
            if (teil := next((ziele.get(v) for k, v in blatt.attrib.items() if k.endswith("}id")), None)) not in teile:
                continue
            zeilen, spalten, rest = set(), [], b""
            with z.open(teil) as f:
                while block := f.read(1 << 20):
                    block = rest + block
                    schnitt = max(block.rfind(b"<"), 0)  # ein Element, das über das Ende reicht, gehört zum nächsten Block
                    rest = block[schnitt:]
                    for art, angaben in _VERBORGENE_ZEILE.findall(block, 0, schnitt) if b"hidden" in block else ():
                        g = {k: int(v) for k, v in _GRENZE.findall(angaben)}
                        if art == b"row" and b"r" in g:
                            zeilen.add(g[b"r"])
                        elif art == b"col" and b"min" in g:
                            spalten.append((g[b"min"], g.get(b"max", g[b"min"])))
            if not zeilen and not spalten:
                continue
            zeilen &= {r for r, _ in zellen}
            weg = {c for c in {c for _, c in zellen} if any(a <= c <= b for a, b in spalten)}
            if zeilen or weg:
                aus[name] = "ausgeblendet: " + ", ".join([*([_spannen(zeilen, "Zeile", "Zeilen")] if zeilen else []), *([_spannen(weg, "Spalte", "Spalten", get_column_letter)] if weg else [])])
    return aus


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
    return [tabellenlage.seite(s.extract_text() or "", s) for s in r.pages]


SCAN_ZEICHEN, SCAN_PIXEL, SCAN_ANTEIL = 200, 1_000_000, 0.5  # ein Stempel oder eine Faxzeile über einem Bild, das mindestens die halbe Seite füllt


def _grosses_bild(seite) -> bool:
    """Füllt ein Bild mindestens die halbe Seite? Die Größe steht in der Zeichenanweisung („595 0 0 842 0 0 cm“), nicht am Bild: Auch ein Logo kann viele Bildpunkte haben."""
    try:
        bilder = [o for o in ((seite.get("/Resources") or {}).get_object().get("/XObject") or {}).get_object().values()]
        if not any(o.get_object().get("/Subtype") == "/Image" and int(o.get_object().get("/Width", 0)) * int(o.get_object().get("/Height", 0)) >= SCAN_PIXEL for o in bilder):
            return False
        flaeche = float(seite.mediabox.width) * float(seite.mediabox.height)
        inhalt = seite.get_contents().get_data().decode("latin-1")[:200_000]
        return any(abs(float(a) * float(d) - float(b) * float(c)) >= SCAN_ANTEIL * flaeche for a, b, c, d in re.findall(r"(-?[\d.]+) (-?[\d.]+) (-?[\d.]+) (-?[\d.]+) -?[\d.]+ -?[\d.]+ cm\b", inhalt))
    except Exception:  # noqa: BLE001 – eine ungewöhnliche Seite gilt als Textseite, wie bisher
        return False


def bildseiten(r, seiten: list[str]) -> list[int]:
    """Die Seiten (ab 0), die die Texterkennung lesen muss: ohne Textschicht, oder ein Scan mit einem Stempel darauf."""
    return [i for i, t in enumerate(seiten) if _ohne_textschicht(t) or (len(re.findall(r"\w", t)) < SCAN_ZEICHEN and _grosses_bild(r.pages[i]))]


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
        _HINWEISE.pop(str(ordner), None)


_HINWEISE: dict[str, list[str]] = {}  # je Ordner die Hinweise zu den Dateien, die für die laufende Frage gelesen wurden (vyvy_core/bueroweg.hinweise_der_frage)


def merke_hinweise(ordner: Path, zeilen: list[str]) -> None:
    with _GEMERKT_LOCK:
        da = _HINWEISE.setdefault(str(ordner), [])
        da += [z for z in dict.fromkeys(zeilen) if z not in da]


def nimm_hinweise(ordner: Path) -> list[str]:
    with _GEMERKT_LOCK:
        return _HINWEISE.pop(str(ordner), [])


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
    `seiten` holds one text per page (empty where nothing could be read), `ocr_seiten` the pages (from 1) read by OCR, `ungelesen` those that need it and stayed unread, `hinweise` the notes for the person."""
    from pypdf import PdfReader

    r = PdfReader(str(pfad))
    felder = {k: (v.get("/V") if isinstance(v, dict) else None) for k, v in (r.get_fields() or {}).items()}
    seiten = _text_der_seiten(r)
    bilder = bildseiten(r, seiten) if ocr else []
    gelesen: list[int] = []
    hinweise: list[str] = []
    if bilder:
        if not ocr_verfuegbar():
            hinweise.append(f"{len(bilder)} Seite(n) ohne Textschicht (vermutlich gescannt): die Texterkennung ist nicht eingerichtet, die Seite(n) blieben ungelesen.")
        else:
            fehler = []
            for i in bilder[:OCR_MAX_SEITEN]:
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
            if len(bilder) > OCR_MAX_SEITEN:
                hinweise.append(f"Texterkennung nur die ersten {OCR_MAX_SEITEN} Seiten ohne Textschicht; {len(bilder) - OCR_MAX_SEITEN} weitere blieben ungelesen.")
    lage = "" if gelesen or len(r.pages) > tabellenlage.MAX_SEITEN else tabellenlage.ganz(r.pages)
    return {"seiten": [einheitlich(t) for t in seiten], "felder": felder, "ocr_seiten": gelesen, "ungelesen": [i + 1 for i in bilder if i + 1 not in gelesen], "hinweise": hinweise, "lage": einheitlich(lage)}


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
                    Decimal(t(li, "ram:SpecifiedLineTradeSettlement/ram:ApplicableTradeTax/ram:RateApplicablePercent")),
                    Decimal(t(li, "ram:SpecifiedLineTradeAgreement/ram:NetPriceProductTradePrice/ram:BasisQuantity") or 1) or Decimal(1)) for li in root.findall(".//ram:IncludedSupplyChainTradeLineItem", _CII)]
    d = t(root, ".//ram:IssueDateTime/udt:DateTimeString")
    return Rechnung(t(root, ".//rsm:ExchangedDocument/ram:ID") if root.find(".//rsm:ExchangedDocument", _CII) is not None else "", date(int(d[:4]), int(d[4:6]), int(d[6:8])),
                    t(root, ".//ram:InvoiceCurrencyCode"), partei("SellerTradeParty"), partei("BuyerTradeParty"), pos, t(root, ".//ram:PayeePartyCreditorFinancialAccount/ram:IBANID"))


def _nicht_aenderbar(xml: bytes, r: Rechnung) -> str:
    """Was beim Neubau verloren ginge und den Betrag oder seine Richtung ändert; leer, wenn nichts davon vorkommt."""
    from lxml import etree

    root = etree.fromstring(xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    art = (root.findtext(".//rsm:ExchangedDocument/ram:TypeCode", "", _CII) or "").strip()
    if art == "381":
        return "eine Gutschrift"
    if art != "380":
        return f"keine gewöhnliche Rechnung (Belegart {art or 'unbekannt'})"
    if any(p.je != 1 for p in r.positionen):
        return "einen Preis je mehrere Einheiten"
    if any(Decimal((e.text or "0").strip() or 0) for e in root.findall(".//ram:TotalPrepaidAmount", _CII)):
        return "eine Anzahlung"
    if root.find(".//ram:SpecifiedTradeAllowanceCharge", _CII) is not None or root.find(".//ram:AppliedTradeAllowanceCharge", _CII) is not None:
        return "einen Nachlass oder Zuschlag"
    return ""


def aendere_rechnung(xml: bytes, position: int, *, menge: Decimal | None = None, einzelpreis: Decimal | None = None, satz: Decimal | None = None) -> bytes:
    """Ändert EINE Position (1-basiert) einer vorhandenen E-Rechnung; alle anderen Positionen, Parteien, Nummer und Datum bleiben, die Summen sind neu gerechnet und stimmen mit den Zeilen überein."""
    r = lies_rechnung(xml)
    if (grund := _nicht_aenderbar(xml, r)):
        raise ValueError(f"Diese E-Rechnung enthält {grund}; beim Ändern ginge das verloren. Bitte ändern Sie sie im Rechnungsprogramm.")
    if not 1 <= position <= len(r.positionen):
        raise LookupError(f"Position {position} gibt es nicht")
    p = r.positionen[position - 1]
    neu = replace(p, menge=p.menge if menge is None else menge, einzelpreis=p.einzelpreis if einzelpreis is None else einzelpreis, satz=p.satz if satz is None else satz)
    return baue_rechnung(replace(r, positionen=[*r.positionen[:position - 1], neu, *r.positionen[position:]]))
