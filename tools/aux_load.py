#!/usr/bin/env python3
"""Load of the auxiliary services of the product (OCR with Tesseract, reading of PDF documents through the product's own extractor) for the total-memory measurement (tools/product_check.py --aux).

    python tools/aux_load.py --ocr 6 --pdf-pages 100 --seed 1

It runs the REAL product code paths, in this one process and its children (Tesseract runs in a child process of its own, as in vyvy_core/ocr.py): synthetic invoice images are read with the OCR engine
and the recognised invoice numbers and amounts are compared with what was drawn; a generated PDF of the given length goes through vyvy_core.inputs.extract (the document adapter pypdf). The numbers in the
result are what THIS process saw (its own peak and the largest child), never the memory of the whole product: the caller samples the whole process group. Synthetic data only.
"""

from __future__ import annotations

import argparse
import io
import json
import random
import sys
import time
from pathlib import Path

try:
    import resource  # POSIX only: on Windows the job object of the caller measures the whole tree
except ImportError:
    resource = None

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def invoice_image(number: str, total: str, seed: int) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("L", (1240, 1000), 255)
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=34)
    lines = ["Musterfirma GmbH", f"Rechnung {number}", "Datum 14.12.2026", "Beratung Januar    1.000,00", f"Summe brutto {total}", "Vielen Dank fuer Ihren Auftrag"]
    y = 60
    for ln in lines:
        d.text((80, y), ln, fill=0, font=font)
        y += 90
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def run_ocr(n: int, seed: int) -> dict:
    from vyvy_core import ocr

    r = random.Random(seed)
    ok = 0
    t0 = time.monotonic()
    for i in range(n):
        number = f"RE-2026-{r.randint(1000, 9999)}"
        total = f"{r.randint(100, 9999)},{r.randint(0, 99):02d}"
        page = ocr.tesseract_read(invoice_image(number, total, seed + i), psm=4, lang="deu", prep=True)
        ok += int(number in page.text and total in page.text)
    return {"pages": n, "fields_found_on": ok, "seconds": round(time.monotonic() - t0, 1)}


def run_pdf(pages: int, seed: int) -> dict:
    from vyvy_core import inputs, virtual_office_files as F

    r = random.Random(seed)
    doc = [[f"Seite {p + 1}", f"Rechnung RE-2026-{r.randint(1000, 9999)}", "Netto 1.000,00 EUR", "USt 19 % 190,00 EUR", "Brutto 1.190,00 EUR"] + [f"Position {k}: Leistung {r.randint(100, 999)}" for k in range(30)] for p in range(pages)]
    data = F.pdf(doc, title="Lasttest")
    t0 = time.monotonic()
    ex = inputs.extract(data, "last.pdf")
    return {"pages": pages, "bytes": len(data), "units": len(ex.units), "status": ex.status, "seconds": round(time.monotonic() - t0, 2)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ocr", type=int, default=0, help="invoice images to read with Tesseract")
    ap.add_argument("--pdf-pages", type=int, default=0, help="pages of the generated PDF to read")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args(argv)
    res: dict = {}
    if a.ocr:
        res["ocr"] = run_ocr(a.ocr, a.seed)
    if a.pdf_pages:
        res["pdf"] = run_pdf(a.pdf_pages, a.seed)
    mb = 1024 * 1024 if sys.platform == "darwin" else 1024
    res["self_peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / mb) if resource else None
    res["largest_child_peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / mb) if resource else None
    res["ok"] = (not a.ocr or res["ocr"]["fields_found_on"] == res["ocr"]["pages"]) and (not a.pdf_pages or res["pdf"]["status"] in ("ok", "partial") and res["pdf"]["units"] == a.pdf_pages)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
