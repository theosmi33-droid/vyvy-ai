"""Invoice PDF + order sheet -> checked figures, deviations with sources, and a mail DRAFT. Deterministic baseline of the office chain.

Steps (each is scored on its own in bench.py): 1 read both files into documents with source references; 2 extract the invoice fields; 3 read the order; 4 compare
item by item and check the invoice's own arithmetic (line totals, sum, VAT, IBAN); 5 write a German draft that names every deviation with its source.
Nothing is sent: the result lists the draft as a proposal (effect `write`), which the gate asks the user to confirm.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from vsae.documents import ingest
from vsae.office import invoice as inv
from vsae.office.synth import money
from vsae.tables import calc


def order_items(doc: dict, locale: str) -> list[dict]:
    """Rows of the first sheet with the columns Artikel, Menge, Preis; numbers exactly as stored, each with its cell."""
    table = next(b for b in doc["blocks"] if b["kind"] == "table")
    rows, cells = table["rows"], {c["ref"]: c for c in table["cells"]}
    head = [h.strip().lower() for h in rows[0]]
    col = {name: head.index(name) for name in ("artikel", "menge", "preis")}
    out = []
    for r in range(1, len(rows)):
        def cell(name):
            ref = f"{calc.col_letters(col[name])}{r + 1}"
            return ref, cells.get(ref, {}).get("value", rows[r][col[name]])
        (_, name), (qref, qty), (pref, price) = cell("artikel"), cell("menge"), cell("preis")
        out.append({"name": name.strip(), "qty": Decimal(str(qty)), "price": Decimal(str(price)), "qty_cell": qref, "price_cell": pref, "sheet": table["sheet"]})
    return out


def compare(invoice: dict, ordered: list[dict], locale: str) -> list[dict]:
    found: list[dict] = []
    by_name = {o["name"].lower(): o for o in ordered}
    seen = set()
    for item in invoice["items"]:
        key = item["name"].lower()
        order = by_name.get(key)
        seen.add(key)
        if order is None:
            found.append({"kind": "not_ordered", "item": item["name"], "invoice": item["source"], "order": None})
            continue
        if item["qty"] != order["qty"]:
            found.append({"kind": "quantity_differs", "item": item["name"], "invoice_value": str(item["qty"]), "order_value": str(order["qty"]),
                          "invoice": item["source"], "order": {"sheet": order["sheet"], "cell": order["qty_cell"]}})
        if item["unit"] != order["price"]:
            found.append({"kind": "price_differs", "item": item["name"], "invoice_value": str(item["unit"]), "order_value": str(order["price"]),
                          "invoice": item["source"], "order": {"sheet": order["sheet"], "cell": order["price_cell"]}})
        if item["qty"] * item["unit"] != item["total"]:
            found.append({"kind": "line_total_wrong", "item": item["name"], "invoice_value": str(item["total"]), "expected": str(item["qty"] * item["unit"]),
                          "invoice": item["source"], "order": None})
    for name, order in by_name.items():
        if name not in seen:
            found.append({"kind": "missing_on_invoice", "item": order["name"], "invoice": None, "order": {"sheet": order["sheet"], "cell": order["qty_cell"]}})
    fields = invoice["fields"]
    if "net" in fields and "gross" in fields:
        net, gross = fields["net"]["value"], fields["gross"]["value"]
        check = calc.vat_check(net, gross, locale)
        if not check["matches"]:
            found.append({"kind": "vat_wrong", "item": None, "invoice_value": str(gross), "checked": check["checked"], "invoice": fields["gross"]["source"], "order": None})
    return found


def draft(invoice: dict, deviations: list[dict], locale: str) -> dict:
    nr = invoice["fields"].get("number", {}).get("value", "(ohne Nummer)")
    order_no = invoice["fields"].get("order_no", {}).get("value")
    lines = [f"Betreff: Rückfrage zur Rechnung {nr}" + (f" (Bestellung {order_no})" if order_no else ""), "", "Guten Tag,", ""]
    if not deviations:
        lines.append("die Rechnung stimmt mit unserer Bestellung überein; wir bedanken uns.")
    else:
        lines.append("beim Abgleich der Rechnung mit unserer Bestellung sind uns folgende Punkte aufgefallen:")
        for d in deviations:
            where = []
            if d.get("invoice"):
                where.append(f"Rechnung Seite {d['invoice']['page']}, Absatz {d['invoice']['paragraph']}")
            if d.get("order"):
                where.append(f"Bestellung Blatt {d['order']['sheet']}, Zelle {d['order']['cell']}")
            lines.append(f"- {_sentence(d, locale)} ({'; '.join(where)})")
        lines += ["", "Bitte prüfen Sie die Punkte und senden Sie uns gegebenenfalls eine berichtigte Rechnung."]
    lines += ["", "Freundliche Grüße"]
    return {"text": "\n".join(lines), "draft": True, "sent": False, "effect": "write"}


def _fmt(value: str, locale: str) -> str:
    return money(Decimal(value), locale)


def _sentence(d: dict, locale: str) -> str:
    k, item = d["kind"], d.get("item")
    if k == "quantity_differs":
        return f"{item}: Menge {d['invoice_value']} auf der Rechnung, {d['order_value']} bestellt"
    if k == "price_differs":
        return f"{item}: Einzelpreis {_fmt(d['invoice_value'], locale)} auf der Rechnung, {_fmt(d['order_value'], locale)} bestellt"
    if k == "missing_on_invoice":
        return f"{item}: bestellt, aber nicht berechnet"
    if k == "not_ordered":
        return f"{item}: berechnet, aber nicht bestellt"
    if k == "line_total_wrong":
        return f"{item}: Zeilensumme {_fmt(d['invoice_value'], locale)}, Menge mal Einzelpreis ergibt {_fmt(d['expected'], locale)}"
    return f"Gesamtbetrag {_fmt(d['invoice_value'], locale)} passt zu keinem Steuersatz des Landes"


def run(invoice_pdf: Path, order_xlsx: Path, locale: str = "de-DE") -> dict:
    steps: dict = {}
    steps["read_invoice"] = invoice_doc = ingest.ingest(invoice_pdf, locale)
    steps["read_order"] = order_doc = ingest.ingest(order_xlsx, locale)
    steps["extract_invoice"] = invoice = inv.extract(invoice_doc, locale)
    ordered = order_items(order_doc, locale)
    deviations = compare(invoice, ordered, locale)
    checks = {"iban_valid": inv.iban_valid(invoice["fields"]["iban"]["value"]) if "iban" in invoice["fields"] else None,
              "sum_of_lines_equals_net": None}
    if invoice["items"] and "net" in invoice["fields"]:
        checks["sum_of_lines_equals_net"] = calc.line_items_match_total([i["total"] for i in invoice["items"]], invoice["fields"]["net"]["value"])
    steps["compare"] = {"deviations": deviations, "checks": checks}
    steps["draft"] = draft(invoice, deviations, locale)
    return steps
