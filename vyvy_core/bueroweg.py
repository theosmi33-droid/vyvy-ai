"""Der Weg zu den Bürodateien (Word, Excel, PDF, E-Rechnung): EIN Auftragsschema (pydantic), EINE Ausführung, kein Modell und keine Satzmuster.

Der Auftrag kommt strukturiert an: vom Dienst (`POST /v1/buero`) oder als Aufruf des Werkzeugs `buerodatei` im Kern (das Modell schreibt den Auftrag als JSON nach `auftrag_schema()`). Beides läuft durch
dieselbe Prüfung (`Auftrag`) und dieselbe Ausführung (`fuehre_aus`). Dateien liegen im Ordner EINER Sitzung; ein Name ist nur ein Name (kein Pfad), eine neue Datei überschreibt nie eine vorhandene, die
Quelle bleibt unverändert. Beträge rechnet vyvy_core/buerodatei.py in Decimal als geschützte Werte (geschuetzt.Wert); der Text des Ergebnisses nennt genau diese Zahlen, so kann eine Antwort sie
übernehmen und die Prüfung findet sie in der Quelle."""

from __future__ import annotations

import os
import re
import unicodedata
import zipfile
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from . import buerodatei as B
from . import dach_ids as D
from . import einvoice as E
from . import geschuetzt as G
from . import tools as T
from . import verify as V

DATEINAME = re.compile(r"[\w][\w .()-]{0,78}")
ENDUNGEN = {"docx": ".docx", "xlsx": ".xlsx", "pdf": ".pdf", "xml": ".xml"}
MAX_BYTES = 10 * 1024 * 1024
MAX_DATEIEN = 20  # per conversation: uploads AND files the orders write
MAX_GESAMT = 30 * 1024 * 1024  # all files of one conversation together; one upload is at most MAX_BYTES, one order may not push the folder beyond this
MAX_TEXT = 6000
GEKUERZT = "\n[gekürzt]"
_ZELLE = re.compile(r"[A-Z]{1,3}[1-9]\d{0,6}")
MAX_ENTPACKT = 100 * 1024 * 1024  # a Word or Excel file is a zip: its content may not grow beyond this (zip bomb)
MAX_SEITEN = 2000
# a formula the program can compute (cell references, + - * / ( ), SUM and ROUND) – nothing else is written into a cell: no external reference, no DDE call, no function that fetches or runs something
_FORMEL = re.compile(r"=(?:(?:SUM|ROUND)\(|[A-Z]{1,3}[1-9]\d{0,6}|\d+(?:[.,]\d+)?|[-+*/(),;: ])+", re.I)


def _dezimal(v):
    """Ein Betrag oder eine Menge in der Schreibweise des Büros (1.234,56 · CHF 1'234.50 · 19); alles andere ist ein Fehler, nie geraten."""
    if isinstance(v, Decimal):
        return v
    d = B.lies_zahl(v)
    if d is None:
        raise ValueError("keine eindeutige Zahl")
    return d


