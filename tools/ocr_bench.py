#!/usr/bin/env python3
"""OCR fast path on the synthetic invoice images of tools/vision_bench.py: Tesseract (Apache-2.0, language deu) plus deterministic field parsing, with the same strict check of the
three fields, time per image and peak memory of the OCR process.

The fields are read from the recognised text by rules (invoice number, date, gross amount), never guessed. The strict amount check stays: the figure must match in the exact written
form (thousands dot, decimal comma); a looser reading is reported separately and never hides a format deviation. Arithmetic cross-check: net + VAT = gross, when all three are found.

    python tools/ocr_bench.py --images images --out ocr-result.json [--tesseract tesseract --lang deu --psm 6]
"""

from __future__ import annotations

import argparse
import json
import re
try:
    import resource  # nur POSIX; die Messung selbst gibt es unter Windows nicht
except ImportError:
    resource = None
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vision_bench as vb  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core.invoice_fields import read_invoice  # noqa: E402

AMOUNT = r"(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2})"


def parse_invoice(text: str) -> dict:
    """Rules over the OCR text; a field that is not found stays None."""
    t = text.replace(" ", " ")
    nr = re.search(r"Rechnungsnummer\s*[:;.]?\s*([A-Z]{2}-\d{4}-\d{3,5})", t)
    d = re.search(r"Rechnungsdatum\s*[:;.]?\s*(\d{2}\.\d{2}\.\d{4})", t)
    gross = re.search(r"(?:Gesamtbetrag\s*brutto|Brutto\w*)\s*[:;.]?\s*" + AMOUNT, t)
    net = re.search(r"Nettobetrag\s*[:;.]?\s*" + AMOUNT, t)
    vat = re.search(r"Umsatzsteuer[^:\n]*[:;.]?\s*" + AMOUNT, t)
    return {"rechnungsnummer": nr.group(1) if nr else None, "datum": d.group(1) if d else None, "brutto": gross.group(1) if gross else None,
            "netto": net.group(1) if net else None, "ust": vat.group(1) if vat else None}


def num(s: str | None) -> float | None:
    return float(s.replace(".", "").replace(",", ".")) if s else None


def arithmetic_ok(f: dict) -> bool | None:
    n, u, b = num(f.get("netto")), num(f.get("ust")), num(f.get("brutto"))
    return None if None in (n, u, b) else abs(n + u - b) < 0.015


def run(images: str, out: str, tesseract: str, lang: str, psm: int, prep: bool = False) -> dict:
    d = Path(images)
    truth = json.loads((d / "truth.json").read_text(encoding="utf-8"))
    rows = []
    for t in truth:
        t0 = time.time()
        src = d / t["file"]
        if prep:
            from vyvy_core.ocr import flatten_background

            src = d / ("prep-" + t["file"])
            src.write_bytes(flatten_background((d / t["file"]).read_bytes()))
        p = subprocess.run([tesseract, str(src), "stdout", "-l", lang, "--psm", str(psm)], capture_output=True, text=True, timeout=300)
        wall = time.time() - t0
        got = parse_invoice(p.stdout)
        core = read_invoice(p.stdout)  # the product rules (vyvy_core/invoice_fields.py): same check, plus the verified/needs_confirmation decision
        core_date = f"{core.date[8:10]}.{core.date[5:7]}.{core.date[:4]}" if core.date else None
        core_ok = {"rechnungsnummer": core.number == t["rechnungsnummer"], "datum": core_date == t["datum"], "brutto": (vb.euro(core.gross) if core.gross is not None else None) == t["brutto"]}
        ok = {k: got.get(k) == t[k] for k in vb.FIELDS}
        rows.append({"file": t["file"], "variant": t["variant"], "wall_s": round(wall, 2), "returncode": p.returncode, "fields_ok": ok, "core_fields_ok": core_ok, "core_status": core.status, "core_verified_but_wrong": core.status == "verified" and not all(core_ok.values()), "arithmetic_ok": arithmetic_ok(got),
                     "brutto_value_ok": vb.amount_value_ok(got.get("brutto") or "", t["brutto"]), "parsed": got})
    total = sum(len(r["fields_ok"]) for r in rows)
    right = sum(sum(r["fields_ok"].values()) for r in rows)
    by_variant: dict[str, list[int]] = {}
    for r in rows:
        by_variant.setdefault(r["variant"], [0, 0])
        by_variant[r["variant"]][0] += sum(r["fields_ok"].values())
        by_variant[r["variant"]][1] += len(r["fields_ok"])
    wrong_but_consistent = sum(1 for r in rows if not all(r["fields_ok"].values()) and r["arithmetic_ok"])
    res = {"images": len(rows), "fields_right": right, "fields_total": total, "field_accuracy": round(right / total, 4) if total else None, "all_three_right": sum(all(r["fields_ok"].values()) for r in rows),
           "by_variant": {k: f"{a}/{b}" for k, (a, b) in by_variant.items()}, "wall_s_median": sorted(r["wall_s"] for r in rows)[len(rows) // 2] if rows else None,
           "peak_rss_mib_children": round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024), "failed_runs": sum(r["returncode"] != 0 for r in rows),
           "wrong_fields_that_pass_the_arithmetic_check": wrong_but_consistent,
           "core_rules": {"all_three_right": sum(all(r["core_fields_ok"].values()) for r in rows), "verified": sum(r["core_status"] == "verified" for r in rows), "verified_but_wrong": sum(r["core_verified_but_wrong"] for r in rows),
                          "by_variant_all_three": {v: f"{sum(all(r['core_fields_ok'].values()) for r in rows if r['variant'] == v)}/{sum(1 for r in rows if r['variant'] == v)}" for v in sorted({r['variant'] for r in rows})}}, "rows": rows}
    Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--images", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--tesseract", default="tesseract")
    p.add_argument("--lang", default="deu")
    p.add_argument("--psm", type=int, default=6)
    p.add_argument("--prep", action="store_true")
    a = p.parse_args(argv)
    res = run(a.images, a.out, a.tesseract, a.lang, a.psm, a.prep)
    print(json.dumps({k: v for k, v in res.items() if k != "rows"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
