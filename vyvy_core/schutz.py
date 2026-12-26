"""Drei Schutzschichten für Auskünfte aus Dateien (Eigentümer 26.12.2026): Beleg-Sperre, Auslassungs- und Bedingungs-Check, Pflicht-Warnhinweis.

Anlass ist eine Fehlerklasse, kein Einzelfall: Antworten aus Dateien wirkten sicher, obwohl die Datei sie nicht trug. Alles hier ist Programm, ohne Modellaufruf und ohne Kenntnis einzelner Aufgaben. Geprüft wird,
was sich prüfen lässt (Zahlen, Daten, tragende Wörter, Bedingungswörter); reicht das nicht, steht es unter der Antwort. Richtigkeit beweist das Programm damit nicht."""

from __future__ import annotations

import re

from . import fundstelle as F
from . import verify as V

HOECHSTENS = 5  # so viele fehlende Bedingungen stehen unter einer Zusammenfassung
KOPF_BEDINGUNGEN = "Bedingungen und Ausnahmen aus der Datei, die oben fehlen (wörtlich, vom Programm bestimmt):"
WARNUNG = "Achtung, bitte selbst prüfen:"

_ZUSAMMENFASSUNG = re.compile(r"(?i)\b(?:zusammen\s*fass\w*|fass\w*\b[^.?!]{0,60}\bzusammen|zusammenfassung|kurzfassung|(?:über|ueber)blick|das\s+wichtigste|worum\s+geht\w*|worauf\s+muss|was\s+steht\b[^.?!]{0,50}\bdrin|in\s+(?:einem|zwei|drei|wenigen)\s+(?:satz|sätzen|sätze)|"
                              r"(?:muss|müssen)\b[^.?!]{0,60}\balles\b|alles\b[^.?!]{0,30}\b(?:machen|tun|beachten|erfüllen|einhalten|erledigen|mitbringen|dabei\s?haben)|was\s+(?:ist|müssen\s+wir|muss\s+ich)\b[^.?!]{0,40}\bbeachten)\b")  # auch die Überblicksfrage: „was müssen wir laut dem Bescheid alles machen?“
_BEDINGUNG = re.compile(r"(?i)\b(?:nicht|nie|kein\w*|ohne|ausgeschlossen|ausgenommen|außer|nur|erst|untersagt|verboten|unzulässig|erlisch\w*|erloschen|widerruf\w*|vorbehaltlich|sofern|falls|soweit|wenn|spätestens|frühestens|höchstens|mindestens|entfällt|entfallen|verfällt|verfallen|freigabe\w*|freigegeben|zustimmung|genehmigung\w*|voraussetz\w*|bedingung\w*|frist\w*)\b")
_VERMUTUNG = re.compile(r"(?i)\b(?:vermutlich|wahrscheinlich|vielleicht|in der regel|normalerweise|üblicherweise|erfahrungsgemäß|möglicherweise|dürfte\w*|könnte\w*)\b")
_OHNE_AUSSAGE = re.compile(r"(?i)^\W*(?:ja|nein)\b[^.!]{0,70}\bbeantwortet\b|^\W*(?:die\s+)?(?:fundstelle|genaue stelle|quelle)\b|[:?]\s*$|nicht geprüft|^\W*(?:bitte|was in eckigen klammern)\b|"  # Überschrift, Rückfrage, Hinweise des Programms
                           r"^\W*(?:diese\w*\s+(?:information\w*|angaben?)|die\s+(?:information\w*|angaben?|entsprechende\s+stelle)|dies\s+steht|das\s+steht)\b.*\b(?:datei|seite|zeile|blatt|spalte|absatz)\b")  # wo es steht, bestimmt das Programm (fundstelle.py)
_VERNEINT = re.compile(F._VERNEINT.pattern + r"|\b(?:nicht|nichts|kein\w*)\b[^.!?\n]{0,80}\b(?:vermerkt|erfasst|bekannt|hervor|entnehmen|erkennbar)|\bkeine?\s+(?:angabe|information|regelung|hinweis)\w*|"
                       r"\bfehl(?:t|en)\b[^.!?\n]{0,60}\b(?:angabe|information|hinweis|vermerk|regelung|eintrag)\w*|\b(?:angabe|information|hinweis|vermerk|regelung|eintrag)\w*\b[^.!?\n]{0,80}\bfehl(?:t|en)\b|" + V._ENTHALTUNG.pattern.removeprefix("(?i)"))
