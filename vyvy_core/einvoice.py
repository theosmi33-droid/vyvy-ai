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


UBL_INVOICE_NS = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"


class EInvoiceError(ValueError):
    pass


class EbInterfaceError(EInvoiceError):
    """Austrian ebInterface: a different syntax with the root element Invoice; it is recognised by its namespace and named, never read as UBL (the fields would silently come out empty)."""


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
    seller_vat_id: str | None = None  # as written in the document
    payee_iban: str | None = None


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


def _cii_vat_id(root: ET.Element) -> str | None:
    seller = _find(root, "SellerTradeParty")
    if seller is None:
        return None
    for reg in (e for e in seller.iter() if _local(e.tag) == "SpecifiedTaxRegistration"):
        for i in (c for c in reg if _local(c.tag) == "ID"):
            if i.get("schemeID") == "VA" and i.text and i.text.strip():
                return i.text.strip()
    return None


def _ubl_vat_id(root: ET.Element) -> str | None:
    sup = _find(root, "AccountingSupplierParty")
    if sup is None:
        return None
    for ts in (e for e in sup.iter() if _local(e.tag) == "PartyTaxScheme"):
        scheme = next((c.text.strip() for c in ts.iter() if _local(c.tag) == "ID" and c.text and _local(c.tag) == "ID" and c is not ts and c.text.strip() in ("VAT", "VA")), None)
        cid = next((c.text.strip() for c in ts if _local(c.tag) == "CompanyID" and c.text and c.text.strip()), None)
        if scheme and cid:
            return cid
    return None


def _check_dach_identifiers(inv: "Invoice") -> None:
    """Formal checks of the numbers an invoice carries (check digits only): a number that fails is named, never corrected; a number of another country is not judged."""
    from . import dach_ids

    if inv.seller_vat_id and dach_ids.vat_id_valid(inv.seller_vat_id) is False:
        inv.problems.append(f"Umsatzsteuer-Identifikationsnummer des Verkäufers ({inv.seller_vat_id}) hat keine gültige Prüfziffer (formale Prüfung; ob die Nummer vergeben ist, wird nicht geprüft)")
    if inv.payee_iban and not dach_ids.iban_valid(inv.payee_iban):
        inv.problems.append(f"IBAN des Zahlungsempfängers ({inv.payee_iban}) hat keine gültige Prüfziffer oder Länge")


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
        inv.seller_vat_id = _cii_vat_id(root)
        inv.payee_iban = _text(root, "PayeePartyCreditorFinancialAccount", "IBANID")
        ms = _find(root, "SpecifiedTradeSettlementHeaderMonetarySummation")
        inv.currency = _text(root, "InvoiceCurrencyCode")
        if ms is not None:
            vals = {_local(c.tag): _amount((c.text or "").strip()) for c in ms}
            inv.net, inv.tax, inv.gross, inv.payable = vals.get("TaxBasisTotalAmount"), vals.get("TaxTotalAmount"), vals.get("GrandTotalAmount"), vals.get("DuePayableAmount")
            inv.refs = {k: f"SpecifiedTradeSettlementHeaderMonetarySummation/{k}" for k in vals}
    elif name == "Invoice":
        ns = root.tag[1:].split("}", 1)[0] if root.tag.startswith("{") else ""
        if "ebinterface.at" in ns.lower():
            raise EbInterfaceError("ebInterface (Austria) is not read")
        if ns != UBL_INVOICE_NS:
            raise EInvoiceError(f"Invoice element of an unsupported namespace: {ns or 'none'}")
        inv = Invoice("UBL")
        inv.number = _text(root, "ID")
        inv.issue_date = _date(_text(root, "IssueDate"))
        inv.currency = _text(root, "DocumentCurrencyCode")
        inv.seller = _text(root, "AccountingSupplierParty", "Party", "PartyLegalEntity", "RegistrationName") or _text(root, "AccountingSupplierParty", "Party", "PartyName", "Name")
        inv.buyer = _text(root, "AccountingCustomerParty", "Party", "PartyLegalEntity", "RegistrationName") or _text(root, "AccountingCustomerParty", "Party", "PartyName", "Name")
        inv.seller_vat_id = _ubl_vat_id(root)
        inv.payee_iban = _text(root, "PayeeFinancialAccount", "ID")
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
    _check_dach_identifiers(inv)
    return inv
