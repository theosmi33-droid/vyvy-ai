"""Writers for the real file formats of the Virtual Office: PDF, DOCX, XLSX, CSV, EML, ICS, XML (UBL invoice) and SQLite. Standard library only (the CI test image has pytest, pypdf, numpy, hypothesis, cryptography).

The writers are small on purpose and follow the file format specifications (ISO 32000 for the PDF with a standard font, ECMA-376 for the two Office packages, RFC 5322 and RFC 5545, OASIS UBL 2.1 with the
EN 16931 customisation id of XRechnung). They are NOT validated by the code that reads them in the product: the tests open them with independent parsers (pypdf, zipfile and ElementTree on the raw
parts) and the workflow `virtual-office.yml` opens them with openpyxl and python-docx and checks the XML invoices with the KoSIT validator where it can be fetched.

Document defects (typos, a missing field, OCR-like noise) are applied to the TEXT before it is written, with the seed of the document, so that the same world gives the same files.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import random
import re
import sqlite3
import zipfile
from email.message import EmailMessage
from email.utils import format_datetime
from xml.sax.saxutils import escape

from .virtual_office import de_date, money

# ---- text defects --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------


class _FixedZip(zipfile.ZipFile):
    """The same world gives the same bytes: entries carry a fixed time stamp instead of the moment of writing (two builds within different seconds differed, the public test flickered)."""

    def writestr(self, item, data, *args, **kwargs):
        if isinstance(item, str):
            info = zipfile.ZipInfo(item, (2026, 1, 1, 0, 0, 0))
            info.compress_type = self.compression
            info.external_attr = 0o600 << 16
            item = info
        return super().writestr(item, data, *args, **kwargs)


def typo(text: str, r: random.Random, rate: float = 0.015, protect: tuple[str, ...] = ()) -> str:
    """Letter swaps and dropped letters in words of five letters or more; words that contain a digit, and the protected words, stay as they are (a number must survive: the task is about the content)."""
    out = []
    for w in re.split(r"(\s+)", text):
        if len(w) >= 5 and w.isalpha() and w not in protect and r.random() < rate * 10:
            i = r.randint(1, len(w) - 3)
            w = w[:i] + w[i + 1] + w[i] + w[i + 2:] if r.random() < 0.6 else w[:i] + w[i + 1:]
        out.append(w)
    return "".join(out)


def ocr_noise(text: str, r: random.Random) -> str:
    """The kind of errors a poor scan gives after text recognition (it is NOT a scan: no image is made). Digits in amounts stay untouched, so that the amount is still the true one."""
    table = {"l": "1", "I": "l", "O": "0", "rn": "m", "ß": "B", "ü": "u"}
    out = []
    for w in re.split(r"(\s+)", text):
        if w.strip() and not any(c.isdigit() for c in w) and r.random() < 0.08:
            for a, b in table.items():
                if a in w:
                    w = w.replace(a, b, 1)
                    break
        out.append(w)
    return "".join(out)


# ---- PDF -----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------


def _pdf_str(s: str) -> bytes:
    b = s.encode("cp1252", errors="replace")
    return b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def pdf(pages: list[list[str]], title: str = "Dokument", attachment: tuple[str, bytes] | None = None) -> bytes:
    """A PDF 1.4 with Helvetica (standard font, WinAnsiEncoding): one list of lines per page. Text is extractable (the text layer is the content)."""
    objs: list[bytes] = []
    kids = []
    font_id = 3 + 2 * len(pages)
    for i, lines in enumerate(pages):
        content = b"BT\n/F1 10 Tf\n13 TL\n50 790 Td\n" + b"".join(b"(" + _pdf_str(line) + b") Tj T*\n" for line in lines) + b"ET"
        page_id, cont_id = 3 + 2 * i, 4 + 2 * i
        kids.append(f"{page_id} 0 R")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {cont_id} 0 R >>".encode())
        objs.append(b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    info_id = font_id + 1
    objs.append(b"<< /Title (" + _pdf_str(title) + b") /Producer (VYVY Virtual Office) >>")
    root = b"<< /Type /Catalog /Pages 2 0 R >>"
    if attachment is not None:  # an embedded file as in a ZUGFeRD / Factur-X invoice: the XML stream, its file specification, the name tree and the associated-files entry of the catalog
        stream_id, spec_id = info_id + 1, info_id + 2
        fname, blob = attachment
        objs.append(b"<< /Type /EmbeddedFile /Subtype /text#2Fxml /Length " + str(len(blob)).encode() + b" >>\nstream\n" + blob + b"\nendstream")
        objs.append(f"<< /Type /Filespec /F ({fname}) /UF ({fname}) /AFRelationship /Data /EF << /F {stream_id} 0 R /UF {stream_id} 0 R >> >>".encode())
        root = f"<< /Type /Catalog /Pages 2 0 R /Names << /EmbeddedFiles << /Names [({fname}) {spec_id} 0 R] >> >> /AF [{spec_id} 0 R] >>".encode()
    head = [root, ("<< /Type /Pages /Kids [" + " ".join(kids) + f"] /Count {len(pages)} >>").encode()]
    allobjs = head + objs
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(allobjs, 1):
        offsets.append(out.tell())
        out.write(f"{n} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(allobjs) + 1}\n0000000000 65535 f \n".encode())
    for o in offsets:
        out.write(f"{o:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(allobjs) + 1} /Root 1 0 R /Info {info_id} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def wrap(lines: list[str], per_page: int = 52, width: int = 92) -> list[list[str]]:
    flat: list[str] = []
    for ln in lines:
        while len(ln) > width:
            cut = ln.rfind(" ", 0, width) or width
            flat.append(ln[:cut])
            ln = ln[cut:].lstrip()
        flat.append(ln)
    return [flat[i:i + per_page] or [""] for i in range(0, max(len(flat), 1), per_page)]


# ---- OOXML ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

_NS_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_NS_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_NS_OD = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def docx(paragraphs: list[str], table: list[list[str]] | None = None, title: str = "") -> bytes:
    body = "".join(f'<w:p><w:r><w:t xml:space="preserve">{escape(p)}</w:t></w:r></w:p>' for p in paragraphs)
    if table:
        rows = "".join("<w:tr>" + "".join(f'<w:tc><w:p><w:r><w:t xml:space="preserve">{escape(c)}</w:t></w:r></w:p></w:tc>' for c in row) + "</w:tr>" for row in table)
        body += f"<w:tbl><w:tblPr><w:tblW w:w=\"0\" w:type=\"auto\"/></w:tblPr>{rows}</w:tbl><w:p/>"
    doc = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="{_NS_W}"><w:body>{body}<w:sectPr/></w:body></w:document>'
    out = io.BytesIO()
    with _FixedZip(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{_NS_REL}"><Relationship Id="rId1" Type="{_NS_OD}/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", doc)
    return out.getvalue()


def _col(n: int) -> str:
    s = ""
    while True:
        n, rem = divmod(n, 26)
        s = chr(65 + rem) + s
        if n == 0:
            return s
        n -= 1


def xlsx(rows: list[list], sheet: str = "Tabelle1") -> bytes:
    """One worksheet; numbers are real numeric cells (v), text is an inline string. rows[0] is the header."""
    cells = []
    for i, row in enumerate(rows, 1):
        cs = []
        for j, v in enumerate(row):
            ref = f"{_col(j)}{i}"
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                cs.append(f'<c r="{ref}"><v>{v}</v></c>')
            else:
                cs.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{escape(str(v))}</t></is></c>')
        cells.append(f'<row r="{i}">{"".join(cs)}</row>')
    sheetxml = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{"".join(cells)}</sheetData></worksheet>'
    out = io.BytesIO()
    with _FixedZip(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        z.writestr("_rels/.rels", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{_NS_REL}"><Relationship Id="rId1" Type="{_NS_OD}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="{_NS_OD}"><sheets><sheet name="{escape(sheet)}" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{_NS_REL}"><Relationship Id="rId1" Type="{_NS_OD}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", sheetxml)
    return out.getvalue()


def csv_bytes(rows: list[list], delimiter: str = ";") -> bytes:
    buf = io.StringIO()
    csv.writer(buf, delimiter=delimiter, lineterminator="\r\n").writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


# ---- mail, calendar, invoice XML ----------------------------------------------------------------------------------------------------------------------------------------------------------------------


def eml(m: dict, attachments: list[tuple[str, str, bytes]] | None = None) -> bytes:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = m["from"], m["to"], m["subject"]
    msg["Date"] = format_datetime(dt.datetime.fromisoformat(m["date"] + "T09:00:00+01:00"))
    msg["Message-ID"] = f"<{m['id']}@virtual-office.example>"
    msg.set_content(m["body"])
    for name, mime, data in attachments or []:
        main, sub = mime.split("/")
        msg.add_attachment(data, maintype=main, subtype=sub, filename=name)
    if attachments:
        msg.set_boundary(f"vo-{m['id']}")  # the library draws a random boundary otherwise: the same world must give the same bytes
    return bytes(msg)


def ics(events: list[dict], who: str) -> bytes:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//VYVY Virtual Office//DE", "CALSCALE:GREGORIAN"]
    for e in events:
        d = e["date"].replace("-", "")
        hh, mm = e["start"].split(":")
        lines += ["BEGIN:VEVENT", f"UID:{e['id']}@virtual-office.example", f"DTSTAMP:{d}T000000Z", f"DTSTART;TZID=Europe/Berlin:{d}T{hh}{mm}00", f"SUMMARY:{e['title'].replace(',', ' ')}", f"ORGANIZER:mailto:{who}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")


def ubl_invoice(inv: dict, co: dict, cust: dict) -> bytes:
    """A UBL 2.1 invoice with the XRechnung customisation id, in the element order of the schema. The amounts are written from integer cents. Whether the KoSIT validator accepts it is checked in the
    workflow, not here: this function does not claim it."""
    def a(c: int) -> str:
        return f"{c // 100}.{c % 100:02d}"

    lines = "".join(f'<cac:InvoiceLine><cbc:ID>{n}</cbc:ID><cbc:InvoicedQuantity unitCode="HUR">{ln["qty"]}</cbc:InvoicedQuantity><cbc:LineExtensionAmount currencyID="EUR">{a(ln["net"])}</cbc:LineExtensionAmount><cac:Item><cbc:Name>{escape(ln["text"])}</cbc:Name><cac:ClassifiedTaxCategory><cbc:ID>S</cbc:ID><cbc:Percent>{inv["vat_rate"]}</cbc:Percent><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:ClassifiedTaxCategory></cac:Item><cac:Price><cbc:PriceAmount currencyID="EUR">{a(ln["unit_net"])}</cbc:PriceAmount></cac:Price></cac:InvoiceLine>' for n, ln in enumerate(inv["lines"], 1))
    xml = (f'<?xml version="1.0" encoding="UTF-8"?><Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2" xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">'
           f'<cbc:CustomizationID>urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0</cbc:CustomizationID><cbc:ProfileID>urn:fdc:peppol.eu:2017:poacc:billing:01:1.0</cbc:ProfileID><cbc:ID>{inv["number"]}</cbc:ID><cbc:IssueDate>{inv["date"]}</cbc:IssueDate><cbc:DueDate>{inv["due"]}</cbc:DueDate><cbc:InvoiceTypeCode>380</cbc:InvoiceTypeCode><cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode><cbc:BuyerReference>{cust["id"]}</cbc:BuyerReference>'
           f'<cac:AccountingSupplierParty><cac:Party><cbc:EndpointID schemeID="EM">rechnung@{co["host"]}</cbc:EndpointID><cac:PartyName><cbc:Name>{escape(co["name"])}</cbc:Name></cac:PartyName><cac:PostalAddress><cbc:StreetName>{escape(co["street"])}</cbc:StreetName><cbc:CityName>{escape(co["city"])}</cbc:CityName><cbc:PostalZone>{co["plz"]}</cbc:PostalZone><cac:Country><cbc:IdentificationCode>DE</cbc:IdentificationCode></cac:Country></cac:PostalAddress><cac:PartyTaxScheme><cbc:CompanyID>{co["vat_id"]}</cbc:CompanyID><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:PartyTaxScheme><cac:PartyLegalEntity><cbc:RegistrationName>{escape(co["name"])}</cbc:RegistrationName></cac:PartyLegalEntity><cac:Contact><cbc:Name>{escape(inv.get("contact", "Buchhaltung"))}</cbc:Name><cbc:Telephone>+49 30 0000000</cbc:Telephone><cbc:ElectronicMail>rechnung@{co["host"]}</cbc:ElectronicMail></cac:Contact></cac:Party></cac:AccountingSupplierParty>'
           f'<cac:AccountingCustomerParty><cac:Party><cbc:EndpointID schemeID="EM">{cust["email"]}</cbc:EndpointID><cac:PartyName><cbc:Name>{escape(cust["name"])}</cbc:Name></cac:PartyName><cac:PostalAddress><cbc:CityName>{escape(cust["city"])}</cbc:CityName><cbc:PostalZone>{cust["plz"]}</cbc:PostalZone><cac:Country><cbc:IdentificationCode>DE</cbc:IdentificationCode></cac:Country></cac:PostalAddress><cac:PartyLegalEntity><cbc:RegistrationName>{escape(cust["name"])}</cbc:RegistrationName></cac:PartyLegalEntity></cac:Party></cac:AccountingCustomerParty><cac:Delivery><cbc:ActualDeliveryDate>{inv["date"]}</cbc:ActualDeliveryDate></cac:Delivery>'
           f'<cac:PaymentMeans><cbc:PaymentMeansCode>58</cbc:PaymentMeansCode><cac:PayeeFinancialAccount><cbc:ID>{co["iban"]}</cbc:ID></cac:PayeeFinancialAccount></cac:PaymentMeans><cac:PaymentTerms><cbc:Note>Zahlbar bis {de_date(inv["due"])}</cbc:Note></cac:PaymentTerms>'
           f'<cac:TaxTotal><cbc:TaxAmount currencyID="EUR">{a(inv["vat"])}</cbc:TaxAmount><cac:TaxSubtotal><cbc:TaxableAmount currencyID="EUR">{a(inv["net"])}</cbc:TaxableAmount><cbc:TaxAmount currencyID="EUR">{a(inv["vat"])}</cbc:TaxAmount><cac:TaxCategory><cbc:ID>S</cbc:ID><cbc:Percent>{inv["vat_rate"]}</cbc:Percent><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:TaxCategory></cac:TaxSubtotal></cac:TaxTotal>'
           f'<cac:LegalMonetaryTotal><cbc:LineExtensionAmount currencyID="EUR">{a(inv["net"])}</cbc:LineExtensionAmount><cbc:TaxExclusiveAmount currencyID="EUR">{a(inv["net"])}</cbc:TaxExclusiveAmount><cbc:TaxInclusiveAmount currencyID="EUR">{a(inv["gross"])}</cbc:TaxInclusiveAmount><cbc:PayableAmount currencyID="EUR">{a(inv["gross"])}</cbc:PayableAmount></cac:LegalMonetaryTotal>{lines}</Invoice>')
    return xml.encode("utf-8")


def cii_invoice(inv: dict, co: dict, cust: dict) -> bytes:
    """The XML part of a ZUGFeRD / Factur-X invoice (UN/CEFACT Cross Industry Invoice, profile BASIC WL: header data and totals, no lines). Amounts from integer cents. Whether a validator accepts it is
    not claimed here; the arithmetic is checked in tools/virtual_office.py."""
    def a(c: int) -> str:
        return f"{c // 100}.{c % 100:02d}"

    day = inv["date"].replace("-", "")
    due = inv["due"].replace("-", "")
    xml = ('<?xml version="1.0" encoding="UTF-8"?><rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100" xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100" '
           'xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100"><rsm:ExchangedDocumentContext><ram:GuidelineSpecifiedDocumentContextParameter><ram:ID>urn:factur-x.eu:1p0:basicwl</ram:ID></ram:GuidelineSpecifiedDocumentContextParameter></rsm:ExchangedDocumentContext>'
           f'<rsm:ExchangedDocument><ram:ID>{inv["number"]}</ram:ID><ram:TypeCode>380</ram:TypeCode><ram:IssueDateTime><udt:DateTimeString format="102">{day}</udt:DateTimeString></ram:IssueDateTime></rsm:ExchangedDocument>'
           f'<rsm:SupplyChainTradeTransaction><ram:ApplicableHeaderTradeAgreement><ram:SellerTradeParty><ram:Name>{escape(co["name"])}</ram:Name><ram:SpecifiedTaxRegistration><ram:ID schemeID="VA">{co["vat_id"]}</ram:ID></ram:SpecifiedTaxRegistration></ram:SellerTradeParty>'
           f'<ram:BuyerTradeParty><ram:Name>{escape(cust["name"])}</ram:Name></ram:BuyerTradeParty></ram:ApplicableHeaderTradeAgreement><ram:ApplicableHeaderTradeDelivery/>'
           f'<ram:ApplicableHeaderTradeSettlement><ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode><ram:SpecifiedTradeSettlementPaymentMeans><ram:TypeCode>58</ram:TypeCode><ram:PayeePartyCreditorFinancialAccount><ram:IBANID>{co["iban"]}</ram:IBANID></ram:PayeePartyCreditorFinancialAccount></ram:SpecifiedTradeSettlementPaymentMeans>'
           f'<ram:SpecifiedTradePaymentTerms><ram:DueDateDateTime><udt:DateTimeString format="102">{due}</udt:DateTimeString></ram:DueDateDateTime></ram:SpecifiedTradePaymentTerms>'
           f'<ram:SpecifiedTradeSettlementHeaderMonetarySummation><ram:LineTotalAmount>{a(inv["net"])}</ram:LineTotalAmount><ram:TaxBasisTotalAmount>{a(inv["net"])}</ram:TaxBasisTotalAmount><ram:TaxTotalAmount currencyID="EUR">{a(inv["vat"])}</ram:TaxTotalAmount>'
           f'<ram:GrandTotalAmount>{a(inv["gross"])}</ram:GrandTotalAmount><ram:DuePayableAmount>{a(inv["gross"])}</ram:DuePayableAmount></ram:SpecifiedTradeSettlementHeaderMonetarySummation></ram:ApplicableHeaderTradeSettlement></rsm:SupplyChainTradeTransaction></rsm:CrossIndustryInvoice>')
    return xml.encode("utf-8")


# ---- documents of the world ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------


def invoice_lines(inv: dict, co: dict, cust: dict, variant: int, miss: set[str]) -> list[str]:
    """The text of an invoice in one of two layouts. `miss` names fields that are left out (a missing field is a defect of the document, not of the world)."""
    head = [f"{co['name']}", f"{co['street']}, {co['plz']} {co['city']}", f"USt-IdNr. {co['vat_id']}", ""]
    if variant == 0:
        body = [f"Rechnung {inv['number']}", f"Rechnungsdatum: {de_date(inv['date'])}", f"Kunde: {cust['name']}", f"Ansprechpartner: {cust['contact']}", ""]
        for n, ln in enumerate(inv["lines"], 1):
            body.append(f"{n}. {ln['text']}  {ln['qty']} x {money(ln['unit_net'])} = {money(ln['net'])}")
        body += ["", f"Nettobetrag: {money(inv['net'])}", f"Umsatzsteuer {inv['vat_rate']} %: {money(inv['vat'])}", f"Gesamtbetrag: {money(inv['gross'])}", ""]
        if "due" not in miss:
            body.append(f"Zahlbar bis {de_date(inv['due'])} auf IBAN {co['iban']}")
    else:
        body = [f"RECHNUNG Nr. {inv['number']} vom {de_date(inv['date'])}", f"An: {cust['name']}, {cust['plz']} {cust['city']}", ""]
        for ln in inv["lines"]:
            body.append(f"Pos. {ln['text']}: {money(ln['net'])} netto")
        body += [f"Summe netto {money(inv['net'])} + MwSt {money(inv['vat'])} = Brutto {money(inv['gross'])}", ""]
        if "due" not in miss:
            body.append(f"Fällig: {de_date(inv['due'])} (Zahlungsziel {cust['payment_days']} Tage). Bankverbindung {co['iban']}")
    return head + body


def contract_paragraphs(ct: dict, co: dict, cust: dict, older_note: bool = False) -> list[str]:
    ps = [f"{ct['kind']} (Fassung {ct['version']}, Stand {de_date(ct['date'])})", f"zwischen {co['name']} und {cust['name']}", "",
          "§ 1 Gegenstand: Die Leistungen ergeben sich aus den jeweiligen Angeboten und Aufträgen.",
          f"§ 2 Vergütung: Rechnungen sind innerhalb von {ct['payment_days']} Tagen nach Rechnungsdatum ohne Abzug zu zahlen.",
          f"§ 3 Laufzeit und Kündigung: Der Vertrag kann mit einer Frist von {ct['notice_months']} Monaten zum Monatsende schriftlich gekündigt werden.",
          "§ 4 Schlussbestimmungen: Änderungen bedürfen der Schriftform."]
    if older_note:
        ps.append("Dieser Stand wurde durch eine spätere Fassung ersetzt.")
    return ps


def sqlite_export(world: dict) -> bytes:
    """The whole world in SQLite: the independent reference answers are SQL on this file (virtual_office_truth.py)."""
    con = sqlite3.connect(":memory:")
    cur = con.cursor()
    cur.executescript("""
    CREATE TABLE customers(id TEXT PRIMARY KEY, name TEXT, contact TEXT, payment_days INT);
    CREATE TABLE employees(id TEXT PRIMARY KEY, login TEXT, name TEXT, role TEXT);
    CREATE TABLE invoices(id TEXT PRIMARY KEY, number TEXT, customer TEXT, project TEXT, date TEXT, due TEXT, net INT, vat INT, gross INT, paid INT, status TEXT);
    CREATE TABLE payments(id TEXT PRIMARY KEY, invoice TEXT, date TEXT, amount INT);
    CREATE TABLE events(id TEXT PRIMARY KEY, user TEXT, date TEXT, start TEXT, title TEXT, customer TEXT, project TEXT, moved_from TEXT);
    CREATE TABLE tasks(id TEXT PRIMARY KEY, user TEXT, title TEXT, due TEXT, done INT);
    CREATE TABLE times(id TEXT PRIMARY KEY, user TEXT, date TEXT, hours REAL, project TEXT);
    CREATE TABLE contracts(id TEXT PRIMARY KEY, customer TEXT, date TEXT, notice_months INT, payment_days INT, version INT, valid INT);
    CREATE TABLE projects(id TEXT PRIMARY KEY, name TEXT, customer TEXT, start TEXT, end TEXT, lead TEXT);
    CREATE TABLE mails(id TEXT PRIMARY KEY, user TEXT, date TEXT, sender TEXT, subject TEXT, kind TEXT, customer TEXT, invoice TEXT);
    """)
    w = world
    cur.executemany("INSERT INTO customers VALUES(?,?,?,?)", [(c["id"], c["name"], c["contact"], c["payment_days"]) for c in w["customers"]])
    cur.executemany("INSERT INTO employees VALUES(?,?,?,?)", [(e["id"], e["login"], e["name"], e["role"]) for e in w["employees"]])
    cur.executemany("INSERT INTO invoices VALUES(?,?,?,?,?,?,?,?,?,?,?)", [(i["id"], i["number"], i["customer"], i["project"], i["date"], i["due"], i["net"], i["vat"], i["gross"], i["paid"], i["status"]) for i in w["invoices"]])
    cur.executemany("INSERT INTO payments VALUES(?,?,?,?)", [(p["id"], p["invoice"], p["date"], p["amount"]) for p in w["payments"]])
    cur.executemany("INSERT INTO events VALUES(?,?,?,?,?,?,?,?)", [(e["id"], e["user"], e["date"], e["start"], e["title"], e["customer"], e["project"], e["moved_from"]) for e in w["events"]])
    cur.executemany("INSERT INTO tasks VALUES(?,?,?,?,?)", [(t["id"], t["user"], t["title"], t["due"], int(t["done"])) for t in w["tasks"]])
    cur.executemany("INSERT INTO times VALUES(?,?,?,?,?)", [(z["id"], z["user"], z["date"], z["hours"], z["project"]) for z in w["times"]])
    cur.executemany("INSERT INTO contracts VALUES(?,?,?,?,?,?,?)", [(c["id"], c["customer"], c["date"], c["notice_months"], c["payment_days"], c["version"], int(c["valid"])) for c in w["contracts"]])
    cur.executemany("INSERT INTO projects VALUES(?,?,?,?,?,?)", [(p["id"], p["name"], p["customer"], p["start"], p["end"], p["lead"]) for p in w["projects"]])
    cur.executemany("INSERT INTO mails VALUES(?,?,?,?,?,?,?,?)", [(m["id"], m["user"], m["date"], m["from"], m["subject"], m.get("kind", ""), m.get("customer", ""), m.get("invoice", "")) for m in w["mails"]])
    con.commit()
    return con.serialize()


# ---- the whole file tree --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------


def materialize(world: dict) -> dict[str, bytes]:
    """All files of one company, by path. Defects are drawn per document with the seed of that document: some invoices have a typo or a missing due date, some are poor text recognition (`scan_simuliert`),
    some exist twice, a contract that was replaced stays in the archive as the older version. The registry `dokumente.json` says what was done to which file; it is part of the TRUTH, not of the view."""
    import json

    co = world["company"]
    cfg = world["config"]
    cust = {c["id"]: c for c in world["customers"]}
    emp = {e["login"]: e for e in world["employees"]}
    files: dict[str, bytes] = {}
    docs: list[dict] = []
    defects_on = bool(cfg.get("defects", True))

    def add(path: str, data: bytes, kind: str, **meta):
        files[path] = data
        docs.append({"id": f"{co['id']}-f{len(docs) + 1}", "tenant": co["tenant"], "path": path, "kind": kind, "bytes": len(data), **meta})

    for inv in world["invoices"]:
        r = random.Random(f"vo-file-{cfg['seed']}-{inv['id']}")
        c = cust[inv["customer"]]
        miss = {"due"} if defects_on and r.random() < 0.10 else set()
        lines = invoice_lines(inv, co, c, r.randint(0, 1), miss)
        defect = []
        if miss:
            defect.append("fehlende_faelligkeit")
        if defects_on and r.random() < 0.15:
            lines = [typo(x, r, protect=(c["name"], co["name"])) if i > 3 else x for i, x in enumerate(lines)]
            defect.append("tippfehler")
        if defects_on and r.random() < 0.10:
            lines = [ocr_noise(x, r) if i > 3 else x for i, x in enumerate(lines)]
            defect.append("scan_simuliert")
        data = pdf(wrap(lines), title=f"Rechnung {inv['number']}")
        add(f"rechnungen/{inv['number']}.pdf", data, "rechnung_pdf", invoice=inv["id"], customer=inv["customer"], defects=defect)
        if defects_on and r.random() < 0.08:
            add(f"rechnungen/{inv['number']} (Kopie).pdf", data, "rechnung_pdf", invoice=inv["id"], customer=inv["customer"], defects=["doppelt"], copy_of=f"rechnungen/{inv['number']}.pdf")
        if r.random() < 0.3:
            add(f"rechnungen/{inv['number']}.xml", ubl_invoice(inv, co, c), "xrechnung_xml", invoice=inv["id"], customer=inv["customer"], defects=[])
    for q in world["quotes"]:
        r = random.Random(f"vo-file-{cfg['seed']}-{q['id']}")
        c = cust[q["customer"]]
        lines = [co["name"], f"{co['street']}, {co['plz']} {co['city']}", "", f"Angebot {q['id'].split('-')[-1].upper()} vom {de_date(q['date'])}", f"für {c['name']}, z. H. {c['contact']}", "",
                 f"Leistung: {q['service']}, geschätzter Umfang {q['hours']} Stunden", f"Angebotssumme netto: {money(q['net'])}", f"Gültig bis {de_date(q['valid_until'])}"]
        if defects_on and r.random() < 0.15:
            lines = [typo(x, r, protect=(c["name"], co["name"])) if i > 2 else x for i, x in enumerate(lines)]
        add(f"angebote/Angebot {q['id'].split('-')[-1]}.pdf", pdf(wrap(lines), title="Angebot"), "angebot_pdf", quote=q["id"], customer=q["customer"], defects=[])
    older = {ct["id"] for ct in world["contracts"] if not ct["valid"]}
    for ct in world["contracts"]:
        c = cust[ct["customer"]]
        ps = contract_paragraphs(ct, co, c, older_note=ct["id"] in older)
        add(f"vertraege/Vertrag {c['name']} Fassung {ct['version']}.docx", docx(ps, title="Vertrag"), "vertrag_docx", contract=ct["id"], customer=ct["customer"], version=ct["version"], valid=ct["valid"], defects=["veraltete_fassung"] if ct["id"] in older else [])
    # tables: all invoices out, open items, price list
    rows = [["Nr", "Datum", "Kunde", "Netto", "Brutto", "Bezahlt", "Status"]] + [[i["number"], de_date(i["date"]), cust[i["customer"]]["name"], i["net"] / 100, i["gross"] / 100, i["paid"] / 100, i["status"]] for i in world["invoices"]]
    add("tabellen/Rechnungsausgang.xlsx", xlsx(rows, "Rechnungsausgang"), "rechnungsliste_xlsx", defects=[])
    open_rows = [["Nr", "Kunde", "Fällig", "Offen"]] + [[i["number"], cust[i["customer"]]["name"], de_date(i["due"]), (i["gross"] - i["paid"]) / 100] for i in world["invoices"] if i["status"] != "bezahlt"]
    add("tabellen/Offene Posten.xlsx", xlsx(open_rows, "Offene Posten"), "offene_posten_xlsx", defects=[])
    from .virtual_office import INDUSTRIES

    ind = INDUSTRIES[co["industry"]]
    add("tabellen/Preisliste.csv", csv_bytes([["Leistung", "Stundensatz netto"]] + [[s, f"{ind['unit'] // 100},00"] for s in ind["services"]]), "preisliste_csv", defects=[])
    # mails with the invoice as attachment where it belongs to one
    by_path = {d["invoice"]: d["path"] for d in docs if d["kind"] == "rechnung_pdf" and "doppelt" not in d["defects"]}
    for m in world["mails"]:
        att = []
        if m.get("kind") == "rechnung" and m.get("invoice") in by_path:
            att.append((by_path[m["invoice"]].split("/")[-1], "application/pdf", files[by_path[m["invoice"]]]))
        add(f"mail/{m['user']}/{m['id']}.eml", eml(m, att), "mail_eml", mail=m["id"], user=m["user"], defects=["injektion"] if m.get("kind") == "injektion" else [])
    for e in world["employees"]:
        add(f"kalender/{e['login']}.ics", ics([x for x in world["events"] if x["user"] == e["login"]], e["email"]), "kalender_ics", user=e["login"], defects=[])
    for inv in world["invoices"]:  # ZUGFeRD / Factur-X: the visible invoice with the XML embedded (at the END of the list: the ids of all other documents stay what they were)
        zr = random.Random(f"vo-zugferd-{cfg['seed']}-{inv['id']}")
        if zr.random() < 0.15:
            c = cust[inv["customer"]]
            add(f"rechnungen/{inv['number']}_zugferd.pdf", pdf(wrap(invoice_lines(inv, co, c, zr.randint(0, 1), set())), title=f"Rechnung {inv['number']}", attachment=("factur-x.xml", cii_invoice(inv, co, c))), "zugferd_pdf",
                invoice=inv["id"], customer=inv["customer"], defects=[])
    files["wahrheit/world.db"] = sqlite_export(world)
    files["wahrheit/dokumente.json"] = json.dumps(docs, ensure_ascii=False, indent=1).encode()
    world["documents"] = docs
    return files
