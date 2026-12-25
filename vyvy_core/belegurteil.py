"""Über Belege urteilt das Modell nicht (Eigentümer 25.12.2026): Gefragt, ob etwas stimmt, sagt Vyvy nur, was das Programm selbst nachgerechnet oder gefunden hat, nie „korrekt“.

Anlass: „Ja, die Rechnung ist korrekt“ zu „10 Std. × 90 = 800“, obwohl das Programm die Abweichung gefunden hatte. Dazu fällt das interne Etikett „(wissen)“ aus dem sichtbaren Text. Kein Modellaufruf, keine Fallnummer."""

from __future__ import annotations

import re

#: gefragt ist, OB etwas stimmt. „richtig“, „passt“ und „ok“ allein genügen nicht: „der richtige Ansprechpartner“, „ok, und bis wann?“
_URTEIL_VERLANGT = re.compile(
    r"(?i)\b(?:stimmt|stimmen|prüf\w*|check\w*|kontrollier\w*|nach(?:ge)?rechn\w*|nachzähl\w*|abweich\w*|unstimmig\w*|übereinstimm\w*|abgleich\w*)\b|\b(?:rechen|tipp|)fehler\w*\b|\brechne?\b[^.?!]{0,60}\bnach\b|"
    r"\b(?:ist|sind|alles)\b[^.?!]{0,60}\b(?:korrekt|richtig|in\s+ordnung|ok(?:ay)?)\b(?!\s+[A-ZÄÖÜ])|\brichtig\s+(?:gerechnet|berechnet|ausgewiesen|addiert)\b|\b(?:korrekt|richtig|in\s+ordnung|okay)\s*\?|"
    r"(?<!wann )\bpass(?:t|en)\s+(?:das|die|der|alles|unsere?|beide)\b|\bpass(?:t|en)\b[^.?!]{0,60}\b(?:zusammen|zu(?:r|m)?\s+(?:bestellung|angebot|lieferschein|rechnung|preisliste|auftrag\w*))\b|\bhaut\s+(?:das\s+)?hin\b|\bzu\s+(?:viel|wenig|hoch|teuer)\b")
_NEBENSATZ = re.compile(r"(?i)\b(?:wenn|falls|sofern|sollte\w*)\b[^,.?!]*")  # „… wenn es nicht passt?“ fragt nicht, ob etwas stimmt (25.12.2026, e03-2)
_BELEGWORT = re.compile(r"(?i)\b(?:rechnung|gutschrift|lieferschein|angebot|offerte|bestellung|auftragsbestätigung|kostenvoranschlag|quittung|kassenbon|mahnung)\w*")
_MENGE = re.compile(r"\d+(?:[.,]\d{2})\b|\d+\s*(?:€|euro|eur|chf|franken|stk|stück|std)\b|(?:€|eur|chf)\s*\d", re.I)
_ETIKETT = re.compile(r"[ \t]*\(wissen\)")
_URTEILSWORT = re.compile(r"(?i)\b(?:korrekt\w*|fehlerfrei\w*|einwandfrei\w*|rechnerisch\s+(?:richtig|passend)|(?:ist|sind|alles)\s+(?:richtig|in\s+ordnung)|richtig\s+(?:berechnet|gerechnet|ausgewiesen)|(?:das|die\s+rechnung|die\s+summen?|alles)\s+(?:stimmt|stimmen|passt|passen))\b|^\W*(?:ja[,.]?\s+)?(?:das\s+)?(?:stimmt|passt)\b")
_SATZ = re.compile(r"(?<=[.!?])[ \t]+|\n")
HOECHSTENS = 8
KOPF = "Ob ein Beleg stimmt, beurteilt Vyvy nicht."
SCHLUSS = "Nicht geprüft ist alles, was hier nicht steht. Bitte sehen Sie am Beleg nach."


def ist_beleg(text: str) -> bool:
    """Eine Rechnung, ein Lieferschein, ein Angebot: das Wort am Anfang und Zahlen darin. Ein Vertrag, der irgendwo eine Abrechnung erwähnt, ist keiner."""
    return bool(_BELEGWORT.search(text[:400]) and _MENGE.search(text))


def urteil_verlangt(frage: str) -> bool:
    return bool(_URTEIL_VERLANGT.search(_NEBENSATZ.sub(" ", frage.split("\n\n„")[0])))


def ohne_etikett(text: str) -> str:
    return _ETIKETT.sub("", text)


def ohne_urteil(text: str) -> str:
    """Sätze, die einen Beleg für richtig erklären, fallen weg; der Rest bleibt, wie er ist."""
    zeilen = []
    for zeile in text.split("\n"):
        saetze = [s for s in re.split(r"(?<=[.!?])[ \t]+", zeile) if not _URTEILSWORT.search(s)]
        if saetze or not zeile.strip():
            zeilen.append(" ".join(saetze))
    return "\n".join(zeilen).strip()


def neutral(zeile: str) -> str:
    """Ein Befund des Programms ohne Urteilswort: „…, stimmt: 2 Rechnungen“ wird zur Aufzählung des Nachgerechneten."""
    zeile = re.sub(r",\s*stimmt\s*:", ":", zeile)
    return re.sub(r"\bstimmt\b", "geht auf", re.sub(r"\bstimmen\b", "gehen auf", zeile))


def programmsatz(befunde: list[dict], karten: list[tuple[str, dict]], hinweise: list[str] | None = None, offen: str = "", gerechnet: list[str] | None = None) -> str:
    """Die Antwort an Stelle eines Urteils: was auffiel, dann was nachgerechnet ist. `befunde`: {"text", "urteil"} der Nachrechnung; `karten`: (Dateiname, Faktenkarte); `hinweise` und `offen`: was die Prüfung im Hintergrund nennt; `gerechnet`: die übrigen Rechenzeilen des Zuges."""
    auf = [*(b["text"] for b in befunde if b["urteil"] != "stimmt"), *(hinweise or [])]
    gut = [b["text"] for b in befunde if b["urteil"] == "stimmt"]
    for name, k in karten:
        for p in k.get("pruefungen") or []:
            (gut if p["ok"] else auf).append(f"„{name}“: {p['text']}")
    schon = {*auf, *(b["text"] for b in befunde), offen.removeprefix("Vom Programm geprüft: ")}
    gut += [z for z in gerechnet or [] if z not in schon]
    liste = lambda x: [f"- {neutral(t)}" for t in list(dict.fromkeys(x))[:HOECHSTENS]]  # noqa: E731
    teile = [KOPF]
    if auf:
        teile.append("\n".join(["Dem Programm ist aufgefallen:", *liste(auf)]))
    if gut:
        teile.append("\n".join(["Selbst nachgerechnet hat es:", *liste(gut)]))
    if not auf and not gut:
        teile.append("Das Programm konnte hier nichts selbst nachrechnen.")
    if offen:
        teile.append(offen.removeprefix("Vom Programm geprüft: "))
    teile.append(SCHLUSS)
    return "\n\n".join(teile)
