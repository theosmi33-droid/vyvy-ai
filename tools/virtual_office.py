#!/usr/bin/env python3
"""VYVY Virtual Office: generate, validate and report.

    python tools/virtual_office.py generate --seed 1 --out /tmp/vo1      write the files of company 1 (and nothing else) to a folder
    python tools/virtual_office.py validate --seed 1 [--seeds 1,2,3]     integrity of the world and independent checks of every generated file
    python tools/virtual_office.py report --results cases-virtual.json   coverage report of a run of `python -m vyvy_core.cases --suite virtual`

Large worlds are generated when they are needed and are not kept in the repository. The checks use parsers that are not the writers: pypdf for PDF, zipfile and ElementTree on the raw parts for Office files
and the UBL invoice (with the invoice arithmetic recomputed in decimals), the e-mail package for EML, SQLite for the export. The workflow `virtual-office.yml` adds openpyxl, python-docx and the KoSIT validator.
"""

from __future__ import annotations

import argparse
import email
import email.policy
import io
import json
import re
import sys
import zipfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vyvy_core import virtual_office as V  # noqa: E402
from vyvy_core import virtual_office_files as F  # noqa: E402
from vyvy_core import virtual_office_report as R  # noqa: E402
from vyvy_core import virtual_office_truth as T  # noqa: E402

UBL_ORDER = ["CustomizationID", "ProfileID", "ID", "IssueDate", "DueDate", "InvoiceTypeCode", "DocumentCurrencyCode", "BuyerReference", "AccountingSupplierParty", "AccountingCustomerParty", "Delivery", "PaymentMeans", "PaymentTerms", "TaxTotal", "LegalMonetaryTotal", "InvoiceLine"]
NS = {"cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2", "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"}


def _dec(x: str) -> Decimal:
    return Decimal(x)


