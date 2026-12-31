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
_LAND = re.compile(r"\b(?:bei\s+uns\s+)?(?:in\s+)?(?:der\s+)?(deutschland|österreich|schweiz)\b")
_JAHR = re.compile(r"\b(?:(?P<zahl>(?:19|20)\d\d)|(?P<dieses>heuer|(?:dieses|diesem|diesen)\s+jahr(?:es)?)|(?P<naechstes>(?:nächste[smn]?|kommende[smn]?)\s+jahr(?:es)?))\b")
_WORT = re.compile(r"[a-zäöüß0-9]+")
_HOEFLICH = "bitte sag sagen sagt mir mal du sie kannst können könnten kann denn eigentlich genau nochmal noch also hallo grüezi servus danke is"  # trägt nichts zur Frage bei
_WOCHENTAGE = "montag dienstag mittwoch donnerstag freitag samstag sonntag"
_FUELL_FEIERTAG = frozenset(f"{_HOEFLICH} {_WOCHENTAGE} wann ist sind fällt fallen wird welches welcher welchen welchem datum tag wochentag woche auf an am der die das den dem des ein im in jahr von haben wir hat nenn nenne".split())
_FRAGT_NACH_DEM_TAG = frozenset(f"{_WOCHENTAGE} wann datum wochentag welches welcher welchem welchen".split())
_FUELL_ABSTAND = frozenset(f"{_HOEFLICH} wie viele viel wieviel wieviele lang ca tage tagen kalendertage arbeitstage werktage liegen sind es das zwischen dazwischen dem den der die und von vom bis zum am einschließlich inklusive inkl mit beiden beide beider mitgezählt mitgerechnet erster letzter zählen zähle zähl ohne feiertage anzahl berechne berechnen rechne rechnen aus ist hat zeitraum urlaub mein unser ich habe hab wir haben dauert in".split())
_OHNE_SAMSTAG = re.compile(r"\bohne\s+(?:die\s+)?(?:samstage?n?|wochenenden?)\b")
_BIS_UND_MIT = re.compile(r"\bbis\s+und\s+mit\b")  # Schweizerisch für „einschließlich“


def kalenderfrage(text: str, land: str, heute: dt.date) -> dict | None:
    """Die Schnellaktion „feiertag“, „abstand“ oder „arbeitstage“, wenn die ganze Eingabe genau danach fragt; sonst None."""
    if len(text) > 160:
        return None
    klein = " ".join(text.lower().split())
    if re.match(r"\W*(?:und|oder|aber)\b", klein):  # eine Nachfrage braucht den Zusammenhang
        return None
    if m := _LAND.search(klein):
        land, klein = {"deutschland": "DE", "österreich": "AT"}.get(m[1], "CH"), klein[:m.start()] + " " + klein[m.end():]
    land = land if land in ("DE", "AT", "CH") else ""
    return _feiertagsfrage(klein, land, heute) or _abstandsfrage(klein, land or "DE")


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
    doc = {"aktion": "feiertag", "namen": ", ".join(dict.fromkeys(namen)), "jahr": str(jahre[0]) if jahre else "", "ab": heute.isoformat(), "land": land or SW.HEIMAT.get(namen[0], "DE")}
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
    rest, ohne_samstag = _OHNE_SAMSTAG.subn(" ", rest)
    rest, mit_ende = _BIS_UND_MIT.subn(" bis einschließlich ", rest)
    woerter = set(_WORT.findall(rest))
    art = woerter & {"arbeitstage", "werktage"} or woerter & {"tage", "tagen", "kalendertage"}  # „wie viele Arbeitstage … in Tagen“ meint Arbeitstage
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
        art = "arbeitstage" if ohne_samstag else art
        doc = {"aktion": "arbeitstage", "von": a.isoformat(), "bis": b.isoformat(), "art": art, "land": land}
    elif woerter & {"ohne", "feiertage"} or ohne_samstag:
        return None
    else:
        doc = {"aktion": "abstand", "von": a.isoformat(), "bis": b.isoformat(), "mit_beiden": "ja" if mit_ende or woerter & {"einschließlich", "inklusive", "inkl", "beide", "beiden", "beider", "mitgezählt", "mitgerechnet"} or {"erster", "letzter"} <= woerter else ""}
    try:
        SW.fuehre_aus(doc)
    except (ValueError, OverflowError):
        return None
    return doc


