#!/usr/bin/env python3
"""Peak memory and time per page of docling's PDF conversion on the CPU, with and without the bound on pages in flight (docling pull request 4706).

`make` writes a synthetic PDF of N text pages (name it `<anything>-N.pdf`: the run then checks that every page arrived with its heading, silent page losses count as a failure) with a table each (reportlab, no customer data). `run` converts it in this process with OCR switched off (text PDFs; scans are a separate
question) and reports peak resident memory of the process, seconds per page and the number of pages and tables found. One configuration per process, so that the peak belongs to it.

    python tools/docling_mem.py make --pages 60 --out synthetic.pdf
    python tools/docling_mem.py run --pdf synthetic.pdf --out docling-result.json [--pages-in-flight 4]
"""

from __future__ import annotations

import argparse
import json
try:
    import resource  # nur POSIX; die Messung selbst gibt es unter Windows nicht
except ImportError:
    resource = None
import time
from pathlib import Path


def make(pages: int, out: str) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(out, pagesize=A4)
    w, h = A4
    for p in range(1, pages + 1):
        c.setFont("Helvetica-Bold", 16)
        c.drawString(60, h - 70, f"Abschnitt {p}: Leistungsübersicht")
        c.setFont("Helvetica", 10)
        y = h - 110
        for i in range(24):
            c.drawString(60, y, f"Absatz {i + 1}: Die Lieferung erfolgt nach Auftragsbestätigung innerhalb von {10 + i % 5} Werktagen, Akte {p}-{i}.")
            y -= 14
        y -= 20
        for r in range(8):
            for col, x in enumerate((60, 200, 340, 460)):
                c.drawString(x, y, ("Position", "Menge", "Einzelpreis", "Summe")[col] if r == 0 else f"{r}-{col}-{p}")
            c.line(55, y - 4, 520, y - 4)
            y -= 18
        c.showPage()
    c.save()


def run(pdf: str, out: str, pages_in_flight: int | None) -> dict:
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    opts = PdfPipelineOptions(do_ocr=False)
    if pages_in_flight is not None:
        opts.max_pages_in_flight = pages_in_flight  # exists only after pull request 4706
    conv = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})
    t0 = time.time()
    res = conv.convert(pdf)
    wall = time.time() - t0
    doc = res.document
    pages = len(doc.pages)
    text = "\n".join(t.text for t in doc.texts)
    expected = int(Path(pdf).stem.rsplit("-", 1)[-1]) if Path(pdf).stem.rsplit("-", 1)[-1].isdigit() else None
    missing = [n for n in range(1, expected + 1) if f"Abschnitt {n}:" not in text] if expected else None
    result = {"pages": pages, "tables": len(doc.tables), "wall_s": round(wall, 1), "s_per_page": round(wall / max(pages, 1), 2),
              "peak_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024), "pages_in_flight": pages_in_flight, "status": str(res.status), "expected_pages": expected, "pages_missing_text": missing,
              "no_page_lost": bool(expected) and pages == expected and not missing}
    Path(out).write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("make")
    a.add_argument("--pages", type=int, default=60)
    a.add_argument("--out", required=True)
    b = sub.add_parser("run")
    b.add_argument("--pdf", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--pages-in-flight", type=int, default=None)
    ns = p.parse_args(argv)
    if ns.cmd == "make":
        make(ns.pages, ns.out)
    else:
        print(json.dumps(run(ns.pdf, ns.out, ns.pages_in_flight)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