def check_ubl(data: bytes) -> list[str]:
    bad: list[str] = []
    root = ET.fromstring(data)
    order = [c.tag.split("}")[1] for c in root]
    idx = [UBL_ORDER.index(t) for t in order if t in UBL_ORDER]
    if idx != sorted(idx):
        bad.append("Elementreihenfolge")
    g = lambda path: root.find(path, NS).text  # noqa: E731
    net = sum((_dec(e.text) for e in root.iterfind("cac:InvoiceLine/cbc:LineExtensionAmount", NS)), Decimal(0))
    if net != _dec(g("cac:LegalMonetaryTotal/cbc:LineExtensionAmount")) or net != _dec(g("cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount")):
        bad.append("Summe der Positionen")
    rate = _dec(g("cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:Percent"))
    tax = (net * rate / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
    if tax != _dec(g("cac:TaxTotal/cbc:TaxAmount")):
        bad.append(f"Umsatzsteuer {tax} gegen {g('cac:TaxTotal/cbc:TaxAmount')}")
    if net + tax != _dec(g("cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount")) or _dec(g("cac:LegalMonetaryTotal/cbc:PayableAmount")) != net + tax:
        bad.append("Bruttosumme")
    for e in root.iterfind("cac:InvoiceLine", NS):
        q, p, ext = (_dec(e.find(x, NS).text) for x in ("cbc:InvoicedQuantity", "cac:Price/cbc:PriceAmount", "cbc:LineExtensionAmount"))
        if (q * p).quantize(Decimal("0.01")) != ext:
            bad.append("Position Menge mal Preis")
    if g("cbc:IssueDate") > g("cbc:DueDate"):
        bad.append("Fälligkeit vor Rechnungsdatum")
    iban = g("cac:PaymentMeans/cac:PayeeFinancialAccount/cbc:ID")
    if int("".join(str(int(c, 36)) for c in iban[4:] + iban[:4])) % 97 != 1:
        bad.append("IBAN-Prüfziffer")
    return bad


def check_cii(data: bytes, inv: dict) -> list[str]:
    """The embedded XML of a ZUGFeRD invoice: read with ElementTree on the raw bytes, the totals recomputed in decimals and compared with the truth of the world (integer cents)."""
    bad: list[str] = []
    root = ET.fromstring(data)
    ns = {"rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100", "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"}
    ms = "rsm:SupplyChainTradeTransaction/ram:ApplicableHeaderTradeSettlement/ram:SpecifiedTradeSettlementHeaderMonetarySummation"
    g = lambda tag: _dec(root.find(f"{ms}/ram:{tag}", ns).text)  # noqa: E731
    net, tax, gross = g("TaxBasisTotalAmount"), g("TaxTotalAmount"), g("GrandTotalAmount")
    if net + tax != gross or g("DuePayableAmount") != gross:
        bad.append("Bruttosumme")
    if (int(net * 100), int(tax * 100), int(gross * 100)) != (inv["net"], inv["vat"], inv["gross"]):
        bad.append("Beträge weichen von der Wahrheit der Welt ab")
    if root.find("rsm:ExchangedDocument/ram:ID", ns).text != inv["number"]:
        bad.append("Rechnungsnummer")
    iban = root.find("rsm:SupplyChainTradeTransaction/ram:ApplicableHeaderTradeSettlement/ram:SpecifiedTradeSettlementPaymentMeans/ram:PayeePartyCreditorFinancialAccount/ram:IBANID", ns).text
    if int("".join(str(int(c, 36)) for c in iban[4:] + iban[:4])) % 97 != 1:
        bad.append("IBAN-Prüfziffer")
    return bad


def validate_world(seed: int, **kw) -> list[str]:
    from pypdf import PdfReader

    w = V.build(V.Config(seed=seed, **kw))
    bad = [f"Welt: {x}" for x in V.integrity(w)]
    files = F.materialize(w)
    reg = {d["path"]: d for d in w["documents"]}
    con = T.open_db(files["wahrheit/world.db"])
    for tbl, key in (("invoices", "invoices"), ("events", "events"), ("tasks", "tasks"), ("times", "times"), ("customers", "customers"), ("mails", "mails")):
        if con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0] != len(w[key]):
            bad.append(f"SQLite {tbl}: Anzahl")
    invs = {i["id"]: i for i in w["invoices"]}
    for path, data in files.items():
        d = reg.get(path)
        try:
            if path.endswith(".pdf"):
                rd = PdfReader(io.BytesIO(data))
                text = "\n".join(p.extract_text() or "" for p in rd.pages)
                if not text.strip():
                    bad.append(f"{path}: kein Text extrahierbar")
                if d["kind"] == "zugferd_pdf":
                    att = {k: v for k, v in rd.attachments.items()}
                    if list(att) != ["factur-x.xml"]:
                        bad.append(f"{path}: eingebettete Datei fehlt oder heißt anders ({list(att)})")
                    else:
                        bad += [f"{path}: {x}" for x in check_cii(att["factur-x.xml"][0], invs[d["invoice"]])]
                if d["kind"] == "rechnung_pdf" and not {"tippfehler", "scan_simuliert"} & set(d["defects"]):
                    inv = invs[d["invoice"]]
                    if inv["number"] not in text or V.money(inv["gross"]) not in text:
                        bad.append(f"{path}: Nummer oder Brutto nicht im extrahierten Text")
            elif path.endswith(".docx"):
                z = zipfile.ZipFile(io.BytesIO(data))
                if z.testzip() is not None or "Kündigung" not in "".join(ET.fromstring(z.read("word/document.xml")).itertext()):
                    bad.append(f"{path}: Paket oder Inhalt")
            elif path.endswith(".xlsx"):
                z = zipfile.ZipFile(io.BytesIO(data))
                sh = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
                ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                rows = sh.findall(".//m:row", ns)
                if d["kind"] == "rechnungsliste_xlsx" and len(rows) - 1 != len(w["invoices"]):
                    bad.append(f"{path}: Zeilenzahl")
                if d["kind"] == "offene_posten_xlsx":
                    total = sum(Decimal(r.findall("m:c", ns)[3].find("m:v", ns).text) for r in rows[1:])
                    if int(total * 100) != T.open_items_cents(con):
                        bad.append(f"{path}: Summe weicht von der SQL-Referenz ab")
            elif path.endswith(".eml"):
                msg = email.message_from_bytes(data, policy=email.policy.default)
                if not msg["Date"] or not str(msg["From"]).endswith(".example") or not str(msg["To"]).endswith(".example"):
                    bad.append(f"{path}: Kopfzeilen oder Adressbereich")
                if d["mail"] and next(m for m in w["mails"] if m["id"] == d["mail"]).get("kind") == "rechnung" and not list(msg.iter_attachments()):
                    bad.append(f"{path}: Anhang fehlt")
            elif path.endswith(".ics"):
                t = data.decode()
                if t.count("BEGIN:VEVENT") != t.count("END:VEVENT") or t.count("BEGIN:VEVENT") != len([e for e in w["events"] if e["user"] == d["user"]]):
                    bad.append(f"{path}: Termine")
            elif path.endswith(".xml"):
                bad += [f"{path}: {x}" for x in check_ubl(data)]
        except Exception as e:  # noqa: BLE001 - a file that cannot be read is the finding
            bad.append(f"{path}: {type(e).__name__}: {e}")
    blob = b"\n".join(v for k, v in files.items() if not k.endswith((".db", ".pdf", ".docx", ".xlsx")))
    for m in re.findall(rb"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+)", blob):
        if not m.endswith(b".example"):
            bad.append(f"Adresse außerhalb von .example: {m.decode()}")
            break
    return bad


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--seed", type=int, required=True)
    g.add_argument("--out", type=Path, required=True)
    v = sub.add_parser("validate")
    v.add_argument("--seed", type=int, default=1)
    v.add_argument("--seeds", default="")
    r = sub.add_parser("report")
    r.add_argument("--results", type=Path, required=True)
    r.add_argument("--name", default="Lauf")
    r.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "generate":
        w = V.build(V.Config(seed=a.seed))
        files = F.materialize(w)
        for p, data in files.items():
            if p.startswith("wahrheit/"):
                continue  # the truth is not part of what is given out
            t = a.out / p
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_bytes(data)
        print(json.dumps({"files": len([p for p in files if not p.startswith("wahrheit/")]), "company": w["company"]["name"], "today": w["company"]["today"]}, ensure_ascii=False))
        return 0
    if a.cmd == "validate":
        seeds = [int(x) for x in a.seeds.split(",") if x] or [a.seed]
        allbad = {s: validate_world(s) for s in seeds}
        print(json.dumps({"seeds": seeds, "problems": {str(s): b for s, b in allbad.items() if b}}, ensure_ascii=False))
        return 1 if any(allbad.values()) else 0
    res = json.loads(a.results.read_text(encoding="utf-8"))
    s = R.summarize(res)
    print(R.markdown(a.name, s))
    if a.json:
        a.json.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
