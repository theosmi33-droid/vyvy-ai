"""Does the chain survive a scan? Synthetic invoice PDF -> picture of the page (pdftoppm) -> Tesseract -> document -> invoice fields, scored against the truth.

The pictures are clean renderings of generated text, not photographs of paper: no skew, no noise, no stamps, one font. The figures say how much the OCR step costs on the
best case, and they are the floor of what a real scan gives. Needs poppler-utils and tesseract with the German data (installed by the cloud task).

    python -m vsae.office.ocr_roundtrip --cases 4 --seed 1 --out out/result.json
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path

from vsae.audio import wer
from vsae.documents import ocr
from vsae.documents import schema as sc
from vsae.office import invoice as inv
from vsae.office import synth
from vsae.office.bench import LOCALES, SETS, _iso


def read_page(pdf: Path, doc_id: str, rasterizer, recognizer, tmp: Path) -> dict:
    image = rasterizer.page_image(pdf, 1, tmp)
    width, height = ocr.png_size(image)
    paragraphs = ocr.parse_tsv(recognizer.recognize(image), width, height)
    blocks = [sc.block(f"o{k}", "paragraph", sc.source(doc_id, page=1, paragraph=k), text=p["text"], lines=p["lines"], confidence=p["confidence"]) for k, p in enumerate(paragraphs, 1)]
    return sc.document(doc_id, media_type="application/pdf", locale="de-DE", blocks=blocks, ocr_used=True)


def run(cases_per_locale: int, seed: int, rasterizer=None, recognizer=None) -> dict:
    rasterizer, recognizer = rasterizer or ocr.PdftoppmRasterizer(), recognizer or ocr.TesseractCli()
    rng = random.Random(seed)
    rows = []
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        for locale in LOCALES:
            for k in range(cases_per_locale):
                case = synth.make_case(rng.randrange(10**6), locale, SETS[k % len(SETS)])
                pdf = tmp / "case.pdf"
                pdf.write_bytes(case["pdf"])
                started = time.perf_counter()
                doc = read_page(pdf, "scan", rasterizer, recognizer, tmp)
                seconds = time.perf_counter() - started
                truth = case["truth"]
                got = inv.extract(doc, locale)
                values = {n: f["value"] for n, f in got["fields"].items()}
                items_ok = [(i["name"], i["qty"], i["unit"], i["total"]) for i in got["items"]] == [(i["name"], Decimal(i["qty"]), Decimal(i["unit"]), Decimal(i["total"])) for i in truth["items"]]
                reference = " ".join(i["name"] for i in truth["items"]) + f" {truth['number']} {truth['order_no']}"
                recognised = " ".join(b["text"] for b in doc["blocks"])
                confidences = [b["confidence"] for b in doc["blocks"]]
                rows.append({"locale": locale, "seconds": seconds, "confidence": sum(confidences) / len(confidences) if confidences else 0.0, "items_exact": items_ok,
                             "fields": {"number": values.get("number") == truth["number"], "date": values.get("date") == _iso(truth["date"]), "order_no": values.get("order_no") == truth["order_no"],
                                        "net": values.get("net") == Decimal(truth["net"]), "gross": values.get("gross") == Decimal(truth["gross"]),
                                        "iban": values.get("iban", "").replace(" ", "") == truth["iban"]},
                             "wer_on_names_and_numbers": wer.wer(reference, recognised)["wer"] if recognised else 1.0})
    n = len(rows)
    return {"cases": n, "seed": seed, "scope": "clean renderings of synthetic invoices; the best case for OCR, not photographs of paper", "items_exact": round(sum(r["items_exact"] for r in rows) / n, 4),
            "fields": {k: round(sum(r["fields"][k] for r in rows) / n, 4) for k in rows[0]["fields"]}, "mean_word_confidence": round(sum(r["confidence"] for r in rows) / n, 1),
            "seconds_per_page": round(sum(r["seconds"] for r in rows) / n, 2), "by_locale": {loc: round(sum(r["items_exact"] for r in rows if r["locale"] == loc) / max(1, sum(1 for r in rows if r["locale"] == loc)), 4) for loc in LOCALES}}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--cases", type=int, default=4)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--out", type=Path)
    p.add_argument("--exp", default="EXP-013")
    p.add_argument("--label", default="office-ocr-roundtrip")
    p.add_argument("--run", default="0")
    a = p.parse_args(argv)
    result = {"experiment": a.exp, "label": a.label, "workflow_run": a.run, "decision": None, "speed": None, **run(a.cases, a.seed)}
    text = json.dumps(result, indent=1, ensure_ascii=False)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
