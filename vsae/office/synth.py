"""Synthetic German, Austrian and Swiss invoices (PDF) and order sheets (xlsx) with known deviations, for the office benchmark.

Everything here is invented: company names, items, IBANs (valid check digits, no real accounts), amounts. The files are written by hand (valid PDF xref, minimal
xlsx), so the benchmark does not depend on a document generator. Each case returns the files and the truth: which deviations were put in and where.
"""

from __future__ import annotations

import io
import random
import zipfile
from decimal import ROUND_HALF_UP, Decimal

from vsae.tables.calc import VAT

ITEMS = [("Aktenordner A4", "3.50"), ("Kopierpapier 500 Blatt", "4.90"), ("Kugelschreiber blau", "0.85"), ("Haftnotizen 76x76", "2.10"), ("Tonerkartusche schwarz", "79.00"),
         ("Bürostuhl Standard", "189.00"), ("Schreibtischlampe LED", "34.50"), ("USB-Stick 64 GB", "9.90"), ("Whiteboard-Marker 4er", "6.40"), ("Locher 4-fach", "7.80"),
         ("Hängeregister 25 Stück", "12.30"), ("Tischkalender 2027", "8.50")]
COMPANIES = ["Musterfirma GmbH", "Alpenbedarf AG", "Nordlicht Büro KG", "Bergwerk Handels GmbH", "Seeblick Service AG"]
WORDS = {"de-DE": ("Umsatzsteuer", "EUR", "DE"), "de-AT": ("USt", "EUR", "AT"), "de-CH": ("MWST", "CHF", "CH")}
DEVIATIONS = ("quantity_differs", "price_differs", "missing_on_invoice", "not_ordered", "line_total_wrong", "vat_wrong")


def iban(country: str, rng: random.Random) -> str:
    body, tail = {"DE": (8 + 10, "131400"), "AT": (5 + 11, "102900"), "CH": (5 + 12, "121700")}[country]
    digits = "".join(str(rng.randrange(10)) for _ in range(body))
    check = 98 - int(digits + tail) % 97
    return f"{country}{check:02d}{digits}"


def money(value: Decimal, locale: str) -> str:
    q = value.quantize(Decimal("0.01"), ROUND_HALF_UP)
    whole, frac = f"{q:.2f}".split(".")
    sign = "-" if whole.startswith("-") else ""
    whole = whole.lstrip("-")
    groups = []
    while whole:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    if locale == "de-CH":
        return f"{sign}{chr(39).join(groups)}.{frac}"
    return f"{sign}{'.'.join(groups)},{frac}"


