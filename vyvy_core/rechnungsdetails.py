"""Einzelheiten einer E-Rechnung für die Faktenkarte: Format und Profil in Klartext, Belegart, Leitweg-ID, Fälligkeit und Skonto, Steuer je Satz mit Rechenprobe, Nachlass, Anzahlung und Zahlbetrag.

Grundlage ist das Dokument, das vyvy_core/einvoice.py schon gelesen und geschützt hat (kein DOCTYPE, keine ENTITY); hier wird nichts ein zweites Mal geöffnet. Gelesen werden XRechnung und ZUGFeRD/Factur-X
(CII, UBL Invoice und CreditNote) und ebInterface 4.0 bis 6.1. Ein Kopffeld wird nur an seiner Stelle im Kopf gesucht, nie in einer Position. Was fehlt, fehlt auch auf der Karte; ein Widerspruch wird genannt,
nie berichtigt. Das Modell sieht diese Texte nicht: der Büro-Weg (vyvy_core/bueroweg.py) liest weiter mit einvoice.parse.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from . import dach_ids, einvoice, steuersaetze
from . import geschuetzt as G
from .einvoice import _amount, _attribut, _children, _date, _local

CENT = Decimal("0.01")
MAX_BEDINGUNG = 160

BELEGART = {  # UNTDID 1001, soweit EN 16931 und XRechnung sie zulassen
    "326": "Teilrechnung", "380": "Rechnung", "381": "Gutschrift", "384": "Rechnungskorrektur", "386": "Vorauszahlungsrechnung", "389": "Gutschrift nach Umsatzsteuerrecht (vom Käufer ausgestellte Rechnung)",
    "875": "Abschlagsrechnung", "876": "Teilschlussrechnung", "877": "Schlussrechnung"}
_BELEGART_EB = {  # DocumentType der ebInterface-Schemas
    "Invoice": "380", "CreditMemo": "381", "SubsequentCredit": "381", "InvoiceForAdvancePayment": "386", "InvoiceForPartialDelivery": "326", "FinalSettlement": "877", "SelfBilling": "389"}
_OHNE_STEUER = {  # UNTDID 5305: warum keine Steuer auf der Zeile steht
    "AE": "Steuerschuld beim Käufer", "E": "steuerfrei", "Z": "Nullsatz", "K": "innergemeinschaftliche Lieferung", "G": "Ausfuhr", "O": "nicht steuerbar"}
_PROFIL = {"minimum": "MINIMUM", "basicwl": "BASIC WL", "basic": "BASIC", "extended": "EXTENDED"}
_SKONTO = re.compile(r"#SKONTO#TAGE=(\d{1,3})#PROZENT=(\d{1,2}(?:\.\d{1,2})?)(?:#BASISBETRAG=-?\d+(?:\.\d+)?)?#?")


@dataclass
class Steuerzeile:
    satz: Decimal | None
    basis: Decimal | None
    steuer: Decimal | None
    kategorie: str = ""


@dataclass
class Details:
    format: str = ""
    nur_kopf: bool = False  # ein Profil ohne einzelne Positionen
    weitere_steuer: bool = False  # eine Abgabe neben der Umsatzsteuer: Brutto ist dann mehr als Netto und Umsatzsteuer
    art: str = ""  # Schlüssel nach UNTDID 1001
    referenz: str | None = None
    bezug: list[str] = field(default_factory=list)
    leistung: list[date] = field(default_factory=list)  # ein Tag oder Anfang und Ende
    faellig: list[date] = field(default_factory=list)
    skonto: list[str] = field(default_factory=list)
    bedingungen: str = ""
    laender: list[str] = field(default_factory=list)
    zeilen: list[Steuerzeile] = field(default_factory=list)
    steuer: Decimal | None = None
    positionen: Decimal | None = None  # Summe der Positionen im Kopf
    einzeln: list[Decimal] | None = None  # die Positionen selbst; None, wenn Unterpositionen eine Summe unklar machen
    nachlass: Decimal = Decimal(0)
    zuschlag: Decimal = Decimal(0)
    bezahlt: Decimal = Decimal(0)
    rundung: Decimal = Decimal(0)


def _alle(e: ET.Element, *pfad: str) -> list[ET.Element]:
    """Alle Elemente genau an dieser Stelle, von `e` aus Ebene für Ebene."""
    stand = [e]
    for name in pfad:
        stand = [c for x in stand for c in _children(x, name)]
    return stand


def _texte(e: ET.Element, *pfad: str) -> list[str]:
    return [x.text.strip() for x in _alle(e, *pfad) if x.text and x.text.strip()]


def _t(e: ET.Element, *pfad: str) -> str | None:
    return next(iter(_texte(e, *pfad)), None)


def _tag(v: str | None) -> date | None:
    iso = _date(re.sub(r"(?<=^\d{4}-\d{2}-\d{2}).*", "", v)) if v else None  # xs:date darf eine Zeitzone tragen
    try:
        return date.fromisoformat(iso) if iso else None
    except ValueError:
        return None


def _tage(*werte: str | None) -> list[date]:
    return list(dict.fromkeys(d for v in werte if (d := _tag(v)) is not None))


def _betrag(e: ET.Element, *pfad: str) -> Decimal | None:
    return _amount(_t(e, *pfad))


def _format(kennung: str, syntax: str) -> tuple[str, bool]:
    k = kennung.lower()
    if m := re.search(r"xrechnung_(\d+\.\d+)", k):
        return f"XRechnung {m.group(1)}{' mit Erweiterung' if ':extension:' in k else ''} ({syntax})", False
    if m := re.search(r"urn:(?:factur-x\.eu:1p0|zugferd\.de:2p0):(\w+)$", k):
        if name := _PROFIL.get(m.group(1)):
            return f"ZUGFeRD / Factur-X, Profil {name}", name in ("MINIMUM", "BASIC WL")
    if "peppol.eu" in k:
        return f"Peppol BIS Billing ({syntax})", False
    if k == "urn:cen.eu:en16931:2017":
        return f"E-Rechnung nach EN 16931 ({syntax})", False
    return f"E-Rechnung ({syntax}), Profil nicht erkannt", False


def _bedingungen(d: Details, texte: list[str]) -> None:
    """Freitext der Zahlungsbedingungen: Skonto in der festen Schreibweise der XRechnung (#SKONTO#…#) als Angabe, der übrige Text gekürzt."""
    text = "\n".join(texte)
    d.skonto += [f"{steuersaetze.prozent(Decimal(p))} innerhalb von {n} Tagen" for n, p in _SKONTO.findall(text) if Decimal(p) > 0]
    rest = " ".join(_SKONTO.sub(" ", text).split())
    d.bedingungen = rest if len(rest) <= MAX_BEDINGUNG else rest[:MAX_BEDINGUNG].rsplit(" ", 1)[0] + " …"


def _cii(root: ET.Element, inv: einvoice.Invoice) -> Details:
    d = Details(steuer=inv.tax)
    d.format, d.nur_kopf = _format(_t(root, "ExchangedDocumentContext", "GuidelineSpecifiedDocumentContextParameter", "ID") or "", "CII")
    d.art = _t(root, "ExchangedDocument", "TypeCode") or ""
    t = "SupplyChainTradeTransaction"
    kopf, lieferung, z = (next(iter(_alle(root, t, x)), ET.Element("leer")) for x in ("ApplicableHeaderTradeAgreement", "ApplicableHeaderTradeDelivery", "ApplicableHeaderTradeSettlement"))
    d.referenz = _t(kopf, "BuyerReference")
    d.laender = _texte(kopf, "SellerTradeParty", "PostalTradeAddress", "CountryID")
    d.bezug = _texte(z, "InvoiceReferencedDocument", "IssuerAssignedID")
    d.leistung = _tage(_t(lieferung, "ActualDeliverySupplyChainEvent", "OccurrenceDateTime", "DateTimeString")) or _tage(*(_t(z, "BillingSpecifiedPeriod", x, "DateTimeString") for x in ("StartDateTime", "EndDateTime")))
    d.faellig = _tage(*_texte(z, "SpecifiedTradePaymentTerms", "DueDateDateTime", "DateTimeString"))
    _bedingungen(d, _texte(z, "SpecifiedTradePaymentTerms", "Description"))
    d.zeilen = [Steuerzeile(_betrag(s, "RateApplicablePercent"), _betrag(s, "BasisAmount"), _betrag(s, "CalculatedAmount"), _t(s, "CategoryCode") or "") for s in _alle(z, "ApplicableTradeTax")]
    for m in _alle(z, "SpecifiedTradeSettlementHeaderMonetarySummation")[:1]:
        d.positionen = _betrag(m, "LineTotalAmount")
        d.nachlass, d.zuschlag, d.bezahlt, d.rundung = (_betrag(m, x) or Decimal(0) for x in ("AllowanceTotalAmount", "ChargeTotalAmount", "TotalPrepaidAmount", "RoundingAmount"))
    posten = _alle(root, t, "IncludedSupplyChainTradeLineItem")
    if not any(_alle(p, "AssociatedDocumentLineDocument", "ParentLineID") for p in posten):
        d.einzeln = [x for p in posten if (x := _betrag(p, "SpecifiedLineTradeSettlement", "SpecifiedTradeSettlementLineMonetarySummation", "LineTotalAmount")) is not None]
    return d


def _ubl(root: ET.Element, inv: einvoice.Invoice) -> Details:
    d = Details(steuer=inv.tax)
    gutschrift = _local(root.tag) == "CreditNote"
    d.format, d.nur_kopf = _format(_t(root, "CustomizationID") or "", "UBL")
    d.art = _t(root, "CreditNoteTypeCode" if gutschrift else "InvoiceTypeCode") or ("381" if gutschrift else "")
    d.referenz = _t(root, "BuyerReference")
    d.laender = _texte(root, "AccountingSupplierParty", "Party", "PostalAddress", "Country", "IdentificationCode")
    d.bezug = _texte(root, "BillingReference", "InvoiceDocumentReference", "ID")
    d.leistung = _tage(_t(root, "Delivery", "ActualDeliveryDate")) or _tage(_t(root, "InvoicePeriod", "StartDate"), _t(root, "InvoicePeriod", "EndDate"))
    d.faellig = _tage(*_texte(root, "DueDate"), *_texte(root, "PaymentMeans", "PaymentDueDate"))
    _bedingungen(d, _texte(root, "PaymentTerms", "Note"))
    d.zeilen = [Steuerzeile(_betrag(s, "TaxCategory", "Percent"), _betrag(s, "TaxableAmount"), _betrag(s, "TaxAmount"), _t(s, "TaxCategory", "ID") or "") for s in _alle(root, "TaxTotal", "TaxSubtotal")]
    for m in _alle(root, "LegalMonetaryTotal")[:1]:
        d.positionen = _betrag(m, "LineExtensionAmount")
        d.nachlass, d.zuschlag, d.bezahlt, d.rundung = (_betrag(m, x) or Decimal(0) for x in ("AllowanceTotalAmount", "ChargeTotalAmount", "PrepaidAmount", "PayableRoundingAmount"))
    posten = _alle(root, "CreditNoteLine" if gutschrift else "InvoiceLine")
    if not any(_children(p, "SubInvoiceLine") + _children(p, "SubCreditNoteLine") for p in posten):
        d.einzeln = [x for p in posten if (x := _betrag(p, "LineExtensionAmount")) is not None]
    return d


def _ebinterface(root: ET.Element, inv: einvoice.Invoice) -> Details:
    d = Details()
    version = root.tag[1:].split("}", 1)[0].rstrip("/").rsplit("/", 1)[-1]
    d.format = "ebInterface " + version.replace("p", ".")
    d.art = _BELEGART_EB.get(_attribut(root, "DocumentType") or "", "")
    d.laender = [c for e in _alle(root, "Biller", "Address", "Country") if (c := _attribut(e, "CountryCode"))]
    d.bezug = _texte(root, "CancelledOriginalDocument", "InvoiceNumber")
    d.leistung = _tage(_t(root, "Delivery", "Date")) or _tage(_t(root, "Delivery", "Period", "FromDate"), _t(root, "Delivery", "Period", "ToDate"))
    d.faellig = _tage(*_texte(root, "PaymentConditions", "DueDate"))
    for s in _alle(root, "PaymentConditions", "Discount"):
        satz, bis = _betrag(s, "Percentage"), _tag(_t(s, "PaymentDate"))
        if satz and bis:
            d.skonto.append(f"{steuersaetze.prozent(satz)} bis {bis:%d.%m.%Y}")
    _bedingungen(d, _texte(root, "PaymentConditions", "Comment"))
    d.weitere_steuer = bool(_alle(root, "Tax", "OtherTax"))
    for satz, basis, steuer, kategorie, _ in einvoice.ebinterface_steuerzeilen(root):
        z = Steuerzeile(_amount(satz), _amount(basis), _amount(steuer), kategorie or "")
        if z.steuer is None and z.satz == 0:  # ab 5.0 darf der Betrag bei einer Zeile ohne Steuer fehlen
            z.steuer = Decimal(0)
        d.zeilen.append(z)
    if d.zeilen and all(z.steuer is not None for z in d.zeilen):
        d.steuer = sum((z.steuer for z in d.zeilen), Decimal(0))
    return d


def lies(inv: einvoice.Invoice, eingebettet: bool = False) -> Details:
    """Die Einzelheiten zu einer gelesenen Rechnung; `eingebettet`: sie steckte in einer PDF, das ist bei EN 16931 das gleichnamige Profil von ZUGFeRD und Factur-X."""
    d = {"CII": _cii, "UBL": _ubl, "ebInterface": _ebinterface}[inv.syntax](inv.wurzel, inv)
    if eingebettet and d.format == "E-Rechnung nach EN 16931 (CII)":
        d.format = "ZUGFeRD / Factur-X, Profil EN 16931"
    return d


def leitweg_id(referenz: str) -> bool | None:
    """True bei stimmender Prüfziffer (ISO 7064, Modulo 97-10), False bei einer Angabe, die wie eine verschriebene Leitweg-ID aussieht (Gemeinde- oder Regionalschlüssel mit 8 oder 12 Stellen, beginnend mit der
    Nummer eines Landes oder des Bundes), sonst None: im selben Feld stehen auch Bestellnummern und Namen."""
    m = re.fullmatch(r"(\d{2,12})(?:-([0-9A-Za-z]{1,30}))?-(\d{2})", referenz.strip())
    if not m:
        return None
    if int("".join(str(int(c, 36)) for c in "".join(x or "" for x in m.groups()))) % 97 == 1:
        return True
    return False if re.fullmatch(r"(?:0[1-9]|1[0-6]|99)(?:\d{6}|\d{10})", m.group(1)) else None


# ---------------------------------------------------------------- Felder und Prüfungen für die Karte
def geld(x: Decimal, inv: einvoice.Invoice) -> str:
    return f"{G.zeige(x)} {inv.currency}".strip()


def _runde(x: Decimal) -> Decimal:
    return x.quantize(CENT, ROUND_HALF_UP)


def felder(d: Details, inv: einvoice.Invoice) -> list[tuple[str, str]]:
    aus: list[tuple[str, str]] = []
    rechnungstag = _tag(inv.issue_date)
    if d.referenz:
        aus.append(("Leitweg-ID" if leitweg_id(d.referenz) else "Käuferreferenz", d.referenz))
    if d.bezug:
        aus.append(("Bezug auf Rechnung", ", ".join(d.bezug[:5])))
    if d.leistung:
        aus.append(("Leistung", " bis ".join(f"{t:%d.%m.%Y}" for t in d.leistung)))
    if len(d.faellig) == 1:
        n = (d.faellig[0] - rechnungstag).days if rechnungstag else 0
        aus.append(("Fällig am", f"{d.faellig[0]:%d.%m.%Y}" + (f" ({n} {'Tag' if n == 1 else 'Tage'} nach dem Rechnungsdatum)" if n > 0 else "")))
    elif d.faellig:
        aus.append(("Fällig in Teilen am", ", ".join(f"{t:%d.%m.%Y}" for t in sorted(d.faellig)[:6])))
    if d.skonto:
        aus.append(("Skonto", "; ".join(d.skonto)))
    if d.bedingungen:
        aus.append(("Zahlungsbedingungen", d.bedingungen))
    if inv.currency:
        for z in d.zeilen:
            if z.satz and z.basis is not None and z.steuer is not None:
                aus.append((f"Steuer {steuersaetze.prozent(z.satz)}", f"{geld(z.basis, inv)} netto, {geld(z.steuer, inv)} Steuer"))
            elif not z.satz and z.basis is not None and not z.steuer:
                aus.append(("Ohne Steuer" + (f" ({grund})" if (grund := _OHNE_STEUER.get(z.kategorie)) else ""), geld(z.basis, inv)))
        for name, x in (("Nachlass", d.nachlass), ("Zuschlag", d.zuschlag), ("Schon bezahlt", d.bezahlt), ("Rundung", d.rundung)):
            if x:
                aus.append((name, geld(x, inv)))
        if inv.payable is not None and inv.payable != inv.gross:
            aus.append(("Zahlbetrag", geld(inv.payable, inv)))
    return aus


def _steuer_je_satz(d: Details, inv: einvoice.Invoice) -> list[dict]:
    """Betrag mal Satz gegen die ausgewiesene Steuer. Toleranz: ein Cent je Position, mindestens zwei, höchstens ein ganzer Betrag wie in den Prüfregeln der EN 16931 (die Steuer darf je Position gerundet sein)."""
    toleranz = min(Decimal(1), CENT * max(2, len(d.einzeln or [])))
    stimmt, offen = [], []
    for z in d.zeilen:
        if not z.satz or z.basis is None or z.steuer is None:
            continue
        soll = _runde(z.basis * z.satz / 100)
        if abs(soll - z.steuer) <= toleranz:
            stimmt.append(steuersaetze.prozent(z.satz))
        else:
            offen.append({"ok": False, "text": f"Steuer zu {steuersaetze.prozent(z.satz)}: aus {geld(z.basis, inv)} ergeben sich {geld(soll, inv)}, angegeben sind {geld(z.steuer, inv)} (Unterschied {geld(abs(soll - z.steuer), inv)})"})
    gut = [{"ok": True, "text": f"Steuer je Satz nachgerechnet: {steuersaetze.aufzaehlung(list(dict.fromkeys(stimmt)))} {'stimmt' if len(set(stimmt)) == 1 else 'stimmen'}"}] if stimmt else []
    return gut + offen


def _summen(d: Details, inv: einvoice.Invoice) -> list[dict]:
    """Aufstellung gegen Kopf, Positionen gegen Kopf, Brutto gegen Zahlbetrag: nur, was das Dokument selbst als Summe ausweist."""
    aus = []

    def offen(text: str) -> None:
        aus.append({"ok": False, "text": text})

    if inv.syntax != "ebInterface":  # dort entstehen Netto und Steuer aus der Aufstellung selbst
        basen, steuern = [z.basis for z in d.zeilen], [z.steuer for z in d.zeilen]
        if basen and None not in basen and inv.net is not None and abs(sum(basen, Decimal(0)) - inv.net) > 2 * CENT:
            offen(f"Die Steueraufstellung nennt zusammen {geld(sum(basen, Decimal(0)), inv)} netto, im Kopf stehen {geld(inv.net, inv)}")
        if steuern and None not in steuern and d.steuer is not None and abs(sum(steuern, Decimal(0)) - d.steuer) > 2 * CENT:
            offen(f"Die Steueraufstellung nennt zusammen {geld(sum(steuern, Decimal(0)), inv)} Steuer, im Kopf stehen {geld(d.steuer, inv)}")
    # ebInterface, die Erweiterung der XRechnung und EXTENDED kennen weitere Beträge zwischen Brutto und Zahlbetrag, MINIMUM nennt schon bezahlte Beträge nicht
    if inv.gross is not None and inv.payable is not None and inv.syntax != "ebInterface" and not re.search("Erweiterung|EXTENDED|MINIMUM", d.format) and abs(inv.gross - d.bezahlt + d.rundung - inv.payable) > 2 * CENT:
        offen(f"Brutto abzüglich schon bezahlter Beträge sind {geld(inv.gross - d.bezahlt + d.rundung, inv)}, als Zahlbetrag stehen {geld(inv.payable, inv)} da")
    return aus


def positionen_erklaeren_netto(d: Details, inv: einvoice.Invoice) -> bool | None:
    """True, wenn Positionen, Nachlass und Zuschlag des Dokuments zusammen das Netto im Kopf ergeben; False, wenn nicht; None, wenn eine Angabe fehlt oder Unterpositionen die Summe unklar machen."""
    if d.positionen is None or inv.net is None or not d.einzeln:
        return None
    toleranz = CENT * max(2, len(d.einzeln))
    return abs(sum(d.einzeln, Decimal(0)) - d.positionen) <= toleranz and abs(d.positionen - d.nachlass + d.zuschlag - inv.net) <= 2 * CENT


def pruefungen(d: Details, inv: einvoice.Invoice) -> list[dict]:
    aus = _steuer_je_satz(d, inv) + _summen(d, inv)
    rechnungstag = _tag(inv.issue_date)
    ust_land = dach_ids.vat_id_country(inv.seller_vat_id or "")
    aus += steuersaetze.pruefungen([z.satz for z in d.zeilen if z.satz], [ust_land] if ust_land else d.laender, rechnungstag, d.leistung)
    if d.referenz and (gut := leitweg_id(d.referenz)) is not None:
        aus.append({"ok": gut, "text": f"Leitweg-ID {d.referenz}: Prüfziffer stimmt" if gut else f"Die Käuferreferenz {d.referenz} sieht wie eine Leitweg-ID aus, ihre Prüfziffer stimmt aber nicht"})
    if rechnungstag and len(d.faellig) == 1 and d.faellig[0] < rechnungstag:
        aus.append({"ok": False, "text": f"Fällig am {d.faellig[0]:%d.%m.%Y}, also vor dem Rechnungsdatum {rechnungstag:%d.%m.%Y}"})
    if inv.gross is not None and inv.gross < 0 and d.art == "380":
        aus.append({"ok": False, "text": f"Als Rechnung gekennzeichnet, der Gesamtbetrag ist aber negativ ({geld(inv.gross, inv)}): bitte prüfen, ob eine Gutschrift gemeint ist"})
    if inv.gross is not None and inv.gross < 0 and d.art == "381":
        aus.append({"ok": False, "text": f"Gutschrift mit negativem Gesamtbetrag ({geld(inv.gross, inv)}): bitte prüfen, zu wessen Gunsten der Betrag gilt"})
    return aus
