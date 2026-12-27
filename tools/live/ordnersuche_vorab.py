"""Vorab-Messung zur Ordner-Wissensschicht: Wie oft verfehlt reines SQLite FTS5 die nötige Stelle in deutschen Unterlagen?

    python tools/live/ordnersuche_vorab.py --out ordnersuche.json

Ohne Modell. Kein Index-Modul für das Produkt: Der Index entsteht im Arbeitsspeicher und verfällt mit dem Lauf.

Alle Unterlagen liegen zusammen in einem Index (wie ein verknüpfter Ordner), gelesen über den Weg samt Sperren (vyvy_core/mikro_lesen.py). Je Frage gehen die bestplatzierten
Abschnitte bis zur Zeichengrenze weiter; „gefunden“ heißt: alle nötigen Zeilen sind darin. Aufgaben, deren nötige Zeile schon beim Lesen oder Sperren wegfällt, werden gezählt und nicht gewertet.

Zwei Sätze, getrennt ausgewiesen:
  vorhanden  die Fragen des 200er-Satzes (research/acceptance/pruefstand/zeilenwahl200*.json), ohne Blick auf die Suche entstanden
  gezielt    research/acceptance/pruefstand/ordnersuche_gezielt.json, selbst geschrieben und absichtlich schwer (Zusammensetzungen, Synonyme)
Fragen, die ohne den Dateinamen mehrdeutig sind, zählen in einem großen Ordner als Fehlschlag; deshalb zwei Ordnergrößen.
"""

from __future__ import annotations

import argparse
import collections
import json
import random
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

import mikro_fundstelle as W  # noqa: E402

from vyvy_core import mikro_lesen as L  # noqa: E402

PRUEFSTAND = ROOT / "research" / "acceptance" / "pruefstand"
ABSCHNITT = 600  # Zeichen
GRENZEN = (7_000, 3_000)
STOPP = frozenset("""der die das den dem des ein eine einen einem einer eines und oder aber auch als am an auf aus bei beim bin bis da dass denn dies diese dieser dieses doch dort du durch er es für
gibt hat habe haben hier ich ihr ihre im in ins ist kann können man mein meine mit muss müssen nach nicht noch nun nur ob ohne sein seine sich sie sind so soll sollen über um uns unser unter vom von
vor wann war was weil welche welchem welchen welcher welches wem wen wer werden wie wieviel wird wir wo wohin wurde zu zum zur viel viele hoch lange oft gilt""".split())


def woerter(text: str) -> list[str]:
    return [w for w in re.findall(r"[^\W_]+", text.casefold()) if len(w) >= 2 and w not in STOPP]


def anfrage(frage: str, art: str) -> str:
    """Die Suchanfrage je Spielart; leer, wenn nichts Suchbares bleibt."""
    ws = woerter(frage)
    if art == "wort":
        teile = [f'"{w}"' for w in ws]
    elif art == "praefix":
        teile = [f'"{w}"*' if len(w) >= 5 else f'"{w}"' for w in ws]
    elif art == "trigramm":
        teile = [f'"{w}"' for w in ws if len(w) >= 3]
    else:  # teilstueck: lange Wörter als ihre Stücke zu fünf Zeichen
        teile = [f'"{w[i:i + 5]}"' for w in ws if len(w) >= 3 for i in range(max(1, len(w) - 4))]
    return " OR ".join(dict.fromkeys(teile))


ARTEN = {"wort": "unicode61 remove_diacritics 2", "praefix": "unicode61 remove_diacritics 2", "trigramm": "trigram", "teilstueck": "trigram"}


def abschnitte(zeilen: list[tuple[str, str]]) -> list[dict]:
    """Aufeinanderfolgende Zeilen derselben Datei, bis etwa ABSCHNITT Zeichen. zeilen: (Datei, Text)."""
    aus: list[dict] = []
    for datei, text in zeilen:
        if aus and aus[-1]["datei"] == datei and len(aus[-1]["text"]) + len(text) < ABSCHNITT:
            aus[-1]["text"] += "\n" + text
        else:
            aus.append({"datei": datei, "text": text})
    return aus


