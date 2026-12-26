"""Rechtlich folgenreiche Zusagen in einem Schreiben: Was einen Anspruch aufgibt, eine Haftung anerkennt, einen Vertrag beendet oder mit Schritten droht, muss die Person verlangt haben (Schritt 1.4).

Anlass: „Die offenen 1.890 Euro lassen wir jetzt einmal ruhen“ wurde im Brief zu „werden wir nicht einfordern“ (Aufgabe v24-1, mehrere Läufe). Jede Klasse hat zwei Muster: was im Text die Folge auslöst, und welche Wörter der Anfrage
oder der Unterlagen sie decken. Das zweite ist absichtlich weit: Im Zweifel gilt die Zusage als verlangt."""

from __future__ import annotations

import re
from types import SimpleNamespace
from dataclasses import dataclass


@dataclass(frozen=True)
class Folge:
    name: str
    im_text: re.Pattern
    verlangt: re.Pattern
    hinweis: str


_KLASSEN = (
    Folge("Verzicht auf eine Forderung",
          re.compile(r"(?i)\bverzichten\s+(?:wir|ich)\b|\b(?:wir|ich)\s+verzichten?\b|\bverzichten\b[^.?!\n]{0,40}\b(?:forderung|betrag|rechnung|zahlung|bezahlung|begleichung)|\b(?:forderung|betrag|rechnung|euro|€|franken|chf)\b[^.?!\n]{0,60}\b(?:erlassen|nicht\s+(?:mehr\s+)?(?:ein(?:zu)?fordern|einfordern|geltend|verlangen|in\s+rechnung)|hinfällig|gegenstandslos|ausgebucht|gestrichen|erledigt)\b|"
                     r"\b(?:müssen\s+sie|sie\s+müssen)\b[^.?!\n]{0,50}\bnicht\s+(?:mehr\s+)?(?:be)?zahlen\b|\b(?:brauchen\s+sie|sie\s+brauchen)\b[^.?!\n]{0,50}\bnicht\s+(?:mehr\s+)?zu\s+(?:be)?zahlen\b"),
          re.compile(r"(?i)verzicht|erlass|erlaß|schenk|nicht\s+(?:mehr\s+)?(?:zu\s+)?(?:be)?(?:zahl|einforder|verlang|berechn|verrechn)|streich|gestrichen|storn|ausbuch|ausgebucht|gutschr|gutgeschrieben|hinfällig|gegenstandslos|erledigt|kulanz|gratis|kostenlos|geschenkt|bezahlt|beglichen|vergiss|vergessen\s+wir"),
          "Ruhen lassen, stunden oder später zahlen ist kein Verzicht: Schreib, dass die Forderung vorerst ruht, und lass sie bestehen."),
    Folge("Anerkenntnis einer Haftung oder Kostenübernahme",
          re.compile(r"(?i)\b(?:übernehmen\s+(?:wir|ich)|(?:wir|ich)\s+übernehmen?)\b[^.?!\n]{0,50}\b(?:haftung|volle\s+verantwortung|kosten|schaden)\b|\b(?:erkennen\s+(?:wir|ich)|(?:wir|ich)\s+erkennen?)\b[^.?!\n]{0,60}\ban\b(?!\s+(?:dem|der|den|ihre[nmr]?)\b)|\bhaften\s+wir\b|\bwir\s+haften\b|"
                     r"\b(?:ersetzen|erstatten)\s+(?:wir|ich)\b|\b(?:wir|ich)\s+(?:ersetzen?|erstatten?)\b"),
          re.compile(r"(?i)haft|kosten|verantwort|anerkenn|erkennen|schaden|ersetz|ersatz|erstatt|übernehm|übernimm|zurückzahl|rückzahl|zurücküberweis|gutschr|gutgeschrieben|vergüt"),
          "Eine Haftung oder Kostenübernahme hat niemand verlangt: Schreib ohne Zusage."),
    Folge("Kündigung oder Rücktritt",
          re.compile(r"(?i)\b(?:hiermit\s+kündigen|kündigen\s+(?:wir|ich)\s+(?:hiermit|den|unser\w*|das|fristlos|fristgerecht|ordentlich|außerordentlich)|(?:wir|ich)\s+kündigen?\s+(?:hiermit|den\s+vertrag|das\s+\w*verhältnis|fristlos|fristgerecht))|\b(?:wir|ich)\s+treten?\b[^.?!\n]{0,50}\bzurück\b|\btreten\s+wir\b[^.?!\n]{0,50}\bzurück\b"),
          re.compile(r"(?i)kündig|kuendig|rücktritt|zurücktret|beend|auflös|raus\s+aus|loswerden|aussteigen|trennen"),
          "Eine Kündigung oder einen Rücktritt hat niemand verlangt."),
    Folge("Androhung rechtlicher Schritte",
          re.compile(r"(?i)\brechtliche\w*\s+schritt|\bgerichtlich|\binkasso|\bmahnbescheid|\bzahlungsbefehl|\bbetreibung\s+ein|\brechtsanwalt|\banwaltlich|\bstrafanzeige|\bklage\s+(?:einreichen|erheben)"),
          re.compile(r"(?i)recht|gericht|inkasso|mahnbescheid|zahlungsbefehl|betreib|anwalt|anwält|anzeige|klag|letzte\s+mahnung|3\.\s*mahnung|dritte\s+mahnung|schärfer|streng|deutlich|ernst"),
          "Rechtliche Schritte hat niemand verlangt: Bleib bei der Erinnerung."),
)
_VERNEINT = re.compile(r"(?i)\b(?:kein\w*|weder|ohne|nicht\s+(?:verzichten|kündigen|haften|übernehmen|erstatten|anerkennen))\b|\b(?:wenn|falls|sollte\w*|sofern)\b[^.?!\n]*$")