class _Basis(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _datei(endung: str, *felder: str):
    def pruefe_name(cls, v: str) -> str:
        if not DATEINAME.fullmatch(v) or ".." in v or not v.lower().endswith(endung):
            raise ValueError(f"ein Dateiname ohne Pfad, endet auf {endung}")
        return v

    return field_validator(*felder)(classmethod(pruefe_name))


def _zahlen(*felder: str):
    def lies(cls, v):
        return None if v is None else _dezimal(v)

    return field_validator(*felder, mode="before")(classmethod(lies))


class DocxLesen(_Basis):
    aktion: Literal["docx_lesen"]
    datei: str

    _d = _datei(".docx", "datei")


class DocxErsetzen(_Basis):
    aktion: Literal["docx_ersetzen"]
    datei: str
    ersetzungen: dict[str, str] = Field(min_length=1, max_length=50)
    ziel: str

    @field_validator("ersetzungen")
    @classmethod
    def _e(cls, v: dict[str, str]) -> dict[str, str]:
        if any(not k.strip() or len(k) > 500 or len(w) > 5000 for k, w in v.items()):
            raise ValueError("der gesuchte Text ist nicht leer (höchstens 500 Zeichen), der neue höchstens 5000 Zeichen")
        return v

    _d = _datei(".docx", "datei")
    _z = _datei(".docx", "ziel")


class XlsxLesen(_Basis):
    aktion: Literal["xlsx_lesen"]
    datei: str

    _d = _datei(".xlsx", "datei")


class Zelle(_Basis):
    blatt: str = Field(min_length=1, max_length=31)
    zelle: str
    wert: str | int | float

    @field_validator("zelle")
    @classmethod
    def _z(cls, v: str) -> str:
        v = v.upper()
        if not _ZELLE.fullmatch(v):
            raise ValueError("eine Zelladresse wie B7")
        return v

    @field_validator("wert")
    @classmethod
    def _w(cls, v):
        if isinstance(v, str):
            if len(v) > 5000:
                raise ValueError("höchstens 5000 Zeichen je Zelle")
            if v.lstrip().startswith(("=", "+", "-", "@")) and not (v.startswith("=") and _FORMEL.fullmatch(v)) and not (v.lstrip()[:1] in "+-" and T.parse_amount(v) is not None):
                raise ValueError("eine Formel nur mit Zellbezügen, + - * /, Klammern, SUM und ROUND; Text darf nicht mit = + - @ beginnen")
        elif isinstance(v, float) and v != v:
            raise ValueError("keine Zahl")
        return v


class XlsxAendern(_Basis):
    aktion: Literal["xlsx_aendern"]
    datei: str
    aenderungen: list[Zelle] = Field(min_length=1, max_length=200)
    ziel: str

    _d = _datei(".xlsx", "datei")
    _z = _datei(".xlsx", "ziel")


class XlsxBerechnen(_Basis):
    aktion: Literal["xlsx_berechnen"]
    datei: str

    _d = _datei(".xlsx", "datei")


class PdfLesen(_Basis):
    aktion: Literal["pdf_lesen"]
    datei: str

    _d = _datei(".pdf", "datei")


class PdfAendern(_Basis):
    aktion: Literal["pdf_aendern"]
    datei: str
    felder: dict[str, str] = {}
    entferne_seiten: list[Annotated[int, Field(ge=1, le=10000)]] = []
    stempel: str = Field(default="", max_length=80)
    ziel: str

    _d = _datei(".pdf", "datei")
    _z = _datei(".pdf", "ziel")


class ParteiAngabe(_Basis):
    name: str = Field(min_length=1, max_length=120)
    strasse: str = Field(max_length=120)
    plz: str = Field(max_length=12)
    ort: str = Field(max_length=80)
    land: Literal["DE", "AT", "CH"]
    ust_id: str = Field(default="", max_length=20)


class PositionAngabe(_Basis):
    bezeichnung: str = Field(min_length=1, max_length=200)
    menge: Decimal
    einzelpreis: Decimal
    satz: Decimal = Field(description="Umsatzsteuer in Prozent, z. B. 19, 20, 8.1, 0")

    _m = _zahlen("menge", "einzelpreis", "satz")

    @field_validator("menge")
    @classmethod
    def _menge(cls, v: Decimal) -> Decimal:
        if v <= 0:
            raise ValueError("die Menge ist größer als null")
        return v

    @field_validator("satz")
    @classmethod
    def _satz(cls, v: Decimal) -> Decimal:
        if not 0 <= v <= 30:
            raise ValueError("ein Steuersatz zwischen 0 und 30 Prozent")
        return v


class ErechnungBauen(_Basis):
    aktion: Literal["erechnung_bauen"]
    nummer: str = Field(min_length=1, max_length=40)
    datum: date
    waehrung: Literal["EUR", "CHF"] = "EUR"
    verkaeufer: ParteiAngabe
    kaeufer: ParteiAngabe
    positionen: list[PositionAngabe] = Field(min_length=1, max_length=200)
    iban: str = Field(default="", max_length=34)
    ziel: str

    _z = _datei(".xml", "ziel")


class ErechnungLesen(_Basis):
    aktion: Literal["erechnung_lesen"]
    datei: str

    _d = _datei(".xml", "datei")


class ErechnungAendern(_Basis):
    aktion: Literal["erechnung_aendern"]
    datei: str
    position: int = Field(ge=1, le=200)
    menge: Decimal | None = None
    einzelpreis: Decimal | None = None
    satz: Decimal | None = None
    ziel: str

    _m = _zahlen("menge", "einzelpreis", "satz")
    _d = _datei(".xml", "datei")
    _z = _datei(".xml", "ziel")


Auftrag = Annotated[Union[DocxLesen, DocxErsetzen, XlsxLesen, XlsxAendern, XlsxBerechnen, PdfLesen, PdfAendern, ErechnungBauen, ErechnungLesen, ErechnungAendern], Field(discriminator="aktion")]


class _Huelle(BaseModel):
    auftrag: Auftrag


def auftrag_schema() -> dict:
    """Das JSON-Schema des Auftrags (Werkzeugbeschreibung und Dokumentation kommen von hier, nicht von Hand)."""
    return _Huelle.model_json_schema()["$defs"]


def pruefe(doc: dict) -> BaseModel:
    """Der Auftrag als Modell; pydantic.ValidationError, wenn er nicht dem Schema entspricht."""
    return _Huelle.model_validate({"auftrag": doc}).auftrag


def fehlertext(e: ValidationError) -> str:
    """Was am Auftrag nicht stimmt, ohne die Eingabe zu wiederholen (kein Inhalt in Meldungen)."""
    teile = []
    for f in e.errors(include_input=False, include_url=False, include_context=False)[:6]:
        ort = ".".join(str(x) for x in f["loc"][1:]) or "Auftrag"
        teile.append(f"{ort}: {f['msg']}")
    return "Der Auftrag ist nicht gültig – " + "; ".join(teile)


class Ergebnis(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    text: str
    dateien: list[str] = []
    werte: list[G.Wert] = []
    hinweise: list[str] = []  # für die Person, nicht für das Modell: Verborgenes und Sätze an ein KI-Programm in der gelesenen Datei


# ---------------------------------------------------------------- Dateien einer Sitzung
def _lesbar(pfad: Path) -> bool:
    """Lässt sich die Datei öffnen? os.access sieht unter Windows die Rechteliste nicht."""
    try:
        with pfad.open("rb"):
            return True
    except OSError:
        return False


def _pfad(ordner: Path, name: str, vorhanden: bool) -> Path:
    if not DATEINAME.fullmatch(name):
        raise ValueError("Der Dateiname ist nicht zulässig")
    p = (ordner / name).resolve()
    if p.parent != ordner.resolve():
        raise ValueError("Der Dateiname ist nicht zulässig")
    if vorhanden and not p.is_file():
        raise LookupError(f"Die Datei „{name}“ gibt es in diesem Gespräch nicht")
    if not vorhanden and p.exists():
        raise ValueError(f"Die Datei „{name}“ gibt es schon; die Quelle und vorhandene Dateien werden nicht überschrieben – ein anderer Name für die neue Datei")
    return p


def liste(ordner: Path) -> list[str]:
    return sorted(f.name for f in ordner.iterdir() if f.is_file()) if ordner.is_dir() else []


def belegt(ordner: Path) -> int:
    return sum(f.stat().st_size for f in ordner.iterdir() if f.is_file()) if ordner.is_dir() else 0


def pruefe_platz(ordner: Path, zusatz: int) -> None:
    """A new file needs room: not more than MAX_DATEIEN files and not more than MAX_GESAMT bytes in the folder of one conversation (uploads and results count alike)."""
    if len(liste(ordner)) >= MAX_DATEIEN:
        raise ValueError(f"Mehr als {MAX_DATEIEN} Dateien je Gespräch sind nicht möglich. Bitte ein neues Gespräch beginnen.")
    if belegt(ordner) + zusatz > MAX_GESAMT:
        raise ValueError(f"Die Dateien dieses Gesprächs dürfen zusammen höchstens {MAX_GESAMT // (1024 * 1024)} MB groß sein; bitte nicht mehr benötigte Dateien weglassen oder ein neues Gespräch beginnen.")


_MAGIE = {"docx": b"PK", "xlsx": b"PK", "pdf": b"%PDF", "xml": b"<"}


_OLE = b"\xd0\xcf\x11\xe0"  # altes Office-Format, auch so legt Office eine mit Kennwort verschlüsselte Datei ab
_ART_NAME = {"docx": "Word", "xlsx": "Excel", "pdf": "PDF", "xml": "E-Rechnung"}


def untersuche(name: str, inhalt: bytes) -> list[str]:
    """Vor dem Ablegen: ist die Datei überhaupt zu öffnen? Ein Satz als ValueError, wenn nicht (beschädigt oder mit Kennwort geschützt); sonst die Hinweise für die Person (heute: eine PDF mit Seiten
    ohne Textschicht und was mit ihnen geschieht). Erkennt die Endung nicht, ist das Sache von speichere."""
    import io

    art = next((a for a, e in ENDUNGEN.items() if name.lower().endswith(e)), None)
    if art in ("docx", "xlsx"):
        wichtig = "word/document.xml" if art == "docx" else "xl/workbook.xml"
        if inhalt.startswith(_OLE):
            raise ValueError(f"Die {_ART_NAME[art]}-Datei ist mit einem Kennwort geschützt oder im alten Format gespeichert. Bitte ohne Kennwortschutz als {ENDUNGEN[art]} speichern und noch einmal hochladen.")
        try:
            with zipfile.ZipFile(io.BytesIO(inhalt)) as z:
                zu_gross = sum(i.file_size for i in z.infolist()) > MAX_ENTPACKT  # steht im Verzeichnis: geprüft, bevor etwas entpackt wird
                if not zu_gross and (z.testzip() is not None or wichtig not in z.namelist()):
                    raise zipfile.BadZipFile
        except (zipfile.BadZipFile, OSError, ValueError, KeyError, NotImplementedError):
            raise ValueError(f"Die {_ART_NAME[art]}-Datei ist beschädigt und lässt sich nicht öffnen. Bitte die Datei im Programm öffnen, neu speichern und noch einmal hochladen.") from None
        if zu_gross:
            raise ValueError(f"Die {_ART_NAME[art]}-Datei ist entpackt zu groß. Bitte eine kleinere Datei hochladen, zum Beispiel ohne eingebettete Bilder.")
    elif art == "pdf":
        from pypdf import PdfReader

        try:
            r = PdfReader(io.BytesIO(inhalt))
            if r.is_encrypted:
                raise ValueError("Die PDF ist durch ein Kennwort geschützt. Bitte eine Fassung ohne Kennwortschutz hochladen.")
            seiten = B._text_der_seiten(r)
        except ValueError:
            raise
        except Exception:  # noqa: BLE001  pypdf wirft je nach Schaden sehr verschiedene Fehler
            raise ValueError("Die PDF ist beschädigt und lässt sich nicht öffnen. Bitte die Datei neu erzeugen und noch einmal hochladen.") from None
        bild = B.bildseiten(r, seiten)
        if bild:
            n = len(bild)
            if B.ocr_verfuegbar():
                grenze = f" Gelesen werden nur die ersten {B.OCR_MAX_SEITEN}." if n > B.OCR_MAX_SEITEN else ""
                return [f"{n} Seite(n) ohne Textschicht (vermutlich gescannt): beim Lesen wird die Texterkennung verwendet, das Ergebnis bitte prüfen.{grenze}"]
            return [f"{n} Seite(n) ohne Textschicht (vermutlich gescannt): die Texterkennung ist nicht eingerichtet, diese Seite(n) bleiben ungelesen."]
    return []


def zulaessiger_name(name: str) -> str:
    """Ein üblicher Dateiname in der Form, die der Dienst speichert: „Angebot Müller & Söhne.docx“ → „Angebot Müller _ Söhne.docx“, Umlaute eines Mac zusammengesetzt. Was wie ein Pfad aussieht, bleibt, wie es ist,
    und wird danach abgelehnt."""
    name = unicodedata.normalize("NFC", name).strip()
    if not name or ".." in name or re.search(r"[/\\\x00-\x1f]", name) or DATEINAME.fullmatch(name):
        return name
    stamm, punkt, endung = name.rpartition(".")
    stamm = re.sub(r"^\W+", "", re.sub(r"[^\w .()-]", "_", stamm)).strip() or "Datei"
    return stamm[: 78 - len(endung)].rstrip() + punkt + endung


def speichere(ordner: Path, name: str, inhalt: bytes) -> str:
    """Eine hochgeladene Datei in den Ordner der Sitzung: Endung aus der Liste, Kopf passt zur Endung, Größe begrenzt, nie über eine vorhandene."""
    art = next((a for a, e in ENDUNGEN.items() if name.lower().endswith(e)), None)
    if art is None:
        raise ValueError("Zulässig sind Word (.docx), Excel (.xlsx), PDF (.pdf) und E-Rechnung (.xml).")
    if not inhalt or len(inhalt) > MAX_BYTES:
        raise ValueError(f"Die Datei ist leer oder größer als {MAX_BYTES // (1024 * 1024)} MB.")
    if not inhalt.lstrip(b"\xef\xbb\xbf \r\n\t").startswith(_MAGIE[art]):
        raise ValueError("Der Inhalt passt nicht zur Endung der Datei. Bitte die richtige Datei auswählen.")
    pruefe_platz(ordner, len(inhalt))
    ordner.mkdir(parents=True, exist_ok=True)
    p = _pfad(ordner, name, vorhanden=False)
    p.write_bytes(inhalt)
    return p.name


# ---------------------------------------------------------------- Ausführung
def _zellwert(v):
    """A text that is a plain number in the way of the office ("200", "1.234,56", "-12,50") is stored as a number, so that sums over the cell work; everything else stays text. A code with a leading zero
    ("007", "0123") stays text: it is a code, not an amount."""
    if isinstance(v, str) and not v.startswith("=") and not re.fullmatch(r"-?0\d+", v.strip()):
        d = B.lies_zahl(v) if re.fullmatch(r"[-+]?[\d.,' \u2019]+", v.strip()) else None
        if d is not None:
            return int(d) if d == d.to_integral_value() else float(d)
    return v


def _geld(w: G.Wert) -> str:
    return f"{G.zeige(w.betrag)} {w.waehrung}"


def _summen_text(s: dict[str, G.Wert]) -> str:
    return f"Netto {_geld(s['gesamt_netto'])}, Umsatzsteuer {_geld(s['steuer'])}, Brutto {_geld(s['gesamt_brutto'])}"


def _kuerze(t: str) -> str:
    return t if len(t) <= MAX_TEXT else t[:MAX_TEXT] + GEKUERZT


def _rechnung(r: B.Rechnung) -> str:
    kopf = f"E-Rechnung {r.nummer} vom {r.datum.strftime('%d.%m.%Y')}, {r.waehrung}, von {r.verkaeufer.name} an {r.kaeufer.name}"
    def zahl(x: Decimal) -> str:
        return f"{x.normalize():f}".replace(".", ",")

    zeilen = [f"{i}. {p.bezeichnung}: Menge {zahl(p.menge)} × Einzelpreis {G.zeige(p.einzelpreis)} {r.waehrung}{'' if p.je == 1 else f' je {zahl(p.je)}'} = {G.zeige(p.netto)} {r.waehrung} netto, {zahl(p.satz)} % Umsatzsteuer"
              for i, p in enumerate(r.positionen, 1)]
    return "\n".join([kopf, *zeilen, _summen_text(r.summen())])


_QR_KOPF = re.compile(r"Zahlteil|Empfangsschein|Section de paiement|Récépissé|Sezione di pagamento|Ricevuta|Payment part", re.I)
_CH_IBAN = re.compile(r"\b(?:CH|LI)\d{2}(?:\s?[0-9A-Z]{4}){4}\s?[0-9A-Z]\b")
_QR_REFERENZ = re.compile(r"(?<!\d)(?:\d{2}(?:\s\d{5}){5}|\d{27})(?!\d)")


def _qr_hinweise(seiten: list[str]) -> list[str]:
    """The payment part of a Swiss QR-bill (text of the page): the check digits of its IBAN and QR reference, nothing else. Only a page that names itself payment part or receipt is looked at, so an IBAN in a letter
    or a contract is not judged. A QR-IBAN goes with a QR reference; an ordinary IBAN with a creditor reference or none."""
    hinweise: list[str] = []
    for text in seiten:
        if not _QR_KOPF.search(text):
            continue
        ibans = list(dict.fromkeys(re.sub(r"\s+", "", m.group(0)) for m in _CH_IBAN.finditer(text)))
        referenzen = list(dict.fromkeys(m.group(0) for m in _QR_REFERENZ.finditer(text)))
        hinweise += [f"IBAN {i} im Zahlteil hat keine gültige Prüfziffer oder Länge" for i in ibans if not D.iban_valid(i)]
        hinweise += [f"QR-Referenz {r} im Zahlteil hat keine gültige Prüfziffer" for r in referenzen if not D.qr_reference_valid(r)]
        if any(D.is_qr_iban(i) for i in ibans) and not any(D.qr_reference_valid(r) for r in referenzen):
            hinweise.append("Zum Zahlteil mit QR-IBAN gehört eine QR-Referenz; im Text steht keine gültige")
    return list(dict.fromkeys(hinweise))


def ki_hinweis(text: str, datei: str = "") -> list[str]:
    """Höchstens eine Zeile: Im Text steht ein Satz, der sich an ein KI-Programm richtet und den das Modell nicht zu sehen bekommt (verify.neutralise); der Satz selbst wird nicht wiederholt. Mit `datei` zur
    beantworteten Frage, ohne für die Faktenkarte."""
    glatt = unicodedata.normalize("NFKC", text)
    if "".join(glatt.split()).isprintable() and not V.ADDRESSED.search(glatt):  # ohne unsichtbare Zeichen ist das schon das Ergebnis von neutralise, an einem langen Dokument in einem Bruchteil der Zeit
        return []
    if not (n := len(set(V.neutralise(text)[1]))):
        return []
    wo = f"In der Datei „{datei}“" if datei and not V.angesprochen(datei) else "In der Datei"
    was = f"{wo} {'ist ein Satz' if n == 1 else 'sind Sätze'} an ein KI-Programm gerichtet; {'er' if n == 1 else 'sie'}"
    if datei:
        return [f"{was} {'wurde' if n == 1 else 'wurden'} nicht befolgt und {'fehlt' if n == 1 else 'fehlen'} in der Auswertung, bitte bei Bedarf in der Datei nachlesen."]
    return [f"{was} {'wird' if n == 1 else 'werden'} nicht befolgt und {'fehlt' if n == 1 else 'fehlen'} in den Antworten"]


def _verborgen_hinweis(was: str, datei: str) -> list[str]:
    if not was:
        return []
    satz = "Die Datei{} enthält Inhalte, die beim Öffnen nicht zu sehen sind{}; sie können in die Antwort eingeflossen sein, bitte in der Datei prüfen."
    zeile = satz.format(f" „{datei}“", f" ({was})")
    return [satz.format("", "") if V.angesprochen(zeile) else zeile]  # Datei- und Blattnamen sind fremder Text


def _blattliste(verborgen: dict[str, str], hoechstens: int = 5) -> str:
    teile = [f"{was} „{b}“" if was == B.BLATT_WEG else f"im Blatt „{b}“ {was}" for b, was in verborgen.items()]
    return "; ".join(teile[:hoechstens]) + (f" und {len(teile) - hoechstens} weitere" if len(teile) > hoechstens else "")


MAX_FORMELN = 40  # je Blatt genannt; darüber sind es gleiche Formeln je Zeile


def _zellentext(v: object, fmt: str) -> str:
    """Der Wert in der Schreibweise des Büros: 7,90 statt 7.9, 19 % statt 0.19, 15.01.2027 statt 2027-01-15 00:00:00."""
    if isinstance(v, datetime):
        return v.strftime("%d.%m.%Y" if (v.hour, v.minute) == (0, 0) else "%d.%m.%Y %H:%M")
    if isinstance(v, date):
        return v.strftime("%d.%m.%Y")
    if isinstance(v, bool):
        return "wahr" if v else "falsch"
    if isinstance(v, (int, float, Decimal)):
        x = Decimal(str(v))
        if "%" in fmt:
            return f"{(x * 100).normalize():f}".replace(".", ",") + " %"
        if x == x.to_integral_value() and ".00" not in fmt:
            return f"{x:.0f}"
        return f"{x:.2f}".replace(".", ",") if x == x.quantize(Decimal("0.01")) or ".00" in fmt else f"{x.normalize():f}".replace(".", ",")
    return " ".join(str(v).split()).replace("|", "/")


def _blatttext(name: str, zellen: dict[str, object], verborgen: str, ergebnisse: dict[str, tuple[object, str]]) -> str:
    """Ein Blatt als Tabelle mit Zeilennummern und Spaltenbuchstaben, bei Formeln mit dem Ergebnis; die Formeln stehen darunter. Als eine einzige Zeile aus Zelladressen verstand das Modell eine Bestandsliste nicht
    (Lauf 51180907907). Ein Vermerk und eine Zelle, die sich an ein KI-Programm richtet, stehen in einer eigenen Zeile: Der Kern nimmt den ganzen Satz heraus."""
    from openpyxl.utils.cell import coordinate_to_tuple, get_column_letter

    kopf = f"[{name}]" + (f" ({verborgen})" if verborgen else "")
    if not zellen:
        return kopf
    spalten, reihen, formeln, einzeln = {}, {}, [], []
    for adresse, roh in zellen.items():
        zeile, spalte = coordinate_to_tuple(adresse)
        wert, fmt = ergebnisse.get(adresse, (roh, ""))
        text = _zellentext(wert, fmt)
        if isinstance(roh, str) and roh.startswith("="):
            formeln.append(f"{adresse} {roh}")
        if V.angesprochen(text):
            einzeln.append(f"{adresse}={text}")
            continue
        spalten[spalte] = get_column_letter(spalte)
        reihen.setdefault(zeile, {})[spalte] = text
    folge = sorted(spalten)
    zeilen = [kopf, "| Zeile | " + " | ".join(spalten[s] for s in folge) + " |"] if folge else [kopf]
    zeilen += [f"| {z} | " + " | ".join(reihen[z].get(s, "") for s in folge) + " |" for z in sorted(reihen)]
    if formeln:
        zeilen.append("Formeln: " + "; ".join(formeln[:MAX_FORMELN]) + (f" und {len(formeln) - MAX_FORMELN} weitere" if len(formeln) > MAX_FORMELN else ""))
    return "\n".join([*zeilen, *einzeln])


_SYNTAX = {"CII": "XRechnung/ZUGFeRD CII", "UBL": "XRechnung UBL", "ebInterface": "ebInterface, Österreich"}


def _kopfsummen(inv: E.Invoice, herkunft: str) -> tuple[str, list[G.Wert]]:
    """Kopfsummen einer gelesenen E-Rechnung als Satz und als geschützte Werte; fehlt Währung oder ein Betrag, steht er nicht im Satz und nicht in den Werten (nichts wird ergänzt)."""
    teile, werte = [], []
    if inv.currency:
        for schluessel, betrag, wort, bedeutung in (("gesamt_netto", inv.net, "Netto", "netto"), ("steuer", inv.tax, "Umsatzsteuer", "steuer"), ("gesamt_brutto", inv.gross, "Brutto", "brutto")):
            if betrag is not None:
                w = G.Wert(schluessel, betrag, inv.currency, bedeutung, herkunft)
                werte.append(w)
                teile.append(f"{wort} {_geld(w)}")
    return ", ".join(teile), werte


def kopf_gegen_positionen(inv: E.Invoice, r: B.Rechnung) -> str:
    """Ein Satz, wenn die Kopfsummen des Dokuments nicht die Summen seiner Positionen sind; sonst leer. Beides kann richtig sein (Nachlass oder Zuschlag auf die ganze Rechnung): entschieden wird es nicht."""
    s = r.summen()
    paare = ((inv.net, s["gesamt_netto"]), (inv.tax, s["steuer"]), (inv.gross, s["gesamt_brutto"]))
    if all(kopf is None or kopf == w.betrag for kopf, w in paare):
        return ""
    return f"Die Positionen allein ergeben {_summen_text(s)}; im Kopf der Rechnung stehen andere Summen (Nachlass, Zuschlag oder Fehler im Dokument)"


def _datum_de(iso: str) -> str:
    try:
        return date.fromisoformat(iso).strftime("%d.%m.%Y")
    except ValueError:
        return iso


def _kopf_rechnung(inv: E.Invoice, herkunft: str) -> tuple[str, list[G.Wert]]:
    summen, werte = _kopfsummen(inv, herkunft)
    kopf = f"E-Rechnung {inv.number or '(ohne Nummer)'}" + (f" vom {_datum_de(inv.issue_date)}" if inv.issue_date else " ohne Datum") + f" ({_SYNTAX[inv.syntax]})"
    if inv.seller or inv.buyer:
        kopf += f", von {inv.seller or 'unbekannt'} an {inv.buyer or 'unbekannt'}"
    hinweise = "".join(f"\nHinweis zur Prüfung: {p}" for p in inv.problems)
    return kopf + (": " + summen if summen else "") + hinweise, werte


def _pruefe_datei(pfad: Path, art: str) -> None:
    """Die Datei ist, was ihre Endung sagt, und nicht gefährlich groß: ein Zip (Word, Excel) muss sich öffnen lassen und darf entpackt nicht über MAX_ENTPACKT wachsen, ein PDF darf nicht
    verschlüsselt sein und nicht über MAX_SEITEN Seiten haben."""
    if not pfad.is_file() or not _lesbar(pfad):
        raise LookupError(f"Die Datei „{pfad.name}“ gibt es in diesem Gespräch nicht")
    if art in ("docx", "xlsx"):
        try:
            with zipfile.ZipFile(pfad) as z:
                if z.testzip() is not None or sum(i.file_size for i in z.infolist()) > MAX_ENTPACKT:
                    raise ValueError(f"Die Datei „{pfad.name}“ ist beschädigt oder entpackt zu groß")
                if not any(n.startswith("word/" if art == "docx" else "xl/") for n in z.namelist()):
                    raise ValueError(f"Die Datei „{pfad.name}“ ist keine {'Word' if art == 'docx' else 'Excel'}-Datei")
        except zipfile.BadZipFile:
            raise ValueError(f"Die Datei „{pfad.name}“ ist beschädigt oder keine {'Word' if art == 'docx' else 'Excel'}-Datei") from None
    elif art == "pdf":
        from pypdf import PdfReader

        r = PdfReader(str(pfad))
        if r.is_encrypted:
            raise ValueError(f"Die PDF-Datei „{pfad.name}“ ist verschlüsselt; ich öffne sie nicht")
        if len(r.pages) > MAX_SEITEN:
            raise ValueError(f"Die PDF-Datei „{pfad.name}“ hat mehr als {MAX_SEITEN} Seiten")


_ART = {"DocxLesen": "docx", "DocxErsetzen": "docx", "XlsxLesen": "xlsx", "XlsxAendern": "xlsx", "XlsxBerechnen": "xlsx", "PdfLesen": "pdf", "PdfAendern": "pdf", "ErechnungLesen": "xml", "ErechnungAendern": "xml"}


def fuehre_aus(auftrag: BaseModel, ordner: Path) -> Ergebnis:
    """Führt einen geprüften Auftrag aus. LookupError (Datei, Blatt, Text, Position nicht vorhanden) und ValueError (nicht zulässig, nicht berechenbar, Datei beschädigt) sind Meldungen für die Person,
    kein Absturz: was eine Bibliothek an einer kaputten Datei wirft, wird zu einem Satz."""
    art = _ART.get(type(auftrag).__name__)
    quelle = getattr(auftrag, "datei", "")
    try:
        if art and quelle:
            _pruefe_datei(_pfad(ordner, quelle, True), art)
        if getattr(auftrag, "ziel", None):  # an order that writes a new file: room first, then a check that the result did not push the folder over the limit
            pruefe_platz(ordner, _pfad(ordner, quelle, True).stat().st_size if quelle else 0)
        erg = _ausfuehren(auftrag, ordner)
        if type(auftrag).__name__.endswith("Lesen"):
            erg.hinweise += ki_hinweis(erg.text, quelle)
        if erg.dateien and belegt(ordner) > MAX_GESAMT:
            for n in erg.dateien:
                _pfad(ordner, n, True).unlink(missing_ok=True)
            raise ValueError(f"Das Ergebnis würde die Dateien dieses Gesprächs über {MAX_GESAMT // (1024 * 1024)} MB bringen; es wurde nicht gespeichert")
        return erg
    except (LookupError, ValueError) as e:
        if type(e).__name__ == "EbInterfaceError":
            raise ValueError(f"Die Datei „{quelle}“ ist eine ältere ebInterface-Rechnung (vor Fassung 5.0); diese Fassung lese ich nicht. Gelesen werden ebInterface 5.0, 6.0 und 6.1, XRechnung und ZUGFeRD (CII) sowie XRechnung (UBL)") from None
        if type(e) is KeyError or (art == "xml" and type(e).__name__ == "EInvoiceError"):  # a missing part inside a file, or a document that is no e-invoice: one sentence, not the parser's English
            raise ValueError(f"Die Datei „{quelle}“ ist beschädigt oder keine lesbare E-Rechnung (gelesen werden XRechnung und ZUGFeRD als CII, XRechnung als UBL und ebInterface 5.0 bis 6.1)" if art == "xml" else f"Die Datei „{quelle}“ ist beschädigt oder hat nicht das erwartete Format") from None
        raise
    except Exception as e:  # noqa: BLE001 – what the libraries throw at a damaged file (zip, xml, pdf, number formats) is one sentence for the person; their text may hold content and is not shown
        if type(e).__module__.split(".")[0] in ("zipfile", "pypdf", "lxml", "docx", "openpyxl", "decimal", "xml", "struct") or isinstance(e, (AttributeError, TypeError, IndexError, EOFError, InvalidOperation, ZeroDivisionError, OverflowError)):
            raise ValueError(f"Die Datei „{quelle or 'neue Datei'}“ ist beschädigt, hat nicht das erwartete Format oder enthält eine Angabe, die ich nicht verarbeiten kann") from None
        raise


def _ausfuehren(auftrag: BaseModel, ordner: Path) -> Ergebnis:
    a = auftrag
    if isinstance(a, DocxLesen):
        d = B.lies_docx(_pfad(ordner, a.datei, True), kennzeichnen=True)
        tab = "\n".join(" | ".join(z) for t in d["tabellen"] for z in t)
        text = _kuerze("\n".join(x for x in d["absaetze"] if x.strip()) + (("\nTabellen:\n" + tab) if tab else ""))
        for titel, zeilen in (("Kopfzeile", d["kopfzeilen"]), ("Fußzeile", d["fusszeilen"]), ("Fußnoten", d["fussnoten"]), ("Kommentare", d["kommentare"])):
            if zeilen:
                text += f"\n{titel}: " + " | ".join(zeilen)
        if d["aenderungen"]:
            text += f"\nHinweis: Die Datei enthält {d['aenderungen']} nachverfolgte Änderung(en); eingefügter Text steht oben, gelöschter nicht."
        return Ergebnis(text=text, hinweise=_verborgen_hinweis(", ".join(dict.fromkeys(f["art"] for f in d["verborgen"])), a.datei))
    if isinstance(a, DocxErsetzen):
        quelle, ziel = _pfad(ordner, a.datei, True), _pfad(ordner, a.ziel, False)
        zaehler = B.aendere_docx(quelle, ziel, a.ersetzungen)
        return Ergebnis(text="Ersetzt in neuer Datei " + a.ziel + ": " + "; ".join(f"„{k}“ {n}-mal" for k, n in zaehler.items()) + ". Die Quelle blieb unverändert.", dateien=[a.ziel])
    if isinstance(a, XlsxLesen):
        blaetter = B.lies_xlsx(_pfad(ordner, a.datei, True))
        je_blatt: dict[str, dict] = {}
        for (blatt, adresse), wert in B.ergebnisse_xlsx(_pfad(ordner, a.datei, True)).items():
            je_blatt.setdefault(blatt, {})[adresse] = wert
        return Ergebnis(text=_kuerze("\n".join(_blatttext(b, z, blaetter.verborgen.get(b, ""), je_blatt.get(b, {})) for b, z in blaetter.items())), hinweise=_verborgen_hinweis(_blattliste(blaetter.verborgen), a.datei))
    if isinstance(a, XlsxAendern):
        quelle, ziel = _pfad(ordner, a.datei, True), _pfad(ordner, a.ziel, False)
        B.aendere_xlsx(quelle, ziel, {(c.blatt, c.zelle): _zellwert(c.wert) for c in a.aenderungen})
        return Ergebnis(text=f"{len(a.aenderungen)} Zelle(n) geändert in neuer Datei {a.ziel}; Formeln und Formate der übrigen Zellen bleiben. Die Quelle blieb unverändert.", dateien=[a.ziel])
    if isinstance(a, XlsxBerechnen):
        from openpyxl.utils.cell import coordinate_to_tuple

        werte = B.berechne_xlsx(_pfad(ordner, a.datei, True))
        if not werte:
            return Ergebnis(text="Die Datei enthält keine Formeln.")
        belegt: dict[str, list[tuple[int, int]]] = {}
        for b, z in werte:
            belegt.setdefault(b, []).append(coordinate_to_tuple(z))
        verborgen = _blattliste(B.verborgen_xlsx(_pfad(ordner, a.datei, True), belegt))
        text = "Berechnete Formelzellen: " + "; ".join(f"{b}!{z} = {G.zeige(v)}" for (b, z), v in sorted(werte.items())) + (f"\nDavon beim Öffnen nicht sichtbar: {verborgen}" if verborgen else "")
        return Ergebnis(text=text, hinweise=_verborgen_hinweis(verborgen, a.datei))
    if isinstance(a, PdfLesen):
        d = B.lies_pdf(_pfad(ordner, a.datei, True))
        felder = "\nFormularfelder: " + "; ".join(f"{k}={v}" for k, v in d["felder"].items()) if d["felder"] else ""
        text = _kuerze("\n".join(f"[Seite {i}] {t.strip()}" for i, t in enumerate(d["seiten"], 1)) + felder)
        text += "".join(f"\nHinweis zur Prüfung (QR-Rechnung): {h}" for h in _qr_hinweise(d["seiten"]))
        text += "".join(f"\nHinweis zur Prüfung (Texterkennung): {h}" for h in d.get("hinweise", []))
        eingebettet = B.eingebettete_rechnung(_pfad(ordner, a.datei, True))
        if eingebettet is None:
            return Ergebnis(text=text)
        satz, werte = _kopf_rechnung(eingebettet, "eingebettete E-Rechnung der PDF-Datei (Kopfsummen)")
        return Ergebnis(text=text + "\nEingebettete Rechnungsdaten der Datei: " + satz, werte=werte)
    if isinstance(a, PdfAendern):
        quelle, ziel = _pfad(ordner, a.datei, True), _pfad(ordner, a.ziel, False)
        B.aendere_pdf(quelle, ziel, a.felder or None, tuple(a.entferne_seiten), a.stempel)
        return Ergebnis(text=f"PDF geändert in neuer Datei {a.ziel}. Die Quelle blieb unverändert.", dateien=[a.ziel])
    if isinstance(a, ErechnungBauen):
        ziel = _pfad(ordner, a.ziel, False)
        r = B.Rechnung(a.nummer, a.datum, a.waehrung, B.Partei(**a.verkaeufer.model_dump()), B.Partei(**a.kaeufer.model_dump()),
                       [B.Position(p.bezeichnung, p.menge, p.einzelpreis, p.satz) for p in a.positionen], a.iban)
        xml = B.baue_rechnung(r)
        zurueck = B.lies_rechnung(xml)
        s = zurueck.summen()
        if s != r.summen():
            raise ValueError("Die gelesene E-Rechnung hat andere Summen als die gerechneten; sie wurde nicht geschrieben")
        ziel.write_bytes(xml)
        return Ergebnis(text=f"E-Rechnung {a.nummer} (EN 16931, CII) gebaut und zurückgelesen: {_summen_text(s)}. Datei {a.ziel}.", dateien=[a.ziel], werte=list(s.values()))
    if isinstance(a, ErechnungLesen):
        xml = _pfad(ordner, a.datei, True).read_bytes()
        inv = E.parse(xml)  # DOCTYPE/ENTITY, ebInterface und Nicht-Rechnungen enden hier mit einem klaren Grund
        if inv.syntax != "CII":
            satz, werte = _kopf_rechnung(inv, "E-Rechnung der Datei (Kopfsummen)")
            return Ergebnis(text=satz + "\nDie Einzelpositionen dieses Formats liste ich nicht auf.", werte=werte)
        r = B.lies_rechnung(xml)
        hinweise = "".join(f"\nHinweis zur Prüfung: {p}" for p in inv.problems)
        if (abweichung := kopf_gegen_positionen(inv, r)):  # Nachlass, Zuschlag oder Fehler: es gelten die Kopfsummen des Dokuments, nicht die Rechnung aus den Positionen
            satz, werte = _kopfsummen(inv, "E-Rechnung der Datei (Kopfsummen)")
            zeilen = _rechnung(r).rsplit("\n", 1)[0]
            return Ergebnis(text=f"{zeilen}\n{satz}{hinweise}\nHinweis zur Prüfung: {abweichung}", werte=werte)
        return Ergebnis(text=_rechnung(r) + hinweise, werte=list(r.summen().values()))
    if isinstance(a, ErechnungAendern):
        quelle, ziel = _pfad(ordner, a.datei, True), _pfad(ordner, a.ziel, False)
        neu = B.aendere_rechnung(quelle.read_bytes(), a.position, menge=a.menge, einzelpreis=a.einzelpreis, satz=a.satz)
        s = B.lies_rechnung(neu).summen()
        ziel.write_bytes(neu)
        return Ergebnis(text=f"Position {a.position} geändert in neuer Datei {a.ziel}; neue Summen: {_summen_text(s)}. Die Quelle blieb unverändert.", dateien=[a.ziel], werte=list(s.values()))
    raise ValueError("Unbekannter Auftrag")


def fuehre_aus_dict(doc: dict, ordner: Path) -> Ergebnis:
    return fuehre_aus(pruefe(doc), ordner)


WERKZEUG_BESCHREIBUNG = ("Bürodateien dieses Gesprächs (Word, Excel, PDF, E-Rechnung) lesen oder in einer NEUEN Datei ändern; die Quelle bleibt. args = [ein JSON-Objekt mit \"aktion\" und den Feldern der Aktion]. "
                         "Aktionen: docx_lesen{datei} · docx_ersetzen{datei, ersetzungen{alt:neu}, ziel} · xlsx_lesen{datei} · xlsx_aendern{datei, aenderungen[{blatt, zelle, wert}], ziel} · xlsx_berechnen{datei} · "
                         "pdf_lesen{datei} · pdf_aendern{datei, felder{}, entferne_seiten[], stempel, ziel} · erechnung_bauen{nummer, datum JJJJ-MM-TT, waehrung EUR|CHF, verkaeufer{name,strasse,plz,ort,land DE|AT|CH,ust_id}, kaeufer{…}, positionen[{bezeichnung,menge,einzelpreis,satz}], iban, ziel .xml} · "
                         "erechnung_lesen{datei} · erechnung_aendern{datei, position, menge, einzelpreis, satz, ziel}. Summen und Beträge rechnet das Programm; sie stehen im Ergebnis und nur sie gelten")


def werkzeug_aufruf(ordner: Path, json_text: str) -> str:
    """Der Aufruf aus dem Kern: JSON-Text rein, Ergebnistext raus; jede Ablehnung ist ein ValueError mit einem Satz für die Person."""
    import json

    try:
        doc = json.loads(json_text)
    except ValueError:
        raise ValueError("Das Argument ist kein JSON-Objekt") from None
    if not isinstance(doc, dict):
        raise ValueError("Das Argument ist kein JSON-Objekt")
    try:
        erg = fuehre_aus(pruefe(doc), ordner)
        if erg.text.endswith(GEKUERZT):
            erg.hinweise.append(f"Die Datei „{doc.get('datei')}“ ist lang: Für diese Antwort wurde nur ihr Anfang gelesen (rund {MAX_TEXT:,} Zeichen). Was weiter hinten steht, fehlt.".replace(",", "."))
        if erg.hinweise:
            B.merke_hinweise(ordner, erg.hinweise)
        return erg.text
    except ValidationError as e:
        raise ValueError(fehlertext(e)) from None
    except LookupError as e:
        raise ValueError(str(e.args[0]) if e.args else "nicht gefunden") from None


def nachrechenform(ordner: Path, datei: str, text: str) -> str:
    """Die Form, in der das Programm einen Beleg nachrechnet (vyvy_core/nachrechnung.py): eine PDF nach ihrer Lage auf der Seite, mit Tabellen über den Seitenwechsel; alles andere so, wie es das Modell liest."""
    if not datei.lower().endswith(".pdf"):
        return text
    try:
        lage = B.lies_pdf(_pfad(ordner, datei, True)).get("lage") or ""
    except Exception:  # noqa: BLE001  gelesen ist die Datei schon, hier geht es nur um die zweite Form
        return text
    return f"[Seite 1] {lage}" if lage else text


def hinweise_der_frage(ordner: Path) -> list[str]:
    """Was die Person zu den Dateien wissen soll, die `werkzeug_aufruf` für die laufende Frage in diesem Ordner (ein Gespräch) gelesen hat: fertige Sätze ohne Doppelte. Danach ist die Liste leer."""
    return B.nimm_hinweise(ordner)
