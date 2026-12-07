"""Structured e-invoices (XRechnung and the XML part of ZUGFeRD / Factur-X): read with the standard library, check the arithmetic, never estimate.

Formats: UN/CEFACT Cross Industry Invoice (XRechnung CII, ZUGFeRD, Factur-X) and UBL 2.1 Invoice (XRechnung UBL). A document with a DOCTYPE or entity declaration is refused before
parsing (entity expansion attacks). Amounts are Decimal. Every value carries the path it was read from, so that an answer can cite it. A mismatch between net, tax and gross
is reported, not corrected.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

DANGEROUS_XML = re.compile(rb"<!DOCTYPE|<!ENTITY", re.I)


class EInvoiceError(ValueError):
    pass


@dataclass
class Invoice:
    syntax: str
    number: str | None = None
    issue_date: str | None = None  # ISO
    currency: str | None = None
    seller: str | None = None
    buyer: str | None = None
    net: Decimal | None = None
    tax: Decimal | None = None
    gross: Decimal | None = None
    payable: Decimal | None = None
    refs: dict[str, str] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find(root: ET.Element, *path: str) -> ET.Element | None:
    cur = [root]
    for name in path:
        nxt = [c for e in cur for c in e.iter() if _local(c.tag) == name and c is not e]
        if not nxt:
            return None
        cur = nxt[:1]
    return cur[0]


def _text(root: ET.Element, *path: str) -> str | None:
    e = _find(root, *path)
    return e.text.strip() if e is not None and e.text and e.text.strip() else None


def _amount(v: str | None) -> Decimal | None:
    try:
        return Decimal(v) if v is not None else None
    except InvalidOperation:
        return None


def _date(v: str | None) -> str | None:
    if v and re.fullmatch(r"\d{8}", v):
        return f"{v[:4]}-{v[4:6]}-{v[6:]}"
    return v if v and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else None


def parse(data: bytes) -> Invoice:
    if DANGEROUS_XML.search(data[:200_000]):
        raise EInvoiceError("DOCTYPE or ENTITY declaration: refused")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise EInvoiceError(f"not well-formed XML: {e}") from e
    name = _local(root.tag)
    if name == "CrossIndustryInvoice":
        inv = Invoice("CII")
        inv.number = _text(root, "ExchangedDocument", "ID")
        inv.issue_date = _date(_text(root, "ExchangedDocument", "IssueDateTime", "DateTimeString"))
        inv.seller = _text(root, "SellerTradeParty", "Name")
        inv.buyer = _text(root, "BuyerTradeParty", "Name")
        ms = _find(root, "SpecifiedTradeSettlementHeaderMonetarySummation")
        inv.currency = _text(root, "InvoiceCurrencyCode")
        if ms is not None:
            vals = {_local(c.tag): _amount((c.text or "").strip()) for c in ms}
            inv.net, inv.tax, inv.gross, inv.payable = vals.get("TaxBasisTotalAmount"), vals.get("TaxTotalAmount"), vals.get("GrandTotalAmount"), vals.get("DuePayableAmount")
            inv.refs = {k: f"SpecifiedTradeSettlementHeaderMonetarySummation/{k}" for k in vals}
    elif name == "Invoice":
        inv = Invoice("UBL")
        inv.number = _text(root, "ID")
        inv.issue_date = _date(_text(root, "IssueDate"))
        inv.currency = _text(root, "DocumentCurrencyCode")
        inv.seller = _text(root, "AccountingSupplierParty", "Party", "PartyLegalEntity", "RegistrationName") or _text(root, "AccountingSupplierParty", "Party", "PartyName", "Name")
        inv.buyer = _text(root, "AccountingCustomerParty", "Party", "PartyLegalEntity", "RegistrationName") or _text(root, "AccountingCustomerParty", "Party", "PartyName", "Name")
        inv.net = _amount(_text(root, "LegalMonetaryTotal", "TaxExclusiveAmount"))
        inv.gross = _amount(_text(root, "LegalMonetaryTotal", "TaxInclusiveAmount"))
        inv.payable = _amount(_text(root, "LegalMonetaryTotal", "PayableAmount"))
        tax = _find(root, "TaxTotal", "TaxAmount")
        inv.tax = _amount(tax.text.strip()) if tax is not None and tax.text else None
        inv.refs = {"net": "LegalMonetaryTotal/TaxExclusiveAmount", "gross": "LegalMonetaryTotal/TaxInclusiveAmount", "payable": "LegalMonetaryTotal/PayableAmount", "tax": "TaxTotal/TaxAmount"}
    else:
        raise EInvoiceError(f"not a supported e-invoice root element: {name}")
    for label in ("number", "issue_date", "net", "gross"):
        if getattr(inv, label) is None:
            inv.problems.append(f"{label} fehlt oder ist nicht lesbar")
    if inv.net is not None and inv.tax is not None and inv.gross is not None and inv.net + inv.tax != inv.gross:
        inv.problems.append(f"Rechenfehler im Dokument: Netto {inv.net} + Steuer {inv.tax} ergibt {inv.net + inv.tax}, angegeben ist Brutto {inv.gross}")
    return inv
