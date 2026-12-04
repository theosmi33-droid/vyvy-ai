"""Local input: text, Markdown, CSV, Word (.docx) and Excel (.xlsx) to the document schema. Nothing leaves the machine and nothing is executed.

Safety rules, enforced before any content is read:
- Office files are ZIP archives: size, entry count, total uncompressed size and compression ratio are limited (ZIP bombs), entry names must not leave the archive.
- XML with a DOCTYPE or entity declaration is refused (entity expansion), external relationships are never followed.
- Macro files (.xlsm, .docm, vbaProject.bin) are refused, formulas are never evaluated (the cached value is read and marked `formula`), links are not opened.
- A format that is not handled raises `Unsupported` with the reason; nothing is guessed. PDF and scans need the OCR path, which does not exist yet and is said so.
"""

from __future__ import annotations

import hashlib
import io
import re
import zipfile
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.etree import ElementTree as ET

from . import schema as sc

MAX_FILE = 50 * 1024 * 1024
MAX_UNCOMPRESSED = 200 * 1024 * 1024
MAX_ENTRIES = 2000
MAX_RATIO = 100
MAX_XML = 64 * 1024 * 1024


class Unsupported(ValueError):
    pass


def _id(path: Path) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", path.stem)[:60] or "doc"


def _finish(path: Path, data: bytes, media: str, locale: str, blocks: list[dict], ocr: bool = False, extra: dict | None = None) -> dict:
    doc = sc.document(_id(path), media_type=media, locale=locale, blocks=blocks, sha256=hashlib.sha256(data).hexdigest(), title=path.name, ocr_used=ocr)
    doc.update(extra or {})
    errs = sc.validate(doc)
    if errs:  # a bug here, not a property of the file
        raise RuntimeError("ingest produced an invalid document: " + "; ".join(errs[:3]))
    return doc


def ingest(path: Path, locale: str = "de-DE") -> dict:
    path = Path(path)
    size = path.stat().st_size
    if size > MAX_FILE:
        raise Unsupported(f"file larger than {MAX_FILE // (1024 * 1024)} MB")
    data = path.read_bytes()
    ext = path.suffix.lower()
    if ext in (".txt", ".md", ".markdown"):
        return text_document(path, data, locale, markdown=ext != ".txt")
    if ext == ".csv":
        return csv_document(path, data, locale)
    if ext in (".docx", ".xlsx"):
        return (docx_document if ext == ".docx" else xlsx_document)(path, data, locale)
    if ext in (".xlsm", ".docm", ".xltm", ".dotm"):
        raise Unsupported("files with macros are not opened")
    if ext == ".pdf":
        return pdf_document(path, data, locale)
    raise Unsupported(f"format {ext or '(none)'} is not supported")


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise Unsupported("text is neither UTF-8 nor Windows-1252")


def text_document(path: Path, data: bytes, locale: str, markdown: bool) -> dict:
    blocks, n = [], 0
    for para in re.split(r"\n\s*\n", _decode(data).replace("\r\n", "\n")):
        para = para.strip()
        if not para:
            continue
        n += 1
        kind, text = "paragraph", para
        if markdown:
            m = re.match(r"^(#{1,6})\s+(.*)$", para, re.S)
            if m:
                kind, text = "heading", m.group(2).strip()
            elif re.match(r"^([-*+]|\d+\.)\s+", para) and "\n" not in para:
                kind, text = "list_item", re.sub(r"^([-*+]|\d+\.)\s+", "", para)
        blocks.append(sc.block(f"p{n}", kind, sc.source(_id(path), paragraph=n), text=text))
    return _finish(path, data, "text/markdown" if markdown else "text/plain", locale, blocks)


def csv_document(path: Path, data: bytes, locale: str) -> dict:
    from ..tables.calc import Table

    text = _decode(data)
    rows = Table.from_csv(text, locale).rows
    if not rows:
        raise Unsupported("the file has no rows")
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    from ..tables.calc import ref

    block = sc.block("t1", "table", sc.source(_id(path), cell=f"A1:{ref(len(rows) - 1, width - 1)}"), rows=rows)
    return _finish(path, data, "text/csv", locale, [block])


