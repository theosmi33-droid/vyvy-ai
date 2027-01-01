"""Was das Programm an einem Entwurf ohne Datei selbst richtet (8-GB-Profil): erkennen, Platzhalter benennen, nicht vorgegebene Vorschriften streichen.

Anlass: 32 Schreibbitten am echten Modell (Lauf 53188307137). Erfundene Begründungen ohne Paragraf erkennt hier nichts; dafür gibt es den Hinweis zur Rechtslage und die Kennzeichnung als Entwurf."""

from __future__ import annotations

import re

from .entwurf import SCHLUSS

_SCHREIBEN = re.compile(r"(?im)^\W{0,3}(?:betreff\s*:|sehr\s+geehrte|liebe[rsn]?\s|hallo\b|guten\s+(?:tag|morgen|abend)|grüezi|servus)|\b(?:grü(?:ß|ss)en?|gru(?:ß|ss)|mfg)\b")
# Bitten um einen Text, die kein Schreibverb tragen
_WILL_TEXT = re.compile(r"(?i)^\W*(?:bitte\s+)?(?:reklamier|mahne?\b|verschieb|bestätig|antworte|sag|mache?\b[^.?!\n]{0,20}protokoll)|\b(?:nachricht|e-?mail)\s+bitte\b")
_WISSEN = re.compile(r"\n*_?Allgemeinwissen, ohne Quellenprüfung\._?")

_PLATZ = (
    (re.compile(r"\[Feld:\s*([^\]\n]{1,40})\]"), r"[\1]"),
    (re.compile(r"\[Feld\](?=\s*(?:€|Euro\b|EUR\b|CHF\b|Franken\b))"), "[Betrag]"),
    (re.compile(r"(?<=CHF )\[Feld\]|(?<=EUR )\[Feld\]"), "[Betrag]"),
    (re.compile(r"\[Feld\](?=\s*Uhr\b)"), "[Uhrzeit]"),
    (re.compile(r"(?i)(?<=bis zum )\[Feld\]|(?<=\bam )\[Feld\]|(?<=\bvom )\[Feld\]"), "[Datum]"),
    (re.compile(r"(?i)(grü(?:ß|ss)en?[^\n]{0,20}\n+)\[Feld\]"), r"\1[Name]"),
)

# „§ 438 Abs. 1 Nr. 3 BGB“, „§§ 280, 286 BGB“, „Art. 210 OR“; „Art.“ nur mit Gesetzeskürzel, sonst wäre jede Artikelnummer eine Vorschrift. Verglichen wird die Nummer nach dem Zeichen
_GESETZ = r"(?:BGB|ABGB|OR|HGB|UGB|ZGB|KSchG|StGB|DSGVO|GewO)"
_ZUSATZ = r"(?:\s*(?:Abs\.|Absatz|Nr\.|Satz|S\.|lit\.|Ziff\.)\s*\w+)*"
_NUMMER = r"\s*(?:\[nicht geprüft:\s*)?(?P<n{0}>\d+[a-z]?)\]?"
_VORSCHRIFT = re.compile(r"§§?" + _NUMMER.format(1) + _ZUSATZ + rf"(?:\s+{_GESETZ}\b)?|\bArt(?:ikel\b|\.)" + _NUMMER.format(2) + _ZUSATZ + rf"\s+{_GESETZ}\b")
_SATZENDE = re.compile(r"(?<=[.!?])(?<!Abs\.)(?<!Art\.)(?<!Nr\.)(?<!bzw\.)(?<!inkl\.)(?<!ggf\.)(?<!z\. B\.)(?<!\d\.)[ \t]+(?=[A-ZÄÖÜ„(])")
GESTRICHEN = "Das Programm hat Sätze mit Vorschriften gestrichen, die Sie nicht vorgegeben haben: {}."
_ZINSREGEL = re.compile(r"(?i)\b(?:basis|verzugs)zins\w*")
# Nur in Antworten, die kein Schreiben sind: In einem Brief spricht die Person selbst („ich habe Ihnen die Rechnung gesendet“)
_AUSGEFUEHRT = re.compile(r"(?i)\b(?:ich\s+habe|wurden?)\b(?:[^.!?\n]|\.(?=\d)){0,200}?\b(?:gesendet|versendet|verschickt|abgeschickt|weitergeleitet|eingereicht|registriert|reserviert|eingetragen|gebucht|storniert|überwiesen|erfasst|gespeichert|angelegt|vermerkt|übermittelt|weitergegeben|aufgegeben)\b")
_NACHGESEHEN = re.compile(r"(?i)\bin\s+(?:Ihren|meinen|den)\s+Unterlagen\b|\bdas\s+Werkzeug\s+hat\b")


