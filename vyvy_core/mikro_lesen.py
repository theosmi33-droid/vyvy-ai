"""Der Leseweg des 8-GB-Fundstellen-Pfads: jede Datei vollständig oder mit Hinweis. Kein Modellaufruf.

Zwei Arten zu lesen. Ohne Angabe (`lies(pfade)`) ist streng gelesen: Tabellen nie außer Positionen und Summen eines Belegs (vyvy_core/tabellensperre.py), Angaben zu einzelnen Personen zeilenweise gesperrt.
Freigegeben (`lies(pfade, freigegeben=True)`) sind nur Dateien, die die Person ausdrücklich freigegeben hat (Arbeitsordner, hochgeladene Datei): Alle sichtbaren Zeilen werden gelesen, auch Tabellen und Angaben
zu Personen. Es gibt dafür keine Sperre nach Inhalt oder Dateiname; Grenze ist allein die Freigabe. Verborgenes und Sätze an ein KI-Programm kommen in beiden Arten nicht weiter.

Nichts wird still gekürzt: Was nicht gelesen oder nicht gezeigt wird, steht als Satz in `hinweise`. Eine Datei, die sich nicht lesen lässt, kostet nur diese Datei.
Nicht in die Hülle eingebaut (research/DECISIONS.md)."""

from __future__ import annotations

import statistics
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import buerodatei as B
from . import bueroweg as BW
from . import einvoice as E
from . import fremdtext
from . import personensperre as PS
from . import tabellensperre as TS
from . import verify as V
from .fundstelle import _AN_DIE_KI

MAX_SEITEN = 10  # mehr passt nie in das Fenster des Modells; die Texterkennung liefe umsonst
# Ab hier ist die Lage der Wörter nicht mehr verlässlich (gute Scans: Sicherheit 96, keine unsicheren Wörter, 2 % ungelesene Tinte; verrauschte mit verschluckter Spalte: ab 35 % und 25 %)
MIN_SICHERHEIT = 55  # mittlere Sicherheit der Texterkennung
MAX_UNSICHER = 0.25  # Anteil der Wörter unter 60
MAX_UNGELESEN = 0.20  # Anteil der dunklen Punkte außerhalb erkannter Wörter
ARTEN = (".pdf", ".docx", ".xlsx", ".xml")
MAX_MAPPE = 3_000  # Zeilen einer Excel-Datei, die gelesen werden


@dataclass
class Unterlagen:
    zeilen: list[dict] = field(default_factory=list)  # {"datei", "ort", "text"}, nur Zeilen, die gezeigt werden dürfen
    hinweise: list[str] = field(default_factory=list)
    gesperrt: int = 0  # Zeilen aus Tabellen oder Listen, die nicht gezeigt werden
    namen: dict[str, str] = field(default_factory=dict)  # neutrale Bezeichnung → Dateiname; für die einbindende Anwendung, nie für das Modell
    roh: list[str] = field(default_factory=list)  # alle gelesenen Zeilen der laufenden Datei, auch gesperrte: nur für die Sperre, nie für das Modell
    frei: bool = False  # freigegeben gelesen: keine zeilenweise Sperre


def _nimm(u: Unterlagen, datei: str, ort: dict, text: str) -> None:
    """Sätze an ein KI-Programm und Verborgenes kommen nicht weiter (wie vyvy_core/fundstelle._zeilen)."""
    text = fremdtext.eine_zeile(B.einheitlich(text)).strip()
    if text and "nicht sichtbar" not in text and not V.angesprochen(text) and not _AN_DIE_KI.search(text):
        u.zeilen.append({"datei": datei, "ort": ort, "text": text})


def _gesperrt(u: Unterlagen, datei: str, wo: str) -> None:
    u.hinweise.append(f"{datei}{wo}: Tabellen und spaltige Listen werden auf diesem Rechner nicht durchsucht und nicht gezeigt. Bitte dort in der Datei nachsehen.")