# Satzgrenzen, vorsichtig: nie nach „15.“, „z.“, „Nr.“ – sonst bleibt vom Datum die Hälfte stehen (Gegencheck 26.12.2026)
_SATZGRENZE = re.compile(r"(?<=[.!?])(?<!\b\d\.)(?<!\b\d\d\.)(?<!\b\w\.)(?<!Nr\.)(?<!ca\.)(?<!bzw\.)(?<!Str\.)(?<!inkl\.)(?<!zzgl\.)(?<!exkl\.)(?<!Abs\.)(?<!gem\.)(?<!ggf\.)(?<!vgl\.)(?<!evtl\.)(?<!Dr\.)(?<!lt\.)\s+(?=[A-ZÄÖÜ\d„\"(])|\n+")
_FUELLWOERTER = re.compile(r"(?i)\b(?:dokument\w*|datei\w*|frage\w*|antwort\w*|angabe\w*|stelle\w*|information\w*|inhalt\w*|programm\w*)\b")


_HILFSVERBEN = frozenset(V._kernwoerter("darf dürfen muss müssen soll sollen kann können wird werden wurde sein sind haben hat"))


def _saetze(text: str) -> list[str]:
    return [s for s in (re.sub(r"^[\s\-–•*|#>]+|\*\*", "", x).strip() for x in _SATZGRENZE.split(text)) if s]


def _behauptet(satz: str) -> bool:
    """Ein Satz, der etwas über die Sache sagt: nicht die Überschrift, die Rückfrage oder das „Ja, das beantwortet die Frage“."""
    ohne = _FUELLWOERTER.sub(" ", satz)
    return not _OHNE_AUSSAGE.search(satz) and bool(V._angaben(satz) or V._kernwoerter(ohne, nur_nomen=True))


def _belegt(satz: str, quelle: str) -> bool:
    return not _VERMUTUNG.search(satz) and V.gestuetzt(_FUELLWOERTER.sub(" ", satz), quelle)


def _erfunden(satz: str, quelle: str) -> bool:
    """Was nachweislich nicht aus der Datei kommt: eine Zahl oder ein Datum, die dort nicht stehen, eine Vermutung, oder ein Satz, von dessen tragenden Wörtern dort keines steht. Eine Ableitung („eine Stimme dagegen“ aus „4 zu 1“)
    kann ein Wortvergleich nicht beurteilen: Sie bleibt stehen und bekommt den Hinweis (Gegencheck 26.12.2026: die strengere Streichung nahm richtige Antworten weg)."""
    if _VERMUTUNG.search(satz) or not V.unsupported(satz, quelle)["ok"]:
        return True
    worte = V._kernwoerter(_FUELLWOERTER.sub(" ", satz))
    return bool(worte) and not worte & V._kernwoerter(quelle)


def _ohne_fund(antwort: str) -> bool:
    """Beginnt die Antwort damit, dass etwas nicht in der Datei steht? Eine Verneinung weiter hinten in einer langen Antwort macht sie nicht zu einer solchen."""
    return any(_VERNEINT.search(s) for s in _saetze(antwort)[:2])


def sperre(antwort: str, quelle: str, frage: str = "") -> tuple[str, int]:
    """Schicht 1: Sagt die Antwort, etwas stehe nicht in der Datei, entfällt daneben jede Zutat, die nachweislich nicht aus der Quelle kommt. Sonst wird nichts gestrichen, und nie aus einer Zusammenfassung:
    Dort wäre jeder gestrichene Punkt eine neue Auslassung. Zurück: der Text und wie viele Sätze entfielen."""
    if _ZUSAMMENFASSUNG.search(frage) or not _ohne_fund(antwort):
        return antwort, 0
    zeilen, weg = [], 0
    for zeile in antwort.split("\n"):
        teile = _SATZGRENZE.split(zeile)
        bleibt = [s for s in teile if not _behauptet(s) or _VERNEINT.search(s) or not _erfunden(s, quelle)]
        weg += len(teile) - len(bleibt)
        if bleibt or not zeile.strip():
            zeilen.append(" ".join(bleibt))
    return ("\n".join(zeilen).strip(), weg) if weg else (antwort, 0)


def _laeuft_weiter(davor: str, danach: str) -> bool:
    """Ist `danach` die Fortsetzung eines umbrochenen Satzes? Eine volle Zeile ohne Satzzeichen läuft weiter („Musik im“ / „Freien …“), Tabellenzeilen, Aufzählungspunkte und gesetzte Kopfzeilen nicht."""
    if davor.endswith((".", "!", "?", ":")) or "|" in davor or re.search(r"\s{3,}", davor + "\n" + danach) or re.match(r"(?:[-•*]|\d+[.)])\s", danach):
        return False
    return danach[:1].islower() or len(davor) >= 60