# ---------------------------------------------------------------- Office (ZIP + XML)

def _open_zip(data: bytes) -> zipfile.ZipFile:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise Unsupported(f"not a valid Office file: {exc}") from exc
    infos = z.infolist()
    if len(infos) > MAX_ENTRIES:
        raise Unsupported(f"archive has more than {MAX_ENTRIES} entries")
    total = 0
    for i in infos:
        name = i.filename
        if name.startswith(("/", "\\")) or ".." in name.replace("\\", "/").split("/") or re.match(r"^[A-Za-z]:", name):
            raise Unsupported("archive entry leaves the archive")
        if i.flag_bits & 0x1:
            raise Unsupported("encrypted Office files are not opened")
        total += i.file_size
        if i.compress_size and i.file_size / i.compress_size > MAX_RATIO and i.file_size > 1024 * 1024:
            raise Unsupported("compression ratio of an entry is not plausible (archive bomb)")
        if name.lower().endswith("vbaproject.bin"):
            raise Unsupported("files with macros are not opened")
    if total > MAX_UNCOMPRESSED:
        raise Unsupported("archive expands beyond the allowed size")
    return z


def _xml(z: zipfile.ZipFile, name: str) -> ET.Element:
    try:
        info = z.getinfo(name)
    except KeyError as exc:
        raise Unsupported(f"part {name} is missing") from exc
    if info.file_size > MAX_XML:
        raise Unsupported(f"part {name} is too large")
    raw = z.read(name)
    if re.search(rb"<!(DOCTYPE|ENTITY)", raw[:200000], re.I):
        raise Unsupported("XML with a DOCTYPE or entity declaration is refused")
    try:
        return ET.fromstring(raw)
    except ET.ParseError as exc:
        raise Unsupported(f"part {name} is not valid XML: {exc}") from exc


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _para_text(p: ET.Element) -> str:
    out = []
    for el in p.iter():
        if el.tag == W + "t":
            out.append(el.text or "")
        elif el.tag == W + "tab":
            out.append("\t")
        elif el.tag == W + "br":
            out.append("\n")
    return "".join(out)


def docx_document(path: Path, data: bytes, locale: str) -> dict:
    z = _open_zip(data)
    root = _xml(z, "word/document.xml")
    body = root.find(W + "body")
    if body is None:
        raise Unsupported("word/document.xml has no body")
    blocks, n, ti = [], 0, 0
    for el in body:
        if el.tag == W + "p":
            text = _para_text(el).strip()
            if not text:
                continue
            n += 1
            style = el.find(f"{W}pPr/{W}pStyle")
            sval = (style.get(W + "val") if style is not None else "") or ""
            kind = "heading" if re.match(r"(?i)^(heading|überschrift|title)", sval) else "list_item" if el.find(f"{W}pPr/{W}numPr") is not None else "paragraph"
            blocks.append(sc.block(f"p{n}", kind, sc.source(_id(path), paragraph=n), text=text))
        elif el.tag == W + "tbl":
            ti += 1
            rows = [[" ".join(_para_text(p).strip() for p in tc.iter(W + "p")).strip() for tc in tr.findall(W + "tc")] for tr in el.findall(W + "tr")]
            if rows:
                width = max(len(r) for r in rows)
                rows = [r + [""] * (width - len(r)) for r in rows]
                blocks.append(sc.block(f"t{ti}", "table", sc.source(_id(path), paragraph=max(n, 1)), rows=rows))
    return _finish(path, data, "application/vnd.openxmlformats-officedocument.wordprocessingml.document", locale, blocks)