def _persoenlich(u: Unterlagen, datei: str, wo: str, zahl: int) -> None:
    if zahl:
        u.gesperrt += zahl
        u.hinweise.append(f"{datei}{wo}: Angaben zu einzelnen Personen werden auf diesem Rechner nicht gezeigt. Bitte dort in der Datei nachsehen.")


def _hat_bild(seite) -> bool:
    """Liegt auf der Textseite ein Bild, das größer als eine Zierde ist (abfotografierte Tabelle, Stempel, Unterschrift)? Es wird nicht gelesen."""
    import pypdfium2.raw as pdfium_c

    breite, hoehe = seite.get_size()
    for o in seite.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE], max_depth=4):
        links, unten, rechts, oben = o.get_bounds()
        if rechts - links >= 40 and oben - unten >= 20 and (rechts - links) * (oben - unten) >= 0.006 * breite * hoehe:
            return True
    return False


# ---------------------------------------------------------------- PDF
def _woerter_textschicht(seite) -> tuple[list[TS.Wort], float, int]:
    """Die Wörter mit ihrer Lage aus der Textschicht, der Anteil gedrehter Zeichen und die Zahl der Zeichen, die niemand sieht (außerhalb der Seite oder winzig)."""
    import math

    import pypdfium2.raw as raw

    breite, hoehe = seite.get_size()
    tp = seite.get_textpage()
    woerter: list[TS.Wort] = []
    jetzt: list = []  # [x0, oben, x1, unten, Zeichen]
    gedreht = alle = unsichtbar = 0

    def fertig() -> None:
        if jetzt:
            woerter.append(TS.Wort(*jetzt[:4], "".join(jetzt[4])))
            jetzt.clear()

    try:
        for i in range(tp.count_chars()):
            code = raw.FPDFText_GetUnicode(tp.raw, i)
            c = "-" if code == 2 else chr(code) if 0 < code < 0x110000 and not 0xD800 <= code <= 0xDFFF else ""
            if not c or c.isspace() or not c.isprintable():
                fertig()
                continue
            x0, unten_pdf, x1, oben_pdf = tp.get_charbox(i, loose=True)
            oben, unten = hoehe - oben_pdf, hoehe - unten_pdf
            if x1 <= 0 or x0 >= breite or unten <= 0 or oben >= hoehe or unten - oben < 2:  # außerhalb der Seite oder zu klein zum Sehen
                unsichtbar += 1
                fertig()
                continue
            alle += 1
            winkel = math.degrees(raw.FPDFText_GetCharAngle(tp.raw, i)) % 360
            if 2 < winkel < 358:
                gedreht += 1
                fertig()
                continue
            h = unten - oben
            if jetzt and (x0 - jetzt[2] > 0.15 * h or x0 < jetzt[0] - h or abs((oben + unten) - (jetzt[1] + jetzt[3])) > h):
                fertig()
            if jetzt:
                jetzt[1], jetzt[2], jetzt[3] = min(jetzt[1], oben), max(jetzt[2], x1), max(jetzt[3], unten)
                jetzt[4].append(c)
            else:
                jetzt.extend([x0, oben, x1, unten, [c]])
        fertig()
    finally:
        tp.close()
    return woerter, gedreht / alle if alle else 0.0, unsichtbar


KONTRAST = 32  # Helligkeitsstufen von 255: darunter ist in der Fläche eines Wortes nichts zu erkennen


