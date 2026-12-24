"""Die Faktenkarte einer hochgeladenen Datei: was das Programm ohne Sprachmodell liest und prüft, sofort nach dem Hochladen (vyvy_core/dienst.py zeigt sie, bevor die Person etwas fragt).

Sie nennt nur, was in der Datei steht: Kopfdaten einer E-Rechnung (vyvy_core/rechnungsdetails.py), die beschrifteten Beträge einer Rechnung, den Zahlteil einer Schweizer QR-Rechnung (vyvy_core/qrrechnung.py), Umfang
und Prüfung einer Excel-Datei (vyvy_core/excelpruefung.py), den Umfang von Word. Was sich nicht eindeutig lesen lässt, fehlt; was sich nicht bestätigen lässt (Netto und Steuer ergeben nicht Brutto, eine Prüfziffer
stimmt nicht, ein Steuersatz ist für Land und Tag nicht hinterlegt), steht als offene Prüfung da und wird nie berichtigt. `karte` speichert nichts; Aufbewahrung und Löschung sind Sache des Dienstes.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import buerodatei as B
from . import belegabgleich, bueroweg, dach_ids, einvoice, excelpruefung, invoice_fields, qrrechnung, steuersaetze
from . import geschuetzt as G
from . import rechnungsdetails as RD

MAX_WERT = 200  # Zeichen je Angabe
MAX_NOTIZ = 20_000  # Zeichen: längere Texte einer E-Rechnung sind eingebettete Dateien

_IBAN = re.compile(r"\b(?:DE\d{2}(?:\s?\d{4}){4}\s?\d{2}|AT\d{2}(?:\s?\d{4}){4}|(?:CH|LI)\d{2}(?:\s?[0-9A-Z]{4}){4}\s?[0-9A-Z])\b")
_UST_ID = re.compile(r"\b(?:DE\s?\d{9}|ATU\s?\d{8}|CHE-?\d{3}\.?\d{3}\.?\d{3})\b")
_KURZE_NUMMER = re.compile(r"(?i)\brechnungs?-?\s?(?:nummer|nr)\.?[ \t]*[:#]?[ \t]*((?:[A-Z]{1,3}[-/]?)?\d{1,4})\b(?![ \t]*[-./]?[ \t]*\d)")  # „Rechnung Nr. 4711“, „RE-7“: invoice_fields liest erst ab fünf Zeichen
_IST_RECHNUNG = re.compile(r"(?i)\brechnungs-?(?:nummer|nr|datum|betrag)|\b(?:honorar|schluss|abschlags)?rechnung\b|\bgutschrift\b")


def _tag(iso: str) -> str:
    try:
        return date.fromisoformat(iso).strftime("%d.%m.%Y")
    except ValueError:
        return iso


def _geld(x: float) -> str:
    return f"{x:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")


def _nummer(text: str, gelesen: str | None) -> str | None:
    """Die Rechnungsnummer, nur wenn sie unmittelbar hinter ihrer Beschriftung steht und es nur eine gibt. invoice_fields sucht hinter der Beschriftung weiter: In „Rechnungsnummer: RE-7  Kunde 10023“ findet es
    die Kundennummer. Im Zweifel keine Nummer statt einer falschen."""
    direkt = [n for n in invoice_fields.number_candidates(text) if any(re.search(rf"(?i:{b})[\s:#.–-]*{re.escape(n)}(?![A-Za-z0-9])", text) for b in invoice_fields.NUMBER_LABELS)]
    kurz = {n for n in _KURZE_NUMMER.findall(text) if len(n) < 5}
    if direkt:
        return gelesen if gelesen in direkt and not kurz else None
    return kurz.pop() if len(kurz) == 1 else None


def _gekuerzt(wert: str, hoechstens: int = MAX_WERT) -> str:
    """Ein Feld einer fremden Datei kann beliebig lang sein; die Karte ist eine Übersicht."""
    wert = " ".join(wert.split())
    return wert if len(wert) <= hoechstens else wert[:hoechstens] + " …"


def _pruefziffer(name: str, nummer: str, gut: bool) -> dict:
    return {"ok": gut, "text": f"{name} {_gekuerzt(nummer, 40)}: Prüfziffer {'stimmt' if gut else 'stimmt nicht (falsch geschrieben oder falsch gelesen)'}"}


def _kennungen(text: str) -> list[dict]:
    """IBAN und Umsatzsteuer-Nummern im Text: nur die Prüfziffer, nicht ob es Konto oder Nummer gibt."""
    aus = []
    for iban in dict.fromkeys(re.sub(r"\s", "", m.group(0)) for m in _IBAN.finditer(text)):
        aus.append(_pruefziffer("IBAN", iban, dach_ids.iban_valid(iban)))
    for nr in dict.fromkeys(re.sub(r"\s", "", m.group(0)) for m in _UST_ID.finditer(text)):
        if (gut := dach_ids.vat_id_valid(nr)) is not None:
            aus.append(_pruefziffer("USt-IdNr.", nr, gut))
    return aus


def _aus_e_rechnung(inv: einvoice.Invoice, eingebettet: bool = False, seiten: str = "") -> dict:
    def geld(x) -> str:
        return f"{G.zeige(x)} {inv.currency}" if x is not None and inv.currency else ""

    d = RD.lies(inv, eingebettet)
    paare = [("Format", d.format), ("Belegart", RD.BELEGART.get(d.art)), ("Rechnungsnummer", inv.number), ("Rechnungsdatum", _tag(inv.issue_date) if inv.issue_date else None), ("Verkäufer", inv.seller), ("Käufer", inv.buyer),
             ("Netto", geld(inv.net)), ("Umsatzsteuer", geld(d.steuer)), ("Brutto", geld(inv.gross)), *RD.felder(d, inv), ("USt-IdNr. des Verkäufers", inv.seller_vat_id), ("IBAN", inv.payee_iban)]
    pruefungen = []
    if None not in (inv.net, d.steuer, inv.gross) and not d.weitere_steuer:
        gut = inv.net + d.steuer == inv.gross
        pruefungen.append({"ok": gut, "text": "Netto und Umsatzsteuer ergeben Brutto" if gut else f"Netto und Umsatzsteuer ergeben {RD.geld(inv.net + d.steuer, inv)}, angegeben ist Brutto {RD.geld(inv.gross, inv)}"})
    pruefungen += [{"ok": False, "text": f"{name} fehlt oder ist nicht lesbar"} for name, wert in (("Rechnungsnummer", inv.number), ("Rechnungsdatum", inv.issue_date), ("Netto", inv.net), ("Brutto", inv.gross)) if wert is None]
    pruefungen += RD.pruefungen(d, inv)
    if inv.payee_iban:
        pruefungen.append(_pruefziffer("IBAN", inv.payee_iban, dach_ids.iban_valid(inv.payee_iban)))
    if inv.seller_vat_id and (gut := dach_ids.vat_id_valid(inv.seller_vat_id)) is not None:
        pruefungen.append(_pruefziffer("USt-IdNr.", inv.seller_vat_id, gut))
    if RD.positionen_erklaeren_netto(d, inv) is False:
        pruefungen.append({"ok": False, "text": _positionen_gegen_kopf(d, inv)})
    hinweise = [text for gilt, text in ((d.nur_kopf, "Dieses Profil enthält nur die Kopfdaten, keine einzelnen Positionen"),
                                        (d.weitere_steuer, "Die Rechnung enthält eine weitere Abgabe; Netto und Umsatzsteuer sind darum nicht gegen Brutto geprüft")) if gilt]
    hinweise += bueroweg.ki_hinweis("\n".join([seiten, *(t for t in inv.wurzel.itertext() if len(t) <= MAX_NOTIZ)]))
    return {"felder": [{"bezeichnung": k, "wert": v} for k, v in paare if v], "pruefungen": pruefungen, "hinweise": hinweise}


def _positionen_gegen_kopf(d: RD.Details, inv: einvoice.Invoice) -> str:
    """Wie im Büro-Weg (kopf_gegen_positionen), damit Karte und Antwort dieselben Zahlen nennen; wo er die Positionen nicht liest, die Summen des Dokuments."""
    if inv.syntax == "CII":
        try:
            if satz := bueroweg.kopf_gegen_positionen(inv, B.lies_rechnung(ET.tostring(inv.wurzel))):
                return satz
        except Exception:  # noqa: BLE001 - Positionen, die sich nicht lesen lassen, kosten nur diese Fassung des Satzes
            pass
    return f"Die Positionen ergeben zusammen {RD.geld(sum(d.einzeln or [], Decimal(0)), inv)}, im Kopf der Rechnung stehen {RD.geld(inv.net, inv)} netto (Nachlass, Zuschlag oder Fehler im Dokument)"


def _aus_xml(pfad: Path) -> dict:
    return _aus_e_rechnung(einvoice.parse(pfad.read_bytes(), erweitert=True))


_UST_WORT = r"(?:Umsatzsteuer|Mehrwertsteuer|MwSt|USt|MWST)\b\.?"
_SATZ_IM_TEXT = re.compile(rf"(?i)(\d{{1,2}}(?:[.,]\d{{1,2}})?)\s?%\s*{_UST_WORT}|{_UST_WORT}\s*[:(]?\s*(\d{{1,2}}(?:[.,]\d{{1,2}})?)\s?%")
_BETRAG_IM_TEXT = re.compile(r"\d[.,]\d{2}(?!\d|\s?%)")
_AUCH_OHNE_STEUER = re.compile(r"(?i)steuerfrei|umsatzsteuerfrei|ohne\s+(?:umsatzsteuer|mwst|ust)|\b0(?:,0+)?\s?%|durchlaufend|auslagen|pfand|kaution|differenzbesteuer")


def _saetze_im_text(text: str) -> list[Decimal]:
    """Die Steuersätze aus Zeilen, die auch einen Betrag nennen; ein Satz in den Bedingungen („zzgl. 19 % USt.“) ist kein ausgewiesener."""
    treffer = [m.group(1) or m.group(2) for z in text.splitlines() for m in _SATZ_IM_TEXT.finditer(z) if _BETRAG_IM_TEXT.search(z[:m.start()] + " " + z[m.end():])]
    return list(dict.fromkeys(Decimal(t.replace(",", ".")) for t in treffer))


def _prozente(text: str) -> set[Decimal]:
    """Alle Prozentangaben außer Skonto und Rabatt: Steht noch eine andere da, kann ein Teil der Rechnung anders besteuert sein."""
    return {Decimal(p.replace(",", ".")) for z in text.splitlines() if not re.search(r"(?i)skonto|rabatt|nachlass", z) for p in re.findall(r"(\d{1,3}(?:[.,]\d{1,2})?)\s?%", z)}


def _steuer_im_text(text: str, r: invoice_fields.InvoiceReading) -> list[dict]:
    """Steuersatz nach Land und Datum, dazu die Rechenprobe. Das Land steht nur fest, wenn alle Umsatzsteuer-Nummern im Text aus demselben sind."""
    saetze = _saetze_im_text(text)
    laender = {dach_ids.vat_id_country(m.group(0)) for m in _UST_ID.finditer(text)}
    try:
        tag = date.fromisoformat(r.date) if r.date else None
    except ValueError:
        tag = None
    aus = steuersaetze.pruefungen(saetze, laender, tag) if len(laender) == 1 else []
    if len(saetze) == 1 and saetze[0] > 0 and r.amounts_ok and r.net and r.vat:
        netto, steuer = Decimal(str(r.net)), Decimal(str(r.vat))
        soll = (netto * saetze[0] / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
        satz = f"{steuersaetze.prozent(saetze[0])} von {G.zeige(netto)}"
        if abs(soll - steuer) <= Decimal("0.05"):  # je Position gerundete Steuer weicht um Cents ab
            aus.append({"ok": True, "text": f"{satz} ergeben {G.zeige(steuer)} Umsatzsteuer"})
        elif not _AUCH_OHNE_STEUER.search(text) and _prozente(text) == {saetze[0]}:
            aus.append({"ok": False, "text": f"{satz} ergeben {G.zeige(soll)} Umsatzsteuer, ausgewiesen sind {G.zeige(steuer)}"})
    return aus


def _betraege_wie_im_abgleich(text: str, r: invoice_fields.InvoiceReading, scan: bool) -> invoice_fields.InvoiceReading:
    """Karte und Belegabgleich stehen nebeneinander und lesen die Beträge darum gleich: Vorzeichen, ganze Beträge („1.000 €“), „exkl. MWST“ und mehrere Steuersätze kennt invoice_fields nicht. Wo der Abgleich
    offen bleibt, gilt die bisherige Lesung mit ihrer Rechenprobe; was er gar nicht als Betrag liest („Nettogewicht 12,00 kg“), fehlt."""
    f = belegabgleich.betraege(text, scan)
    alt = (r.net, r.vat, r.gross)
    neu = tuple(None if a not in f or f[a].grund == belegabgleich.VORZEICHEN_UNKLAR else float(f[a].wert[0]) if f[a].wert else x for a, x in zip(("Netto", "Umsatzsteuer", "Brutto"), alt))
    return replace(r, net=neu[0], vat=neu[1], gross=neu[2], amounts_ok=all(a in f and f[a].wert for a in ("Netto", "Umsatzsteuer", "Brutto")) or (r.amounts_ok and neu == alt))


def _anderer_beleg(text: str, scan: bool) -> tuple[list[dict], list[dict]]:
    """Angebot, Auftragsbestätigung, Lieferschein und andere Belege: was der Belegabgleich eindeutig liest, steht auch auf der Karte. Ohne erkannte Belegart oder ohne eindeutige Angabe nichts."""
    funde, sorte, _ = belegabgleich.aus_text(text, scan)
    klar = {a: f for a, f in funde.items() if f.wert is not None}
    if not sorte or not klar:
        return [], []
    n, u, b = (klar[a].wert[0] if a in klar else None for a in ("Netto", "Umsatzsteuer", "Brutto"))
    stimmt = n is not None and u and b is not None and n + u == b
    return [{"bezeichnung": "Belegart", "wert": sorte}, *({"bezeichnung": a, "wert": f.zeige} for a, f in klar.items())], [{"ok": True, "text": "Netto und Umsatzsteuer ergeben Brutto"}] if stimmt else []


def _aus_pdf(pfad: Path) -> dict:
    d = B.lies_pdf(pfad)
    text = "\n".join(d["seiten"])
    eingebettet = B.eingebettete_rechnung(pfad)
    if eingebettet is not None:
        aus = _aus_e_rechnung(eingebettet, eingebettet=True, seiten=text)
        return {**aus, "hinweise": ["Angaben aus den eingebetteten Rechnungsdaten der PDF", *aus["hinweise"], *d["hinweise"]], "ungelesen": d["ungelesen"]}
    felder = [{"bezeichnung": "Seiten", "wert": str(len(d["seiten"]))}]
    pruefungen: list[dict] = []
    hinweise = [*d["hinweise"], *bueroweg.ki_hinweis(text)]
    zahlteil = qrrechnung.lies(d["seiten"])
    getrennt = zahlteil is not None and _IST_RECHNUNG.search(zahlteil.uebriger_text) is not None
    rechnungstext = zahlteil.uebriger_text if getrennt else text  # der Zahlteil wiederholt Betrag und Referenz: gelesen wird die Rechnung davor; steht er im Text der PDF vorn, bleibt nur der ganze Text
    r = invoice_fields.read_invoice(rechnungstext) if _IST_RECHNUNG.search(rechnungstext) else None
    r = _betraege_wie_im_abgleich(rechnungstext, r, bool(d["ocr_seiten"])) if r is not None else None
    nummer = _nummer(rechnungstext, r.number) if r is not None else None
    if r is not None and (nummer or r.gross is not None):
        werte = (("Rechnungsnummer", nummer), ("Rechnungsdatum", _tag(r.date) if r.date else None), ("Netto", r.net), ("Umsatzsteuer", r.vat), ("Brutto", r.gross))
        felder += [{"bezeichnung": k, "wert": v if isinstance(v, str) else _geld(v)} for k, v in werte if v is not None]
        faellig = belegabgleich.aus_text(rechnungstext, bool(d["ocr_seiten"]))[0].get("Fällig am")
        if faellig is not None and faellig.wert is not None:
            felder.append({"bezeichnung": "Fällig am", "wert": faellig.zeige})
        if r.amounts_ok and r.net is not None and r.vat:
            pruefungen.append({"ok": True, "text": "Netto und Umsatzsteuer ergeben Brutto"})
        elif not r.amounts_ok and sum(x is not None for x in (r.net, r.vat, r.gross)) > 1:  # ein einzelner Betrag lässt sich gegen nichts prüfen
            pruefungen.append({"ok": False, "text": "Netto, Umsatzsteuer und Brutto ließen sich nicht gegeneinander bestätigen"})
        if any(x.grund == belegabgleich.VORZEICHEN_UNKLAR for x in belegabgleich.betraege(rechnungstext, bool(d["ocr_seiten"])).values()):
            pruefungen.append({"ok": False, "text": "Ein Betrag steht mit Klammer oder abgesetztem Minus da: Forderung oder Gutschrift ist nicht eindeutig"})
        pruefungen += _steuer_im_text(rechnungstext, r)
    elif zahlteil is None:
        beleg, probe = _anderer_beleg(text, bool(d["ocr_seiten"]))
        felder += beleg or [{"bezeichnung": "Wörter", "wert": str(len(re.findall(r"\w+", text)))}]
        pruefungen += probe
    if zahlteil:
        felder += [{"bezeichnung": k, "wert": v} for k, v in qrrechnung.felder(zahlteil)]
        gesichert = Decimal(str(r.gross)) if getrennt and r is not None and r.amounts_ok and r.gross is not None else None
        pruefungen += qrrechnung.pruefungen(zahlteil, gesichert)
        hinweise.append(qrrechnung.HINWEIS)
    schon_da = " ".join(p["text"] for p in pruefungen if not p["ok"])
    pruefungen += [p for p in _kennungen(text) if p["ok"] or not any(w in schon_da for w in p["text"].split(":")[0].split()[1:2])]  # eine IBAN, die der Zahlteil schon beanstandet, nicht zweimal
    return {"felder": felder, "pruefungen": pruefungen, "hinweise": hinweise, "ungelesen": d["ungelesen"]}


def _aus_excel(pfad: Path) -> dict:
    return excelpruefung.pruefe(pfad)


def _aus_word(pfad: Path) -> dict:
    d = B.lies_docx(pfad)
    paare = [("Absätze", sum(1 for x in d["absaetze"] if x.strip())), ("Tabellen", len(d["tabellen"])), ("Kommentare", len(d["kommentare"])), ("Nachverfolgte Änderungen", d["aenderungen"])]
    alles = [*d["absaetze"], *(c for t in d["tabellen"] for z in t for c in z), *d["kopfzeilen"], *d["fusszeilen"], *d["fussnoten"], *d["kommentare"]]
    beleg, probe = _anderer_beleg("\n".join([*d["absaetze"], *(" ".join(z) for t in d["tabellen"] for z in t)]), False) if not d["verborgen"] else ([], [])  # Verborgenes stünde sonst wie Sichtbares auf der Karte
    return {"felder": [*({"bezeichnung": k, "wert": str(n)} for k, n in paare if n), *beleg], "pruefungen": [*probe, *_kennungen("\n".join(d["absaetze"]))], "hinweise": [*_verborgen_in_word(d["verborgen"]), *bueroweg.ki_hinweis("\n".join(alles))]}


_SICHTBAR_MACHEN = {B.AUSGEBLENDET: "in Word mit ¶ einblenden", B.WEISS: "in Word mit einer anderen Schriftfarbe lesbar"}


def _verborgen_in_word(stellen: list[dict]) -> list[str]:
    arten = ", ".join(f"{a} ({wie})" for a, wie in _SICHTBAR_MACHEN.items() if any(s["art"] == a for s in stellen))
    return [f"Nicht sichtbarer Text an {len(stellen)} {'Stelle' if len(stellen) == 1 else 'Stellen'}: {arten}"] if stellen else []


_LESER = {".xml": ("E-Rechnung", _aus_xml), ".pdf": ("PDF", _aus_pdf), ".xlsx": ("Excel", _aus_excel), ".docx": ("Word", _aus_word)}


def kurztext(k: dict) -> str:
    """Die Karte zum Kopieren: gelesene Angaben und offene Prüfungen, ein Punkt je Zeile. Ob alles stimmt, sagt er nur, wenn etwas geprüft wurde."""
    offen = [p["text"] for p in k["pruefungen"] if not p["ok"]]
    zeilen = [f"{k['art']} „{k['name']}“", *(f"{f['bezeichnung']}: {f['wert']}" for f in k["felder"]), *(f"Hinweis: {h}" for h in k["hinweise"])]
    if offen:
        zeilen += ["Bitte prüfen:", *(f"– {t}" for t in offen)]
    elif k["pruefungen"]:
        zeilen.append("Offene Prüfungen: keine")
    return "\n".join(zeilen)


def karte(pfad: Path) -> dict:
    """{"name", "art", "felder": [{"bezeichnung", "wert"}], "pruefungen": [{"ok", "text"}], "hinweise": [...], "kurztext"}, bei einer PDF auch "ungelesen" (Seiten ab 1, die ein Scan sind und ungelesen blieben); eine unlesbare Datei wirft (der Dienst zeigt dann keine Karte)."""
    art, lies = _LESER[pfad.suffix.lower()]
    k = {"name": pfad.name, "art": art, **lies(pfad)}
    k["felder"] = [{"bezeichnung": f["bezeichnung"], "wert": _gekuerzt(f["wert"])} for f in k["felder"]]
    return {**k, "kurztext": kurztext(k)}