_FRAGT = re.compile(r"\?|\b(?:wann|wänn|welche[rsnm]?|datum|wochentag|wie\s*vie?l\w*|arbeitstage)\b")
_AUFTRAG_AM_TEXT = re.compile(r"\b(?:übersetz\w*|kürz\w*|korrigier\w*|überarbeit\w*|umformulier\w*|verbesser\w*|notiz|aushang|schreiben|newsletter|text)\b")
_TAGEWORT = re.compile(r"\b(?:(?P<art>arbeits|werk)tage|(?:kalender)?tagen?)\b")


def kalenderangaben(text: str, land: str, heute: dt.date) -> str:
    """Zweite Stufe für Fragen mit Beiwerk: Was die Frage an Feiertagen oder einem Zeitraum nennt, rechnet das Programm, gibt es dem Modell mit und zeigt es. Leer bei Schreib- und Textaufträgen und wenn nichts eindeutig ist."""
    doc = kalenderdoc(text, land, heute)
    return SW.fuehre_aus(doc) if doc else ""


def kalenderdoc(text: str, land: str, heute: dt.date) -> dict | None:
    """Die Rechnung zu `kalenderangaben` (höchstens eine: ein Feiertag oder ein Zeitraum), oder None."""
    klein = " ".join(text.lower().split())
    if len(klein) > 400 or not _FRAGT.search(klein) or _SCHREIBEN.search(klein) or _AUFTRAG_AM_TEXT.search(klein):
        return None
    if m := _LAND.search(klein):
        land = {"deutschland": "DE", "österreich": "AT"}.get(m[1], "CH")
    land = land if land in ("DE", "AT", "CH") else ""
    tage, docs = TE._alle_tage(klein, "2000-01-01"), []
    namen = list(dict.fromkeys(SW.FEIERTAGE[int(x.lastgroup[1:])][1] for x in _FEIERTAG.finditer(klein)))
    jahre = {int(x["zahl"]) if x["zahl"] else heute.year + bool(x["naechstes"]) for x in _JAHR.finditer(klein)} | {2000 + int(x) for x in re.findall(r"['’](\d\d)\b", klein)}
    if namen and not tage and len(namen) <= 3 and len(jahre) <= 1:
        docs.append({"aktion": "feiertag", "namen": ", ".join(namen), "jahr": str(min(jahre)) if jahre else "", "ab": heute.isoformat(), "land": land or SW.HEIMAT.get(namen[0], "DE")})
    woerter = list(_TAGEWORT.finditer(klein))
    if len(tage) == 2 and tage[1][2] and woerter:
        try:
            a, b = (dt.date(int(j or tage[1][2]) + (2000 if len(j or tage[1][2]) == 2 else 0), mo, t) for t, mo, j, *_ in tage)
        except ValueError:
            return None
        art = next((x["art"] for x in woerter if x["art"]), None)
        if a <= b and art:
            docs.append({"aktion": "arbeitstage", "von": a.isoformat(), "bis": b.isoformat(), "art": "werktage" if art == "werk" and not _OHNE_SAMSTAG.search(klein) else "arbeitstage", "land": land or "DE"})
        elif a <= b:
            beide = _BIS_UND_MIT.search(klein) or re.search(r"\b(?:einschließlich|inklusive|inkl|beide\w*|mitgezählt|mitgerechnet)\b|erster und letzter", klein)
            docs.append({"aktion": "abstand", "von": a.isoformat(), "bis": b.isoformat(), "mit_beiden": "ja" if beide and not re.search(r"\bnicht\b", klein) else ""})
    if not docs:
        return None
    try:
        SW.fuehre_aus(docs[0])
    except (ValueError, OverflowError):
        return None
    return docs[0]