def _quellsaetze(texte: dict[str, str]) -> list[str]:
    """Die Sätze der gelesenen Dateien, ohne das, was nie zitiert werden darf (verborgen, an ein KI-Programm gerichtet: fundstelle._zeilen). Ein über den Zeilenumbruch laufender Satz wird zusammengesetzt."""
    aus: list[str] = []
    for datei, text in texte.items():
        absatz: list[str] = []
        seite = None
        for z in F._zeilen({datei: text}):
            t = z["text"].strip()
            if absatz and not (z["ort"].get("seite") == seite and _laeuft_weiter(absatz[-1], t)):
                aus += _SATZGRENZE.split(" ".join(absatz))
                absatz = []
            absatz.append(t)
            seite = z["ort"].get("seite")
        if absatz:
            aus += _SATZGRENZE.split(" ".join(absatz))
    return [s.strip() for s in aus if s.strip()]


def _genannt(satz: str, saetze: list[str]) -> bool:
    """Kommt die Einschränkung in einem dieser Sätze vor: mit denselben Zahlen und Daten, oder mit der Hälfte ihrer tragenden Wörter (Wortanfang zählt: „Gastgarten“ und „Gastgartens“)."""
    worte = V._kernwoerter(satz) - _HILFSVERBEN
    for s in saetze:
        if V._angaben(satz) and not any(V.unsupported(satz, s)[k] for k in ("numbers", "dates")):
            return True
        andere = V._kernwoerter(s)
        if 2 * sum(any(w == a or len(w) >= 6 and len(a) >= 6 and w[:6] == a[:6] for a in andere) for w in worte) >= len(worte):
            return True
    return False


def fehlende_bedingungen(frage: str, antwort: str, texte: dict[str, str]) -> list[str]:
    """Schicht 2: bei einer Zusammenfassung die Sätze der Datei mit Ausschluss, Frist, Bedingung oder Freigabe, die in keinem Satz der Antwort vorkommen. Vorkommen heißt: die Hälfte der tragenden Wörter in einem Satz,
    der selbst eine Einschränkung nennt. Wer das Thema nennt und das „nicht“ weglässt, hat die Bedingung nicht genannt."""
    if not _ZUSAMMENFASSUNG.search(frage):
        return []
    einschraenkend = [s for s in _saetze(antwort) if _BEDINGUNG.search(s)]
    return list(dict.fromkeys(s for s in _quellsaetze(texte) if _BEDINGUNG.search(s) and len(V._kernwoerter(s) - _HILFSVERBEN) >= 2 and not _genannt(s, einschraenkend)))


def warnung(frage: str, antwort: str, texte: dict[str, str], quelle: str, entfallen: int = 0) -> str:
    """Schicht 3: der Satz unter der Antwort, sobald Belegdeckung oder Vollständigkeit nicht eindeutig sind; leer, wenn jede Aussage getragen ist und nichts fehlen kann."""
    gruende = []
    if not texte:
        gruende.append("Für diese Antwort wurde keine Datei neu gelesen.")
    if any("[gekürzt]" in t for t in texte.values()):
        gruende.append("Die Datei war zu lang und wurde nur zum Teil gelesen.")
    if entfallen:
        gruende.append(f"{entfallen} {'Satz' if entfallen == 1 else 'Sätze'} ohne Beleg in der Datei habe ich entfernt.")
    offen = sum(1 for s in _saetze(antwort) if _behauptet(s) and not _VERNEINT.search(s) and not _belegt(s, quelle))
    if offen and texte:
        gruende.append(f"{offen} {'Aussage' if offen == 1 else 'Aussagen'} ließ{'' if offen == 1 else 'en'} sich in der Datei nicht belegen.")
    if _ZUSAMMENFASSUNG.search(frage):
        gruende.append("Eine Zusammenfassung kann Wichtiges auslassen.")
    if _ohne_fund(antwort):
        gesucht = V._kernwoerter(_FUELLWOERTER.sub(" ", frage))
        if any(len(gesucht & V._kernwoerter(s)) >= 2 for s in _quellsaetze(texte)):
            gruende.append("Ob es wirklich nicht in der Datei steht, ist nicht sicher: Sie enthält Stellen zum selben Thema.")
    return f"{WARNUNG} {' '.join(gruende)}" if gruende else ""


def anhang(frage: str, antwort: str, texte: dict[str, str], quelle: str, entfallen: int = 0) -> str:
    """Was unter die fertige Antwort gehört: die fehlenden Bedingungen und der Warnhinweis."""
    teile = []
    if fehlt := fehlende_bedingungen(frage, antwort, texte):
        kurz = [f"- „{s if len(s) <= F.AUSZUG else s[:F.AUSZUG].rsplit(' ', 1)[0] + ' …'}“" for s in fehlt[:HOECHSTENS]]
        rest = [f"- und {len(fehlt) - HOECHSTENS} weitere"] if len(fehlt) > HOECHSTENS else []
        teile.append("\n".join([KOPF_BEDINGUNGEN, *kurz, *rest]))
    if hinweis := warnung(frage, antwort, texte, quelle, entfallen):
        teile.append(hinweis)
    return "\n\n".join(teile)
