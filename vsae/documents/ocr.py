"""OCR for the pages the PDF reader marked `needs_ocr`: rasterise a page, recognise it, and give the text back as blocks with the page and a bounding box.

Both steps are separate programs behind small interfaces (poppler's pdftoppm and Tesseract by default), so either can be replaced (PDFium, Docling, another recogniser)
and neither is linked into Vyvy. The programs run with a scrubbed environment and a time limit; for untrusted files the caller runs `ocr_document` inside the isolation
layer (vsae.guard.isolate) like any other reader.

Output: paragraph blocks (`ocr: true`) whose `lines` keep the recognised line texts (the invoice reader works on lines), a `bbox` in page fractions (0..1) and the mean
word confidence of the paragraph (0..100). The document is marked `ocr_used`. Recognised text is data, not truth: it can be wrong, and a low confidence is passed on, never hidden.
"""

from __future__ import annotations

import csv
import io
import os
import re
import struct
import subprocess
import sys
import tempfile
import zlib
from collections import defaultdict
from pathlib import Path
from typing import Protocol

from . import schema as sc

SAFE_ENV = {"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "LANG": "C.UTF-8", "OMP_THREAD_LIMIT": "1"}
# Windows: ohne SYSTEMROOT starten viele Programme nicht; TESSDATA_PREFIX sagt tesseract, wo die Sprachdaten liegen
SAFE_ENV.update({k: os.environ[k] for k in ("SYSTEMROOT", "TEMP", "TMP", "TESSDATA_PREFIX") if sys.platform == "win32" and k in os.environ})


class Rasterizer(Protocol):
    def page_image(self, pdf: Path, page: int, workdir: Path) -> Path: ...


class Recognizer(Protocol):
    def recognize(self, image: Path) -> str:
        """Tesseract TSV text for the image."""


class PdftoppmRasterizer:
    def __init__(self, binary: str = "pdftoppm", dpi: int = 200, timeout: float = 120.0) -> None:
        self.binary, self.dpi, self.timeout = binary, dpi, timeout

    def page_image(self, pdf: Path, page: int, workdir: Path) -> Path:
        prefix = workdir / f"page{page}"
        run = subprocess.run([self.binary, "-r", str(self.dpi), "-f", str(page), "-l", str(page), "-png", "-singlefile", str(pdf), str(prefix)],
                             capture_output=True, timeout=self.timeout, env=SAFE_ENV, check=False)
        image = prefix.with_suffix(".png")
        if run.returncode != 0 or not image.exists():
            raise RuntimeError(f"{self.binary} failed (exit {run.returncode}): {run.stderr.decode('utf-8', 'replace')[-300:]}")
        return image


class TesseractCli:
    def __init__(self, binary: str = "tesseract", language: str = "deu", timeout: float = 180.0) -> None:
        self.binary, self.language, self.timeout = binary, language, timeout

    def recognize(self, image: Path) -> str:
        run = subprocess.run([self.binary, str(image), "stdout", "-l", self.language, "--psm", "6", "tsv"], capture_output=True, timeout=self.timeout, env=SAFE_ENV, check=False)
        if run.returncode != 0:
            raise RuntimeError(f"{self.binary} failed (exit {run.returncode}): {run.stderr.decode('utf-8', 'replace')[-300:]}")
        return run.stdout.decode("utf-8", "replace")


def png_size(path: Path) -> tuple[int, int]:
    """Width and height of a PNG from its header (no imaging library)."""
    head = path.read_bytes()[:33]
    if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise ValueError(f"{path.name} is not a PNG")
    return struct.unpack(">II", head[16:24])


def parse_tsv(tsv: str, width: int, height: int) -> list[dict]:
    """Paragraphs from Tesseract's TSV: [{text, lines, bbox (fractions), confidence}]. Words of confidence -1 (structure rows) and empty words are skipped."""
    rows = list(csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE))
    lines: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        try:
            text, conf = (r.get("text") or "").strip(), float(r["conf"])
            x, y, w, h = int(r["left"]), int(r["top"]), int(r["width"]), int(r["height"])
            key = (int(r["block_num"]), int(r["par_num"]), int(r["line_num"]))
        except (KeyError, ValueError, TypeError):
            continue
        if text and conf >= 0 and w > 0 and h > 0:
            lines[key].append({"text": text, "conf": conf, "box": (x, y, x + w, y + h)})
    paragraphs: dict[tuple, list[tuple]] = defaultdict(list)
    for key in sorted(lines):
        paragraphs[key[:2]].append(key)
    out = []
    for _par, keys in sorted(paragraphs.items()):
        words = [wd for k in keys for wd in lines[k]]
        x0, y0 = min(wd["box"][0] for wd in words), min(wd["box"][1] for wd in words)
        x1, y1 = max(wd["box"][2] for wd in words), max(wd["box"][3] for wd in words)
        line_texts = [re.sub(r"\s+", " ", " ".join(wd["text"] for wd in lines[k])).strip() for k in keys]
        out.append({"text": " ".join(line_texts), "lines": line_texts, "confidence": round(sum(wd["conf"] for wd in words) / len(words), 1),
                    "bbox": [round(max(0.0, x0 / width), 4), round(max(0.0, y0 / height), 4), round(min(1.0, x1 / width), 4), round(min(1.0, y1 / height), 4)]})
    return out


def ocr_document(pdf: Path, doc: dict, rasterizer: Rasterizer, recognizer: Recognizer) -> dict:
    """The document with its `needs_ocr` image blocks replaced by recognised paragraphs. A page that fails stays an image block with `ocr_error`."""
    pages = list(doc.get("needs_ocr_pages") or [])
    if not pages:
        return doc
    doc_id = doc["id"]
    replaced: dict[str, list[dict]] = {}
    failed: list[int] = []
    with tempfile.TemporaryDirectory(prefix="vyvy-ocr-") as tmp:
        for page in pages:
            try:
                image = rasterizer.page_image(pdf, page, Path(tmp))
                width, height = png_size(image)
                paragraphs = parse_tsv(recognizer.recognize(image), width, height)
            except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
                failed.append(page)
                replaced[f"p{page}.img"] = [{"error": f"{type(exc).__name__}: {str(exc)[:200]}"}]
                continue
            blocks = []
            for k, para in enumerate(paragraphs, start=1):
                box = para["bbox"]
                src = sc.source(doc_id, page=page, paragraph=k, bbox=tuple(box) if box[0] < box[2] and box[1] < box[3] else None)
                blocks.append(sc.block(f"p{page}.o{k}", "paragraph", src, text=para["text"], lines=para["lines"], ocr=True, confidence=para["confidence"]))
            replaced[f"p{page}.img"] = blocks
    out = dict(doc)
    out["blocks"] = []
    for b in doc["blocks"]:
        got = replaced.get(b["id"])
        if got is None:
            out["blocks"].append(b)
        elif got and "error" in got[0]:
            out["blocks"].append({**b, "ocr_error": got[0]["error"]})
        else:
            out["blocks"].extend(got)
    out["ocr_used"] = len(failed) < len(pages)
    out["needs_ocr_pages"] = failed
    errors = sc.validate(out)
    if errors:
        raise RuntimeError("OCR produced an invalid document: " + "; ".join(errors[:3]))
    return out


def make_png(width: int, height: int) -> bytes:
    """A blank grey PNG of the given size (used by tests and stand-ins; no imaging library)."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + b"\xf0" * width for _ in range(height))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