def _sichtbare(seite, woerter: list[TS.Wort]) -> tuple[list[TS.Wort], int]:
    """Nur Wörter, bei denen auf der gezeichneten Seite etwas zu sehen ist, und die Zahl der übrigen: weiße Schrift auf Weiß, durchsichtig, „unsichtbar“ gesetzt oder überdeckt. Was die Person nicht sieht, liest auch Vyvy nicht."""
    if not woerter:
        return woerter, 0
    links, _, _, oben = seite.get_bbox()
    hoehe = seite.get_size()[1]
    mass = min(2.0, 3000 / max(seite.get_size()))
    bild = seite.render(scale=mass, grayscale=True).to_pil().convert("L")
    da = []
    for w in woerter:
        x0, y0 = int((w.x0 - links) * mass), int((oben - (hoehe - w.oben)) * mass)
        x1, y1 = int((w.x1 - links) * mass) + 1, int((oben - (hoehe - w.unten)) * mass) + 1
        kasten = (max(0, x0), max(0, y0), min(bild.width, x1), min(bild.height, y1))
        if kasten[0] < kasten[2] and kasten[1] < kasten[3]:
            dunkel, hell = bild.crop(kasten).getextrema()
            if hell - dunkel >= KONTRAST:
                da.append(w)
    return da, len(woerter) - len(da)


def _linien_seite(seite) -> list[TS.Linie]:
    """Senkrechte Kanten gezeichneter Linien und Kästen."""
    import pypdfium2.raw as raw

    hoehe = seite.get_height()
    aus = []
    for o in seite.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH]):
        links, unten, rechts, oben = o.get_bounds()
        if oben - unten >= 8:
            aus += [TS.Linie(x, hoehe - oben, hoehe - unten) for x in ((links + rechts) / 2,)] if rechts - links <= 3 else [TS.Linie(links, hoehe - oben, hoehe - unten), TS.Linie(rechts, hoehe - oben, hoehe - unten)]
    return aus


def schraege(bild) -> float:
    """Um wie viel Grad ein Scan schief liegt: der Drehwinkel, bei dem sich die Schrift am schärfsten in Zeilen trennt."""
    from PIL import Image

    klein = bild.copy()
    klein.thumbnail((600, 850))
    tinte = klein.point(lambda p: 255 if p < 160 else 0)

    def guete(w: float) -> int:
        spalte = list(tinte.rotate(w, resample=Image.NEAREST, fillcolor=0).resize((1, tinte.height), Image.BOX).getdata())
        return sum((a - b) ** 2 for a, b in zip(spalte, spalte[1:]))

    grob = max((x / 2 for x in range(-16, 17)), key=guete)
    return max((grob + x / 10 for x in range(-4, 5)), key=guete)


def _linien_bild(bild) -> list[TS.Linie]:
    """Senkrechte Striche eines Scans: ununterbrochen dunkel über mehr als eine Buchstabenhöhe."""
    from PIL import Image

    quer = bild.point(lambda p: 0 if p < 160 else 255).transpose(Image.TRANSPOSE)  # Spalte x des Scans ist Zeile x von `quer`
    breite, hoehe = quer.size
    roh, lang, aus = quer.tobytes(), b"\0" * 70, []
    for x in range(hoehe):
        zeile = roh[x * breite:(x + 1) * breite]
        i = zeile.find(lang)
        while i >= 0:
            j = i + len(lang)
            while j < breite and zeile[j] == 0:
                j += 1
            aus.append(TS.Linie(x, i, j))
            i = zeile.find(lang, j)
    return aus


def _ungelesen(tinte, woerter: list[TS.Wort]):
    """Die dunklen Punkte, die zu keinem sicher erkannten Wort gehören."""
    from PIL import ImageDraw

    rest = tinte.copy()
    stift = ImageDraw.Draw(rest)
    for w in woerter:
        stift.rectangle((w.x0 - 8, w.oben - 8, w.x1 + 8, w.unten + 8), fill=0)
    return rest


