"""Universal input engine: recognise the REAL format of a file, handle it safely, extract text with references, and never lose anything silently.

Order of work for every file: size limit -> detect the format from the content (the file name is only a hint) -> safety checks (encryption, macros, archive bombs, path
traversal, DOCTYPE in XML) -> extraction by a replaceable handler -> result with status, units (each with a reference such as 'Datei.xlsx, Blatt1!B3') and warnings.

Statuses: ok, partial (some content was not extracted, listed in warnings), unsupported, encrypted, corrupt, dangerous, too_large, adapter_missing (the format needs a media or document
adapter that is not installed: PDF text, OCR, audio, images, video). A refusal always names its reason; nothing is skipped without a warning.

Standard library only for text, CSV, JSON, XML, HTML, EML, DOCX, XLSX, PPTX and OpenDocument. PDF, scans, images, audio and video go through adapters (docling or pypdf, an OCR engine,
whisper.cpp, a vision model); their licences, sizes, RAM and German quality are measured before they are enabled.
"""

from __future__ import annotations

import csv
import email
import email.policy
import io
import json
import re
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from xml.etree import ElementTree as ET

from . import einvoice

MAX_BYTES = 50 * 1024 * 1024
MAX_UNCOMPRESSED = 200 * 1024 * 1024
MAX_RATIO = 100
MAX_ENTRIES = 2000
ZIP_KINDS = {"docx", "xlsx", "pptx", "odt", "ods", "odp", "docm", "xlsm", "pptm", "zip"}
MACRO_KINDS = {"docm", "xlsm", "pptm"}


@dataclass
class Unit:
    ref: str
    text: str


@dataclass
class Extraction:
    kind: str
    status: str
    name: str = ""
    units: list[Unit] = field(default_factory=list)
    tables: dict[str, list[list[str]]] = field(default_factory=dict)
    structured: dict | None = None
    warnings: list[str] = field(default_factory=list)
    reason: str = ""
    attachments: list[str] = field(default_factory=list)

    def text(self) -> str:
        return "\n".join(u.text for u in self.units)


