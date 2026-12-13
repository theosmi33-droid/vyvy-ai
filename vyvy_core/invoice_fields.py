"""Field rules over OCR text of printed German-language invoices (DE, AT; CH apostrophe amounts are read too): number, date, net, VAT, gross.

The OCR engine delivers text; this module reads fields from it by rule and says how sure it is. Nothing is guessed: a field that is not found stays None, a gross amount is
`verified` only if it is arithmetically consistent with net and VAT (or the invoice names no VAT at all) and appears in the exact written form; everything else is
`needs_confirmation`, which sends the document to the deep path or to the person. A wrong value that passes as verified is the critical case this module is built to avoid.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

AMOUNT = r"(\d{1,3}(?:[.'’ ]\d{3})*,\d{2}|\d+,\d{2}|\d{1,3}(?:[,'’ ]\d{3})*\.\d{2}|\d+\.\d{2})"
MONTHS = {"januar": 1, "jänner": 1, "jaenner": 1, "februar": 2, "märz": 3, "maerz": 3, "april": 4, "mai": 5, "juni": 6, "juli": 7, "august": 8, "september": 9, "oktober": 10, "november": 11, "dezember": 12}
GROSS_LABELS = r"(?:gesamtbetrag|endsumme|gesamt\s*(?:eur|€|brutto)|honorar\s+gesamt|rechnungssumme|bruttosumme|gesamtsumme|rechnungsbetrag|endbetrag|zahlbetrag|zu\s+zahlen(?:der\s+betrag)?|gesamt\s+brutto|summe\s+brutto|brutto(?:betrag|summe)?|total|summe|betrag)"
NET_LABELS = r"(?:nettobetrag|nettosumme|summe\s+der\s+positionen|positionssumme|netto(?:summe)?|zwischensumme|summe\s+netto|gesamt\s+netto|warenwert)"
VAT_LABELS = r"(?:umsatzsteuer|mehrwertsteuer|mwst\.?|ust\.?|vat)"


@dataclass
class InvoiceReading:
    number: str | None = None
    date: str | None = None  # ISO
    raw_date: str | None = None
    raw_gross: str | None = None
    net: float | None = None
    vat: float | None = None
    gross: float | None = None
    status: str = "needs_confirmation"  # verified | needs_confirmation
    amounts_ok: bool = False  # net, VAT and gross agree arithmetically (or no VAT is named): independent of number and date
    source_line: str | None = None  # the line the amounts were read from
    notes: list[str] = field(default_factory=list)


def to_float(s: str) -> float | None:
    t = s.replace("’", "'").replace(" ", "")
    if re.fullmatch(r"\d{1,3}(?:[.']\d{3})*,\d{2}|\d+,\d{2}", t):
        return float(t.replace(".", "").replace("'", "").replace(",", "."))
    if re.fullmatch(r"\d{1,3}(?:[,']\d{3})*\.\d{2}|\d+\.\d{2}", t):
        return float(t.replace(",", "").replace("'", ""))
    return None


def _after(text: str, label: str, tail: str, window: int = 60, reject_after: str | None = None) -> list[str]:
    """Values that follow `label`. The window grows until the match no longer touches its end, so a long token is never cut at the window border (found on a development document:
    "INV-2026-5144" was read as "INV-2026-51")."""
    out = []
    for m in re.finditer(label, text, re.I):
        w = window
        while True:
            seg = text[m.end(): m.end() + w]
            t = re.search(tail, seg)
            if not t or t.end(1) < len(seg) or m.end() + w >= len(text) or w >= 480:
                break
            w *= 2
        if t and not (reject_after and re.match(reject_after, text[m.end() + t.end(1): m.end() + t.end(1) + 12])):
            out.append(t.group(1))
    return out


def read_date(text: str, raw: list | None = None) -> str | None:
    cands: list[str] = []
    tail = r"[:\s]*(\d{1,2}\.\d{1,2}\.(?:\d{4}|\d{2})(?!\d)|\d{4}-\d{2}-\d{2}|\d{1,2}\.\s*[A-Za-zäöü]+\s+\d{4})"
    for group in ((r"rechnungs-?datum", r"beleg-?datum", r"gutschrifts-?datum", r"ausstellungs-?datum", r"datum der rechnung", r"rechnung\s+vom", r"(?m:^)[ \t]*(?:rechnung|gutschrift)(?:\s+nr\.?)?\s+[A-Z0-9][A-Z0-9/_.-]{3,}[A-Z0-9]\s+vom"), (r"\bdatum\b", r"ausgestellt am")):
        for lab in group:  # all specific labels count together (two different dates among them are ambiguous); the generic ones only when no specific label gave a date
            cands += _after(text, lab, tail)
        if cands:
            break
    def iso_of(c: str) -> str | None:
        m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})", c)
        if m:
            d, mo, y = map(int, m.groups())
            y = y + 2000 if y < 100 else y
            return f"{y:04d}-{mo:02d}-{d:02d}" if 1 <= mo <= 12 and 1 <= d <= 31 else None
        m = re.fullmatch(r"(\d{1,2})\.\s*([A-Za-zäöü]+)\s+(\d{4})", c)
        if m and m.group(2).lower() in MONTHS:
            return f"{int(m.group(3)):04d}-{MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
        return c if re.fullmatch(r"\d{4}-\d{2}-\d{2}", c) else None

    if len({iso_of(c) for c in cands if iso_of(c)}) > 1:  # two different dates under the date labels: not guessed
        return None
    for c in cands:
        m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})", c)
        if m:
            d, mo, y = map(int, m.groups())
            y = y + 2000 if y < 100 else y
            if raw is not None:
                raw.append(c)
            return f"{y:04d}-{mo:02d}-{d:02d}" if 1 <= mo <= 12 and 1 <= d <= 31 else None
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", c)
        if m:
            if raw is not None:
                raw.append(c)
            return c
        m = re.fullmatch(r"(\d{1,2})\.\s*([A-Za-zäöü]+)\s+(\d{4})", c)
        if m and m.group(2).lower() in MONTHS:
            if raw is not None:
                raw.append(c)
            return f"{int(m.group(3)):04d}-{MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
    return None


NUMBER_LABELS = (r"rechnungs-?(?:nummer|nr\.?)", r"gutschrifts?-?(?:nummer|nr\.?)", r"beleg-?(?:nummer|nr\.?)", r"(?:honorar|kosten)(?:rechnung|note)\s*(?:nr\.?|nummer|no\.?)", r"rechnung\s*(?:nr\.?|nummer|no\.?)", r"(?m:^)[ \t]*(?:rechnung|gutschrift)(?=\s+[A-Z]{1,6}-?\d)")


def number_candidates(text: str) -> list[str]:
    out: list[str] = []
    for lab in NUMBER_LABELS:
        for g in _after(text, lab, r"[:\s#.-]*([A-Z0-9][A-Z0-9/_.-]{3,}[A-Z0-9])", 40, reject_after=r" \d{2,4}\b"):  # "INV-2026-51 44": a number split by the OCR is not read
            if re.search(r"\d", g) and not re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{2,4}", g) and g not in out:
                out.append(g)
    return out


def read_number(text: str) -> str | None:
    """The number only if all labelled candidates agree; two different numbers under different labels (a credit note quoting the invoice it corrects) are ambiguous and give None."""
    c = number_candidates(text)
    return c[0] if len(c) == 1 else None


def _labelled_amounts(text: str, label: str, raws: dict | None = None, exclude: str | None = None) -> list[float]:
    vals = []
    for line in text.splitlines():
        if re.search(label, line, re.I) and not (exclude and re.search(exclude, line, re.I)):
            found = re.findall(AMOUNT, line)
            for a in found[-1:]:  # the amount of a labelled line is its LAST amount ("19 % MwSt. auf 134,00  25,46 EUR": 25,46)
                v = to_float(a)
                if v is not None:
                    vals.append(v)
                    if raws is not None:
                        raws.setdefault(v, a)
    return vals


_INLINE_AMOUNT = r"(?<![\d.,])" + AMOUNT + r"(?![\d]|[.,]\d)"
_INLINE_LABELS = (("net", NET_LABELS), ("vat", VAT_LABELS + r"|steuer(?:betrag)?"), ("gross", GROSS_LABELS))


_FUZZY_VOCAB = {"net": ("netto", "nettobetrag", "nettosumme"), "vat": ("umsatzsteuer", "mehrwertsteuer", "steuerbetrag"), "gross": ("brutto", "bruttobetrag", "gesamtbetrag", "rechnungsbetrag", "endbetrag", "zahlbetrag", "gesamtsumme")}


def _fuzzy_kind(word: str) -> str | None:
    """A label with a typing or reading error ("ntto", "Brtuto", "Usmatzsteuer"): the closest known label word, only for words of five letters or more. The result is never trusted alone: the amounts
    must add up (net + VAT = gross)."""
    import difflib

    w = word.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    best = (0.0, None)
    for kind, vocab in _FUZZY_VOCAB.items():
        for v in vocab:
            r = difflib.SequenceMatcher(None, w, v).ratio()
            if r > best[0]:
                best = (r, kind)
    return best[1] if best[0] >= 0.8 and len(w) >= 4 else None


def inline_triples(text: str) -> list[tuple[float, float, float, str]]:
    """Net, VAT and gross as labelled amounts: in ONE line ("Summe netto 3.240,00 € + MwSt 615,60 € = Brutto 3.855,60 €", "netto 3240.00, Steuer 615.60, brutto 3855.60") or in several lines of the
    document, also when a label has a typing or reading error. Every amount belongs to the label that stands directly before it in its line. Only a triple that adds up is returned (net + VAT =
    gross), nothing is guessed."""
    out = []
    per_kind: dict[str, list[tuple[float, str]]] = {"net": [], "vat": [], "gross": []}
    for line in text.splitlines():
        marks = []
        for kind, lab in _INLINE_LABELS:
            for m in re.finditer(lab, line, re.I):
                if kind == "gross" and m.start() > 0 and line[m.start() - 1].isalpha():  # "Umsatzsteuerbetrag": the "betrag" inside a compound is not a gross label
                    continue
                marks.append((m.start(), m.end(), kind))
        marks.sort(key=lambda m: (m[0], -(m[1] - m[0])))  # at the same place the longer label wins ("Summe netto" before "Summe")
        kept = []
        for mk in marks:
            if not kept or mk[0] >= kept[-1][1]:
                kept.append(mk)
        for w in re.finditer(r"[A-Za-zÄÖÜäöüß]{4,}", line):  # a word that is no known label but looks like one
            if not any(k[0] <= w.start() < k[1] for k in kept):
                kind = _fuzzy_kind(w.group())
                if kind:
                    kept.append((w.start(), w.end(), kind))
        kept.sort()
        vals: dict[str, float] = {}
        for m in re.finditer(_INLINE_AMOUNT, line):
            before = [k for k in kept if k[1] <= m.start()]
            v = to_float(m.group(1))
            if before and v is not None:
                vals[before[-1][2]] = v
        for kind, v in vals.items():
            per_kind[kind].append((v, line.strip()))
        if len(vals) == 3 and abs(vals["net"] + vals["vat"] - vals["gross"]) < 0.015:
            out.append((vals["net"], vals["vat"], vals["gross"], line.strip()))
    if not out:
        for n, nl in per_kind["net"]:
            for v, vl in per_kind["vat"]:
                for g, gl in per_kind["gross"]:
                    if abs(n + v - g) < 0.015:
                        out.append((n, v, g, gl))
    return out

def read_invoice(text: str, page=None, min_conf: float = 85.0) -> InvoiceReading:
    """`page` (vyvy_core.ocr.OcrPage) adds the word confidences: a critical value read with a confidence below `min_conf`, or one that cannot be tied to OCR words, is never `verified`."""
    raw_dates: list[str] = []
    r = InvoiceReading(number=read_number(text), date=read_date(text, raw_dates))
    r.raw_date = raw_dates[0] if raw_dates else None
    raws: dict = {}
    nets = _labelled_amounts(text, NET_LABELS)
    vats = [v for v in _labelled_amounts(text, VAT_LABELS) if v > 0]
    gross_c = _labelled_amounts(text, GROSS_LABELS, raws, exclude=NET_LABELS + r"|" + VAT_LABELS + r"|netto|zwischen")  # a net or VAT line is never a gross line, even if it says "Betrag" or "Summe"
    pairs = []  # "19 % MwSt. auf 3.563,00  676,97 EUR": base and tax on one line
    for line in text.splitlines():
        if re.search(VAT_LABELS, line, re.I):
            amts = [to_float(a) for a in re.findall(AMOUNT, line)]
            amts = [a for a in amts if a is not None]
            if len(amts) >= 2 and amts[-1] > 0:
                pairs.append((amts[-2], amts[-1]))
    pick = None
    for g in sorted(set(gross_c), reverse=True):
        for base, tax in pairs:
            if abs(base + tax - g) < 0.015:
                pick = (base, tax, g)
    vat_sets = [[v] for v in vats] + ([vats] if len(vats) > 1 else [])  # one VAT line, or the sum of several rates
    for g in sorted(set(gross_c), reverse=True):  # prefer a gross that net + VAT explains
        for n in nets:
            for vs in vat_sets:
                if abs(n + sum(vs) - g) < 0.015:
                    pick = (n, round(sum(vs), 2), g)
    if not pick:
        tri = inline_triples(text)
        if len({t[:3] for t in tri}) == 1:
            pick = tri[0][:3]
            r.source_line = tri[0][3]
    exempt = bool(gross_c) and not vats and not pairs and any(abs(n - g) < 0.005 for n in nets for g in gross_c)
    if pick:
        r.net, r.vat, r.gross = pick
        r.status = "verified"
    elif exempt:  # net and gross are the same amount and no VAT line exists: consistent for an invoice without VAT (e.g. residential rent)
        r.gross = max(g for g in gross_c if any(abs(n - g) < 0.005 for n in nets))
        r.net, r.vat = r.gross, 0.0
        r.status = "verified"
        r.notes.append("Netto gleich Brutto, keine Umsatzsteuer ausgewiesen")
    else:
        r.gross = max(gross_c) if gross_c else None
        r.net = nets[0] if nets else None
        r.vat = vats[0] if vats else None
        if r.gross is not None and not vats and not nets and re.search(r"(umsatzsteuer|mwst|ust)[^\n]{0,60}(nicht|befreit|§\s*19|steuerschuld)|kleinunternehmer|reverse", text, re.I):
            r.status = "verified"
            r.notes.append("keine Umsatzsteuer ausgewiesen (Hinweis im Text)")
        else:
            r.notes.append("Brutto nicht durch Netto und Umsatzsteuer erklärt" if r.gross is not None else "Gesamtbetrag nicht gefunden")
    r.amounts_ok = r.status == "verified"
    r.raw_gross = raws.get(r.gross) if r.gross is not None else None
    if r.number is None or r.date is None:
        r.status = "needs_confirmation"
        r.notes.append("Nummer oder Datum fehlt")
    if page is not None and r.status == "verified":
        for label, token in (("Rechnungsnummer", r.number), ("Datum", r.raw_date), ("Gesamtbetrag", r.raw_gross)):
            conf = page.confidence_of(token) if token else None
            if conf is None or conf < min_conf:
                r.status = "needs_confirmation"
                r.notes.append(f"{label} „{token}“: OCR-Sicherheit {'unbekannt' if conf is None else f'{conf:.0f}'} unter {min_conf:.0f}")
    return r