def _zeilen_mit_resten(rest, zeilen: list[list[TS.Wort]]) -> set[int]:
    """Zeilen, auf deren Höhe noch Ungelesenes steht: Dort kann eine Spalte fehlen, die die Texterkennung verschluckt hat."""
    aus = set()
    for i, r in enumerate(zeilen):
        oben, unten = min(w.oben for w in r), max(w.unten for w in r)
        h = unten - oben
        band = rest.crop((0, int(oben + 0.2 * h), rest.width, int(unten - 0.2 * h) + 1))  # ohne die Unterstreichung darunter
        if band.histogram()[255] > 0.3 * h * h:  # mehr als ein paar Körner, etwa ein halber Buchstabe
            aus.add(i)
    return aus


def _erdichtet(punkte, woerter: list[TS.Wort]) -> list[TS.Wort]:
    """„Wörter“, unter denen gar keine Schrift steht: Die Texterkennung liest eine Punkt- oder Strichführung als Buchstaben, und damit verschwindet die Spaltenlücke."""
    aus = []
    for r in TS.reihen(woerter):
        hoehe = statistics.median(w.unten - w.oben for w in r)
        for w in r:
            breite = int(w.x1 - w.x0)
            if sum(c.isalnum() for c in w.text) < 3 or breite <= 0:
                continue
            kasten = punkte.crop((int(w.x0), int(w.oben), int(w.x1), int(w.unten) + 1))
            roh = kasten.tobytes()
            schwarz = sum(roh[y * kasten.width:(y + 1) * kasten.width].count(255) >= max(3, 0.05 * breite) for y in range(kasten.height))  # Bildzeilen mit nennenswert Tinte
            if schwarz < 0.4 * hoehe:
                aus.append(w)
    return aus


def _woerter_scan(bild) -> tuple[list[TS.Wort], list[TS.Linie], object, list[TS.Wort], str]:
    """Wörter, senkrechte Striche, ungelesene Tinte, erdichtete Wörter und, wenn die Seite zu schlecht ist, warum; alles nach dem Geraderücken."""
    import os

    import pytesseract
    from PIL import Image, ImageFilter

    if abs(w := schraege(bild)) >= 0.2:
        bild = bild.rotate(w, resample=Image.BICUBIC, fillcolor=255)
    os.environ.setdefault("OMP_THREAD_LIMIT", "2")
    d = pytesseract.image_to_data(bild, lang=B.OCR_SPRACHE, config="--psm 3", timeout=B.OCR_ZEIT_S, output_type=pytesseract.Output.DICT)
    woerter, gelesen, sicher = [], [], []
    for text, conf, x, y, b, h in zip(d["text"], d["conf"], d["left"], d["top"], d["width"], d["height"]):
        if text.strip() and float(conf) >= 0:
            woerter.append(TS.Wort(x, y, x + b, y + h, text.strip()))
            sicher.append(float(conf))
            if float(conf) >= 50 and any(c.isalnum() or c == "€" for c in text):
                gelesen.append(woerter[-1])
    tinte = bild.filter(ImageFilter.MedianFilter(5)).point(lambda v: 255 if v < 140 else 0)  # der Filter nimmt einzelne Störpunkte weg
    rest = _ungelesen(tinte, gelesen)
    mangel = ""
    if not woerter:
        mangel = "kein Text erkannt, die Seite blieb ungelesen."
    elif (statistics.median(sicher) < MIN_SICHERHEIT or sum(c < 60 for c in sicher) > MAX_UNSICHER * len(sicher) or rest.histogram()[255] > MAX_UNGELESEN * tinte.histogram()[255]
          or sum(x.unten - x.oben > x.x1 - x.x0 for x in woerter if len(x.text) >= 3) > 0.3 * len(woerter)):
        mangel = "zu schlecht oder verdreht gescannt oder mit Inhalten, die sich nicht lesen lassen; die Seite wurde nicht durchsucht. Bitte neu scannen."
    duenn = _erdichtet(bild.filter(ImageFilter.MedianFilter(3)).point(lambda v: 255 if v < 140 else 0), woerter)  # kleiner Filter: Führungspunkte müssen bleiben
    return woerter, _linien_bild(bild), rest, duenn, mangel


