"""Aufgaben, die das Programm allein und sofort löst: Umsatzsteuer, Prozent, Fristen, Abstand zweier Daten, Prüfziffern, Skonto und kurze Schreiben mit festem Wortlaut. Kein Sprachmodell, keine Vermutung.

Zwei Eingänge:
  - `fuehre_aus(doc)`: die Schnellaktionen der Oberfläche. Die Person wählt die Aufgabe und füllt benannte Felder; es gibt nichts zu deuten.
  - `erkenne(text)`: Freitext nur, wenn die GANZE Eingabe eine solche Aufgabe ist (eine IBAN, „19 % von 250 Euro“). Jedes weitere Wort, das die Aufgabe verändern könnte, führt zu None, und die Frage geht
    unverändert an das Modell. Hier kommen keine Satzmuster dazu (docs/engine-layers.md): was Deutung braucht, ist Sache des Modells.
Die Schreiben (Zahlungserinnerung, Rückfrage zu einer Rechnung) enthalten nur, was die Person eingibt; Namen bleiben als [Name] und [Ihr Name] stehen. Sie behaupten nichts Rechtliches: kein Verzug, keine
Zinsen, keine Mahnstufe. Eine Eingabe, die nicht eindeutig ist, wirft ValueError mit einem Satz für die Person. Gerechnet wird in Decimal, gerundet kaufmännisch auf Cent.
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
from decimal import Decimal

from . import dach_ids, feiertage
from . import geschuetzt as G
from . import tools as T
from .buerodatei import cent

TAGE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
_EINHEIT = {"tage": ("Tag", "Tage"), "wochen": ("Woche", "Wochen"), "monate": ("Monat", "Monate"), "jahre": ("Jahr", "Jahre")}
_MAX = {"tage": 3660, "wochen": 520, "monate": 120, "jahre": 100}


def _text(doc: dict, feld: str) -> str:
    v = doc.get(feld, "")
    if not isinstance(v, (str, int)) or isinstance(v, bool):
        raise ValueError(f"Das Feld „{feld}“ ist nicht lesbar.")
    return str(v).strip()


def _wahl(doc: dict, feld: str, erlaubt, vorgabe: str = "") -> str:
    v = _text(doc, feld) or vorgabe
    if v not in erlaubt:
        raise ValueError(f"Bitte „{feld}“ auswählen.")
    return v


def _zahl(doc: dict, feld: str, name: str, hoechstens: Decimal) -> Decimal:
    x = T.parse_amount(_text(doc, feld))
    if x is None or not x.is_finite() or x < 0:
        raise ValueError(f"{name}: Bitte eine Zahl eingeben, zum Beispiel 1.234,56.")
    if x > hoechstens:
        raise ValueError(f"{name}: höchstens {G.zeige(hoechstens)}.")
    return x


def _betrag(doc: dict, feld: str) -> Decimal:
    return _zahl(doc, feld, "Betrag", Decimal(10) ** 12)


def _satz(doc: dict) -> Decimal:
    return _zahl(doc, "satz", "Prozentsatz", Decimal(100))


def _datum(doc: dict, feld: str) -> dt.date:
    try:
        d = dt.date.fromisoformat(_text(doc, feld))
    except ValueError:
        raise ValueError("Bitte ein gültiges Datum auswählen.") from None
    if not 1900 <= d.year <= 2200:
        raise ValueError("Bitte ein Datum zwischen 1900 und 2200 auswählen.")
    return d


def _prozent(x: Decimal) -> str:
    return f"{x.normalize():f}".replace(".", ",") + " %"


def _tag(d: dt.date) -> str:
    kw = d.isocalendar()
    return f"{TAGE[d.weekday()]}, {d:%d.%m.%Y} (KW {kw.week}/{kw.year})"


def _steuer(doc: dict) -> str:
    betrag, satz, w = _betrag(doc, "betrag"), _satz(doc), _wahl(doc, "waehrung", ("EUR", "CHF"), "EUR")
    if _wahl(doc, "richtung", ("netto", "brutto")) == "netto":
        netto = cent(betrag)
        steuer = cent(netto * satz / 100)
        brutto = netto + steuer
    else:
        brutto = cent(betrag)
        netto = cent(brutto / (1 + satz / 100))
        steuer = brutto - netto  # die Steuer ist der Rest: so gehen die drei Beträge immer auf
    return f"Netto {G.zeige(netto)} {w}\nUmsatzsteuer {_prozent(satz)}: {G.zeige(steuer)} {w}\nBrutto {G.zeige(brutto)} {w}"


def _prozentrechnung(doc: dict) -> str:
    art, grund, satz, w = _wahl(doc, "art", ("anteil", "aufschlag", "abzug"), "anteil"), _betrag(doc, "grundwert"), _satz(doc), _wahl(doc, "waehrung", ("EUR", "CHF", ""), "")
    einheit = f" {w}" if w else ""
    teil = cent(grund * satz / 100)
    kopf = f"{_prozent(satz)} von {G.zeige(grund)}{einheit} = {G.zeige(teil)}{einheit}"
    if art == "anteil":
        return kopf
    return kopf + (f"\nMit Aufschlag: {G.zeige(cent(grund) + teil)}{einheit}" if art == "aufschlag" else f"\nNach Abzug: {G.zeige(cent(grund) - teil)}{einheit}")


def _plus_monate(d: dt.date, n: int) -> dt.date:
    """Derselbe Tag im Zielmonat; gibt es ihn dort nicht, der letzte Tag des Monats (31.01. plus ein Monat = 28.02.)."""
    jahr, monat = divmod(d.year * 12 + d.month - 1 + n, 12)
    return dt.date(jahr, monat + 1, min(d.day, calendar.monthrange(jahr, monat + 1)[1]))


def _frist(doc: dict) -> str:
    start, einheit, richtung, land = _datum(doc, "datum"), _wahl(doc, "einheit", _EINHEIT), _wahl(doc, "richtung", ("nach", "vor"), "nach"), _wahl(doc, "land", ("DE", "AT", "CH"), "DE")
    roh = _text(doc, "anzahl")
    if not re.fullmatch(r"\d{1,5}", roh) or not 1 <= int(roh) <= _MAX[einheit]:
        raise ValueError(f"Anzahl: Bitte eine ganze Zahl von 1 bis {_MAX[einheit]} eingeben.")
    n = int(roh) * (1 if richtung == "nach" else -1)
    ende = start + dt.timedelta(days=n * (7 if einheit == "wochen" else 1)) if einheit in ("tage", "wochen") else _plus_monate(start, n * (12 if einheit == "jahre" else 1))
    aus = f"{roh} {_EINHEIT[einheit][int(roh) != 1]} {richtung} dem {start:%d.%m.%Y}: {_tag(ende)}\nDer {start:%d.%m.%Y} selbst zählt nicht mit."
    name = feiertage.feiertag(ende, land)
    if name or ende.weekday() >= 5:
        was = f"ein landesweiter Feiertag ({name})" if name else "am Wochenende"
        aus += f"\nHinweis: Dieser Tag ist {was}. Ob sich die Frist dadurch verschiebt, hängt von Vertrag oder Gesetz ab; Feiertage einzelner Länder oder Kantone sind nicht geprüft."
    return aus


def _abstand(doc: dict) -> str:
    a, b = sorted((_datum(doc, "von"), _datum(doc, "bis")))
    n = (b - a).days
    wochen, rest = divmod(n, 7)
    lang = f" ({wochen} {_EINHEIT['wochen'][wochen != 1]}" + (f" und {rest} {_EINHEIT['tage'][rest != 1]}" if rest else "") + ")" if wochen else ""
    return f"Vom {a:%d.%m.%Y} bis zum {b:%d.%m.%Y}: {n} {_EINHEIT['tage'][n != 1]}{lang}\nDer erste Tag zählt nicht mit."


def _art_der_kennung(nummer: str) -> str:
    """„iban“, „ust“ oder leer: nur Nummern, deren Verfahren hier hinterlegt ist (IBAN und Umsatzsteuer-Nummern aus DE, AT, CH, LI)."""
    s = re.sub(r"[\s.-]", "", nummer).upper()
    if re.fullmatch(r"DE\d{9}|ATU\d{8}|CHE\d{9}(?:MWST|TVA|IVA)?", s):
        return "ust"
    return "iban" if re.fullmatch(r"(?:DE|AT|CH|LI)\d{2}[A-Z0-9]{11,24}", re.sub(r"\s", "", nummer).upper()) else ""


def _kennung(doc: dict) -> str:
    nummer = _text(doc, "nummer").upper()
    art = _art_der_kennung(nummer)
    if not art:
        raise ValueError("Bitte eine IBAN oder Umsatzsteuer-Nummer aus Deutschland, Österreich, der Schweiz oder (IBAN) Liechtenstein eingeben.")
    gut = dach_ids.iban_valid(nummer) if art == "iban" else bool(dach_ids.vat_id_valid(nummer))
    name, offen = ("IBAN", "ob es das Konto gibt und wem es gehört") if art == "iban" else ("USt-IdNr./UID", "ob die Nummer vergeben ist und wem sie gehört")
    return f"{name} {re.sub(r'\s+', ' ', nummer)}: " + (f"Länge und Prüfziffer stimmen.\nNicht geprüft: {offen}." if gut else "Länge oder Prüfziffer stimmt nicht. Bitte die Schreibweise prüfen.")


def _rechnung(doc: dict) -> str:
    """„RE-7 vom 05.12.2026“; ohne Datum nur die Nummer."""
    nummer = _text(doc, "nummer")
    if not re.fullmatch(r"[^\W_][\w ./#-]{0,39}", nummer):
        raise ValueError("Rechnungsnummer: Bitte eine Nummer mit höchstens 40 Zeichen eingeben.")
    return nummer + (f" vom {_datum(doc, 'datum'):%d.%m.%Y}" if _text(doc, "datum") else "")


def _positiv(doc: dict) -> Decimal:
    x = cent(_betrag(doc, "betrag"))
    if x <= 0:
        raise ValueError("Betrag: Bitte einen Betrag größer als null eingeben.")
    return x


def _schreiben(betreff: str, absaetze: list[str], schweiz: bool = False) -> str:
    return "\n\n".join([f"Betreff: {betreff}", "Guten Tag [Name],", *absaetze, f"Freundliche {'Grüsse' if schweiz else 'Grüße'}\n[Ihr Name]"])


def _zahlungserinnerung(doc: dict) -> str:
    datum, betrag, w, frist = _datum(doc, "datum"), _positiv(doc), _wahl(doc, "waehrung", ("EUR", "CHF"), "EUR"), _datum(doc, "frist")
    faellig = _datum(doc, "faellig") if _text(doc, "faellig") else None
    if frist <= datum or (faellig and not datum <= faellig < frist):
        raise ValueError("Bitte die Reihenfolge prüfen: Rechnungsdatum, dann Fälligkeit, dann die neue Frist.")
    rechnung = _rechnung(doc)
    return _schreiben(f"Zahlungserinnerung zur Rechnung {rechnung}", [
        f"für unsere Rechnung {rechnung} über {G.zeige(betrag)} {w}{f', fällig am {faellig:%d.%m.%Y},' if faellig else ''} haben wir noch keinen Zahlungseingang gefunden.",
        f"Bitte überweisen Sie den Betrag bis zum {frist:%d.%m.%Y}. Falls Sie inzwischen bezahlt haben, ist diese Nachricht erledigt."], schweiz=w == "CHF")


def _rueckfrage(doc: dict) -> str:
    """Rückfrage zu einer Rechnung; `punkte` sind die offenen Prüfungen der Faktenkarte, einer je Zeile, so wie sie dort stehen."""
    punkte = list(dict.fromkeys(z for zeile in _text(doc, "punkte").splitlines() if (z := re.sub(r"^[–•*-]\s+", "", zeile.strip()))))
    if not 1 <= len(punkte) <= 10 or any(len(z) > 300 for z in punkte):
        raise ValueError("Punkte: Bitte 1 bis 10 Punkte eingeben, einen je Zeile, jeweils höchstens 300 Zeichen.")
    rechnung = _rechnung(doc)
    return _schreiben(f"Rückfrage zur Rechnung {rechnung}", [
        f"beim Prüfen Ihrer Rechnung {rechnung} {'ist uns dieser Punkt' if len(punkte) == 1 else 'sind uns diese Punkte'} aufgefallen:", "\n".join(f"– {z}" for z in punkte),
        "Bitte sehen Sie sich die Angaben an und schicken Sie uns, falls nötig, eine berichtigte Rechnung."], schweiz=_wahl(doc, "land", ("DE", "AT", "CH"), "DE") == "CH")


def _tage(doc: dict, feld: str, name: str) -> int:
    roh = _text(doc, feld)
    if not re.fullmatch(r"\d{1,3}", roh) or not 1 <= int(roh) <= 365:
        raise ValueError(f"{name}: Bitte eine ganze Zahl von 1 bis 365 eingeben.")
    return int(roh)


def _skonto(doc: dict) -> str:
    betrag, satz, w, datum, tage = _positiv(doc), _satz(doc), _wahl(doc, "waehrung", ("EUR", "CHF"), "EUR"), _datum(doc, "datum"), _tage(doc, "tage", "Skontofrist in Tagen")
    if not 0 < satz < 100:
        raise ValueError("Prozentsatz: Bitte eine Zahl größer als 0 und kleiner als 100 eingeben.")
    ziel = _tage(doc, "zieltage", "Zahlungsziel in Tagen") if _text(doc, "zieltage") else None
    if ziel is not None and ziel <= tage:
        raise ValueError("Das Zahlungsziel muss länger sein als die Skontofrist.")
    abzug = cent(betrag * satz / 100)
    bis, ende = datum + dt.timedelta(days=tage), datum + dt.timedelta(days=ziel) if ziel else None
    voll, weniger, ab = f"{G.zeige(betrag)} {w}", f"{G.zeige(betrag - abzug)} {w}", f"{_prozent(satz)} Skonto ({G.zeige(abzug)} {w})"
    zeilen = [f"Mit {ab}: {weniger} bis {_tag(bis)}", f"Ohne Skonto: {voll}" + (f" bis {_tag(ende)}" if ende else ""), f"Gerechnet ab dem {datum:%d.%m.%Y}; dieser Tag zählt nicht mit."]
    if am_wochenende := [d for d in (bis, ende) if d and d.weekday() >= 5]:
        zeilen.append(f"Hinweis: Der {' und der '.join(f'{d:%d.%m.%Y}' for d in am_wochenende)} {'liegt' if len(am_wochenende) == 1 else 'liegen'} am Wochenende.")
    text = f"Bei Zahlung bis zum {bis:%d.%m.%Y} gewähren wir {ab}, der Zahlbetrag ist dann {weniger}." + (f" Ohne Abzug sind {voll} bis zum {ende:%d.%m.%Y} zu zahlen." if ende else f" Danach sind {voll} ohne Abzug zu zahlen.")
    return "\n".join(zeilen) + "\n\nText zum Kopieren: " + text


AKTIONEN = {"steuer": _steuer, "prozent": _prozentrechnung, "frist": _frist, "abstand": _abstand, "kennung": _kennung, "skonto": _skonto, "zahlungserinnerung": _zahlungserinnerung, "rueckfrage": _rueckfrage}


def fuehre_aus(doc: dict) -> str:
    """Eine Schnellaktion: {"aktion": …, Felder}. Gibt den Antworttext zurück oder wirft ValueError mit einem Satz für die Person."""
    aktion = doc.get("aktion")
    if not isinstance(aktion, str) or aktion not in AKTIONEN:
        raise ValueError("Diese Schnellaktion gibt es nicht.")
    return AKTIONEN[aktion](doc)


_NUR_KENNUNG = re.compile(r"(?i)\s*(?:(?:IBAN|USt-?Id-?Nr\.?|UID)\s*:?\s*)?([A-Z]{2}[A-Z0-9][A-Z0-9 .-]{7,40}?)\s*[.?]?\s*")
_NUR_PROZENT = re.compile(r"(?i)\s*(?:wie\s*viel\s+(?:sind|ist)\s+|was\s+(?:sind|ist)\s+)?(\d[\d.]*(?:,\d+)?)\s*(?:%|Prozent)\s+von\s+(\d[\d.]*(?:,\d{1,2})?)\s*(€|EUR|Euro|CHF|Franken)?\s*[.?]?\s*")


def erkenne(text: str) -> dict | None:
    """Die Schnellaktion, die diese Eingabe als Ganzes ist, sonst None."""
    if (m := _NUR_KENNUNG.fullmatch(text)) and _art_der_kennung(m.group(1)):
        return {"aktion": "kennung", "nummer": m.group(1)}
    if m := _NUR_PROZENT.fullmatch(text):
        doc = {"aktion": "prozent", "art": "anteil", "satz": m.group(1), "grundwert": m.group(2), "waehrung": {"€": "EUR", "EUR": "EUR", "EURO": "EUR", "CHF": "CHF", "FRANKEN": "CHF"}.get((m.group(3) or "").upper(), "")}
        try:
            fuehre_aus(doc)
        except ValueError:
            return None
        return doc
    return None


def als_frage(doc: dict) -> str:
    """Die Schnellaktion in Worten, für den Verlauf: die nächste Frage („Schreib das in eine Mail“) kennt sie dann."""
    felder = ", ".join(f"{k}: {v}" for k, v in doc.items() if k != "aktion" and v not in ("", None))
    return {"steuer": "Umsatzsteuer rechnen", "prozent": "Prozent rechnen", "frist": "Frist berechnen", "abstand": "Tage zwischen zwei Daten", "kennung": "Nummer prüfen", "skonto": "Skonto rechnen",
            "zahlungserinnerung": "Zahlungserinnerung schreiben", "rueckfrage": "Rückfrage zu einer Rechnung schreiben"}[doc["aktion"]] + f" ({felder})"
