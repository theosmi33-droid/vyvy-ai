"""Rechnen im Hauptfeld: Was das Programm sicher kann, rechnet es selbst; bei allem anderen sagt es, dass niemand nachgerechnet hat.

Ein Tag plus oder minus eine Frist („30 Tage nach dem 14.01.2027“) geht an den Rechner der Schnellaktionen (vyvy_core/schnellweg.py), nie an das Modell: Ein 4B-Modell zählt Tage im Kopf falsch.
Erkannt wird nur, wo genau ein Tag mit Jahreszahl und genau eine Frist mit Richtung zusammengehören; Werktage, zwei Fristen oder ein Tag ohne Jahr bleiben beim Modell."""

from __future__ import annotations

import datetime as dt
import re

from . import angaben as A
from . import schnellweg as SW
from . import termine as TE

_ZAHL = r"\d{1,4}|" + "|".join(sorted(A.ZAHLWORT, key=len, reverse=True))
_FRIST = re.compile(rf"(?i)\b(?P<n>{_ZAHL})\s+(?P<e>tag(?:e|en)?|täg(?:e|en)?|wochen?|monat(?:e|en)?|jahr(?:e|en)?)\b")
_ZWISCHEN = re.compile(r"(?is)\s*(?P<r>nach|ab|seit|vor|später als|früher als)\s+(?:(?:dem|der|den|diesem)\s+)?(?:(?:[\wäöüß-]*(?:datum|eingang|zugang|erhalt|lieferung|abnahme|termin|beginn)\w*)\s*,?\s*(?:(?:vom|am)\s+)?(?:dem\s+)?)?"
                       r"(?:(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag),?\s*(?:den\s+)?)?")
_PLUS = re.compile(r"(?i)\s*(?:plus|\+)\s*")
_MINUS = re.compile(r"(?i)\s*(?:minus|abzüglich|-|–)\s*")
_DANACH = re.compile(r"(?i)\s*(?:später|danach)\b")
_DAVOR = re.compile(r"(?i)\s*(?:früher|davor|vorher|zuvor)\b")
_AB = re.compile(r"(?i)\b(?:ab|seit)\s+(?:dem\s+)?$")
_EINHEIT = {"täg": "tage", "tag": "tage", "woc": "wochen", "mon": "monate", "jah": "jahre"}
_FRAGEFORM = re.compile(r"(?i)^\W*(?:welche[rsnm]?|wann|was|bis|wie|auf welche[ns]|an welche[mn]|rechne|berechne|nenn\w*|sag\w*|gib)\b|\?")
_SCHREIBEN = re.compile(r"(?i)\b(?:schreib\w*|formulier\w*|verfass\w*|entwirf|entwurf|mail|brief|antwort\w*|aufsetzen|erinner\w*|aufgabe|termin eintragen|kalender)\b")
_TEXTRECHNUNG = re.compile(r"(?i)\b(?:wie\s*viel\w*|wie\s+lange|wie\s+teuer|wie\s+hoch|was\s+kostet|was\s+kosten|berechne\w*|rechne\w*|reicht\s+(?:das|die|der)|braucht?\s+(?:man|er|sie|ich|wir))\b")
_ZAHLEN = re.compile(r"\d+(?:[.,'’]\d+)*")
_PROZENT = re.compile(r"(?i)%|\b(?:prozent|skonto|raten?|mwst|umsatzsteuer|mehrwertsteuer|ust)\b")  # dafür hat das Programm eigene Rechner
# Fristen, die ohne „nach“ oder „vor“ eindeutig sind: Die Worte sagen, ob das Datum der Beginn oder das Ende ist.
_ZIEL = re.compile(r"(?i)\bzahl(?:ungs|igs)(?:ziel|frist)|\bzahlbar\b|\b(?:skonto|einspruchs|widerspruchs|widerrufs|rücktritts|reklamations|rüge|annahme)frist|\b(?:innerhalb|binnen|innert)\b|\bzeit\s+(?:zum|für)\b|\btage\s+netto\b")
_BEGINN = re.compile(r"(?i)\brechn(?:ung|ig)\w*\b[^.?!]{0,40}?\b(?:vom|mit|am)\b|\brechnungsdatum\b|\b(?:datiert|ausgestellt|eingegangen|eingelangt|zugegangen|zugestellt|erhalten|bekommen|gekommen|geliefert|abgenommen|übergeben|unterschrieben|bestellt|geschickt)\b")
_VOR_ENDE = re.compile(r"(?i)kündigungsfrist|\b(?:vorher|im voraus|zuvor|vorlauf)\b|\bfrist\s+zur\s+kündigung")
_ENDE = re.compile(r"(?i)\b(?:endet|ende[nt]?\s+soll|auslaufen|ausläuft|läuft\b[^.?!]{0,40}\baus|vertragsende|ablauf|zum)\b")
_UNKLAR = re.compile(r"(?i)monatsende|quartalsende|jahresende|ende\s+des\s+(?:monats|quartals|jahres)|\bbis\s+zum\s+\d{1,2}\.\s*des\b")


