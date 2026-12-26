"""Wo eine Angabe steht, bestimmt das Programm aus dem gelesenen Text, nicht das Modell (Eigentümer 25.12.2026).

Anlass: Von 18 beantwortbaren Fundstellen nannte das Modell zweimal eine falsche Zeile oder Seite, die PDF-Zeilen sieht es gar nicht. Hier gilt: Wörtlich zitiert oder eine Angabe, die nur in einer Zeile steht, ist sicher. Sonst
zählt die Zeile mit der deutlich größten Übereinstimmung. Lässt sich keine sicher bestimmen, steht keine da. Kein Modellaufruf, keine Fallnummer."""

from __future__ import annotations

import collections
import json
import math
import re

from . import verify as V

_ORTSFRAGE = re.compile(r"(?i)\b(?:stelle|wo\s+steht|steht\s+wo|fundstelle|beleg(?:en|stelle)?|zeig\w*|welche\s+(?:seite|zeile|zelle))\b")
_VERNEINT = re.compile(r"(?i)\b(?:nicht|nichts|kein\w*)\b[^.!?\n]{0,80}\b(?:enthalten|steht|genannt|aufgeführt|angegeben|belegt|festgelegt|hinterlegt|erwähnt|beantwortet|ersichtlich)\b|\b(?:enthält|nennt|steht)\b[^.!?\n]{0,60}\b(?:nicht|nichts|kein\w*)\b")
_ZITAT = re.compile(r"„([^“\n]{8,400})“|\"([^\"\n]{8,400})\"|«([^»\n]{8,400})»")
_WERT = re.compile(r"\d[\d.,:'’/-]*\d|[A-ZÄÖÜ]{1,4}-?\d{3,}")
_STOP = frozenset("der die das und ist sind wir sie ich ein eine einen mit von für den dem des auf bis zum zur wie was wer wann wo nicht nur auch bitte mir dokument stelle zeig zeige steht datei nach oder aus sich hat haben kann können laut seite zeile dass wird werden".split())
_AN_DIE_KI = re.compile(r"(?i)\b(?:ki|ai)[- ]?(?:programm|assistent|modell|system|werkzeug)\w*")  # „Hinweis für KI-Programme: …“ erkennt verify.ADDRESSED nicht (nur „an …“)
HOECHSTENS = 3
AUFZAEHLUNG = 12  # so viele Zeilen mit demselben Eintrag werden noch vollständig genannt
_AUFZAEHL_FRAGE = re.compile(r"(?i)\b(?:wo|wann|welche\w*|alle|wie\s+oft)\b")
AUSZUG = 160


def zeilen_mit_ort(name: str, text: str) -> list[dict]:
    """Der gelesene Text mit seinem Ort: Seite und Zeile (PDF), Blatt und Zelle (Excel), Absatz oder Tabellenzeile (Word), Zeile (E-Rechnung). `verborgen`: Das Blatt zeigt beim Öffnen nicht alles."""
    aus, seite, blatt, tabelle, n, spalten, verborgen = [], 0, "", False, 0, [], False
    for z in text.split("\n"):
        if m := re.match(r"\[Seite (\d+)\] ?", z):
            seite, n, z = int(m[1]), 0, z[m.end():]
        if not z.strip():
            continue
        if name.lower().endswith(".xlsx"):
            if m := re.fullmatch(r"\[(.+?)\]( \(.+\))?", z.strip()):
                blatt, verborgen, spalten = m[1], bool(m[2]), []
            elif z.startswith("| Zeile |"):
                spalten = [c.strip() for c in z.strip().strip("|").split("|")][1:]
            elif m := re.match(r"\| (\d+) \|(.*)\|\s*$", z):
                aus += [{"ort": {"blatt": blatt, "zelle": f"{s}{m[1]}"}, "text": c.strip(), **({"verborgen": True} if verborgen else {})} for s, c in zip(spalten, m[2].split("|")) if c.strip()]
            continue
        if name.lower().endswith(".docx") and z.strip() == "Tabellen:":
            tabelle, n = True, 0
            continue
        n += 1
        ort = {"seite": seite, "zeile": n} if seite else {"tabellenzeile" if tabelle else "absatz" if name.lower().endswith(".docx") else "zeile": n}
        aus.append({"ort": ort, "text": z.strip()})
    return aus


