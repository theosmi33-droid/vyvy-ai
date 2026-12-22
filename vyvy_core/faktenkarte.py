"""Die Faktenkarte einer hochgeladenen Datei: was das Programm ohne Sprachmodell liest und prüft, sofort nach dem Hochladen (vyvy_core/dienst.py zeigt sie, bevor die Person etwas fragt).

Sie nennt nur, was in der Datei steht: Kopfdaten einer E-Rechnung, die beschrifteten Beträge einer Rechnung, den Umfang von Word und Excel. Was sich nicht eindeutig lesen lässt, fehlt; was sich nicht bestätigen
lässt (Netto und Steuer ergeben nicht Brutto, eine Prüfziffer stimmt nicht), steht als offene Prüfung da und wird nie berichtigt. `karte` speichert nichts; Aufbewahrung und Löschung sind Sache des Dienstes.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from . import buerodatei as B
from . import bueroweg, dach_ids, einvoice, invoice_fields
from . import geschuetzt as G

_IBAN = re.compile(r"\b(?:DE\d{2}(?:\s?\d{4}){4}\s?\d{2}|AT\d{2}(?:\s?\d{4}){4}|(?:CH|LI)\d{2}(?:\s?[0-9A-Z]{4}){4}\s?[0-9A-Z])\b")
_UST_ID = re.compile(r"\b(?:DE\s?\d{9}|ATU\s?\d{8}|CHE-?\d{3}\.?\d{3}\.?\d{3})\b")
_KURZE_NUMMER = re.compile(r"(?i)\brechnungs?-?\s?(?:nummer|nr)\.?[ \t]*[:#]?[ \t]*(\d{1,4})\b(?![ \t]*[-./]?[ \t]*\d)")  # „Rechnung Nr. 4711“: invoice_fields liest erst ab fünf Zeichen
_IST_RECHNUNG = re.compile(r"(?i)\brechnungs-?(?:nummer|nr|datum|betrag)|\b(?:honorar|schluss|abschlags)?rechnung\b|\bgutschrift\b")


def _tag(iso: str) -> str:
    try:
        return date.fromisoformat(iso).strftime("%d.%m.%Y")
    except ValueError:
        return iso


def _geld(x: float) -> str:
    return f"{x:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")


def _nummer(text: str, gelesen: str | None) -> str | None:
    """Die Rechnungsnummer; eine kurze nur, wenn im Text genau eine steht und keine längere daneben."""
    kurz = set(_KURZE_NUMMER.findall(text))
    return gelesen or (kurz.pop() if len(kurz) == 1 and not invoice_fields.number_candidates(text) else None)


def _kennungen(text: str) -> list[dict]:
    """IBAN und Umsatzsteuer-Nummern im Text: nur die Prüfziffer, nicht ob es Konto oder Nummer gibt."""
    aus = []
    for iban in dict.fromkeys(re.sub(r"\s", "", m.group(0)) for m in _IBAN.finditer(text)):
        gut = dach_ids.iban_valid(iban)
        aus.append({"ok": gut, "text": f"IBAN {iban}: Prüfziffer stimmt" if gut else f"IBAN {iban}: Prüfziffer stimmt nicht (falsch geschrieben oder falsch gelesen)"})
    for nr in dict.fromkeys(re.sub(r"\s", "", m.group(0)) for m in _UST_ID.finditer(text)):
        if (gut := dach_ids.vat_id_valid(nr)) is not None:
            aus.append({"ok": gut, "text": f"USt-IdNr. {nr}: Prüfziffer stimmt" if gut else f"USt-IdNr. {nr}: Prüfziffer stimmt nicht (falsch geschrieben oder falsch gelesen)"})
    return aus


def _aus_e_rechnung(inv: einvoice.Invoice) -> dict:
    def geld(x) -> str:
        return f"{G.zeige(x)} {inv.currency}" if x is not None and inv.currency else ""

    paare = [("Rechnungsnummer", inv.number), ("Rechnungsdatum", _tag(inv.issue_date) if inv.issue_date else None), ("Verkäufer", inv.seller), ("Käufer", inv.buyer),
             ("Netto", geld(inv.net)), ("Umsatzsteuer", geld(inv.tax)), ("Brutto", geld(inv.gross))]
    pruefungen = [{"ok": False, "text": p} for p in inv.problems]
    if None not in (inv.net, inv.tax, inv.gross) and inv.net + inv.tax == inv.gross:
        pruefungen.insert(0, {"ok": True, "text": "Netto und Umsatzsteuer ergeben Brutto"})
    if inv.payee_iban and dach_ids.iban_valid(inv.payee_iban):
        pruefungen.append({"ok": True, "text": f"IBAN {inv.payee_iban}: Prüfziffer stimmt"})
    return {"felder": [{"bezeichnung": k, "wert": v} for k, v in paare if v], "pruefungen": pruefungen, "hinweise": []}


def _aus_xml(pfad: Path) -> dict:
    xml = pfad.read_bytes()
    inv = einvoice.parse(xml)
    aus = _aus_e_rechnung(inv)
    if inv.syntax == "CII":
        try:
            abweichung = bueroweg.kopf_gegen_positionen(inv, B.lies_rechnung(xml))
        except Exception:  # noqa: BLE001 - Positionen, die sich nicht lesen lassen, kosten nur diesen Vergleich
            abweichung = "Die einzelnen Positionen ließen sich nicht lesen; gezeigt sind die Summen aus dem Kopf der Rechnung"
        if abweichung:
            aus["pruefungen"].append({"ok": False, "text": abweichung})
    return aus


def _aus_pdf(pfad: Path) -> dict:
    d = B.lies_pdf(pfad)
    text = "\n".join(d["seiten"])
    eingebettet = B.eingebettete_rechnung(pfad)
    if eingebettet is not None:
        aus = _aus_e_rechnung(eingebettet)
        return {**aus, "hinweise": ["Angaben aus den eingebetteten Rechnungsdaten der PDF", *d["hinweise"]]}
    felder = [{"bezeichnung": "Seiten", "wert": str(len(d["seiten"]))}]
    pruefungen: list[dict] = []
    r = invoice_fields.read_invoice(text) if _IST_RECHNUNG.search(text) else None
    nummer = _nummer(text, r.number) if r is not None else None
    if r is not None and (nummer or r.gross is not None):
        werte = (("Rechnungsnummer", nummer), ("Rechnungsdatum", _tag(r.date) if r.date else None), ("Netto", r.net), ("Umsatzsteuer", r.vat), ("Brutto", r.gross))
        felder += [{"bezeichnung": k, "wert": v if isinstance(v, str) else _geld(v)} for k, v in werte if v is not None]
        if r.amounts_ok and r.net is not None and r.vat:
            pruefungen.append({"ok": True, "text": "Netto und Umsatzsteuer ergeben Brutto"})
        elif not r.amounts_ok:
            pruefungen.append({"ok": False, "text": "Netto, Umsatzsteuer und Brutto ließen sich nicht gegeneinander bestätigen"})
    else:
        felder.append({"bezeichnung": "Wörter", "wert": str(len(re.findall(r"\w+", text)))})
    return {"felder": felder, "pruefungen": pruefungen + _kennungen(text), "hinweise": list(d["hinweise"])}


def _aus_excel(pfad: Path) -> dict:
    felder = []
    for blatt, zellen in B.lies_xlsx(pfad).items():
        orte = [re.fullmatch(r"([A-Z]+)(\d+)", z).groups() for z in zellen]
        formeln = sum(1 for v in zellen.values() if isinstance(v, str) and v.startswith("="))
        umfang = f"{len({n for _, n in orte})} Zeilen, {len({s for s, _ in orte})} Spalten" + (f", {formeln} Formeln" if formeln else "") if orte else "leer"
        felder.append({"bezeichnung": f"Blatt „{blatt}“", "wert": umfang})
    return {"felder": felder, "pruefungen": [], "hinweise": []}


def _aus_word(pfad: Path) -> dict:
    d = B.lies_docx(pfad)
    paare = [("Absätze", sum(1 for x in d["absaetze"] if x.strip())), ("Tabellen", len(d["tabellen"])), ("Kommentare", len(d["kommentare"])), ("Nachverfolgte Änderungen", d["aenderungen"])]
    return {"felder": [{"bezeichnung": k, "wert": str(n)} for k, n in paare if n], "pruefungen": _kennungen("\n".join(d["absaetze"])), "hinweise": []}


_LESER = {".xml": ("E-Rechnung", _aus_xml), ".pdf": ("PDF", _aus_pdf), ".xlsx": ("Excel", _aus_excel), ".docx": ("Word", _aus_word)}


def karte(pfad: Path) -> dict:
    """{"name", "art", "felder": [{"bezeichnung", "wert"}], "pruefungen": [{"ok", "text"}], "hinweise": [...]}; eine unlesbare Datei wirft (der Dienst zeigt dann keine Karte)."""
    art, lies = _LESER[pfad.suffix.lower()]
    return {"name": pfad.name, "art": art, **lies(pfad)}