def beanstande(text: str, lauf) -> list[str]:
    from . import entwurf

    if not entwurf.ist_brief(text, lauf.anfrage):
        return []
    quelle = f"{lauf.kontext}\n{lauf.anfrage}\n{getattr(lauf, 'menschlich', '') or ''}\n{lauf.daten or ''}"
    funde = []
    for k in _KLASSEN:
        if k.verlangt.search(quelle):
            continue
        for m in k.im_text.finditer(text):
            satz = text[max(text.rfind(z, 0, m.start()) for z in ".?!\n") + 1:m.end()]
            if not _VERNEINT.search(satz):
                funde.append(f"„{' '.join(m[0].split())[:90]}“ ist rechtlich folgenreich ({k.name}) und steht nicht im Auftrag. {k.hinweis}")
                break
    return funde


def hinweise(text: str, frage: str, auswahl: str, daten: str = "") -> list[str]:
    """Dieselben Funde als Satz an die Person. Seit 26.12.2026 gehen sie nicht mehr als Anweisung an das Modell: „Schreib, dass die Forderung vorerst ruht“ machte aus einem richtigen Entwurf einen schweren Fehler."""
    lauf = SimpleNamespace(anfrage=f"{frage}\n{auswahl}", kontext="", menschlich="", daten=daten)
    return [f"Bitte prüfen: {f.split('. ')[0].replace(' und steht nicht im Auftrag', ' und steht so nicht in Ihrer Vorgabe')}." for f in beanstande(text, lauf)]


# ---------------------------------------------------------------- Zeugnissprache
_NOTEN = ("sehr gut", "gut", "befriedigend", "ausreichend", "mangelhaft", "mangelhaft bis ungenügend")
_FORMELN = (  # vom Genaueren zum Allgemeineren; die erste, die passt, gilt
    (re.compile(r"(?i)\bbemüht\b|\b(?:war\s+)?(?:stets\s+)?bestrebt\b|\bnach\s+(?:besten\s+)?kräften\b"), 5),
    (re.compile(r"(?i)\bim\s+(?:großen\s+und\s+ganzen|wesentlichen|allgemeinen)\b[^.\n]{0,60}\bzufriedenheit"), 4),
    (re.compile(r"(?i)\b(?:stets|immer|jederzeit)\b[^.\n]{0,40}\bvollsten\s+zufriedenheit|\bvollsten\s+zufriedenheit\b[^.\n]{0,30}\b(?:stets|immer)\b"), 0),
    (re.compile(r"(?i)\b(?:stets|immer|jederzeit)\b[^.\n]{0,40}\bvollen\s+zufriedenheit|\bvollsten\s+zufriedenheit"), 1),
    (re.compile(r"(?i)\bvollen\s+zufriedenheit|\b(?:stets|immer|jederzeit)\b[^.\n]{0,40}\bzu\s+unserer\s+zufriedenheit"), 2),
    (re.compile(r"(?i)\bzu\s+unserer\s+zufriedenheit"), 3),
)
_ZEUGNIS = re.compile(r"(?i)\b(?:arbeits|dienst|zwischen|ausbildungs|praktikums)?zeugnis\b")
_LOB = re.compile(r"(?i)\b(?:sehr\s+)?(?:positiv\w*|gutes?\s+(?:zeugnis|zeichen|beurteilung|bewertung)|gute\s+(?:beurteilung|bewertung|leistung\w*)|überzeugend\w*|empfehlenswert)\b|\bzeugnis\s+ist\s+(?:sehr\s+)?gut\b")
_STARKES_LOB = re.compile(r"(?i)\bsehr\s+(?:gut\w*|positiv\w*)|\bdurchweg\s+(?:positiv|gut)|\bohne\s+bedenken|\bhervorragend|\bausgezeichnet")
_TADEL = re.compile(r"(?i)\bmangelhaft|\bungenügend|\bschlecht|\bschwach|\bnegativ|\bnote\s+[4-6]|\bunterdurchschnitt|\bnicht\s+(?:gut|positiv|überzeug)|\bkein\w*\s+(?:gut|positiv|lob)|\bkritisch|\bbedenklich|\bvorsicht|\bnur\s+bemüht|\bausreichend")