# Eigentümer 31.12.2026: Eine reine Kalenderfrage mit Umständen („… wir wollen danach zumachen“) beantwortet das Programm allein. Der Satzteil mit der Frage muss für sich die strenge Prüfung `kalenderfrage` bestehen;
# was daneben steht, darf an der Rechnung nichts ändern können. Im Zweifel geht die Frage an das Modell.
_WERT_VERLANGT = re.compile(r"\b(?:wann|wänn|welche[rsnm]?\s+(?:tag|datum|wochentag)\w*|datum|wochentag|wie\s*vie?le?\s+(?:(?:kalender|arbeits|werk)-?)?tage?|arbeitstage|werktage|kalendertage)\b")
_FRAGEWORT = re.compile(r"\b(?:wann|wänn|wie|wieviel\w*|was|warum|wieso|weshalb|wozu|ob|welche\w*|wo|woher|wohin|wer|wen|wem|wessen)\b")
_JA_NEIN_FRAGE = re.compile(r"(?:^|[,;:.?!]\s*|\b(?:und|oder|aber|sowie)\s+)(?:darf|dürfen|darfst|muss|müssen|musst|soll|sollen|sollte|sollten|kann|können|kannst|könnt|könnte|gilt|gelten|zählt|zählen|hat|habe|habt|haben|ist|sind|war|wird|werden|gibt|fällt|fallen|bekommt|bekommen|bekomme|kriegt|kriegen|kriege|braucht|brauchen)\b")
_BITTE_DAZU = re.compile(r"\b(?:bitte|sag\w*|gib|gebt|nenn\w*|hilf\w*|helf\w*|erklär\w*|empfiehl\w*|empfehl\w*|schlag\w*|tipps?|vorschl\w+|ideen?|erstell\w*|rechne|berechne|zeig\w*|schick\w*|such\w*|check\w*|prüf\w*|notier\w*|kannst|könntest|würdest|außerdem|zusätzlich|auch noch|und dann|(?:mach|plan|trag|leg|setz|stell)e?\s+(?:mir|uns|das|den|die|es|ein\w*)|"
                         r"(?:brauch\w*|will|wollen|möchte\w*|hätte\w*)\b[^.?!]*\b(?:liste|tabelle|vorlage|formular|übersicht|checkliste|plan|einladung|plakat|schild))\b")
_AUS_UNTERLAGEN = re.compile(r"\b(?:laut|vertrag\w*|rechnung|angebot|datei|dokument|bescheid|unterlagen|anhang|angehängt)\b")
_TEILSATZ = re.compile(r"(?:(?<=[a-zäöüß)])[.!]|(?<=\d{4})[.!]|[?;,])(?:\s+|$)")  # „19. Juni“ ist kein Satzende
_STOERT = re.compile(r"\d|\b(?:wohn|sitz|standort|filiale|niederlassung|kanton|bundesland)\w*")  # eine Zahl (etwa das Jahr) oder ein Ort
_WOCHENTEIL = re.compile(r"\b(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|wochenende)s?\b")  # bei Tagesabständen: Vielleicht zählen nicht alle Tage


def ohne_nebenfrage(text: str, land: str, heute: dt.date) -> bool:
    """Steht neben der Kalenderfrage nur, warum jemand fragt? Keine zweite Frage, keine Bitte, kein Bezug auf Unterlagen oder auf das Gespräch davor; bei Arbeitstagen gar nichts außer Gruß und Höflichkeit."""
    klein = re.sub(r"\?+", "?", " ".join(text.lower().split()))
    if re.match(r"\W*(?:und|oder|aber)\b", klein) or klein.count("?") > 1 or len(_FRAGEWORT.findall(klein)) > 1:
        return False
    if _JA_NEIN_FRAGE.search(klein) or _BITTE_DAZU.search(klein) or _SCHREIBEN.search(klein) or _AUFTRAG_AM_TEXT.search(klein) or _AUS_UNTERLAGEN.search(klein):
        return False
    teile = [x for x in _TEILSATZ.split(klein) if x.strip()]
    fragen = [x for x in teile if _WERT_VERLANGT.search(x)]
    if len(fragen) != 1 or ("?" in klein and not _WERT_VERLANGT.search(_TEILSATZ.split(klein.split("?")[0] + "?")[-2])):
        return False  # das Fragezeichen gehört zu etwas anderem als dem Tag oder der Anzahl
    doc = kalenderdoc(text, land, heute)
    if doc is None or kalenderfrage(fragen[0], land, heute) != doc:
        return False  # der Fragesatz allein fragt nicht genau nach dem, was gerechnet würde
    daneben = [x for x in teile if x != fragen[0]]
    if doc["aktion"] == "arbeitstage":
        return all(set(_WORT.findall(x)) <= set(_HOEFLICH.split()) for x in daneben)
    return not any(_STOERT.search(x) or _FEIERTAG.search(x) or _LAND.search(x) or doc["aktion"] == "abstand" and _WOCHENTEIL.search(x) for x in daneben)