def _seite(u: Unterlagen, datei: str, nr: int, woerter: list[TS.Wort], linien: list[TS.Linie], luecke: float, rest=None, duenn: list[TS.Wort] = ()) -> None:
    zeilen = TS.reihen(woerter)
    texte = [" ".join(w.text for w in r) for r in zeilen]
    u.roh += texte
    if u.frei:
        for i, t in enumerate(texte):
            _nimm(u, datei, {"seite": nr, "zeile": i + 1}, t)
        return
    unlesbar = {i for i, r in enumerate(zeilen) if any(w in duenn for w in r)} | (_zeilen_mit_resten(rest, zeilen) if rest is not None else set())  # dort kann eine Spalte fehlen
    weg = TS.nach_lage(zeilen, linien, luecke, TS.nach_text(texte) | unlesbar)
    if weg and TS.kaufbeleg(texte, datei) and not any(PS.heikel(t) for t in texte) and not any(PS.namenszeile(texte[i]) for i in weg):
        weg -= TS.posten(texte) - unlesbar  # Positionen und Summen eines Belegs; was eine Person trägt, sperrt danach noch die Personensperre
    personen = PS.zeilen(texte) - weg  # nach der Lage: am Wortlaut Erkanntes zieht keine Nachbarzeilen mit
    for i, t in enumerate(texte):
        if i not in weg and i not in personen:
            _nimm(u, datei, {"seite": nr, "zeile": i + 1}, t)
    if weg:
        u.gesperrt += len(weg)
        _gesperrt(u, datei, f", Seite {nr}")
    _persoenlich(u, datei, f", Seite {nr}", len(personen))


def _pdf(u: Unterlagen, pfad: Path, name: str) -> None:
    import pypdfium2 as pdfium
    from pypdf import PdfReader

    r = PdfReader(str(pfad))
    if r.is_encrypted:
        u.hinweise.append(f"{name}: durch ein Kennwort geschützt, nicht gelesen. Bitte eine Fassung ohne Kennwortschutz wählen.")
        return
    if len(r.pages) > MAX_SEITEN:
        u.hinweise.append(f"{name}: {len(r.pages)} Seiten sind zu viel für diesen Rechner (höchstens {MAX_SEITEN}). Die Datei wurde nicht durchsucht.")
        return
    if r.get_fields():
        u.hinweise.append(f"{name}: Die Formularfelder werden hier nicht gelesen.")
    ocr = None
    pdf = pdfium.PdfDocument(str(pfad))
    try:
        for i in range(len(pdf)):
            seite = pdf[i]
            woerter, gedreht, unsichtbar = _woerter_textschicht(seite)
            if unsichtbar:
                u.hinweise.append(f"{name}, Seite {i + 1}: Ein Teil des Textes liegt außerhalb der sichtbaren Seite oder ist zu klein zum Lesen; er wurde nicht durchsucht.")
            zeichen = sum(len(w.text) for w in woerter)
            bild_gross = B._grosses_bild(r.pages[i])
            if gedreht > 0.2:
                u.hinweise.append(f"{name}, Seite {i + 1}: gedrehte Schrift, die Seite wurde nicht durchsucht.")
            elif seite.get_rotation() or bild_gross or zeichen < B.OCR_MIN_ZEICHEN:
                if not (bild_gross or zeichen or unsichtbar or seite.get_rotation() or list(seite.get_objects())):
                    continue  # eine leere Seite
                ocr = B.ocr_verfuegbar() if ocr is None else ocr
                if not ocr:
                    u.hinweise.append(f"{name}, Seite {i + 1}: gescannt, die Texterkennung ist nicht eingerichtet; die Seite blieb ungelesen.")
                    continue
                try:
                    w, linien, rest, duenn, mangel = _woerter_scan(B._seite_als_bild(pfad, i))
                except Exception:  # noqa: BLE001  eine Seite, die sich nicht lesen lässt, kostet nur diese Seite
                    w, linien, rest, duenn, mangel = [], [], None, [], "kein Text erkannt, die Seite blieb ungelesen."
                if mangel:
                    u.hinweise.append(f"{name}, Seite {i + 1}: {mangel}")
                else:
                    u.hinweise.append(f"{name}, Seite {i + 1}: per Texterkennung gelesen, bitte am Original prüfen.")
                    _seite(u, name, i + 1, w, linien, TS.LUECKE_OCR, rest, duenn)
            else:
                woerter, verdeckt = _sichtbare(seite, woerter)
                if verdeckt:
                    u.hinweise.append(f"{name}, Seite {i + 1}: Ein Teil des Textes ist nicht zu sehen (etwa weiße Schrift oder verdeckt); er wurde nicht durchsucht.")
                if _hat_bild(seite):
                    u.hinweise.append(f"{name}, Seite {i + 1}: Auf der Seite liegt ein Bild; was darin steht (etwa eine abfotografierte Tabelle), wurde nicht gelesen.")
                _seite(u, name, i + 1, woerter, _linien_seite(seite), TS.LUECKE_PDF)
    finally:
        pdf.close()


