"""Zwei Schritte mit Belegpflicht für Fragen und Zusammenfassungen zu einem Dokument (Prototyp, nicht in der Oberfläche).

Schritt 1: Das Modell nennt nur Zeilennummern, getrennt nach Kernaussagen und Vorbehalten (Ausschluss, Bedingung, Frist, Kosten, Freigabe), und ob das Dokument den Auftrag beantwortet. Den Wortlaut holt der Code aus dem Dokument.
Schritt 2: Das Modell formuliert nur aus diesen Zeilen und nennt je Satz die benutzten Nummern. Der Code prüft, dass keine gewählte Zeile verloren geht und keine Zahl ohne Beleg im Satz steht.

Grenze: Was Schritt 1 übersieht, merkt der Code nicht. Dagegen hilft nur die wahlweise Nachfrage zu Zeilen mit einschränkenden Wörtern; wie weit, muss gemessen werden.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace

#: (Systemtext, Nutzertext, JSON-Schema, höchste Token) -> Antworttext des Modells
Modell = Callable[[str, str, dict, int], str]

NICHTS = "Dazu steht in dem Dokument nichts."
ARTEN = ("ausschluss", "bedingung", "frist", "kosten", "freigabe")
MONATE = ("januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember")

_EINSCHRAENKEND = re.compile(
    r"\b(?:nicht|keine?[mnrs]?|nur|außer|ausgenommen|ausgeschlossen|ausschließlich|sofern|soweit|falls|wenn|vorbehalt\w*|vorbehaltlich|zustimmung|genehmigung|freigabe|bewilligung|"
    r"spätestens|frühestens|innerhalb|binnen|frist|zuzüglich|gesondert|zusätzlich|höchstens|mindestens|bis zu|erst|entfällt|erlischt|setzt voraus|voraussetzung)\b", re.IGNORECASE)

AUSWAHL = """Du liest ein Dokument. Jede Zeile beginnt mit ihrer Nummer in eckigen Klammern.
kernaussagen: die Nummern der Zeilen, die den Auftrag beantworten oder seinen Inhalt tragen.
vorbehalte: die Nummern ALLER Zeilen mit Ausschlüssen, Bedingungen, Fristen, Zusatzkosten oder Zustimmungs- und Genehmigungsvorbehalten, die dazu gehören, auch wenn sie weit entfernt stehen. Lies dafür das Dokument bis zum Ende.
belegt: true nur, wenn das Gefragte selbst im Dokument steht. Steht dort nur etwas Ähnliches zum selben Thema, dann false."""

NACHFRAGE = """Du prüfst weitere Zeilen eines Dokuments. Nenne nur die Nummern der Zeilen, die die bereits erfassten Aussagen zum Auftrag einschränken: durch einen Ausschluss, eine Bedingung, eine Frist, Zusatzkosten oder einen Vorbehalt. Gehört keine dazu, nenne keine."""

ANTWORT = """Du beantwortest den Auftrag ausschließlich mit den gegebenen Zeilen, in klarem Deutsch. Jeder Satz nennt in zeilen die Nummern, auf denen er beruht. Jede gegebene Zeile muss in mindestens einem Satz berücksichtigt sein, besonders jeder Vorbehalt. Zahlen, Fristen und Beträge genau wie in der Zeile. Nichts hinzufügen."""


def _liste(n: int) -> dict:
    return {"type": "array", "items": {"type": "integer", "minimum": 1, "maximum": n}, "maxItems": 25}


KARTE = """Du fasst die gegebenen Zeilen zu einer knappen Karte in klarem Deutsch zusammen.
kern: höchstens fünf kurze Stichpunkte mit dem Wesentlichen.
vorbehalte: Vorbehalte, Fristen und Bedingungen als kurze Stichpunkte. Fasse Zusammengehöriges in einem Stichpunkt zusammen und wiederhole nichts aus kern.
Jeder Stichpunkt nennt in zeilen die Nummern, auf denen er beruht. Jede mit „Vorbehalt“ markierte Zeile muss in einem Stichpunkt vorkommen. Zahlen, Fristen und Beträge genau wie in der Zeile. Stichworte statt ganzer Sätze, solange der Sinn eindeutig bleibt. Nichts hinzufügen."""


def schema_karte(n: int) -> dict:
    punkt = {"type": "object", "properties": {"text": {"type": "string", "maxLength": 160}, "zeilen": {**_liste(n), "minItems": 1}}, "required": ["text", "zeilen"], "additionalProperties": False}
    return {"type": "object", "properties": {"kern": {"type": "array", "items": punkt, "maxItems": 5}, "vorbehalte": {"type": "array", "items": punkt, "maxItems": 10}}, "required": ["kern", "vorbehalte"], "additionalProperties": False}


def schema_auswahl(n: int, vorbehalte_zuerst: bool = False) -> dict:
    vorbehalt = {"type": "object", "properties": {"zeile": {"type": "integer", "minimum": 1, "maximum": n}, "art": {"type": "string", "enum": list(ARTEN)}}, "required": ["zeile", "art"], "additionalProperties": False}
    felder = {"kernaussagen": _liste(n), "vorbehalte": {"type": "array", "items": vorbehalt, "maxItems": 25}}
    if vorbehalte_zuerst:  # die Reihenfolge im Schema ist die Reihenfolge, in der das Modell schreibt
        felder = dict(reversed(felder.items()))
    return {"type": "object", "properties": {**felder, "belegt": {"type": "boolean"}}, "required": [*felder, "belegt"], "additionalProperties": False}


def schema_nachfrage(n: int) -> dict:
    return {"type": "object", "properties": {"zeilen": _liste(n)}, "required": ["zeilen"], "additionalProperties": False}


def schema_antwort(n: int) -> dict:
    satz = {"type": "object", "properties": {"text": {"type": "string", "maxLength": 400}, "zeilen": _liste(n)}, "required": ["text", "zeilen"], "additionalProperties": False}
    return {"type": "object", "properties": {"saetze": {"type": "array", "items": satz, "maxItems": 20}}, "required": ["saetze"], "additionalProperties": False}


def zahlen(text: str) -> set[str]:
    """Alle Zahlen einer Zeile oder eines Satzes, vergleichbar gemacht: Tausenderpunkte, führende Nullen und „,00“ zählen nicht, Monatsnamen gelten als Zahl, Paragraphennummern bleiben außen vor."""
    t = re.sub(r"§+\s*\d+[a-z]?", " ", text.casefold())
    for nummer, monat in enumerate(MONATE, 1):
        t = re.sub(rf"\b{monat}\b", f" {nummer}. ", t)
    t = re.sub(r"(?<=\d)[.' ](?=\d{3}\b)", "", t)
    aus = set()
    for z in re.findall(r"\d+(?:,\d+)?", t):
        z = re.sub(r",0+$", "", z)
        aus.add(z.lstrip("0") or "0")
    return aus


@dataclass
class Ergebnis:
    text: str
    belegt: bool
    kern: list[int] = field(default_factory=list)
    vorbehalte: list[tuple[int, str]] = field(default_factory=list)
    nachgefragt: list[int] = field(default_factory=list)  # erst durch die Nachfrage gefunden
    angehaengt: list[int] = field(default_factory=list)  # vom Modell ausgelassen, wörtlich ergänzt
    gestrichen: int = 0  # Sätze mit Zahlen ohne Beleg
    aufrufe: int = 0


def _json(roh: str) -> dict:
    try:
        d = json.loads(roh)
    except (ValueError, TypeError):
        return {}
    return d if isinstance(d, dict) else {}


def _nummern(werte, n: int) -> list[int]:
    return list(dict.fromkeys(w for w in (werte if isinstance(werte, list) else []) if type(w) is int and 1 <= w <= n))


def _block(zeilen: list[str], nummern: list[int]) -> str:
    return "\n".join(f"[{i}] {zeilen[i - 1]}" for i in nummern)


_VERWEIS = re.compile(r"\s*\[(\d+(?:\s*,\s*\d+)*)\]")


def _ohne_verweise(text: str, nummern: list[int]) -> str:
    """Der Satz ohne „[4]“-Verweise auf seine eigenen Zeilen: eine Zeilennummer ist keine Angabe. Andere Klammern bleiben und werden geprüft."""
    return _VERWEIS.sub(lambda m: "" if {int(z) for z in m.group(1).split(",")} <= set(nummern) else m.group(0), text).strip()


def _gedeckt(text: str, zeilen: list[str], nummern: list[int]) -> bool:
    """Jede Zahl des Satzes steht in einer seiner Zeilen; „zwölf“ und „12“ sind dieselbe Zahl."""
    return bool(nummern) and not _werte(text) - set().union(*(_werte(zeilen[i - 1]) for i in nummern))


def _pruefe(saetze: list, zeilen: list[str]) -> tuple[list[str], set[int], int]:
    """Sätze mit Beleg, die berücksichtigten Zeilen und die Zahl gestrichener Sätze."""
    gut, benutzt, gestrichen = [], set(), 0
    for s in saetze if isinstance(saetze, list) else []:
        if not isinstance(s, dict) or not isinstance(s.get("text"), str) or not s["text"].strip():
            continue
        nr = _nummern(s.get("zeilen"), len(zeilen))
        text = _ohne_verweise(s["text"], nr)
        if not _gedeckt(text, zeilen, nr):
            gestrichen += 1
            continue
        gut.append(text)
        benutzt.update(i for i in nr if _werte(zeilen[i - 1]) <= _werte(text))  # eine Zeile zählt nur, wenn ihre Zahlen mitkommen
    return gut, benutzt, gestrichen


#: Vor der Messung an den 48 ungesehenen Aufgaben festgelegt (28.12.2026): Anteil der Wortstämme einer Vorbehaltszeile, den ein Abschnitt der Antwort nennen muss.
ANTEIL = 0.6
_ZAHLWOERTER = dict(zip("zwei drei vier fünf sechs sieben acht neun zehn elf zwölf".split(), map(str, range(2, 13))))
_FUELLWOERTER = frozenset("werden worden wurde einer einem einen eines dieser diese dieses diesem diesen unsere unser unserer unseren sowie sofern können müssen dürfen haben nicht durch "
                          "unter gegen zwischen ihrer ihren ihrem keine keinen keiner".split())
_ABSCHNITT = re.compile(r"\n+|(?<=[.!?;])(?<!\d\.)\s+(?=[A-ZÄÖÜ„])")


def _werte(text: str) -> set[str]:
    return zahlen(re.sub(r"\b(" + "|".join(_ZAHLWOERTER) + r")\b", lambda m: _ZAHLWOERTER[m.group(1)], text.casefold()))


def fehlende(antwort: str, zeilen: list[str], nummern: list[int], anteil: float = ANTEIL) -> list[int]:
    """Die Zeilen unter nummern, die kein Abschnitt der Antwort deckt: alle ihre Zahlen und der Anteil ihrer Wortstämme (erste fünf Buchstaben) im selben Satz oder Aufzählungspunkt.

    Im Zweifel fehlt eine Zeile; dann steht sie doppelt statt gar nicht. Ob die Antwort ihren Sinn verdreht, erkennt der Vergleich nicht.
    """
    abschnitte = [(_werte(a), a.casefold()) for a in _ABSCHNITT.split(antwort) if a.strip()]
    aus = []
    for i in nummern:
        staemme = {w[:5] for w in re.findall(r"[a-zäöüß]{5,}", zeilen[i - 1].casefold()) if w not in _FUELLWOERTER}
        werte = _werte(zeilen[i - 1])
        if not staemme and not werte:
            continue
        if not any(werte <= da and sum(s in a for s in staemme) >= anteil * len(staemme) for da, a in abschnitte):
            aus.append(i)
    return aus


def ergaenze(antwort: str, zeilen: list[str], vorbehalte: list[int], anteil: float = ANTEIL) -> tuple[str, list[int]]:
    """Die gewöhnliche Antwort, darunter wörtlich nur die Vorbehalte, die ihr fehlen."""
    nummern = fehlende(antwort, zeilen, sorted(_nummern(vorbehalte, len(zeilen))), anteil) if antwort.strip() else []
    if nummern:
        antwort = antwort.rstrip() + "\n\nDazu gehören laut Dokument auch:\n" + "\n".join(f"– {zeilen[i - 1]}" for i in nummern)
    return antwort, nummern


def waehle(auftrag: str, zeilen: list[str], modell: Modell, *, nachfrage: bool = False, vorbehalte_zuerst: bool = False) -> Ergebnis:
    """Schritt 1: welche Zeilen den Auftrag tragen und welche ihn einschränken. Ohne Beleg ist der Text die feste Ablehnung."""
    n = len(zeilen)
    if not n:
        return Ergebnis(NICHTS, False)
    alle = list(range(1, n + 1))
    d = _json(modell(AUSWAHL, f"Auftrag: {auftrag}\n\nDokument:\n{_block(zeilen, alle)}", schema_auswahl(n, vorbehalte_zuerst), 700))
    kern = _nummern(d.get("kernaussagen"), n)
    vorbehalte: dict[int, str] = {}
    for v in d.get("vorbehalte") if isinstance(d.get("vorbehalte"), list) else []:
        if isinstance(v, dict) and _nummern([v.get("zeile")], n) and v.get("art") in ARTEN:
            vorbehalte.setdefault(v["zeile"], v["art"])
    if d.get("belegt") is not True or not (kern or vorbehalte):
        return Ergebnis(NICHTS, False, aufrufe=1)

    erg = Ergebnis("", True, kern=kern, aufrufe=1)
    if nachfrage:
        offen = [i for i in alle if i not in kern and i not in vorbehalte and _EINSCHRAENKEND.search(zeilen[i - 1])]
        if offen:
            r = _json(modell(NACHFRAGE, f"Auftrag: {auftrag}\n\nBereits erfasst:\n{_block(zeilen, sorted({*kern, *vorbehalte}))}\n\nWeitere Zeilen:\n{_block(zeilen, offen)}", schema_nachfrage(n), 200))
            erg.aufrufe += 1
            erg.nachgefragt = [i for i in _nummern(r.get("zeilen"), n) if i in offen]
            vorbehalte.update({i: "bedingung" for i in erg.nachgefragt})
    erg.vorbehalte = sorted(vorbehalte.items())
    return erg


def _eingabe(auftrag: str, zeilen: list[str], gewaehlt: list[int], vorbehalte: dict[int, str]) -> str:
    return f"Auftrag: {auftrag}\n\nZeilen:\n" + "\n".join(f"[{i}]{' (Vorbehalt: ' + vorbehalte[i] + ')' if i in vorbehalte else ''} {zeilen[i - 1]}" for i in gewaehlt)


def antworte(auftrag: str, zeilen: list[str], modell: Modell, *, nachfrage: bool = False) -> Ergebnis:
    """Beantwortet einen Auftrag (Frage oder Bitte um Zusammenfassung) zu den Zeilen eines Dokuments."""
    erg = waehle(auftrag, zeilen, modell, nachfrage=nachfrage)
    return formuliere(auftrag, zeilen, erg, modell) if erg.belegt else erg


def formuliere(auftrag: str, zeilen: list[str], auswahl: Ergebnis, modell: Modell) -> Ergebnis:
    """Schritt 2 als Fließtext: jede gewählte Zeile kommt vor, sonst wörtlich darunter."""
    n, erg, vorbehalte = len(zeilen), replace(auswahl), dict(auswahl.vorbehalte)
    gewaehlt = sorted({*erg.kern, *vorbehalte})
    eingabe = _eingabe(auftrag, zeilen, gewaehlt, vorbehalte)
    gut, benutzt, gestrichen = _pruefe(_json(modell(ANTWORT, eingabe, schema_antwort(n), 1200)).get("saetze"), zeilen)
    erg.aufrufe += 1
    if set(gewaehlt) - benutzt:  # ein zweiter Versuch, dann wörtlich
        fehlt = sorted(set(gewaehlt) - benutzt)
        zweit = _pruefe(_json(modell(ANTWORT, f"{eingabe}\n\nIm ersten Versuch fehlten die Zeilen {', '.join(map(str, fehlt))}. Nimm sie mit ihren Zahlen auf.", schema_antwort(n), 1200)).get("saetze"), zeilen)
        erg.aufrufe += 1
        if len(set(gewaehlt) - zweit[1]) < len(fehlt):
            gut, benutzt, gestrichen = zweit
    erg.gestrichen = gestrichen
    erg.angehaengt = sorted(set(gewaehlt) - benutzt)
    text = " ".join(gut)
    if erg.angehaengt:
        text += ("\n\n" if text else "") + "Aus dem Dokument, wörtlich:\n" + "\n".join(f"– {zeilen[i - 1]}" for i in erg.angehaengt)
    erg.text = text
    return erg


def _punkte(liste: list, zeilen: list[str]) -> tuple[list[tuple[str, list[int]]], int]:
    """Stichpunkte, deren Zahlen alle in ihren Zeilen stehen, ohne Doppel; dazu die Zahl der gestrichenen."""
    gut, gesehen, gestrichen = [], set(), 0
    for p in liste if isinstance(liste, list) else []:
        if not isinstance(p, dict) or not isinstance(p.get("text"), str) or not p["text"].strip():
            continue
        nr = _nummern(p.get("zeilen"), len(zeilen))
        text = _ohne_verweise(p["text"], nr)
        if not _gedeckt(text, zeilen, nr):
            gestrichen += 1
        elif text.casefold() not in gesehen:
            gesehen.add(text.casefold())
            gut.append((text, nr))
    return gut, gestrichen


def karte(auftrag: str, zeilen: list[str], auswahl: Ergebnis, modell: Modell) -> Ergebnis:
    """Schritt 2 als Kurz-Karte: höchstens fünf Kernpunkte und ein eigener Block mit Vorbehalten. Fehlt ein Vorbehalt auch im zweiten Versuch, steht er wörtlich darunter."""
    if not auswahl.belegt:
        return auswahl
    n, erg, vorbehalte = len(zeilen), replace(auswahl), dict(auswahl.vorbehalte)
    eingabe = _eingabe(auftrag, zeilen, sorted({*erg.kern, *vorbehalte}), vorbehalte)

    def versuch(zusatz: str) -> tuple[list, list, int, list[int]]:
        d = _json(modell(KARTE, eingabe + zusatz, schema_karte(n), 1200))
        erg.aufrufe += 1
        kern, g1 = _punkte(d.get("kern"), zeilen)
        vorb, g2 = _punkte(d.get("vorbehalte"), zeilen)
        genannt = {i for text, nr in (*kern, *vorb) for i in nr if _werte(zeilen[i - 1]) <= _werte(text)}
        return kern[:5], vorb, g1 + g2, sorted(set(vorbehalte) - genannt)

    kern, vorb, gestrichen, fehlt = versuch("")
    if fehlt:
        zweit = versuch(f"\n\nIm ersten Versuch fehlten die Zeilen {', '.join(map(str, fehlt))}. Nimm sie mit ihren Zahlen auf.")
        if len(zweit[3]) < len(fehlt):
            kern, vorb, gestrichen, fehlt = zweit
    erg.gestrichen, erg.angehaengt = gestrichen, fehlt
    bloecke = [titel + "\n" + "\n".join(f"• {t}" for t in punkte) for titel, punkte in
               (("Kurz-Karte", [t for t, _ in kern]), ("Vorbehalte, Fristen & Bedingungen", [t for t, _ in vorb]), ("Außerdem wörtlich", [zeilen[i - 1] for i in fehlt])) if punkte]
    erg.text = "\n\n".join(bloecke)
    return erg