def _aus_den_worten(text: str) -> str | None:
    if _UNKLAR.search(text):
        return None
    if _VOR_ENDE.search(text):
        return "vor" if _ENDE.search(text) and re.search(r"(?i)kündig", text) else None
    return "nach" if _ZIEL.search(text) and _BEGINN.search(text) and not _ENDE.search(text.replace("zum Zahlen", "").replace("zum Bezahlen", "")) else None


NICHT_NACHGERECHNET = "Diese Textaufgabe hat die KI selbst gerechnet, das Programm hat sie nicht geprüft: bitte nachrechnen. Verlässlich rechnet Vyvy Fristen, Skonto, Raten und offene Posten."


def datumsrechnung(text: str, land: str = "") -> dict | None:
    """Die Schnellaktion „frist“, wenn die Worte genau eine nennen; sonst None."""
    fristen, tage = list(_FRIST.finditer(text)), TE._alle_tage(text, "2000-01-01")
    if len(fristen) != 1 or len(tage) != 1 or not tage[0][2]:
        return None
    f, (t, m, jahr, ds, de) = fristen[0], tage[0]
    os_, oe = f.span()
    richtung = None
    if ds >= oe and (z := _ZWISCHEN.fullmatch(text[oe:ds])):
        richtung = "vor" if z["r"].lower() in ("vor", "früher als") else "nach"
    elif os_ >= de:
        zwischen, danach = text[de:os_], text[oe:oe + 20]
        if _PLUS.fullmatch(zwischen) or _DANACH.match(danach):
            richtung = "nach"
        elif _MINUS.fullmatch(zwischen) or _DAVOR.match(danach):
            richtung = "vor"
        elif _AB.search(text[max(0, ds - 12):ds]) and len(zwischen) < 60 and not re.match(r"(?i)\s*vor\b", danach):
            richtung = "nach"
    richtung = richtung or _aus_den_worten(text)
    if richtung is None:
        return None
    try:
        start = dt.date(int(jahr) + (2000 if len(jahr) == 2 else 0), m, t)
        wort = f["n"].lower()
        doc = {"aktion": "frist", "datum": start.isoformat(), "anzahl": str(A.ZAHLWORT.get(wort, wort)), "einheit": _EINHEIT[f["e"].lower()[:3]], "richtung": richtung, "land": land if land in ("DE", "AT", "CH") else "DE"}
        SW.fuehre_aus(doc)
    except (ValueError, OverflowError):
        return None
    return doc


# Feiertage und Tagesabstände: nur, wenn die Eingabe aus nichts anderem besteht. Jedes unbekannte Wort heißt: Das ist mehr als eine Kalenderfrage, sie geht an das Modell.
_FEIERTAG = re.compile(r"\b(?:" + "|".join(f"(?P<f{i}>{muster})" for i, (muster, _) in enumerate(SW.FEIERTAGE)) + r")\b")
_LAND = re.compile(r"\bin\s+(deutschland|österreich|der\s+schweiz)\b")
_JAHR = re.compile(r"\b(?:(?P<zahl>(?:19|20)\d\d)|(?P<dieses>heuer|(?:dieses|diesem|diesen)\s+jahr(?:es)?)|(?P<naechstes>(?:nächste[smn]?|kommende[smn]?)\s+jahr(?:es)?))\b")
_WORT = re.compile(r"[a-zäöüß0-9]+")
_FUELL_FEIERTAG = frozenset("wann ist sind fällt fallen wird welches welcher welchen welchem datum tag wochentag auf an am der die das den dem des im in jahr von bitte sag sagen mir eigentlich genau denn nochmal noch mal haben wir hat kannst du nenn nenne".split())
_FRAGT_NACH_DEM_TAG = frozenset("wann datum wochentag welches welcher welchem welchen".split())
_FUELL_ABSTAND = frozenset("wie viele viel tage kalendertage arbeitstage werktage liegen sind es das zwischen dem den der die und von vom bis zum am einschließlich inklusive inkl mit beiden beide mitgezählt ohne feiertage anzahl berechne zähle zähl bitte sag mir ist zeitraum urlaub mein unser ich habe wir haben dauert".split())


