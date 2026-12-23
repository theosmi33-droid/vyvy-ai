"""Was die Person sieht, solange die Antwort entsteht (Betreiber 23.12.2026: Die gefühlte Antwortzeit zählt). Zwei Teile, streng getrennt:

  gerechnet  Zeilen, die das Programm selbst gerechnet hat. Sie stehen fest und erscheinen sofort.
  entwurf    Der Text des Modells, während es schreibt. Er ist noch nicht geprüft, darum steht an der Stelle jeder Zahl ein Balken, bis die Prüfung fertig ist. Bei Rechtsfragen gibt es keinen Entwurf:
             Dort kann auch ein Satz ohne Zahl falsch sein.

Beides lebt nur im laufenden Auftrag und endet mit ihm."""

from __future__ import annotations

import re

BALKEN = "█"  # die Seite macht daraus ein graues Feld
_ZAHLWORT = r"(?:einund|zweiund|dreiund|vierund|fünfund|sechsund|siebenund|achtund|neunund|zwei|drei|vier|fünf|sechs|sech|sieben|sieb|acht|neun|zehn|elf|zwölf|zwanzig|dreißig|dreissig|zig|hundert|tausend)"
_WOERTER = re.compile(rf"(?i)\b(?:{_ZAHLWORT}+(?:mal|fach|s?te[nrsm]?)?|dritte[nrsm]?|montags?|dienstags?|mittwochs?|donnerstags?|freitags?|samstags?|sonnabends?|sonntags?|"
                      r"januar|jänner|februar|märz|april|juni|juli|august|september|oktober|november|dezember)\b|\bMai\b")
_ZIFFERN = re.compile(r"\d(?:[\d.,:/’'\u00a0\u202f ]*\d)?")
_LISTE = re.compile(r"(?m)^(\s*)\d{1,2}[.)]\s+")
_AUFRUF = re.compile(r"<\s*/?\s*(?:tool|function|parameter|think)|^\s*\{\s*\"|```\s*(?:json|xml)", re.I)
_RECHNUNG = re.compile(r"\{+[^{}\n]*(?:\}+|$)")


def verdeckt(text: str) -> str:
    """Der bisherige Text des Modells, wie er gezeigt werden darf: ohne Werkzeugaufrufe, ohne Zahlen, ohne ein halbes letztes Wort. Leer, solange noch nichts Lesbares da ist."""
    if (m := _AUFRUF.search(text)):
        text = text[: m.start()]
    if "<" in text[-12:]:  # hier kann gerade ein Aufruf beginnen
        text = text[: text.rindex("<")]
    text = _RECHNUNG.sub(BALKEN, text)
    text = text[: m.end()] if (m := re.search(r"(?s).*[\s.,;:!?)“\"]", text)) else ""
    text = _WOERTER.sub(BALKEN, _ZIFFERN.sub(BALKEN, _LISTE.sub(r"\1– ", text)))
    return re.sub(rf"{BALKEN}(?:[\s.,]*{BALKEN})+", BALKEN, text).replace("**", "").rstrip()
