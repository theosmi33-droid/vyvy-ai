"""Structured e-invoices (XRechnung and the XML part of ZUGFeRD / Factur-X): read with the standard library, check the arithmetic, never estimate.

Formats: UN/CEFACT Cross Industry Invoice (XRechnung CII, ZUGFeRD, Factur-X) and UBL 2.1 Invoice (XRechnung UBL). A document with a DOCTYPE or entity declaration is refused before
parsing (entity expansion attacks). Amounts are Decimal. Every value carries the path it was read from, so that an answer can cite it. A mismatch between net, tax and gross
is reported, not corrected.

`parse(data)` is what the office path and the model see. `parse(data, erweitert=True)` reads more for the fact card (vyvy_core/faktenkarte.py): the UBL CreditNote and ebInterface 4.0 to 4.3. The default stays as it is,
because the measured answers of the model depend on the texts of the office path.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

DANGEROUS_XML = re.compile(rb"<!DOCTYPE|<!ENTITY", re.I)


UBL_INVOICE_NS = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
UBL_CREDIT_NOTE_NS = "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"


class EInvoiceError(ValueError):
    pass


EBINTERFACE_READ = ("5p0", "6p0", "6p1")  # versions whose element paths were checked against the published schemas (austriapro/ebinterface-standards); 4.x has another tax structure and is read for the fact card only
EBINTERFACE_4 = ("4p0", "4p1", "4p2", "4p3")


class EbInterfaceError(EInvoiceError):
    """Austrian ebInterface of a version that is not read: recognised by its namespace and named, never read as UBL (the fields would silently come out empty)."""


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
    wurzel: ET.Element | None = field(default=None, repr=False, compare=False)  # the document itself, for vyvy_core/rechnungsdetails.py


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


def _children(e: ET.Element, name: str) -> list[ET.Element]:
    return [c for c in e if _local(c.tag) == name]


def _attribut(e: ET.Element, name: str) -> str | None:
    """An attribute by its local name: ebInterface 4.x writes its attributes with the namespace, 5.0 and later without."""
    return next((v.strip() for k, v in e.attrib.items() if _local(k) == name and v.strip()), None)


def ebinterface_steuerzeilen(root: ET.Element) -> list[tuple[str | None, str | None, str | None, str | None, str | None]]:
    """(rate, taxable amount, tax amount, category code, reason of an exemption) per line of the tax block as written: Tax/TaxItem from 5.0 on, Tax/VAT/VATItem in 4.1 to 4.3, Tax/VAT/Item in 4.0."""
    def t(e: ET.Element, *namen: str) -> str | None:
        return next((c.text.strip() for n in namen for c in _children(e, n) if c.text and c.text.strip()), None)

    zeilen = []
    for steuer in _children(root, "Tax")[:1]:
        for i in _children(steuer, "TaxItem"):
            p = _children(i, "TaxPercent")
            zeilen.append((t(i, "TaxPercent"), t(i, "TaxableAmount"), t(i, "TaxAmount"), _attribut(p[0], "TaxCategoryCode") if p else None, t(i, "Comment")))
        for i in (x for v in _children(steuer, "VAT") for n in ("VATItem", "Item") for x in _children(v, n)):
            zeilen.append((t(i, "VATRate", "TaxRate"), t(i, "TaxedAmount"), t(i, "Amount"), None, t(i, "TaxExemption")))
    return zeilen


def _tax_total(amounts: list[ET.Element], currency: str | None) -> ET.Element | None:
    """The tax total in the currency of the invoice: EN 16931 allows a second one in the accounting currency of the seller (BT-111). None if that does not single one out; the caller keeps its own rule then."""
    fitting = [a for a in amounts if _attribut(a, "currencyID") == currency]
    return fitting[0] if currency and len(amounts) > 1 and len(fitting) == 1 else None


def _parse_ebinterface(root: ET.Element) -> "Invoice":
    """ebInterface 5.0, 6.0, 6.1 (Austria), for the fact card also 4.0 to 4.3. Header figures only: net is the sum of the taxable amounts per tax rate, tax the sum of the tax amounts (None if one is missing), gross and payable as written.
    A document with a further tax (OtherTax) is not checked for net + tax = gross: its gross amount holds more than the two sums."""
    inv = Invoice("ebInterface", wurzel=root)
    inv.currency = _attribut(root, "InvoiceCurrency")
    num = _children(root, "InvoiceNumber")
    inv.number = num[0].text.strip() if num and num[0].text and num[0].text.strip() else None
    d = _children(root, "InvoiceDate")
    m = re.match(r"\d{4}-\d{2}-\d{2}", d[0].text.strip()) if d and d[0].text else None  # xs:date may carry a time zone
    inv.issue_date = m.group(0) if m else None
    inv.seller = _text(root, "Biller", "Address", "Name")
    inv.buyer = _text(root, "InvoiceRecipient", "Address", "Name")
    inv.seller_vat_id = _text(root, "Biller", "VATIdentificationNumber")
    inv.payee_iban = _text(root, "PaymentMethod", "BeneficiaryAccount", "IBAN")
    for name, label in (("TotalGrossAmount", "gross"), ("PayableAmount", "payable")):
        e = _children(root, name)
        setattr(inv, label, _amount(e[0].text.strip()) if e and e[0].text else None)
    steuer = _children(root, "Tax")
    if (items := ebinterface_steuerzeilen(root)):
        basis, betrag = [_amount(i[1]) for i in items], [_amount(i[2]) for i in items]
        inv.net = sum(basis, Decimal(0)) if None not in basis else None
        inv.tax = sum(betrag, Decimal(0)) if None not in betrag else None
    inv.refs = {"net": "Tax/TaxItem/TaxableAmount (Summe)", "tax": "Tax/TaxItem/TaxAmount (Summe)", "gross": "TotalGrossAmount", "payable": "PayableAmount"}
    weitere_steuer = bool(steuer and _children(steuer[0], "OtherTax"))
    if weitere_steuer:
        inv.problems.append("Die Rechnung enthält eine weitere Steuer (OtherTax); Netto und Steuer sind darum nicht gegen Brutto geprüft")
    return _fertig(inv, summen_pruefen=not weitere_steuer)


def _check_dach_identifiers(inv: "Invoice") -> None:
    """Formal checks of the numbers an invoice carries (check digits only): a number that fails is named, never corrected; a number of another country is not judged."""
    from . import dach_ids

    if inv.seller_vat_id and dach_ids.vat_id_valid(inv.seller_vat_id) is False:
        inv.problems.append(f"Umsatzsteuer-Identifikationsnummer des Verkäufers ({inv.seller_vat_id}) hat keine gültige Prüfziffer (formale Prüfung; ob die Nummer vergeben ist, wird nicht geprüft)")
    if inv.payee_iban and not dach_ids.iban_valid(inv.payee_iban):
        inv.problems.append(f"IBAN des Zahlungsempfängers ({inv.payee_iban}) hat keine gültige Prüfziffer oder Länge")


def _fertig(inv: "Invoice", summen_pruefen: bool = True) -> "Invoice":
    """The checks every syntax goes through: required fields, net + tax = gross, the check digits of the numbers."""
    for label in ("number", "issue_date", "net", "gross"):
        if getattr(inv, label) is None:
            inv.problems.append(f"{label} fehlt oder ist nicht lesbar")
    if summen_pruefen and inv.net is not None and inv.tax is not None and inv.gross is not None and inv.net + inv.tax != inv.gross:
        inv.problems.append(f"Rechenfehler im Dokument: Netto {inv.net} + Steuer {inv.tax} ergibt {inv.net + inv.tax}, angegeben ist Brutto {inv.gross}")
    _check_dach_identifiers(inv)
    return inv


def parse(data: bytes, erweitert: bool = False) -> Invoice:
    if DANGEROUS_XML.search(data[:200_000]):
        raise EInvoiceError("DOCTYPE or ENTITY declaration: refused")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise EInvoiceError(f"not well-formed XML: {e}") from e
    name = _local(root.tag)
    if name == "CrossIndustryInvoice":
        inv = Invoice("CII", wurzel=root)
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
            if (tax := _tax_total(_children(ms, "TaxTotalAmount"), inv.currency)) is not None:
                inv.tax = _amount((tax.text or "").strip())
            inv.refs = {k: f"SpecifiedTradeSettlementHeaderMonetarySummation/{k}" for k in vals}
    elif name == "Invoice" or (erweitert and name == "CreditNote"):
        ns = root.tag[1:].split("}", 1)[0] if root.tag.startswith("{") else ""
        if "ebinterface.at" in ns.lower():
            version = ns.rstrip("/").rsplit("/", 1)[-1]
            if version not in EBINTERFACE_READ + (EBINTERFACE_4 if erweitert else ()):
                raise EbInterfaceError(f"ebInterface version {version} is not read")
            return _parse_ebinterface(root)
        if ns != (UBL_CREDIT_NOTE_NS if name == "CreditNote" else UBL_INVOICE_NS):
            raise EInvoiceError(f"{name} element of an unsupported namespace: {ns or 'none'}")
        inv = Invoice("UBL", wurzel=root)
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
        tax = _tax_total([a for t in _children(root, "TaxTotal") for a in _children(t, "TaxAmount")], inv.currency)
        tax = tax if tax is not None else _find(root, "TaxTotal", "TaxAmount")
        inv.tax = _amount(tax.text.strip()) if tax is not None and tax.text else None
        inv.refs = {"net": "LegalMonetaryTotal/TaxExclusiveAmount", "gross": "LegalMonetaryTotal/TaxInclusiveAmount", "payable": "LegalMonetaryTotal/PayableAmount", "tax": "TaxTotal/TaxAmount"}
    else:
        raise EInvoiceError(f"not a supported e-invoice root element: {name}")
    return _fertig(inv)
