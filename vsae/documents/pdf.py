"""PDF text with page references (reader: pypdf, exchangeable: this module is the only place that imports it).

What it does: reads the text layer page by page, groups it into paragraphs (by the vertical gaps between lines), and gives every block its page and its
paragraph number on that page. A page with no text layer but with images is marked as needing OCR (an `image` block with `needs_ocr`), never
guessed at. Active content (JavaScript, launch actions, embedded files, automatic actions) is never run: pypdf does not execute anything; the
document records that it was present (`warnings`), so a caller can show it or refuse.

What it refuses: not a PDF, encrypted files, more than MAX_PAGES pages, more than MAX_CHARS characters of text, damaged files that cannot be read.

What it does not do yet: OCR, tables, layout (reading order of columns), bounding boxes. A hostile file can still make a pure-Python reader slow;
the intended place for that risk is the isolated document process of the Guard (not built), not a timeout in here.
"""

from __future__ import annotations

import io
import re

MAX_PAGES = 500
MAX_CHARS = 5_000_000
ACTIVE_MARKERS = {b"/JavaScript": "javascript", b"/JS": "javascript", b"/Launch": "launch action", b"/EmbeddedFile": "embedded file",
                  b"/OpenAction": "automatic action", b"/AA": "automatic action", b"/RichMedia": "rich media", b"/XFA": "xfa form"}


class PdfUnsupported(ValueError):
    """The file is not read, with the reason in plain words."""


def active_content(data: bytes) -> list[str]:
    """Names of the active-content features that appear anywhere in the raw bytes (conservative: compressed object streams hide some)."""
    found = {name for marker, name in ACTIVE_MARKERS.items() if re.search(re.escape(marker) + rb"(?![A-Za-z])", data)}
    return sorted(found)


def _paragraphs(text: str) -> list[str]:
    text = re.sub(r"[ \t]+\n", "\n", text.replace("\r\n", "\n").replace("\r", "\n"))
    parts = [re.sub(r"\s*\n\s*", " ", p).strip() for p in re.split(r"\n{2,}", text)]
    return [p for p in parts if p]


def page_paragraphs(page) -> list[str]:
    return [text for text, _lines in page_paragraph_lines(page)]


def page_paragraph_lines(page) -> list[tuple[str, list[str]]]:
    """Paragraphs of one page from the vertical positions of the text lines: a gap larger than 1.4 times the smallest line gap of the page starts
    a new paragraph. A text layer without positions falls back to blank lines. A heuristic: columns and tables are not understood here."""
    fragments: list[tuple[float, str]] = []

    def visit(text, cm, tm, _font, _size):
        if text and text.strip():
            fragments.append((round(tm[5] * cm[3] + cm[5], 1), text))

    plain = page.extract_text(visitor_text=visit) or ""
    if not fragments:
        return [(p, [p]) for p in _paragraphs(plain)]
    lines: list[tuple[float, str]] = []
    for y, text in fragments:
        if lines and lines[-1][0] == y:
            joined = lines[-1][1]
            lines[-1] = (y, joined + ("" if joined.endswith(" ") or text.startswith(" ") else " ") + text)
        else:
            lines.append((y, text))
    gaps = [abs(lines[i - 1][0] - lines[i][0]) for i in range(1, len(lines))]
    base = min((g for g in gaps if g > 0), default=0.0)
    groups: list[list[str]] = [[lines[0][1]]]
    for gap, (_y, text) in zip(gaps, lines[1:], strict=True):
        if base and gap > 1.4 * base:
            groups.append([])
        groups[-1].append(text)
    clean = [[re.sub(r"\s+", " ", t).strip() for t in g if t.strip()] for g in groups]
    return [(" ".join(g), g) for g in clean if g]


def _has_images(page) -> bool:
    try:
        resources = page.get("/Resources")
        xobjects = (resources.get_object() if resources is not None else {}).get("/XObject")
        if xobjects is None:
            return False
        return any(obj.get_object().get("/Subtype") == "/Image" for obj in xobjects.get_object().values())
    except Exception:  # noqa: BLE001  (a page whose resources cannot be read is treated as having none)
        return False


def read_pages(data: bytes) -> tuple[list[dict], list[str]]:
    """[{page, paragraphs, has_images}] and the warnings. Raises PdfUnsupported."""
    if b"%PDF-" not in data[:1024]:
        raise PdfUnsupported("not a PDF file")
    try:
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError
    except ImportError as exc:
        raise PdfUnsupported("the PDF reader (pypdf) is not installed") from exc
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise PdfUnsupported("encrypted PDF files are not opened")
        total = len(reader.pages)
        if total > MAX_PAGES:
            raise PdfUnsupported(f"more than {MAX_PAGES} pages")
        pages, chars = [], 0
        for number, page in enumerate(reader.pages, start=1):
            pairs = page_paragraph_lines(page)
            paragraphs = [text for text, _ in pairs]
            chars += sum(len(p) for p in paragraphs)
            if chars > MAX_CHARS:
                raise PdfUnsupported("more text than the limit allows")
            pages.append({"page": number, "paragraphs": paragraphs, "lines": [ln for _, ln in pairs], "has_images": _has_images(page)})
    except PdfUnsupported:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, RecursionError, OSError) as exc:
        raise PdfUnsupported(f"the PDF is damaged and cannot be read ({type(exc).__name__})") from exc
    return pages, active_content(data)