def _cell_index(ref: str) -> tuple[int, int]:
    m = re.match(r"^([A-Z]+)(\d+)$", ref)
    if not m:
        raise Unsupported(f"cell reference {ref!r} is not understood")
    col = 0
    for ch in m.group(1):
        col = col * 26 + ord(ch) - 64
    return int(m.group(2)) - 1, col - 1


def xlsx_document(path: Path, data: bytes, locale: str) -> dict:
    from ..tables.calc import col_letters

    z = _open_zip(data)
    wb = _xml(z, "xl/workbook.xml")
    rels = {r.get("Id"): r.get("Target") for r in _xml(z, "xl/_rels/workbook.xml.rels")}
    shared: list[str] = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in _xml(z, "xl/sharedStrings.xml").iter(S + "si"):
            shared.append("".join(t.text or "" for t in si.iter(S + "t")))
    blocks = []
    sheets = wb.find(S + "sheets")
    for k, sh in enumerate(sheets if sheets is not None else [], 1):
        name, rid = sh.get("name") or f"Sheet{k}", sh.get(R + "id")
        target = (rels.get(rid) or "").lstrip("/")
        part = target if target.startswith("xl/") else "xl/" + target
        if part not in z.namelist():
            continue
        cells: dict[tuple[int, int], dict] = {}
        for c in _xml(z, part).iter(S + "c"):
            ref, t = c.get("r"), c.get("t") or "n"
            v, f = c.find(S + "v"), c.find(S + "f")
            raw = v.text if v is not None and v.text is not None else None
            if t == "inlineStr":
                raw, t = "".join(x.text or "" for x in c.iter(S + "t")), "str"
            elif t == "s" and raw is not None:
                raw, t = shared[int(raw)], "str"
            if raw is None:
                continue
            cell = {"ref": ref, "value": raw, "type": {"n": "number", "str": "text", "b": "bool", "e": "error"}.get(t, "text"), "formula": f is not None}
            if cell["type"] == "number":
                try:
                    Decimal(raw)
                except InvalidOperation:
                    cell["type"] = "text"
            cells[_cell_index(ref)] = cell
        if not cells:
            continue
        height, width = max(r for r, _ in cells) + 1, max(c for _, c in cells) + 1
        rows = [[(cells[(r, c)]["value"] if (r, c) in cells else "") for c in range(width)] for r in range(height)]
        blocks.append(sc.block(f"s{k}", "table", sc.source(_id(path), sheet=name, cell=f"A1:{col_letters(width - 1)}{height}"), rows=rows,
                               cells=sorted(cells.values(), key=lambda x: _cell_index(x["ref"])), sheet=name))
    if not blocks:
        raise Unsupported("the workbook has no readable cells")
    return _finish(path, data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", locale, blocks)


def pdf_document(path: Path, data: bytes, locale: str) -> dict:
    from . import pdf

    try:
        pages, warnings = pdf.read_pages(data)
    except pdf.PdfUnsupported as exc:
        raise Unsupported(str(exc)) from exc
    doc_id = _id(path)
    blocks: list[dict] = []
    needs_ocr: list[int] = []
    for page in pages:
        for k, text in enumerate(page["paragraphs"], start=1):
            blocks.append(sc.block(f"p{page['page']}.{k}", "paragraph", sc.source(doc_id, page=page["page"], paragraph=k), text=text,
                                   lines=page["lines"][k - 1]))
        if not page["paragraphs"] and page["has_images"]:
            needs_ocr.append(page["page"])
            blocks.append(sc.block(f"p{page['page']}.img", "image", sc.source(doc_id, page=page["page"]), needs_ocr=True))
    extra = {"pages": len(pages), "needs_ocr_pages": needs_ocr, "warnings": [f"active content present and not run: {w}" for w in warnings]}
    return _finish(path, data, "application/pdf", locale, blocks, ocr=False, extra=extra)


def ingest_path(path: str, locale: str = "de-DE") -> dict:
    """The function the isolated child calls: arguments and result are plain JSON."""
    return ingest(Path(path), locale)