def make_pdf(pages: list[list[str]]) -> bytes:
    """A PDF with one text line per list entry (an empty entry is a blank line), Helvetica 11 pt, valid cross-reference table."""
    objs: list[bytes] = [b"", b""]
    font = len(objs) + 1
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    kids = []
    for lines in pages:
        ops = ["BT /F1 11 Tf 14 TL 50 790 Td"] + [f"({_esc(ln)}) Tj T*" if ln else "T*" for ln in lines] + ["ET"]
        stream = "\n".join(ops).encode("cp1252", "replace")
        objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        content = len(objs)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 {font} 0 R >> >> /Contents {content} 0 R >>".encode())
        kids.append(len(objs))
    objs[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_xlsx(rows: list[list]) -> bytes:
    """A workbook with one sheet 'Bestellung'; numbers (int, Decimal) are stored as numbers, text as shared strings."""
    shared: list[str] = []
    cells = []
    for r, row in enumerate(rows, start=1):
        for c, value in enumerate(row):
            ref = f"{chr(65 + c)}{r}"
            if isinstance(value, (int, Decimal)):
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            else:
                shared.append(str(value))
                cells.append(f'<c r="{ref}" t="s"><v>{len(shared) - 1}</v></c>')
    by_row: dict[int, list[str]] = {}
    for cell in cells:
        by_row.setdefault(int("".join(ch for ch in cell.split('"')[1] if ch.isdigit())), []).append(cell)
    sheet = "".join(f'<row r="{r}">{"".join(cs)}</row>' for r, cs in sorted(by_row.items()))
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", f'<workbook {ns} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Bestellung" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>{sheet}</sheetData></worksheet>")
        z.writestr("xl/sharedStrings.xml", f"<sst {ns}>{''.join(f'<si><t>{_xml(s)}</t></si>' for s in shared)}</sst>")
    return buf.getvalue()


def _xml(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def make_case(seed: int, locale: str = "de-DE", deviations: tuple[str, ...] = ()) -> dict:
    """{pdf, xlsx, truth}: truth lists the invoice fields, the ordered items and the deviations that were put into the invoice."""
    rng = random.Random(seed)
    tax_word, currency, country = WORDS[locale]
    rate = VAT[locale][0]
    chosen = rng.sample(ITEMS, rng.randint(3, 6))
    ordered = [{"name": n, "qty": rng.randint(1, 40), "price": Decimal(p)} for n, p in chosen]
    invoiced = [dict(o) for o in ordered]
    truth_dev: list[dict] = []
    for kind in deviations:
        if kind == "vat_wrong":
            continue
        pick = rng.randrange(len(invoiced)) if invoiced else 0
        if kind == "quantity_differs":
            invoiced[pick]["qty"] += rng.randint(1, 5)
            truth_dev.append({"kind": kind, "item": invoiced[pick]["name"]})
        elif kind == "price_differs":
            invoiced[pick]["price"] += Decimal("0.50")
            truth_dev.append({"kind": kind, "item": invoiced[pick]["name"]})
        elif kind == "missing_on_invoice":
            truth_dev.append({"kind": kind, "item": invoiced.pop(pick)["name"]})
        elif kind == "not_ordered":
            extra = next(i for i in ITEMS if i[0] not in {o["name"] for o in ordered})
            invoiced.append({"name": extra[0], "qty": 2, "price": Decimal(extra[1])})
            truth_dev.append({"kind": kind, "item": extra[0]})
    totals = [Decimal(i["qty"]) * i["price"] for i in invoiced]
    wrong_line = None
    if "line_total_wrong" in deviations and totals:
        wrong_line = rng.randrange(len(totals))
        totals[wrong_line] += Decimal("1.00")
        truth_dev.append({"kind": "line_total_wrong", "item": invoiced[wrong_line]["name"]})
    net = sum(totals, Decimal(0)) if "line_total_wrong" not in deviations else sum((Decimal(i["qty"]) * i["price"] for i in invoiced), Decimal(0))
    vat = (net * rate / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
    gross = net + vat
    if "vat_wrong" in deviations:
        gross += Decimal("5.00")
        truth_dev.append({"kind": "vat_wrong", "item": None})
    number = f"RE-2026-{rng.randint(100, 999):04d}"
    order_no = f"B-{rng.randint(1000, 9999)}"
    date = f"{rng.randint(1, 28):02d}.{rng.randint(1, 12):02d}.2026"
    account = iban(country, rng)
    lines = [rng.choice(COMPANIES), "Beispielstraße 1, Musterstadt", "", "Rechnung", f"Rechnungsnummer: {number}", f"Rechnungsdatum: {date}", f"Bestellnummer: {order_no}", "",
             "Pos Bezeichnung Menge Einzelpreis Gesamt"]
    for n, (item, total) in enumerate(zip(invoiced, totals), start=1):
        lines.append(f"{n} {item['name']} {item['qty']} {money(item['price'], locale)} {money(total, locale)}")
    lines += ["", f"Nettobetrag: {money(net, locale)} {currency}", f"{tax_word} {rate:g} %: {money(vat, locale)} {currency}", f"Gesamtbetrag: {money(gross, locale)} {currency}", "",
              f"IBAN: {account}"]
    rows: list[list] = [["Artikel", "Menge", "Preis"]] + [[o["name"], o["qty"], o["price"]] for o in ordered]
    return {"pdf": make_pdf([lines]), "xlsx": make_xlsx(rows), "locale": locale,
            "truth": {"number": number, "date": date, "order_no": order_no, "net": str(net), "vat": str(vat), "gross": str(gross), "iban": account,
                      "items": [{"name": i["name"], "qty": i["qty"], "unit": str(i["price"]), "total": str(t)} for i, t in zip(invoiced, totals)],
                      "ordered": [{"name": o["name"], "qty": o["qty"], "price": str(o["price"])} for o in ordered], "deviations": truth_dev}}
