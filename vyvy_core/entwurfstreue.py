"""Die Hülle darf einen Entwurf nicht verschlechtern (Eigentümer 26.12.2026). Anlass: Von 11 Korrekturrunden an Schreiben von Gemma 4 12B halfen 2 und schadeten 5, darunter beide schweren Fehler.

Drei Dinge, ohne Modellaufruf und ohne Fallnummer: was die Person vorgegeben hat (nicht die eingegangene Nachricht), wann der erste Entwurf stehen bleibt, und ein sichtbarer Abgleich der Vorgabe mit dem Entwurf."""

from __future__ import annotations

import re
from contextvars import ContextVar

from . import antwortpruefung as P
from . import schreibpruefung as S

#: je Zug vom Dienst gesetzt: Bei diesem Modell wird ein Schreiben nicht zum Umschreiben zurückgegeben (core/model_registry.json, `erster_entwurf`)
ERSTER_ENTWURF: ContextVar[bool] = ContextVar("erster_entwurf", default=False)
#: Beanstandungen an Form, Vollständigkeit und Rolle („Ein Brief an …“); alles andere (erfundene Beträge, behauptete Ausführung, leerer Text) wird weiter korrigiert
NUR_HINWEIS = ("Anrede", "Ein Brief", "Für die Datei", "Der Text lässt Angaben", "Der Dateiname", "Das ist eine Rechnung mit Zahlen der Anfrage")

_NACHRICHT = re.compile(r"^\W{0,3}(?:sehr\s+geehrte|liebe[rs]?\b|hallo|hi\b|guten\s+(?:tag|morgen|abend)|servus|grüezi|moin|werte)|\b(?:grüße|gruß|grüsse|gruss|mfg)\b", re.I)
_ANTWORTEN = re.compile(r"(?i)\bantwort\w*|\bschreib\w*\b[^.?!\n]{0,20}\bzurück\b")


def ist_nachricht(text: str) -> bool:
    """Sieht der Text aus wie etwas, das man verschickt (Anrede oder Gruß)?"""
    return bool(_NACHRICHT.search(text))


def vorgabe(anfrage: str) -> str:
    """Was die Person selbst verlangt. Eine eingegangene Nachricht, auf die sie antwortet, ist nicht ihre Vorgabe; ein mitgegebener Stoff (Stichpunkte, Positionen) schon."""
    worte, auswahl = S._teile(anfrage)
    if auswahl and (P._ROLLENZEILE.search(anfrage) or _NACHRICHT.search(auswahl.strip()) or _ANTWORTEN.search(worte) or P._ANTWORT_VERLANGT.search(worte)):
        return worte
    return anfrage


def bleibt(anfrage: str, text: str, probleme: list[str]) -> bool:
    """Ob der erste Entwurf so stehen bleibt und die Person statt einer Umschreibung einen Hinweis bekommt."""
    schreiben = S.ist_auftrag(S._teile(anfrage)[0]) or bool(S._ANREDE.search(text))  # ein Entwurf mit Anrede ist ein Schreiben, wie auch immer es verlangt war („neujahrsgruß an …“)
    return bool(ERSTER_ENTWURF.get() and probleme and text.strip() and schreiben and all(p.startswith(NUR_HINWEIS) for p in probleme))


# ---------------------------------------------------------------- Abgleich Vorgabe gegen Entwurf
_MONATE = ("januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember")
_DATUM = re.compile(rf"(?i)\b(\d{{1,2}})\.\s?(?:(\d{{1,2}})\.(?:\d{{2,4}})?|({'|'.join(_MONATE)})\b)")
_GRENZE = re.compile(r"(?i)\b(ab|bis|vor|nach|frühestens|spätestens)(?:\s+(?:dem|zum|den|einschließlich))?(?:\s+(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag),?)?(?:\s+den)?\s*$")
_BEDINGUNG = re.compile(r"(?i)\b(?:nur\s+wenn|erst\s+wenn|wenn|falls|sofern|vorausgesetzt)\b[^.;!?\n]*")
_BEDINGT = re.compile(r"(?i)\b(?:wenn|falls|sofern|sollte\w*|vorausgesetzt|bedingung|voraussetzung|soweit|sobald|solange|andernfalls|sonst|nur\s+dann|erst\s+nach)\b")
_VORLAEUFIG = re.compile(r"(?i)\b(?:vorerst|vorläufig)\b")
_FUELL = frozenset("nicht diese dieser dieses einen einem eine können könnte würde sollen sollte bitte vorher dann auch noch schon".split())


def _tage(text: str) -> list[tuple[tuple[int, int], str, str]]:
    """(Tag und Monat, Grenzwort davor, Wortlaut)"""
    aus = []
    for m in _DATUM.finditer(text):
        monat = int(m[2]) if m[2] else _MONATE.index(m[3].lower()) + 1
        davor = _GRENZE.search(text[max(0, m.start() - 40):m.start()])
        aus.append(((int(m[1]), monat), davor[1].lower() if davor else "", (davor[0] if davor else "") + m[0]))
    return aus


def _staemme(t: str) -> set[str]:
    return {w.lower()[:5] for w in re.findall(r"[A-Za-zÄÖÜäöüß]{5,}", t) if w.lower() not in _FUELL}


def abgleich(worte: str, text: str) -> list[str]:
    """Hinweise unter einem Schreiben: eine Bedingung der Person fehlt, oder an einem Datum steht eine Einschränkung, die sie nicht gemacht hat. Ändert nichts und löst nichts aus."""
    if not S.ist_auftrag(worte) or not text.strip():
        return []
    aus, saetze = [], re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ])|\n", text)
    for m in _BEDINGUNG.finditer(worte):
        satz = " ".join(m[0].split())
        staemme = _staemme(satz)
        if not any(_BEDINGT.search(s) and (not staemme or staemme & _staemme(s)) for s in saetze):
            aus.append(f"Bitte prüfen: Ihre Bedingung „{satz[:90]}“ finde ich im Entwurf nicht.")
    vorher: dict[tuple, set[str]] = {}
    for tag, grenze, _ in _tage(worte):
        vorher.setdefault(tag, set()).add(grenze)
    for tag, grenze, wortlaut in _tage(text):
        if grenze and tag in vorher and grenze not in vorher[tag]:
            aus.append(f"Bitte prüfen: Im Entwurf steht „{' '.join(wortlaut.split())}“, in Ihrer Vorgabe ohne „{grenze}“.")
    if (m := _VORLAEUFIG.search(text)) and not _VORLAEUFIG.search(worte):
        aus.append(f"Bitte prüfen: „{m[0]}“ steht nicht in Ihrer Vorgabe.")
    return list(dict.fromkeys(aus))[:4]