def detect(data: bytes, name: str = "") -> tuple[str, str]:
    """(kind, why). The content decides; the extension only breaks ties between container formats."""
    head = data[:16]
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if head.startswith(b"%PDF"):
        return "pdf", "magic %PDF"
    if head.startswith(b"\x89PNG"):
        return "png", "magic PNG"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg", "magic JPEG"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif", "magic GIF"
    if head[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav", "magic RIFF/WAVE"
    if head[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "magic RIFF/WEBP"
    if head[:3] == b"ID3" or head[:2] in (b"\xff\xfb", b"\xff\xf3"):
        return "mp3", "magic MP3"
    if head[:4] == b"fLaC":
        return "flac", "magic FLAC"
    if head[:4] == b"OggS":
        return "ogg", "magic Ogg"
    if data[4:8] == b"ftyp":
        return ("m4a" if ext == "m4a" else "mp4"), "magic ftyp"
    if head[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return {"doc": "doc", "xls": "xls", "ppt": "ppt", "msg": "msg"}.get(ext, "ole"), "magic OLE compound file"
    if head[:2] == b"PK":
        return _zip_kind(data, ext), "magic ZIP"
    if head[:6] == b"7z\xbc\xaf\x27\x1c" or head[:4] == b"Rar!":
        return "archive", "magic 7z/RAR"
    if head[:2] == b"\x1f\x8b":
        return "gzip", "magic gzip"
    try:
        text = data[:200_000].decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = data[:200_000].decode("cp1252")
        except UnicodeDecodeError:
            return "binary", "not text, no known magic"
    low = text.lstrip("﻿ \r\n\t").lower()
    if low.startswith("<?xml") or low.startswith("<rsm:") or low.startswith("<invoice") or low.startswith("<ubl"):
        return "xml", "XML declaration or root"
    if low.startswith("<!doctype html") or low.startswith("<html") or "<body" in low[:2000]:
        return "html", "HTML markup"
    if re.match(r"(?im)^(from|received|return-path|mime-version|subject|date):", text):
        return "eml", "mail headers"
    if low[:1] in "{[":
        try:
            json.loads(data.decode("utf-8", "replace"))
            return "json", "valid JSON"
        except ValueError:
            pass
    lines = [ln for ln in text.splitlines()[:20] if ln.strip()]
    for delim in (";", "\t", "|", ","):
        counts = [ln.count(delim) for ln in lines]
        if len(counts) >= 2 and counts[0] >= 1 and len(set(counts)) == 1 and (ext == "csv" or delim != "," or counts[0] >= 2):
            return "csv", f"{counts[0] + 1} columns separated by {delim!r} in every line"
    return "text", "plain text"


def _zip_kind(data: bytes, ext: str) -> str:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        names = set(z.namelist())
    except zipfile.BadZipFile:
        return "corrupt-zip"
    if "mimetype" in names:
        m = z.read("mimetype")[:100]
        for sub, kind in ((b"opendocument.text", "odt"), (b"opendocument.spreadsheet", "ods"), (b"opendocument.presentation", "odp")):
            if sub in m:
                return kind
    if "[Content_Types].xml" in names:
        if "word/document.xml" in names:
            return "docm" if any("vbaProject" in n for n in names) else "docx"
        if "xl/workbook.xml" in names:
            return "xlsm" if any("vbaProject" in n for n in names) else "xlsx"
        if "ppt/presentation.xml" in names:
            return "pptm" if any("vbaProject" in n for n in names) else "pptx"
        if "EncryptedPackage" in names:
            return "ooxml-encrypted"
    return "zip"


def _zip_safety(data: bytes) -> str | None:
    """None when the archive is harmless to open; otherwise the reason."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return "corrupt"
    infos = z.infolist()
    if len(infos) > MAX_ENTRIES:
        return f"too many entries ({len(infos)})"
    total = sum(i.file_size for i in infos)
    if total > MAX_UNCOMPRESSED:
        return f"unpacked size {total} bytes exceeds the limit"
    if any(i.compress_size and i.file_size / i.compress_size > MAX_RATIO for i in infos):
        return "compression ratio suggests an archive bomb"
    if any(n.startswith(("/", "\\")) or ".." in n.replace("\\", "/").split("/") for n in z.namelist()):
        return "path traversal in entry names"
    if any(i.flag_bits & 0x1 for i in infos):
        return "encrypted"
    return None


class _Html(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.skip = 0
        self.links: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "template"):
            self.skip += 1
        if tag in ("p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "template"):
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.parts.append(data.strip() + " ")


def _xml_text(root: ET.Element) -> list[str]:
    return ["".join(t.text or "" for t in p.iter() if t.tag.endswith("}t") or t.tag.endswith("}text")).strip() for p in root.iter() if p.tag.endswith("}p")]


def _docx(z: zipfile.ZipFile, name: str, ex: Extraction) -> None:
    root = ET.fromstring(z.read("word/document.xml"))
    n = 0
    for p in root.iter():
        if p.tag.endswith("}p"):
            t = "".join(x.text or "" for x in p.iter() if x.tag.endswith("}t")).strip()
            if t:
                n += 1
                ex.units.append(Unit(f"{name}, Absatz {n}", t))
    if any(i.filename.startswith("word/media/") for i in z.infolist()):
        ex.warnings.append("Das Dokument enthält Bilder; ihr Inhalt wurde nicht ausgewertet.")
        ex.status = "partial"


def _xlsx(z: zipfile.ZipFile, name: str, ex: Extraction) -> None:
    shared: list[str] = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")):
            shared.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t")))
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    sheets = [s.get("name") for s in wb.iter() if s.tag.endswith("}sheet")]
    for idx, sname in enumerate(sheets, 1):
        path = f"xl/worksheets/sheet{idx}.xml"
        if path not in z.namelist():
            ex.warnings.append(f"Blatt {sname} nicht gefunden")
            ex.status = "partial"
            continue
        rows: dict[int, dict[str, str]] = {}
        for c in ET.fromstring(z.read(path)).iter():
            if c.tag.endswith("}c"):
                ref = c.get("r", "")
                v = next((x.text for x in c if x.tag.endswith("}v")), None)
                if c.get("t") == "inlineStr":  # a writer without a shared string table (constant-memory writers, some exporters): the text stands in the cell itself
                    v = "".join(t.text or "" for t in c.iter() if t.tag.endswith("}t"))
                    val = v
                elif v is None:
                    continue
                else:
                    val = shared[int(v)] if c.get("t") == "s" and v.isdigit() and int(v) < len(shared) else v
                if v is None:
                    continue
                m = re.fullmatch(r"([A-Z]+)(\d+)", ref)
                if m:
                    rows.setdefault(int(m.group(2)), {})[m.group(1)] = val
                    ex.units.append(Unit(f"{name}, {sname}!{ref}", val))
        cols = sorted({c for r in rows.values() for c in r}, key=lambda c: (len(c), c))
        ex.tables[sname] = [[rows[r].get(c, "") for c in cols] for r in sorted(rows)]
    if any(n.startswith("xl/charts/") or n.startswith("xl/media/") for n in z.namelist()):
        ex.warnings.append("Diagramme oder Bilder in der Arbeitsmappe wurden nicht ausgewertet.")
        ex.status = "partial"


def _pptx(z: zipfile.ZipFile, name: str, ex: Extraction) -> None:
    slides = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda n: int(re.findall(r"\d+", n)[0]))
    for i, n in enumerate(slides, 1):
        t = " ".join(x for x in _xml_text(ET.fromstring(z.read(n))) if x)
        if t:
            ex.units.append(Unit(f"{name}, Folie {i}", t))
    if any(n.startswith("ppt/media/") for n in z.namelist()):
        ex.warnings.append("Bilder auf Folien wurden nicht ausgewertet.")
        ex.status = "partial"


def _odf(z: zipfile.ZipFile, name: str, ex: Extraction) -> None:
    root = ET.fromstring(z.read("content.xml"))
    n = 0
    for p in root.iter():
        if p.tag.endswith("}p") or p.tag.endswith("}h"):
            t = "".join(p.itertext()).strip()
            if t:
                n += 1
                ex.units.append(Unit(f"{name}, Absatz {n}", t))


_EMBEDDED_XML_LIMIT = 2_000_000


def _embedded_einvoice(reader, name: str, ex: "Extraction") -> None:
    """A PDF that carries the XML of its own invoice (ZUGFeRD, Factur-X, XRechnung as PDF/A-3): the embedded file is read as an e-invoice and its figures become one more unit of the document, so the amounts
    of the structured part and of the visible part stand side by side. A file that is no e-invoice, is too large or has a DOCTYPE is not read; nothing is guessed."""
    try:
        files = dict(reader.attachments)
    except Exception:  # a damaged name tree is no reason to lose the text of the pages
        return
    for fname, blobs in files.items():
        if not str(fname).lower().endswith(".xml"):
            continue
        for blob in blobs[:1]:
            if not isinstance(blob, (bytes, bytearray)) or len(blob) > _EMBEDDED_XML_LIMIT or einvoice.DANGEROUS_XML.search(bytes(blob[:200_000])):
                continue
            try:
                inv = einvoice.parse(bytes(blob))
            except einvoice.EInvoiceError:
                continue
            ex.structured = {**(ex.structured or {}), "einvoice": {"syntax": inv.syntax, "number": inv.number, "issue_date": inv.issue_date, "currency": inv.currency, "seller": inv.seller, "buyer": inv.buyer,
                                                                     "net": str(inv.net), "tax": str(inv.tax), "gross": str(inv.gross), "payable": str(inv.payable), "problems": inv.problems}}
            ex.units.append(Unit(f"{name}, eingebettete Rechnungsdaten {fname}", f"Rechnung {inv.number} vom {inv.issue_date}: netto {inv.net}, Steuer {inv.tax}, brutto {inv.gross} {inv.currency}"))
            ex.warnings += inv.problems
            return


def extract(data: bytes, name: str = "") -> Extraction:
    if len(data) > MAX_BYTES:
        return Extraction("unknown", "too_large", name, reason=f"{len(data)} bytes exceed the limit of {MAX_BYTES}")
    kind, why = detect(data, name)
    ex = Extraction(kind, "ok", name)
    try:
        if kind in ("corrupt-zip",):
            return Extraction(kind, "corrupt", name, reason="ZIP container cannot be read")
        if kind == "ooxml-encrypted" or (kind == "ole" and name.lower().endswith((".docx", ".xlsx", ".pptx"))):
            return Extraction(kind, "encrypted", name, reason="encrypted Office document: a password is needed and is never guessed")
        if kind in MACRO_KINDS:
            return Extraction(kind, "dangerous", name, reason="macro-enabled Office file: not opened, macros are never executed")
        if kind in ZIP_KINDS:
            bad = _zip_safety(data)
            if bad:
                st = "encrypted" if bad == "encrypted" else ("corrupt" if bad == "corrupt" else "dangerous")
                return Extraction(kind, st, name, reason=bad)
            z = zipfile.ZipFile(io.BytesIO(data))
            if kind == "docx":
                _docx(z, name, ex)
            elif kind == "xlsx":
                _xlsx(z, name, ex)
            elif kind == "pptx":
                _pptx(z, name, ex)
            elif kind in ("odt", "ods", "odp"):
                _odf(z, name, ex)
            else:
                return Extraction(kind, "unsupported", name, reason="archive: members are not unpacked automatically; ask the user which member to open")
            return ex
        if kind == "pdf":
            if b"/Encrypt" in data[-4096:] or b"/Encrypt" in data[:4096]:
                return Extraction(kind, "encrypted", name, reason="encrypted PDF")
            try:
                import pypdf  # noqa: PLC0415
            except ImportError:
                return Extraction(kind, "adapter_missing", name, reason="PDF text extraction needs the document adapter (pypdf or docling), not installed here")
            reader = pypdf.PdfReader(io.BytesIO(data))
            empty = 0
            for i, page in enumerate(reader.pages, 1):
                t = (page.extract_text() or "").strip()
                if t:
                    ex.units.append(Unit(f"{name}, Seite {i}", t))
                else:
                    empty += 1
            if empty:
                ex.warnings.append(f"{empty} Seite(n) ohne Text (vermutlich gescannt): Texterkennung (OCR) nötig, nicht ausgeführt.")
                ex.status = "partial"
            _embedded_einvoice(reader, name, ex)
            return ex
        if kind == "wav":
            from .audio_guard import check_wav, sounds_like_something

            verdict = check_wav(data)
            if not verdict.ok:
                return Extraction(kind, "dangerous", name, reason="Audiodatei abgelehnt: " + verdict.reason)
            has_signal, why = sounds_like_something(data, verdict)
            if not has_signal:
                return Extraction(kind, "unsupported", name, reason="Audiodatei ohne Sprachsignal: " + why)
        if kind in ("png", "jpeg", "gif", "webp", "wav", "mp3", "flac", "ogg", "m4a", "mp4"):
            what = "Bild: Vision- oder OCR-Adapter" if kind in ("png", "jpeg", "gif", "webp") else "Audio/Video: Spracherkennungs-Adapter (whisper.cpp)"
            return Extraction(kind, "adapter_missing", name, reason=what + " nötig, nicht installiert")
        if kind in ("doc", "xls", "ppt", "msg", "ole"):
            return Extraction(kind, "unsupported", name, reason="altes Binärformat (OLE): bitte als DOCX, XLSX, PPTX oder PDF bereitstellen")
        if kind in ("archive", "gzip", "binary"):
            return Extraction(kind, "unsupported", name, reason="Archiv- oder Binärformat ohne Auswertung")
        text = data.decode("utf-8-sig") if _is_utf8(data) else data.decode("cp1252", "replace")
        if kind == "xml":
            if einvoice.DANGEROUS_XML.search(data[:200_000]):
                return Extraction(kind, "dangerous", name, reason="XML mit DOCTYPE oder ENTITY wird nicht gelesen")
            try:
                inv = einvoice.parse(data)
                ex.structured = {"einvoice": {"syntax": inv.syntax, "number": inv.number, "issue_date": inv.issue_date, "currency": inv.currency, "seller": inv.seller, "buyer": inv.buyer,
                                              "net": str(inv.net), "tax": str(inv.tax), "gross": str(inv.gross), "payable": str(inv.payable), "problems": inv.problems}}
                ex.units.append(Unit(f"{name}, Rechnung {inv.number}", f"Rechnung {inv.number} vom {inv.issue_date}: netto {inv.net}, Steuer {inv.tax}, brutto {inv.gross} {inv.currency}"))
                ex.warnings += inv.problems
                if inv.problems:
                    ex.status = "partial"
                return ex
            except einvoice.EInvoiceError:
                root = ET.fromstring(data)
                ex.units.append(Unit(name, " ".join(t.strip() for t in root.itertext() if t.strip())))
                return ex
        if kind == "html":
            p = _Html()
            p.feed(text)
            ex.units.append(Unit(name, re.sub(r"\n\s*\n+", "\n", "".join(p.parts)).strip()))
            return ex
        if kind == "json":
            ex.structured = json.loads(text)
            ex.units.append(Unit(name, json.dumps(ex.structured, ensure_ascii=False)[:20000]))
            return ex
        if kind == "csv":
            rows = list(csv.reader(io.StringIO(text), csv.Sniffer().sniff(text[:4096], delimiters=";,\t|")))
            ex.tables["csv"] = rows
            for i, r in enumerate(rows, 1):
                ex.units.append(Unit(f"{name}, Zeile {i}", "; ".join(r)))
            return ex
        if kind == "eml":
            msg = email.message_from_string(text, policy=email.policy.default)
            body = msg.get_body(preferencelist=("plain", "html"))
            content = body.get_content() if body is not None else ""
            if body is not None and body.get_content_type() == "text/html":
                p = _Html()
                p.feed(content)
                content = "".join(p.parts)
            ex.units.append(Unit(f"{name}, Kopf", f"Von: {msg.get('From', '')}\nAn: {msg.get('To', '')}\nBetreff: {msg.get('Subject', '')}\nDatum: {msg.get('Date', '')}"))
            ex.units.append(Unit(f"{name}, Text", content.strip()))
            ex.attachments = [a.get_filename() or "ohne Namen" for a in msg.iter_attachments()]
            if ex.attachments:
                ex.warnings.append(f"{len(ex.attachments)} Anhang/Anhänge nicht automatisch geöffnet: " + ", ".join(ex.attachments))
                ex.status = "partial"
            return ex
        ex.units.append(Unit(name, text))
        return ex
    except (zipfile.BadZipFile, ET.ParseError, KeyError, ValueError) as e:
        return Extraction(kind, "corrupt", name, reason=f"{type(e).__name__}: {str(e)[:120]}")


def _is_utf8(data: bytes) -> bool:
    try:
        data.decode("utf-8-sig")
        return True
    except UnicodeDecodeError:
        return False


def extract_many(files: list[tuple[str, bytes]]) -> list[Extraction]:
    """Several files in one request: every file gets its own result; one failing file never hides the others."""
    return [extract(data, name) for name, data in files]