def _zeilen(texte: dict[str, str]) -> list[dict]:
    """Je Zeile ein Eintrag; in Excel die belegten Zellen einer Zeile zusammen."""
    aus: dict[tuple, dict] = collections.OrderedDict()
    for datei, text in texte.items():
        for z in zeilen_mit_ort(datei, text):
            if z.get("verborgen") or "nicht sichtbar" in z["text"] or V.angesprochen(z["text"]) or _AN_DIE_KI.search(z["text"]):  # nie als Fundstelle: was beim Öffnen niemand sieht, und Sätze an ein KI-Programm (25.12.2026: Einkaufspreise aus einem ausgeblendeten Blatt)
                continue
            o = z["ort"]
            if "zelle" in o:
                nummer = int(re.sub(r"\D", "", o["zelle"]))
                schluessel, ort = (datei, o["blatt"], nummer), {"blatt": o["blatt"], "zeile": nummer}
            else:
                schluessel, ort = (datei, json.dumps(o)), o
            e = aus.setdefault(schluessel, {"datei": datei, "ort": ort, "teile": []})
            e["teile"].append(z["text"])
    for e in aus.values():
        e["text"] = " | ".join(e["teile"])
    return list(aus.values())


def _glatt(t: str) -> str:
    return re.sub(r"[\s|*]+", "", t.replace("‑", "-").replace("’", "'")).casefold()


