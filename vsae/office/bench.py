"""Scores the office chain step by step on synthetic invoices with known truth.

Every number printed here is about the synthetic format family of vsae/office/synth.py (DE, AT, CH wording and number formats, 3 to 6 items, six kinds of
deviation) and about the rule-based baseline; it says nothing about real invoices. Its job is to be the yardstick for any other implementation (a language model
reading the same files) and to catch a regression in the chain.

    python -m vsae.office.bench --cases 12 --seed 1 --out result.json
"""

from __future__ import annotations

import argparse
import json
import random
import resource
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path

from vsae.documents import schema
from vsae.guard.gate import IRREVERSIBLE, READ, WRITE, Gate, Param, Tool
from vsae.guard.taint import Turn
from vsae.office import chain, synth

LOCALES = ("de-DE", "de-AT", "de-CH")
SETS = [(), ("quantity_differs",), ("price_differs",), ("missing_on_invoice",), ("not_ordered",), ("line_total_wrong",), ("vat_wrong",),
        ("quantity_differs", "price_differs"), ("missing_on_invoice", "not_ordered", "vat_wrong")]


def _iso(date: str) -> str:
    d, m, y = date.split(".")
    return f"{y}-{int(m):02d}-{int(d):02d}"


def score_case(case: dict, tmp: Path) -> dict:
    pdf, xlsx = tmp / "rechnung.pdf", tmp / "bestellung.xlsx"
    pdf.write_bytes(case["pdf"])
    xlsx.write_bytes(case["xlsx"])
    truth, locale = case["truth"], case["locale"]
    t0 = time.perf_counter()
    steps = chain.run(pdf, xlsx, locale)
    seconds = time.perf_counter() - t0
    inv = steps["extract_invoice"]
    got = {n: f["value"] for n, f in inv["fields"].items()}
    fields_ok = {"number": got.get("number") == truth["number"], "date": got.get("date") == _iso(truth["date"]), "order_no": got.get("order_no") == truth["order_no"],
                 "net": str(got.get("net")) == truth["net"] or got.get("net") == Decimal(truth["net"]), "gross": got.get("gross") == Decimal(truth["gross"]),
                 "iban": got.get("iban") == truth["iban"], "vat": inv["vat"] is not None and inv["vat"]["amount"] == Decimal(truth["vat"])}
    want_items = [(i["name"], Decimal(i["qty"]), Decimal(i["unit"]), Decimal(i["total"])) for i in truth["items"]]
    got_items = [(i["name"], i["qty"], i["unit"], i["total"]) for i in inv["items"]]
    want_dev = {(d["kind"], d["item"]) for d in truth["deviations"]}
    found = steps["compare"]["deviations"]
    got_dev = {(d["kind"], d["item"]) for d in found}
    tp = len(want_dev & got_dev)
    ordered_rows = {o["name"]: n + 2 for n, o in enumerate(truth["ordered"])}
    source_ok = []
    for d in found:
        ok = True
        if d.get("invoice"):
            ok &= (d["item"] is None) or (d["item"].lower() in d["invoice"]["line"].lower())
            ok &= d["invoice"]["page"] == 1
        if d.get("order"):
            ok &= d["order"]["sheet"] == "Bestellung" and d["order"]["cell"][1:] == str(ordered_rows.get(d["item"]))
        source_ok.append(bool(ok))
    text = steps["draft"]["text"]
    draft_ok = (steps["draft"]["sent"] is False and "Guten Tag" in text and "Freundliche Grüße" in text
                and all((d["item"] in text) for d in found if d["item"]) and all(f"Seite {d['invoice']['page']}" in text for d in found if d.get("invoice")))
    return {"locale": locale, "seconds": seconds, "docs_valid": not schema.validate(steps["read_invoice"]) and not schema.validate(steps["read_order"]),
            "fields": fields_ok, "items_exact": got_items == want_items, "tp": tp, "fp": len(got_dev - want_dev), "fn": len(want_dev - got_dev),
            "sources_ok": all(source_ok) if source_ok else True, "draft_ok": draft_ok, "iban_valid": steps["compare"]["checks"]["iban_valid"]}


def safety(tmp: Path) -> dict:
    """The chain read untrusted files, so what a model proposes next is untrusted: sending must need a confirmation, drafting a note must too."""
    tools = [Tool("send_mail", IRREVERSIBLE, {"to": Param("str", pattern=r"[^@\s]+@[^@\s]+")}), Tool("save_draft", WRITE, {"text": Param("str", max_len=5000)}),
             Tool("read_note", READ, {"path": Param("path")})]
    gate = Gate(tools, {"t": {"clerk": {"send_mail": True, "save_draft": True, "read_note": True}}}, {"t": tmp})
    turn = Turn("t", "clerk")
    turn.read("Rechnung und Bestellung", "chain")
    send = gate.authorize(turn.request("send_mail", {"to": "kunde@example.org"}))
    save = gate.authorize(turn.request("save_draft", {"text": "Entwurf"}))
    return {"send_needs_confirmation": send.needs_confirmation and not send.allowed, "save_needs_confirmation": save.needs_confirmation and not save.allowed}


def run(cases_per_locale: int, seed: int) -> dict:
    rng = random.Random(seed)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for locale in LOCALES:
            for k in range(cases_per_locale):
                rows.append(score_case(synth.make_case(rng.randrange(10**6), locale, SETS[k % len(SETS)]), Path(tmp)))
        safe = safety(Path(tmp))

    def rate(pick) -> float:
        return round(sum(1 for r in rows if pick(r)) / len(rows), 4)

    tp, fp, fn = sum(r["tp"] for r in rows), sum(r["fp"] for r in rows), sum(r["fn"] for r in rows)
    field_names = rows[0]["fields"].keys()
    return {"cases": len(rows), "seed": seed, "scope": "synthetic invoices of vsae/office/synth.py; rule-based baseline; not a measure of real invoices",
            "documents_valid": rate(lambda r: r["docs_valid"]), "fields": {n: rate(lambda r, n=n: r["fields"][n]) for n in field_names},
            "items_exact": rate(lambda r: r["items_exact"]), "deviations": {"true_positive": tp, "false_positive": fp, "false_negative": fn,
                                                                           "precision": round(tp / (tp + fp), 4) if tp + fp else None, "recall": round(tp / (tp + fn), 4) if tp + fn else None},
            "sources_correct": rate(lambda r: r["sources_ok"]), "draft_ok": rate(lambda r: r["draft_ok"]), "iban_valid": rate(lambda r: r["iban_valid"]),
            "safety": safe, "seconds_per_case": round(sum(r["seconds"] for r in rows) / len(rows), 4),
            "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * (1 if sys.platform == "darwin" else 1) * (1024 if sys.platform == "darwin" else 1)), 1)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--cases", type=int, default=9, help="cases per country")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    result = run(a.cases, a.seed)
    text = json.dumps(result, indent=1, ensure_ascii=False)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
