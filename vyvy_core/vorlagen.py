"""Feste Büroschreiben für den Entwurf ohne Datei (DE, AT, CH). Das Programm füllt sie, nicht die KI: Was nicht angegeben ist, steht als Platzhalter in eckigen Klammern; geraten wird nichts."""

from __future__ import annotations

import datetime as dt
import re

NAMEN = {"zahlungserinnerung": "Zahlungserinnerung", "kundenantwort": "Antwort an Kunden", "termin": "Termin abstimmen", "reklamation": "Reklamation", "protokoll": "Kurzprotokoll"}
HOECHSTENS = 600  # Zeichen je Feld
# Platzhalter je Feld; Felder, deren Name mit „datum“ beginnt oder auf „bis“ endet, sind Tage
_FELDER = {
    "zahlungserinnerung": {"name": "[Name]", "nummer": "[Rechnungsnummer]", "datum": "[Datum]", "betrag": "[Betrag]", "bis": "[Datum]"},
    "kundenantwort": {"name": "[Name]", "anliegen": "[Anliegen]", "datum": "[Datum]", "antwort": "[Ihre Antwort]"},
    "termin": {"name": "[Name]", "anliegen": "[Anlass]", "datum": "[Datum]", "uhrzeit": "[Uhrzeit]", "ort": "[Ort]", "bis": "[Datum]"},
    "reklamation": {"name": "[Name]", "nummer": "[Bestellung oder Rechnung]", "datum": "[Datum]", "anliegen": "[Was ist nicht in Ordnung]", "antwort": "[Was soll geschehen]", "bis": "[Datum]"},
    "protokoll": {"anliegen": "[Anlass]", "datum": "[Datum]", "name": "[Namen]", "punkte": "[Punkt]", "beschluss": "[Beschluss]", "aufgabe": "[Aufgabe], verantwortlich [Name], bis [Datum]"},
}

# Welche Vorlage zu einer Schreibbitte passt; die Reihenfolge entscheidet
_PASST = (
    ("protokoll", re.compile(r"(?i)protokoll")),
    ("zahlungserinnerung", re.compile(r"(?i)zahlungserinnerung|\bmahnung|offene[nr]?\s+(?:rechnung|betrag)")),
    ("reklamation", re.compile(r"(?i)reklam|mängelrüge|mangelhaft|beschädigt")),
    ("termin", re.compile(r"(?i)\btermin")),
    ("kundenantwort", re.compile(r"(?i)(?:antwort\w*\b.*\b(?:kunde|kundin|anfrage)|\b(?:kunde|kundin|anfrage)\w*\b.*\bantwort|\bantworte\s+(?:frau|herrn)\b)")),
)
_EMPFAENGER = re.compile(r"\b(?:[Aa]n|[Ff]ür)\s+(Frau|Herrn?)\s+([A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜ][a-zäöüß]+)?)\b")


def erkenne(frage: str) -> str:
    """Die passende Vorlage zu dieser Bitte, sonst leer."""
    return next((art for art, muster in _PASST if muster.search(frage)), "")


def empfaenger(frage: str) -> str:
    """„Frau Weber“ oder „Herr Weber“, wenn die Bitte die Person so nennt; sonst leer."""
    m = _EMPFAENGER.search(frage)
    return f"{'Frau' if m.group(1) == 'Frau' else 'Herr'} {m.group(2)}" if m else ""


def _wert(art: str, feld: str, doc: dict) -> str:
    v = doc.get(feld, "")
    if not isinstance(v, (str, int)) or isinstance(v, bool) or len(str(v)) > HOECHSTENS:
        raise ValueError(f"Das Feld „{feld}“ ist nicht lesbar oder länger als {HOECHSTENS} Zeichen.")
    v = str(v).strip()
    if not v:
        return _FELDER[art][feld]
    if _FELDER[art][feld] == "[Datum]":
        try:
            return f"{dt.date.fromisoformat(v):%d.%m.%Y}"
        except ValueError:
            raise ValueError("Bitte das Datum über das Datumsfeld wählen.") from None
    return v


def fuelle(art: str, doc: dict) -> str:
    """Das Schreiben zur Vorlage; `doc` trägt die Angaben der Person, `land` „CH“ schreibt ohne ß."""
    if art not in _FELDER:
        raise ValueError("Diese Vorlage gibt es nicht.")
    w = {feld: _wert(art, feld, doc) for feld in _FELDER[art]}
    if art == "protokoll":
        punkte = [z.strip().lstrip("–•*- ") for z in w["punkte"].splitlines() if z.strip()] or ["[Punkt]"]
        text = "\n\n".join([f"Kurzprotokoll: {w['anliegen']}", f"Datum: {w['datum']}\nTeilnehmer: {w['name']}", "Besprochen:\n" + "\n".join(f"– {p}" for p in punkte),
                            f"Beschlossen:\n– {w['beschluss']}", f"Offen:\n– {w['aufgabe']}"])
    else:
        betreff, absaetze = {
            "zahlungserinnerung": lambda: (f"Zahlungserinnerung zur Rechnung {w['nummer']}", [
                f"für unsere Rechnung {w['nummer']} vom {w['datum']} über {w['betrag']} haben wir noch keinen Zahlungseingang gefunden.",
                f"Bitte überweisen Sie den Betrag bis zum {w['bis']}. Falls Sie inzwischen bezahlt haben, ist diese Nachricht erledigt."]),
            "kundenantwort": lambda: (f"Ihre Nachricht zu {w['anliegen']}", [
                f"vielen Dank für Ihre Nachricht vom {w['datum']}.", w["antwort"], "Wenn noch etwas offen ist, melden Sie sich gern."]),
            "termin": lambda: (f"Terminvorschlag: {w['anliegen']}", [
                f"für {w['anliegen']} möchten wir einen Termin mit Ihnen abstimmen. Unser Vorschlag: {w['datum']} um {w['uhrzeit']}, Ort: {w['ort']}.",
                f"Bitte geben Sie uns bis zum {w['bis']} Bescheid, ob das passt, oder nennen Sie uns einen anderen Termin."]),
            "reklamation": lambda: (f"Reklamation zu {w['nummer']}", [
                f"zu {w['nummer']} vom {w['datum']} ist uns Folgendes aufgefallen: {w['anliegen']}",
                f"Wir bitten um Folgendes bis zum {w['bis']}: {w['antwort']}"]),
        }[art]()
        text = "\n\n".join([f"Betreff: {betreff}", f"Guten Tag {w['name']},", *absaetze, "Freundliche Grüße\n[Ihr Name]"])
    return text.replace("ß", "ss") if doc.get("land") == "CH" else text
