#!/usr/bin/env python3
"""BelegBench (DACH invoices, synthetic, Apache-2.0, 10,002 documents, scan degradations) through the OCR fast path: Tesseract plus the field rules of vyvy_core/invoice_fields.py.

Per document the three business-critical fields (invoice number, invoice date, gross total) are compared with the ground truth. Outcome per field: correct, not_found (the rules said nothing:
the document would go to the deep path or to the person) or WRONG (a value was read and it is not the printed one). The decisive figure is not the hit rate: it is `verified_but_wrong`,
the documents that the rules called `verified` while at least one critical field was wrong (the critical case; the target is zero), next to `needs_confirmation` rates by scan degradation.

Independence from earlier data: the dataset is a public benchmark of a third party; Vyvy trains nothing on it. To keep the rule tuning honest, the first `--dev` documents of a shard are the
development part (the only ones the rules may be adjusted on); everything after them is held out and reported separately.

    python tools/belegbench_eval.py --parquet de-0.parquet --n 200 --dev 60 --out belegbench-de.json [--psm 4]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core.invoice_fields import read_invoice  # noqa: E402
from vyvy_core.ocr import OcrPage, tesseract_read  # noqa: E402


def tesseract_text(image: bytes, psm: int = 4, lang: str = "deu") -> str:
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "page.png"
        f.write_bytes(image)
        p = subprocess.run(["tesseract", str(f), "stdout", "-l", lang, "--psm", str(psm)], capture_output=True, text=True, timeout=300)
        return p.stdout


def judge(reading, gt: dict) -> dict:
    total = gt.get("total")
    fields = {
        "number": "not_found" if reading.number is None else ("correct" if reading.number == gt.get("invoice_number") else "wrong"),
        "date": "not_found" if reading.date is None else ("correct" if reading.date == gt.get("invoice_date") else "wrong"),
        "total": "not_found" if reading.gross is None else ("correct" if total is not None and abs(reading.gross - float(total)) < 0.005 else "wrong"),
    }
    return {"fields": fields, "status": reading.status, "verified_but_wrong": reading.status == "verified" and "wrong" in fields.values(), "notes": reading.notes}


def evaluate(rows: Iterable[dict], ocr: Callable[[bytes], "OcrPage | str"], dev: int, dump_dev: int = 0) -> dict:
    parts = {"dev": [], "held_out": []}
    dumps = []
    for i, row in enumerate(rows):
        gt = row["ground_truth"] if isinstance(row["ground_truth"], dict) else json.loads(row["ground_truth"])
        page = ocr(row["image"])
        text = page if isinstance(page, str) else page.text
        reading = read_invoice(text, None if isinstance(page, str) else page)
        res = judge(reading, gt)
        if i < dev and i < dump_dev and (res["verified_but_wrong"] or "wrong" in res["fields"].values() or "not_found" in res["fields"].values()):  # only development documents are ever shown
            dumps.append({"index": i, "gt": {k: gt.get(k) for k in ("invoice_number", "invoice_date", "total", "subtotal", "vat_total")}, "reading": {"number": reading.number, "date": reading.date, "gross": reading.gross, "net": reading.net, "vat": reading.vat,
                          "status": reading.status, "notes": reading.notes}, "fields": res["fields"], "layout": row.get("layout"), "degraded": bool(row.get("degraded")), "ocr_text": text[:1800]})
        res["degraded"] = bool(row.get("degraded"))
        res["index"] = i
        parts["dev" if i < dev else "held_out"].append(res)
    return {name: summarise(rs) for name, rs in parts.items()} | {"rows": parts["dev"] + parts["held_out"], "dev_dump": dumps}


def summarise(rs: list[dict]) -> dict:
    n = len(rs)
    if not n:
        return {"documents": 0}

    def share(pred) -> float:
        return round(sum(1 for r in rs if pred(r)) / n, 4)

    out = {"documents": n, "all_three_correct": share(lambda r: all(v == "correct" for v in r["fields"].values())), "verified": share(lambda r: r["status"] == "verified"),
           "verified_but_wrong": sum(1 for r in rs if r["verified_but_wrong"]), "any_field_wrong": sum(1 for r in rs if "wrong" in r["fields"].values()),
           "per_field": {f: {k: sum(1 for r in rs if r["fields"][f] == k) for k in ("correct", "not_found", "wrong")} for f in ("number", "date", "total")}}
    for label, flag in (("clean", False), ("degraded", True)):
        sub = [r for r in rs if r["degraded"] == flag]
        if sub:
            out[label] = {"documents": len(sub), "all_three_correct": round(sum(1 for r in sub if all(v == "correct" for v in r["fields"].values())) / len(sub), 4),
                          "verified_but_wrong": sum(1 for r in sub if r["verified_but_wrong"]), "needs_confirmation": round(sum(1 for r in sub if r["status"] != "verified") / len(sub), 4)}
    return out


def main(argv: list[str] | None = None) -> int:
    import pyarrow.parquet as pq

    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--parquet", required=True, type=Path)
    p.add_argument("--n", type=int, default=200)
    p.add_argument("--dev", type=int, default=60)
    p.add_argument("--psm", type=int, default=4)
    p.add_argument("--prep", action="store_true", help="flatten the background before OCR")
    p.add_argument("--dump-dev", type=int, default=0, help="write OCR text and readings of failing DEVELOPMENT documents (never of held-out ones)")
    p.add_argument("--out", required=True, type=Path)
    a = p.parse_args(argv)
    table = pq.read_table(a.parquet).slice(0, a.n).to_pylist()
    rows = [{"image": r["image"]["bytes"] if isinstance(r["image"], dict) else r["image"], "ground_truth": r["ground_truth"], "degraded": r.get("degraded"), "layout": r.get("layout")} for r in table]
    res = evaluate(rows, lambda img: tesseract_read(img, psm=a.psm, prep=a.prep), a.dev, a.dump_dev)
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k not in ("rows", "dev_dump")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
