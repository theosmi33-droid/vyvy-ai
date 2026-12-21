"""Weg N im Dienst: der Verlauf der Werkzeugschritte in der Form, die das Modell selbst erzeugt.

Der Kern führt seine Schritte als JSON-Text: Er legt den Aufruf des Modells als Text einer Assistentennachricht ab (`{"aktion": …, "args": […]}`) und das Ergebnis als Nutzernachricht mit dem Satz
„Beantwortet das schon die Frage? Dann aktion antwort; …“. Im nativen Weg sieht das Modell damit im zweiten Schritt einen eigenen Zug als Klartext-JSON und einen Auftrag, im JSON-Format zu antworten:
Der 9B setzte den Aufruf dann als Text fort statt ihn nativ zu machen oder in Worten zu antworten (Browserlauf 21.12.2026, Scan-PDF-Frage: der Antworttext war fünfmal der Werkzeugaufruf).
Diese Umsetzung gibt dem Modell seinen eigenen Zug als echten Funktionsaufruf zurück und das Ergebnis als Werkzeugnachricht; der Kern (eingefroren) bleibt unverändert."""

from __future__ import annotations

import json

# Der Satz, mit dem der Kern jede Beobachtung beschließt (vyvy_core/kern.py, Schleife); ein Test hält ihn mit dem Kern zusammen.
KERN_SCHLUSS = "\nBeantwortet das schon die Frage? Dann aktion antwort; sonst ein weiteres Werkzeug, oder antworte mit dem, was belegt ist, und nenne, was fehlt."
NATIV_SCHLUSS = "Beantwortet das schon die Frage? Dann antworte jetzt in Worten. Sonst rufe ein weiteres Werkzeug auf, oder antworte mit dem, was belegt ist, und nenne, was fehlt."
_ERGEBNIS = ("Ergebnis von ", "Fehler bei ")


def parameter_der(werkzeuge: list[dict] | None) -> dict[str, list[str]]:
    """Name des Werkzeugs → Namen seiner Parameter in der Reihenfolge, in der der Kern die Werte als `args` ablegt."""
    return {w["function"]["name"]: list(w["function"]["parameters"]["properties"]) for w in werkzeuge or []}


def _aufruf(inhalt: str) -> tuple[str, list] | None:
    """Der Text einer Assistentennachricht als genau ein Werkzeugaufruf des Kerns; sonst None."""
    try:
        doc = json.loads(inhalt)
    except ValueError:
        return None
    if not isinstance(doc, dict) or not isinstance(doc.get("aktion"), str) or doc["aktion"] == "antwort" or doc.get("weitere") or not isinstance(doc.get("args", []), list):
        return None
    return doc["aktion"], doc.get("args", [])


def nativ_nachrichten(nachrichten: list[dict], parameter: dict[str, list[str]]) -> list[dict]:
    """Ersetzt jedes Paar „Assistent: Aufruf als JSON-Text“ + „Nutzer: Ergebnis von …“ durch einen Funktionsaufruf und eine Werkzeugnachricht. Alles andere bleibt, wie es ist (mehrere Aufrufe in einem Schritt,
    unbekannte Werkzeuge, Antworten): im Zweifel die Form des Kerns."""
    aus: list[dict] = []
    i = 0
    while i < len(nachrichten):
        m = nachrichten[i]
        folge = nachrichten[i + 1] if i + 1 < len(nachrichten) else None
        aufruf = _aufruf(m["content"]) if m.get("role") == "assistant" and isinstance(m.get("content"), str) else None
        if aufruf and aufruf[0] in parameter and folge and folge.get("role") == "user" and isinstance(folge.get("content"), str) and folge["content"].startswith(_ERGEBNIS) and len(aufruf[1]) == len(parameter[aufruf[0]]):
            kennung = f"aufruf_{len(aus)}"
            namen = parameter[aufruf[0]]
            aus.append({"role": "assistant", "content": "", "tool_calls": [{"id": kennung, "type": "function", "function": {"name": aufruf[0], "arguments": json.dumps(dict(zip(namen, [str(v) for v in aufruf[1]])), ensure_ascii=False)}}]})
            ergebnis = folge["content"].removesuffix(KERN_SCHLUSS)
            aus.append({"role": "tool", "tool_call_id": kennung, "content": ergebnis})
            if ergebnis != folge["content"]:
                aus.append({"role": "user", "content": NATIV_SCHLUSS})
            i += 2
            continue
        aus.append(m)
        i += 1
    return aus