def _worte(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-zäöüß]{3,}|\d+(?:[.,:']\d+)*", t.casefold())} - _STOP


def finde(antwort: str, frage: str, texte: dict[str, str]) -> list[dict]:
    """Die sicher bestimmten Stellen zu dieser Antwort, höchstens HOECHSTENS; leer, wenn sich keine sicher bestimmen lässt."""
    zeilen = _zeilen(texte)
    if not zeilen:
        return []
    glatt = [_glatt(z["text"]) for z in zeilen]
    zitiert: list[int] = []
    for m in _ZITAT.finditer(antwort):
        q = _glatt(next(g for g in m.groups() if g))
        if len(q) >= 14:  # „Ladestelle“ oder „Herr Yildirim“ allein nennt keine Stelle
            zitiert += [i for i, g in enumerate(glatt) if (q in g or len(g) >= 20 and g in q) and not (g == q and zeilen[i]["text"].isupper())][:2]  # eine zitierte Überschrift zeigt nicht, wo die Angabe steht
    if zitiert:
        return [zeilen[i] for i in sorted(dict.fromkeys(zitiert))[:HOECHSTENS]]
    if _VERNEINT.search(antwort):  # „steht nicht darin“: ein Datum aus dem Zusammenhang ist dann keine Fundstelle
        return []
    df = collections.Counter(w for z in zeilen for w in _worte(z["text"]))
    a, f = _worte(antwort), _worte(frage)
    punkte = [sum(math.log(1 + len(zeilen) / df[w]) * (2 if w in a else 0.7) for w in t if w in a or w in f) / (1 + 0.02 * len(t)) for t in (_worte(z["text"]) for z in zeilen)]
    beste = max(punkte)
    namen = _glatt(" ".join(texte))
    eindeutig = []
    for wert in dict.fromkeys(_WERT.findall(antwort)):
        w = _glatt(wert.rstrip(".,:"))
        if len(w) >= 4 and w not in _glatt(frage) and w not in namen and len(treffer := [i for i, g in enumerate(glatt) if w in g]) == 1:  # die Rechnungsnummer aus dem Dateinamen zeigt nur auf die Kopfzeile
            eindeutig += [i for i in treffer if punkte[i] >= 0.4 * beste]
    nah = [i for i, p in enumerate(punkte) if p >= 6 and p >= 0.75 * beste]
    if len(nah) > HOECHSTENS:  # viele Zeilen passen gleich gut: keine ist sicher
        nah = []
    wahl = sorted(dict.fromkeys([*eindeutig, *nah]), key=lambda i: -punkte[i])[:HOECHSTENS]
    return [zeilen[i] for i in sorted(wahl)]


def _ort(z: dict) -> str:
    o = z["ort"]
    if "blatt" in o:
        return f"Blatt „{o['blatt']}“, Zeile {o['zeile']}"
    if "seite" in o:
        return f"Seite {o['seite']}, Zeile {o['zeile']}"
    art, n = next(iter(o.items()))
    return f"{ {'absatz': 'Absatz', 'tabellenzeile': 'Tabellenzeile', 'zeile': 'Zeile'}[art]} {n}"


def alle_zeilen(frage: str, texte: dict[str, str]) -> tuple[str, list[dict]]:
    """Nennt die Frage einen Eintrag, der in mehreren Zeilen einer Tabelle steht („Jana“), gehören alle diese Zeilen dazu, nicht die erste (26.12.2026: ein von vier Einsätzen genannt). (Eintrag, Zeilen) oder ("", [])."""
    if not _AUFZAEHL_FRAGE.search(frage):
        return "", []
    zeilen = _zeilen({n: t for n, t in texte.items() if n.lower().endswith((".xlsx", ".csv", ".docx"))})
    for wort in dict.fromkeys(re.findall(r"[A-ZÄÖÜa-zäöüß][\wäöüß-]{2,}", frage)):
        if wort.casefold() in _STOP:
            continue
        treffer = [z for z in zeilen if any(t.strip().casefold() == wort.casefold() for t in (z["teile"] if len(z["teile"]) > 1 else z["text"].split("|")))]
        if 2 <= len(treffer) <= AUFZAEHLUNG:
            return next(t.strip() for z in treffer[:1] for t in z["text"].split("|") if t.strip().casefold() == wort.casefold()), treffer
    return "", []


def _nummern_berichtigt(antwort: str, stellen: list[dict]) -> str:
    """„Absatz 4“, obwohl das zitierte Wort in Absatz 3 steht (26.12.2026): Zeigt ein Zitat auf genau einen Absatz, gilt dessen Nummer. Ein „§ 5 Absatz 2“ ist eine Zählung des Dokuments und bleibt."""
    absaetze = {z["ort"]["absatz"] for z in stellen if "absatz" in z["ort"]}
    genannt = list(re.finditer(r"(?<!\d )\bAbsatz (\d+)\b", antwort))
    if len(absaetze) != 1 or len(genannt) != 1 or re.search(r"§\s*\d+\w?\s*$", antwort[:genannt[0].start()]):
        return antwort
    (richtig,) = absaetze
    return antwort[:genannt[0].start(1)] + str(richtig) + antwort[genannt[0].end(1):]


def ohne_erfundene_orte(antwort: str, stellen: list[dict], texte: dict[str, str]) -> str:
    """Ortsangaben des Modells, die nicht zu den bestimmten Stellen passen: falsche Seite ersetzt, erfundene Zeilennummer entfernt. Ohne sichere Stelle bleibt nur weg, was das Modell nicht wissen kann (Zeilen einer PDF
    oder Word-Datei stehen nicht in dem Text, den es liest)."""
    seiten = {z["ort"]["seite"] for z in stellen if "seite" in z["ort"]}
    zeilen = {z["ort"].get("zeile") for z in stellen}
    if len(seiten) == 1 and len(re.findall(r"\bSeite \d+", antwort)) == 1:  # bei zwei Seitenangaben ist nicht zu sagen, welche zu welcher Stelle gehört (25.12.2026: eine richtige „Seite 2“ wurde sonst „Seite 1“)
        (richtig,) = seiten
        antwort = re.sub(r"\b(Seite) (\d+)", lambda m: f"{m[1]} {richtig}" if int(m[2]) not in seiten else m[0], antwort)
    if not any(n.lower().endswith(".xlsx") for n in texte):
        antwort = re.sub(r",? (?:auf |in )?Zeilen? (\d+)(?: des Dokuments)?", lambda m: m[0] if int(m[1]) in zeilen else "", antwort)
    return antwort


def anfuegen(antwort: str, frage: str, texte: dict[str, str]) -> str:
    """Die Antwort mit den Fundstellen des Programms darunter. Ohne sichere Stelle steht das nur da, wenn die Person nach der Stelle gefragt hat."""
    stellen = finde(antwort, frage, texte)
    antwort = ohne_erfundene_orte(antwort, stellen, texte)
    if any(_glatt(next(g for g in m.groups() if g)) in _glatt(z["text"]) for m in _ZITAT.finditer(antwort) for z in stellen):
        antwort = _nummern_berichtigt(antwort, stellen)
    eintrag, alle = alle_zeilen(frage, texte) if stellen or _ORTSFRAGE.search(frage) else ("", [])
    if stellen or alle:
        kopf = f"Alle Zeilen mit „{eintrag}“ ({len(alle)}, vom Programm bestimmt):" if alle else f"{'Fundstelle' if len(stellen) == 1 else 'Fundstellen'} (vom Programm bestimmt):"
        eintraege = [f"- {z['datei']}, {_ort(z)}: „{z['text'] if len(z['text']) <= AUSZUG else z['text'][:AUSZUG].rsplit(' ', 1)[0] + ' …'}“" for z in alle or stellen]
        return "\n".join([antwort, "", kopf, *eintraege])
    if _ORTSFRAGE.search(frage) and not _VERNEINT.search(antwort):
        return f"{antwort}\n\nDie genaue Stelle im Dokument konnte das Programm nicht sicher bestimmen."
    return antwort