def index(teile: list[dict], tokenizer: str) -> sqlite3.Connection:
    c = sqlite3.connect(":memory:")
    c.execute(f"CREATE VIRTUAL TABLE t USING fts5(text, tokenize='{tokenizer}')")
    c.executemany("INSERT INTO t(rowid, text) VALUES (?, ?)", [(i, a["text"]) for i, a in enumerate(teile)])
    return c


def auswahl(c: sqlite3.Connection, teile: list[dict], frage: str, art: str, grenze: int) -> list[dict]:
    q = anfrage(frage, art)
    if not q:
        return []
    gewaehlt, laenge = [], 0
    for (i,) in c.execute("SELECT rowid FROM t WHERE t MATCH ? ORDER BY bm25(t), rowid", (q,)):
        if laenge + len(teile[i]["text"]) > grenze:
            break
        gewaehlt.append(teile[i])
        laenge += len(teile[i]["text"])
    return gewaehlt


def _glatt(t: str) -> str:
    return "".join(x for x in t.casefold() if x.isalnum())


def ursache(frage: str, abschnitt: str) -> str:
    """Warum die Stelle fehlt, aus den Wörtern bestimmt: stehen sie gleich, als Teil eines Wortes oder gar nicht im Abschnitt?"""
    q, a = set(woerter(frage)), set(woerter(abschnitt))
    if q & a:
        return "gleiches Wort, aber andere Abschnitte lagen vorn"
    if any(len(x) >= 4 and len(y) >= 4 and (x[:5] in y or y[:5] in x) for x in q for y in a):
        return "nur Wortteil gleich (Zusammensetzung, Beugung)"
    return "kein gemeinsames Wort (Synonym, Umschreibung)"


def messe(dokumente: dict[str, list[str]], aufgaben: list[dict], ordner: int | None, samen: int = 1) -> dict:
    """dokumente: Fall → gelesene Zeilen als „Datei\\tText“. aufgaben: {"fall", "frage", "noetig": [Texte]}. ordner: Zahl der Fälle im Index (None = alle)."""
    r = random.Random(samen)
    ergebnis = {(art, g): collections.Counter() for art in ARTEN for g in GRENZEN}
    zwischen: dict[tuple, tuple] = {}
    for n, f in enumerate(aufgaben):
        faelle = sorted(dokumente)
        if ordner and ordner < len(faelle):
            faelle = sorted(r.sample([x for x in faelle if x != f["fall"]], ordner - 1) + [f["fall"]])
        schluessel = tuple(faelle)
        if schluessel not in zwischen:
            teile = abschnitte([(f"{k}/{z.split(chr(9), 1)[0]}", z.split(chr(9), 1)[1]) for k in faelle for z in dokumente[k]])
            zwischen = {schluessel: (teile, {art: index(teile, t) for art, t in ARTEN.items()})}  # nur der letzte Ordner bleibt im Speicher
        teile, indizes = zwischen[schluessel]
        eigene = [a for a in teile if a["datei"].split("/", 1)[0] == f["fall"]]
        for (art, grenze), z in ergebnis.items():
            gewaehlt = auswahl(indizes[art], teile, f["frage"], art, grenze)
            da = _glatt(" ".join(a["text"] for a in gewaehlt if a["datei"].split("/", 1)[0] == f["fall"]))
            fehlt = [t for t in f["noetig"] if _glatt(t) not in da]
            z["aufgaben"] += 1
            z["gefunden"] += not fehlt
            if fehlt:
                stelle = next((a["text"] for a in eigene if _glatt(fehlt[0]) in _glatt(a["text"])), fehlt[0])
                z[ursache(f["frage"], stelle)] += 1
    return ergebnis