def ist_schreiben(text: str) -> bool:
    """Anrede, Betreff oder Gruß irgendwo in einer Zeile: dann ist es etwas zum Verschicken."""
    return bool(_SCHREIBEN.search(text))


def will_text(frage: str) -> bool:
    return bool(_WILL_TEXT.search(frage))


def unbrauchbar(text: str, vorgabe: str) -> str:
    """Warum diese Antwort nie gezeigt wird; leer, wenn nichts dagegen spricht. Ohne Datei gibt es keine Unterlagen, und Vyvy führt nichts aus."""
    if re.search(r"(?i)\bvyvy\b", text) and not re.search(r"(?i)\bvyvy\b", vorgabe):
        return "Er spricht über das Programm statt zum Empfänger."
    if not ist_schreiben(text) and _AUSGEFUEHRT.search(text):
        return "Er behauptet, etwas ausgeführt zu haben. Vyvy sendet, bucht und speichert nichts."
    if not ist_schreiben(text) and _NACHGESEHEN.search(text):
        return "Er beruft sich auf Unterlagen, die Sie nicht mitgegeben haben."
    return ""


def platzhalter(text: str) -> str:
    """„[Feld]“ bekommt den Namen, den die Stelle verlangt, wo er eindeutig ist."""
    for muster, neu in _PLATZ:
        text = muster.sub(neu, text)
    return text


def ohne_wissenszeile(text: str) -> str:
    """Die Herkunftszeile gehört nicht in ein Schreiben; die Kennzeichnung als Entwurf steht darüber."""
    return _WISSEN.sub("", text)


def ohne_fremde_vorschriften(text: str, vorgabe: str) -> tuple[str, list[str]]:
    """Jeder Satz mit einer Vorschrift oder Zinsregel, die die Person nicht genannt hat, entfällt. Zurück: der Text und die gestrichenen Fundstellen."""
    eigene = set(re.findall(r"\d+[a-z]?", vorgabe)) if re.search(r"§|\bArt(?:ikel|\.)", vorgabe) else set()
    zinsen = "zins" in vorgabe.lower()
    weg: list[str] = []
    zeilen = []
    for zeile in text.split("\n"):
        bleibt = []
        for satz in _SATZENDE.split(zeile):
            fremd = [m.group(0).strip() for m in _VORSCHRIFT.finditer(satz) if (m["n1"] or m["n2"]) not in eigene]
            if not zinsen:
                fremd += [m.group(0) for m in _ZINSREGEL.finditer(satz)]  # eine Zinsregel ist eine Rechtsregel, auch ohne Paragraf
            weg += fremd
            if not fremd:
                bleibt.append(satz)
        if bleibt or not zeile.strip():
            zeilen.append(" ".join(bleibt))
    neu = "\n".join(zeilen)
    if "[nicht geprüft" not in neu:
        neu = neu.replace(SCHLUSS, "")  # ohne Klammer im Text ist die Erklärung zu den Klammern gegenstandslos
    return re.sub(r"\n{3,}", "\n\n", neu).strip(), list(dict.fromkeys(f.replace("[nicht geprüft: ", "").replace("]", "") for f in weg))