def zeugnisnote(text: str, frage: str = "") -> tuple[str, int] | None:
    """(Formel, Notenstufe 0 bis 5) der Leistungsbeurteilung eines Arbeitszeugnisses; None, wenn der Text keins ist oder keine der festen Formeln enthält."""
    if not _ZEUGNIS.search(f"{text}\n{frage}") and not re.search(r"(?i)\bverlässt\s+uns|\barbeitsverhältnis\s+endet|\bin\s+unserem\s+(?:hause?|betrieb|unternehmen)\b[^.]{0,40}\b(?:tätig|beschäftigt)", text):
        return None
    glatt = re.sub(r"\s+", " ", text)
    for rx, stufe in _FORMELN:
        if m := rx.search(glatt):
            a, e = glatt.rfind(". ", 0, m.start()) + 1, glatt.find(".", m.end())
            return glatt[a:e if e > 0 else None].strip()[:160], stufe
    return None


def zeugniszeilen(text: str, frage: str = "") -> list[str]:
    """Was die festen Formeln der Zeugnissprache bedeuten, als Zeile des Programms: Das Modell hielt „hat sich stets bemüht“ für ein Lob (Aufgabe v12-1)."""
    if (note := zeugnisnote(text, frage)) is None:
        return []
    zeilen = [f"Vom Programm geprüft: Zeugnissprache: „{note[0]}“ entspricht der Note {_NOTEN[note[1]]}." + (" „Bemüht“ heißt: angestrengt, aber ohne den erwarteten Erfolg. Das ist kein Lob." if note[1] == 5 else "")]
    if len(text) > 300 and re.search(r"(?i)\bendet|\bverlässt|\bscheidet|\bbeendet", text) and not re.search(r"(?i)\bbedauern|\bdanken|\bdank\b|\bwünschen", text):
        zeilen.append("Vom Programm geprüft: Die übliche Schlussformel (Dank, Bedauern, gute Wünsche) fehlt in diesem Zeugnis; auch das gilt als Zeichen.")
    return zeilen


def zeugnis_verkehrt(text: str, lauf) -> list[str]:
    """Die Antwort lobt, wo die Formel des Zeugnisses eine schlechte Note ist."""
    note = zeugnisnote(f"{lauf.daten or ''}\n{lauf.anfrage}")
    if note is None:
        return []
    if (m := re.search(r"(?i)\bnote\s*:?\s*\W{0,2}([1-6])\b", text)) and abs(int(m[1]) - 1 - min(note[1], 5)) >= 1 and note[1] < 4 and not re.search(rf"\b{note[1] + 1}\b", text):
        return [f"„{note[0]}“ entspricht in der Zeugnissprache der Note {_NOTEN[note[1]]} ({note[1] + 1}), nicht {m[1]}"]
    if note[1] < 3 or not (_LOB if note[1] >= 4 else _STARKES_LOB).search(text) or _TADEL.search(text):
        return []
    return [f"In der Zeugnissprache entspricht „{note[0]}“ der Note {_NOTEN[note[1]]}. Die Antwort nennt das gut: Sag, dass die Beurteilung schlecht ist"]