def kalenderfrage(text: str, land: str, heute: dt.date) -> dict | None:
    """Die Schnellaktion „feiertag“, „abstand“ oder „arbeitstage“, wenn die ganze Eingabe genau danach fragt; sonst None."""
    if len(text) > 160:
        return None
    klein = " ".join(text.lower().split())
    if re.match(r"\W*(?:und|oder|aber)\b", klein):  # eine Nachfrage braucht den Zusammenhang
        return None
    if m := _LAND.search(klein):
        land, klein = {"deutschland": "DE", "österreich": "AT"}.get(m[1], "CH"), klein[:m.start()] + " " + klein[m.end():]
    land = land if land in ("DE", "AT", "CH") else "DE"
    return _feiertagsfrage(klein, land, heute) or _abstandsfrage(klein, land)


def _feiertagsfrage(klein: str, land: str, heute: dt.date) -> dict | None:
    namen = [SW.FEIERTAGE[int(m.lastgroup[1:])][1] for m in _FEIERTAG.finditer(klein)]
    if not namen:
        return None
    rest, jahre = _FEIERTAG.sub(" ", klein), []
    for m in _JAHR.finditer(rest):
        jahre.append(int(m["zahl"]) if m["zahl"] else heute.year + bool(m["naechstes"]))
    woerter = set(_WORT.findall(_JAHR.sub(" ", rest)))
    if len(jahre) > 1 or not woerter & _FRAGT_NACH_DEM_TAG or woerter - _FUELL_FEIERTAG - ({"und"} if len(namen) > 1 else set()):
        return None
    doc = {"aktion": "feiertag", "namen": ", ".join(dict.fromkeys(namen)), "jahr": str(jahre[0]) if jahre else "", "ab": heute.isoformat(), "land": land}
    try:
        SW.fuehre_aus(doc)
    except (ValueError, OverflowError):
        return None
    return doc


def _abstandsfrage(klein: str, land: str) -> dict | None:
    tage = TE._alle_tage(klein, "2000-01-01")
    if len(tage) != 2 or not tage[1][2]:
        return None
    rest = klein
    for *_, von, bis in reversed(tage):
        rest = rest[:von] + " " + rest[bis:]
    woerter = set(_WORT.findall(rest))
    art = woerter & {"tage", "kalendertage", "arbeitstage", "werktage"}
    if len(art) != 1 or woerter - _FUELL_ABSTAND:
        return None
    try:
        a, b = (dt.date(int(j or tage[1][2]) + (2000 if len(j or tage[1][2]) == 2 else 0), m, t) for t, m, j, *_ in tage)
    except ValueError:
        return None
    if not tage[0][2] and a > b:  # ohne Jahr beim ersten Tag und über den Jahreswechsel: nicht geraten
        return None
    art = art.pop()
    if art in ("arbeitstage", "werktage"):
        if "mit" in woerter:
            return None
        doc = {"aktion": "arbeitstage", "von": a.isoformat(), "bis": b.isoformat(), "art": art, "land": land}
    elif woerter & {"ohne", "feiertage"}:
        return None
    else:
        doc = {"aktion": "abstand", "von": a.isoformat(), "bis": b.isoformat(), "mit_beiden": "ja" if woerter & {"einschließlich", "inklusive", "inkl", "beide", "beiden", "mitgezählt"} else ""}
    try:
        SW.fuehre_aus(doc)
    except (ValueError, OverflowError):
        return None
    return doc


def reine_datumsfrage(text: str) -> bool:
    """Will die Person nur den Tag wissen? Dann antwortet das Programm allein."""
    return len(text) <= 200 and bool(_FRAGEFORM.search(text)) and not _SCHREIBEN.search(text)


def freie_textrechnung(text: str) -> bool:
    """Eine Rechenaufgabe in Worten, für die kein Rechner des Programms zuständig ist."""
    return bool(_TEXTRECHNUNG.search(text)) and not _PROZENT.search(text) and not _SCHREIBEN.search(text) and len(_ZAHLEN.findall(f"{text}\n{A.zahlwoerter(text)}")) >= 2
