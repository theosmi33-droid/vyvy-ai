"""OCR engine adapter (Tesseract, Apache-2.0) with word confidences and a preprocessing step for uneven scans.

The text for the field rules is rebuilt from Tesseract's TSV output line by line, and every word keeps its confidence (0 to 100). The field rules use the confidences of the tokens they
read as critical values (invoice number, date, amounts): a value read with low confidence is never `verified`. `flatten_background` removes shadows and uneven light (a dark gradient
from a folded sheet made the plain reading fail completely in the synthetic test) by adding the difference between white and its own heavily blurred background.

The engine runs in its own process with limits like every decoder of untrusted input (see audio_pipeline.run_isolated for the same pattern).
"""

from __future__ import annotations

import io
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class OcrPage:
    text: str
    words: list[tuple[str, float]] = field(default_factory=list)  # (word, confidence 0..100), reading order

    def confidence_of(self, token: str) -> float | None:
        """Lowest confidence among the OCR words that make up `token` (a date like "5. Mai 2026" is several words). None when any part is not a word of the page, i.e. the token cannot be tied to the OCR output."""
        parts = token.split()
        if not parts:
            return None
        confs = []
        for part in parts:
            hits = [c for w, c in self.words if w == part]
            if not hits:
                return None
            confs.append(min(hits))
        return min(confs)


def parse_tsv(tsv: str) -> OcrPage:
    rows = [ln.split("\t") for ln in tsv.splitlines()[1:] if ln.count("\t") >= 11]
    lines: dict[tuple[str, str, str], list[str]] = {}
    words: list[tuple[str, float]] = []
    for r in rows:
        level, block, par, line, text, conf = r[0], r[2], r[3], r[4], r[11].strip(), r[10]
        if level != "5" or not text:
            continue
        try:
            c = float(conf)
        except ValueError:
            continue
        if c < 0:
            continue
        lines.setdefault((block, par, line), []).append(text)
        words.append((text, c))
    return OcrPage("\n".join(" ".join(ws) for ws in lines.values()), words)


def flatten_background(image: bytes, *, min_width: int = 1500) -> bytes:
    """Grayscale, compensate the blurred background (shadow and gradient removal), stretch the contrast, enlarge small images. Returns PNG bytes."""
    from PIL import Image, ImageChops, ImageFilter, ImageOps

    img = Image.open(io.BytesIO(image)).convert("L")
    if img.width < min_width:
        k = min_width / img.width
        img = img.resize((int(img.width * k), int(img.height * k)), Image.LANCZOS)
    bg = img.filter(ImageFilter.GaussianBlur(max(img.width // 25, 15)))
    flat = ImageChops.add(img, ImageChops.invert(bg))  # additive background compensation: pixel + (255 - background), clipped at 255
    flat = ImageOps.autocontrast(flat, cutoff=1)
    out = io.BytesIO()
    flat.save(out, "PNG")
    return out.getvalue()


def tesseract_read(image: bytes, *, psm: int = 4, lang: str = "deu", prep: bool = False, binary: str = "tesseract", timeout: int = 300) -> OcrPage:
    data = flatten_background(image) if prep else image
    with tempfile.TemporaryDirectory(prefix="vyvy-ocr-") as d:
        f = Path(d) / "page.png"
        f.write_bytes(data)
        p = subprocess.run([binary, str(f), "stdout", "-l", lang, "--psm", str(psm), "tsv"], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, cwd=d)
    return parse_tsv(p.stdout)