_WOCHENTAG = re.compile(r"(?i)\b(montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonnabend|sonntag)s?\b")
_TAGEZAHL = re.compile(r"(?i)(?<![\d.,])(\d+)\s*(?:(?:kalender|arbeits|werk)-?)?tag(?:e|en|es)?\b")


def _wochentage(text: str) -> set[str]:
    return {"samstag" if w.lower() == "sonnabend" else w.lower() for w in _WOCHENTAG.findall(text)}


def _tagesangaben(text: str) -> list[tuple[int, int, int]]:
    """(Tag, Monat, Jahr oder 0) jeder Datumsangabe."""
    return [(t, m, int(j) + (2000 if len(j) == 2 else 0) if j else 0) for t, m, j, *_ in TE._alle_tage(text.lower(), "")]


def widerspricht(text: str, kalender: str, frage: str) -> bool:
    """Nennt der Modelltext einen Tag, Wochentag oder eine Tageszahl, die weder das Programm gerechnet noch die Person genannt hat? Dann stünden zwei Angaben nebeneinander (Lauf 53011678055: „15 Arbeitstage“ über „10 Arbeitstage“)."""
    erlaubt = _tagesangaben(kalender) + _tagesangaben(frage)
    if any(not any((t, m) == (t2, m2) and (not j or not j2 or j == j2) for t2, m2, j2 in erlaubt) for t, m, j in _tagesangaben(text)):
        return True
    tage = _wochentage(kalender) | _wochentage(frage)
    for t, m, j in erlaubt:
        try:
            tage |= {SW.TAGE[dt.date(j, m, t).weekday()].lower()} if j else set()
        except ValueError:
            continue
    if _wochentage(text) - tage - ({"samstag", "sonntag"} if "Arbeitstage" in kalender else set()):
        return True
    zahlen = {int(z) for z in _TAGEZAHL.findall(kalender)}
    if not zahlen:
        return False  # das Programm hat nur einen Tag genannt, keine Anzahl
    for zeile in kalender.split("\n"):
        if zeile.startswith("Vom ") and len(ende := re.findall(r"(\d\d)\.(\d\d)\.(\d{4})", zeile)) == 2:
            a, b = (dt.date(int(j), int(m), int(t)) for t, m, j in ende)
            zahlen |= {(b - a).days, (b - a).days + 1}  # die Kalendertage desselben Zeitraums sind kein Widerspruch
    return bool({int(z) for z in _TAGEZAHL.findall(text)} - zahlen - {int(z) for z in _TAGEZAHL.findall(frage)})


def reine_datumsfrage(text: str) -> bool:
    """Will die Person nur den Tag wissen? Dann antwortet das Programm allein."""
    return len(text) <= 200 and bool(_FRAGEFORM.search(text)) and not _SCHREIBEN.search(text)


def freie_textrechnung(text: str) -> bool:
    """Eine Rechenaufgabe in Worten, für die kein Rechner des Programms zuständig ist."""
    return bool(_TEXTRECHNUNG.search(text)) and not _PROZENT.search(text) and not _SCHREIBEN.search(text) and len(_ZAHLEN.findall(f"{text}\n{A.zahlwoerter(text)}")) >= 2