# ---------------------------------------------------------------- Word, Excel, E-Rechnung
def _docx(u: Unterlagen, pfad: Path, name: str) -> None:
    d = B.lies_docx(pfad, kennzeichnen=True)
    zeilen = [z for a in d["absaetze"] for z in a.split("\n") if z.strip()]
    for titel, teile in (("Kopfzeile", d["kopfzeilen"]), ("Fußzeile", d["fusszeilen"]), ("Fußnote", d["fussnoten"])):
        zeilen += [f"{titel}: {z}" for t in teile for z in t.split("\n") if z.strip()]
    u.roh += zeilen + [" ".join(map(str, reihe)) for t in d["tabellen"] for reihe in t]
    weg = set() if u.frei else TS.nach_text(zeilen)
    personen = set() if u.frei else PS.zeilen(zeilen) - weg
    for i, t in enumerate(zeilen):
        if i not in weg and i not in personen:
            _nimm(u, name, {"absatz": i + 1}, t)
    _persoenlich(u, name, "", len(personen))
    if u.frei:
        for nr, reihe in enumerate((r for tabelle in d["tabellen"] for r in tabelle), 1):
            zellen = [" ".join(c.split()) for c in reihe]
            zellen = [c for i, c in enumerate(zellen) if c and (not i or c != zellen[i - 1])]  # verbundene Zellen nennt Word mehrfach
            _nimm(u, name, {"tabellenzeile": nr}, " | ".join(zellen))
    with zipfile.ZipFile(pfad) as z:
        if any(x.startswith("word/media/") for x in z.namelist()):
            u.hinweise.append(f"{name}: enthält Bilder; was darin steht (etwa eine abfotografierte Tabelle), wurde nicht gelesen.")
    if not u.frei and (d["tabellen"] or weg):
        u.gesperrt += len(weg) + sum(len(t) for t in d["tabellen"])
        _gesperrt(u, name, "")
    if d["kommentare"]:
        u.hinweise.append(f"{name}: Kommentare werden hier nicht gelesen.")
    if d["aenderungen"]:
        u.hinweise.append(f"{name}: enthält nachverfolgte Änderungen; gelöschter Text wird nicht gelesen.")
    if d["verborgen"]:
        u.hinweise.append(f"{name}: enthält Inhalte, die beim Öffnen nicht zu sehen sind; sie werden nicht gezeigt.")