def _lies(dateien: list[tuple[str, bytes]]) -> list[str]:
    with tempfile.TemporaryDirectory() as t:
        pfade = []
        for name, inhalt in dateien:
            (Path(t) / name).write_bytes(inhalt)
            pfade.append(Path(t) / name)
        return [f"{z['datei']}\t{z['text']}" for z in L.lies(pfade).zeilen]


def satz_vorhanden() -> tuple[dict, list[dict], int]:
    import dateifragen as DF

    satz = json.loads((PRUEFSTAND / "zeilenwahl200.json").read_text(encoding="utf-8"))["faelle"]
    soll = json.loads((PRUEFSTAND / "zeilenwahl200_soll.json").read_text(encoding="utf-8"))["aufgaben"]
    dokumente, aufgaben, weg = {}, [], 0
    for fall in satz:
        dokumente[fall["id"]] = _lies([(d["name"], DF.baue(d)) for d in fall["dateien"]])
        gelesen = _glatt(" ".join(z.split("\t", 1)[1] for z in dokumente[fall["id"]]))
        for f in fall["fragen"]:
            s = soll[f["id"]]
            if not s["noetig"] or s["art"] != "text":
                continue
            if all(_glatt(t) in gelesen for t in s["texte"]):
                aufgaben.append({"fall": fall["id"], "frage": f["text"], "noetig": s["texte"]})
            else:
                weg += 1
    return dokumente, aufgaben, weg


def satz_gezielt() -> tuple[dict, list[dict]]:
    faelle = json.loads((PRUEFSTAND / "ordnersuche_gezielt.json").read_text(encoding="utf-8"))["faelle"]
    dokumente = {f["id"]: [f"{f['datei']}\t{z}" for z in f["zeilen"]] for f in faelle}
    return dokumente, [{"fall": f["id"], "frage": f["frage"], "noetig": [f["noetig"]], "art": f["art"]} for f in faelle]


def tabelle(name: str, ergebnis: dict) -> str:
    ursachen = ["gleiches Wort, aber andere Abschnitte lagen vorn", "nur Wortteil gleich (Zusammensetzung, Beugung)", "kein gemeinsames Wort (Synonym, Umschreibung)"]
    aus = [f"**{name}**", "", "| Spielart | Zeichen ans Modell | verfehlt (obere 95-%-Grenze) | Rangfolge | Wortteil | anderes Wort |", "|---|---|---|---|---|---|"]
    for (art, grenze), z in ergebnis.items():
        aus.append(f"| {art} | {grenze} | {W._quote(z['aufgaben'] - z['gefunden'], z['aufgaben'])} | " + " | ".join(str(z[u]) for u in ursachen) + " |")
    return "\n".join(aus)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    dokumente, aufgaben, weg = satz_vorhanden()
    gd, ga = satz_gezielt()
    laeufe = {f"vorhanden, Ordner mit allen {len(dokumente)} Fällen": messe(dokumente, aufgaben, None), "vorhanden, Ordner mit 20 Fällen": messe(dokumente, aufgaben, 20)}
    for art in ("zusammensetzung", "synonym"):  # die gezielten Sätze liegen zwischen den vorhandenen Unterlagen
        eigene = [x for x in ga if x["art"] == art]
        laeufe[f"gezielt: {art}, Ordner mit allen Unterlagen"] = messe({**dokumente, **gd}, eigene, None)
    print(f"Vorhandener Satz: {len(aufgaben)} Fragen gewertet, {weg} fallen schon beim Lesen oder Sperren weg.\n")
    print("\n\n".join(tabelle(n, e) for n, e in laeufe.items()))
    a.out.write_text(json.dumps({"gewertet": len(aufgaben), "beim_lesen_verloren": weg, "laeufe": {n: [{"art": art, "grenze": g, **z} for (art, g), z in e.items()] for n, e in laeufe.items()}}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
