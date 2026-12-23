"""Rechnungen im Text des Modells in die Schreibweise bringen, die der Kern auswertet.

Das 9B soll `{=480*1,19}` schreiben und schreibt oft `{=rechne(brutto, 480*1,19)}`, `{=prozent(aufschlag, 310, 19, brutto)}` oder nur `{=brutto}`, obwohl das Programm die Zahl schon ausgerechnet hat. Der Kern verwarf solche Antworten nach zwei
Korrekturrunden (Mitschnitt 23.12.2026: 29 von 78 Rechnungen im Text; Aufgabe v8a). Umgeschrieben wird nur die Form. Ob die Zahlen aus der Anfrage stammen, prüft danach der Kern wie bei jeder anderen Rechnung."""

from __future__ import annotations

import re

_INLINE = re.compile(r"\{=\s*([^{}]+?)\s*\}")
_NAME = r"[A-Za-zÄÖÜäöüß_]\w*"
_ERGEBNIS = re.compile(rf"(?m)^\W*(?:rechne:\s*|prozent:\s*)?({_NAME})\s*=[^=\n]*(?:=[^=\n]*)?=\s*(-?\d[\d.]*(?:,\d+)?)\b")


def _ausdruck(roh: str, werte: dict[str, str]) -> str:
    t = roh.strip()
    if m := re.fullmatch(rf"({_NAME})\s*[:=]\s*(.+)", t):  # „brutto: 480*1,19“
        t = m[2].strip()
    if m := re.fullmatch(rf"rechne\(\s*(?:{_NAME}\s*,\s+)?(.+)\)", t, re.I):
        t = m[1].strip()
    if m := re.fullmatch(r"prozent\(\s*(aufschlag|abzug|anteil)\s*,\s+([\d.,]+)\s*,\s+([\d.,]+)\s*(?:,\s*\w+\s*)?\)", t, re.I):
        art, grund, satz = m[1].lower(), m[2], m[3]
        return f"{grund}*{satz}/100" if art == "anteil" else f"{grund}*(1{'+' if art == 'aufschlag' else '-'}{satz}/100)"
    if re.fullmatch(_NAME, t):
        return werte.get(t.lower(), roh)
    return t


def normalisiere(text: str, nachrichten: list[dict]) -> str:
    """Der Text mit auswertbaren Rechnungen; ohne `{=` unverändert. Ein bloßer Name wird zu dem Wert, den ein Werkzeug in diesem Gespräch unter dem Namen gerechnet hat."""
    if "{=" not in (text or ""):
        return text
    werte = {m[1].lower(): m[2] for n in nachrichten if n.get("role") != "system" for m in _ERGEBNIS.finditer(str(n.get("content") or ""))}
    return _INLINE.sub(lambda m: "{=" + _ausdruck(m[1], werte) + "}", text)