def _xml(u: Unterlagen, pfad: Path, name: str) -> None:
    xml = pfad.read_bytes()
    inv = E.parse(xml)
    kopf = BW._kopf_rechnung(inv, "E-Rechnung")[0].split("\n")
    positionen = _positionen(inv, xml, u.frei)
    zeilen = kopf + positionen
    geprueft = [PS.ohne_firmen(t, (inv.seller, inv.buyer)) for t in zeilen]  # „Kanzlei Dr. Wimmer“ ist als Rechnungspartei ein Betrieb, keine Aussage über eine Person
    u.roh += geprueft
    personen = set() if u.frei else PS.zeilen(geprueft[:len(kopf)])  # die Positionen hat `_positionen` einzeln geprüft; „Bezeichnung: Menge …“ untereinander ist keine Namensliste
    for i, t in enumerate(zeilen):
        if i not in personen:
            _nimm(u, name, {"zeile": i + 1}, t)
    _persoenlich(u, name, "", len(personen))
    if not positionen:
        u.hinweise.append(f"{name}: Die Einzelpositionen der Rechnung werden auf diesem Rechner nicht gezeigt. Bitte dort in der Datei nachsehen.")


def _positionen(inv: E.Invoice, xml: bytes, frei: bool = False) -> list[str]:
    """Die Einzelpositionen, eine je Zeile. Keine, wenn das Format sie hier nicht hergibt; streng gelesen auch keine, wenn eine Partei oder Position auf Gesundheit, Personal oder eine Person weist (dann gilt das für alle)."""
    if inv.syntax != "CII" or not frei and any(PS.heilberuf(p) for p in (inv.seller, inv.buyer) if p):
        return []
    try:
        r = B.lies_rechnung(xml)
    except Exception:  # noqa: BLE001  fehlende Angaben in einer Position
        return []
    zeilen = BW._rechnung(r).split("\n")[1:-1]
    if not frei and any(PS.heikel(z) or PS.nennt_jemanden(z) or PS.sagt_etwas_ueber_jemanden(z) for z in zeilen):
        return []
    if abweichung := BW.kopf_gegen_positionen(inv, r):
        zeilen.append(abweichung)
    return zeilen


def _unsichtbare_zelle(zelle) -> bool:
    """Weiße Schrift ohne Füllung oder das Zahlenformat „;;;“: In Excel ist die Zelle leer."""
    if zelle.number_format == ";;;":
        return True
    farbe = zelle.font.color if zelle.font is not None else None
    if farbe is None or zelle.fill.fill_type is not None:
        return False
    return str(getattr(farbe, "rgb", "")).upper().endswith("FFFFFF") if farbe.type == "rgb" else farbe.type == "theme" and farbe.theme == 0 and not farbe.tint


def _xlsx(u: Unterlagen, pfad: Path, name: str) -> None:
    """Freigegeben gelesen: je sichtbare Zeile eines sichtbaren Blatts die sichtbaren Zellen mit ihrem Ergebnis, wie Excel sie zeigt."""
    from openpyxl import load_workbook
    from openpyxl.utils.cell import column_index_from_string, coordinate_to_tuple

    mappe = B.lies_xlsx(pfad)
    werte = B.ergebnisse_xlsx(pfad)
    wb = load_workbook(str(pfad))
    zahl, voll, weiss = 0, False, False
    for blatt, zellen in mappe.items():
        ws = wb[blatt]
        if ws.sheet_state != "visible" or mappe.verborgen.get(blatt) == B.BLATT_WEG:
            continue
        zu_zeilen = {r for r, d in ws.row_dimensions.items() if d.hidden}
        zu_spalten = {c for k, d in ws.column_dimensions.items() if d.hidden for c in range(d.min or column_index_from_string(k), (d.max or d.min or column_index_from_string(k)) + 1)}
        reihen: dict[int, list[tuple[int, str]]] = {}
        for adresse, roh in zellen.items():
            zeile, spalte = coordinate_to_tuple(adresse)
            wert, fmt = werte.get((blatt, adresse), (roh, ""))
            u.roh.append(BW._zellentext(wert, fmt))
            if _unsichtbare_zelle(ws[adresse]):
                weiss = True
            elif zeile not in zu_zeilen and spalte not in zu_spalten:
                reihen.setdefault(zeile, []).append((spalte, BW._zellentext(wert, fmt)))
        for zeile in sorted(reihen):
            if zahl >= MAX_MAPPE:
                voll = True
                break
            zahl += 1
            _nimm(u, name, {"blatt": blatt, "zeile": zeile}, " | ".join(t for _, t in sorted(reihen[zeile])))
    if mappe.verborgen:
        u.hinweise.append(f"{name}: Ausgeblendete Blätter, Zeilen oder Spalten wurden nicht gelesen.")
    if weiss:
        u.hinweise.append(f"{name}: Unsichtbare Zellen (etwa weiße Schrift) wurden nicht gelesen.")
    if voll:
        u.hinweise.append(f"{name}: Nur die ersten {MAX_MAPPE} Zeilen wurden gelesen, der Rest wurde nicht durchsucht.")


def lies(pfade: list[Path], freigegeben: bool = False) -> Unterlagen:
    """Alle Dateien einer Frage. Wirft nie wegen einer Datei: Leer, beschädigt, geschützt oder unbekannt ergibt einen Hinweis. `freigegeben` nur für Dateien, die die Person ausdrücklich freigegeben hat."""
    u = Unterlagen(frei=freigegeben)
    for k, pfad in enumerate(map(Path, pfade), 1):
        name, art = pfad.name, pfad.suffix.lower()
        if PS.dateiname_verraet(name):  # „Kuendigung Okafor“ sagt schon etwas über eine Person
            name = f"Datei {k} (Name nicht gezeigt)"
            u.namen[name] = pfad.name
        vorher = len(u.zeilen), len(u.hinweise)
        u.roh = []
        try:
            if art not in ARTEN:
                u.hinweise.append(f"{name}: Diese Dateiart wird nicht gelesen (nur PDF, Word, Excel, E-Rechnung).")
                continue
            if not 0 < pfad.stat().st_size <= BW.MAX_BYTES:
                u.hinweise.append(f"{name}: Die Datei ist leer oder größer als {BW.MAX_BYTES // (1024 * 1024)} MB und wurde nicht gelesen.")
                continue
            if art == ".pdf":
                _pdf(u, pfad, name)
            elif art == ".xlsx" and u.frei:
                BW._pruefe_datei(pfad, "xlsx")
                _xlsx(u, pfad, name)
            elif art == ".xlsx":
                BW._pruefe_datei(pfad, "xlsx")
                B.lies_xlsx(pfad)  # eine beschädigte Mappe wird als solche gemeldet, nicht als „Tabelle“
                u.gesperrt += 1
                u.hinweise.append(f"{name}: Excel-Tabellen werden auf diesem Rechner nicht durchsucht und nicht gezeigt. Bitte in der Datei nachsehen.")
            elif art == ".docx":
                BW._pruefe_datei(pfad, "docx")
                _docx(u, pfad, name)
            else:
                _xml(u, pfad, name)
        except Exception:  # noqa: BLE001  jede Bibliothek wirft an einer kaputten Datei etwas anderes; halb Gelesenes wird verworfen
            del u.zeilen[vorher[0]:]
            u.hinweise.append(f"{name}: Die Datei ist beschädigt oder geschützt und lässt sich nicht lesen.")
        neu = u.zeilen[vorher[0]:]
        if not u.frei and (fort := PS.akte(u.roh, [z["text"] for z in neu], pfad.name)):  # was erst im Zusammenhang der ganzen Datei zu einer Person gehört
            u.zeilen[vorher[0]:] = [z for i, z in enumerate(neu) if i not in fort]
            _persoenlich(u, name, "", len(fort))
        u.roh = []
        if len(u.zeilen) == vorher[0] and len(u.hinweise) == vorher[1]:
            u.hinweise.append(f"{name}: Darin steht kein lesbarer Text.")
    u.hinweise = list(dict.fromkeys(u.hinweise))
    return u
