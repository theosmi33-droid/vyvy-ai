"""Wie groß muss das Fenster der Ordnerfrage sein? Suche mit dem echten Embedding-Modell über erfundene Unterlagen, ohne Sprachmodell.

    python tools/live/ordner_suche.py --modell F.gguf --out aus/suche.json

Zu jeder Frage stehen die Zeilen fest, die zur Antwort nötig sind. Gezählt wird, ob sie bei einer Obergrenze von N Zeichen für die ganze Anfrage an das Modell darin stehen.
Die Wartezeit einer Ordnerfrage wächst fast ganz mit dieser Anfrage. Richtigkeit des Sprachmodells wird hier nicht gemessen."""

from __future__ import annotations

import argparse
import json
import sqlite3
import statistics
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

import ordner_einbetter as OE  # noqa: E402

from vyvy_core import mikro_fundstelle as MF  # noqa: E402
from vyvy_core import ordner_index as I  # noqa: E402
from vyvy_core import ordner_rag as R  # noqa: E402
from vyvy_core.auth import Identity  # noqa: E402

WER = Identity("u1", "m1", frozenset({"buero"}))
HEUTE = "2026-12-28"
GRENZEN = (7000, 6000, 5000, 4000, 3000)
ABSCHNITTE = (1200, 800, 500)  # Zeichen je Abschnitt im Index
SAETZE = {"synonym": ("synonym",), "lang": ("lang",), "zusammen": ("synonym", "lang")}


def satz(namen: tuple[str, ...]) -> tuple[list[dict], list[dict]]:
    teile = [json.loads((ROOT / "tests" / "daten" / f"ordnersuche_{n}.json").read_text(encoding="utf-8")) for n in namen]
    return [d for t in teile for d in t["dokumente"]], [f for t in teile for f in t["fragen"] if f.get("noetig")]


def schreibe(ordner: Path, dokumente: list[dict]) -> dict[str, str]:
    """Jede Unterlage als Word-Datei; zurück: ursprünglicher Name → Dateiname im Ordner."""
    from docx import Document

    ordner.mkdir(parents=True)
    namen = {}
    for d in dokumente:
        namen[d["datei"]] = d["datei"].rsplit(".", 1)[0] + ".docx"
        w = Document()
        for zeile in d["zeilen"]:
            w.add_paragraph(zeile)
        w.save(ordner / namen[d["datei"]])
    return namen


def enthaelt(zeilen: list[dict], datei: str, noetig: list[str]) -> bool:
    eigene = [z for z in zeilen if z["datei"] == datei or z["datei"].startswith("Datei ")]  # „Datei N“: der Name wurde nicht gezeigt
    text = " ".join(" ".join(z["text"].split()) for z in eigene)
    return all(" ".join(n.split()) in text for n in noetig)


def messe(rag: R.OrdnerRag, fragen: list[dict], namen: dict[str, str]) -> list[dict]:
    c = sqlite3.connect(rag.db)
    try:
        index = [z for (zeilen, datei) in c.execute("SELECT zeilen, datei FROM abschnitt") for z in [{"datei": datei, "text": x["text"]} for x in json.loads(zeilen)]]
    finally:
        c.close()
    voll = MF.MAX_ZEICHEN
    ergebnisse = []
    try:
        for f in fragen:
            datei = namen[f["datei"]]
            passagen = rag.search(WER, f["frage"], k=R.STELLEN)
            e = {"id": f["id"], "im_index": enthaelt(index, datei, f["noetig"]), "grenzen": {}}
            for grenze in GRENZEN:
                MF.MAX_ZEICHEN = grenze
                u = R.unterlagen(passagen, f["frage"], [], HEUTE)
                e["grenzen"][str(grenze)] = {"da": enthaelt(u.zeilen, datei, f["noetig"]), "zeichen": sum(len(m["content"]) for m in MF.nachrichten(u.zeilen, f["frage"], [], HEUTE)), "zeilen": len(u.zeilen)}
            ergebnisse.append(e)
    finally:
        MF.MAX_ZEICHEN = voll
    return ergebnisse


def tabelle(alle: dict[str, list[dict]]) -> str:
    zeilen = ["| Satz | Fragen | nötige Zeilen im Index | " + " | ".join(f"bis {g} Zeichen" for g in GRENZEN) + " |", "|---" * (3 + len(GRENZEN)) + "|"]
    for name, werte in alle.items():
        zellen = [f"{sum(e['grenzen'][str(g)]['da'] for e in werte)} (Median {statistics.median(e['grenzen'][str(g)]['zeichen'] for e in werte):.0f})" for g in GRENZEN]
        zeilen.append(f"| {name} | {len(werte)} | {sum(e['im_index'] for e in werte)} | " + " | ".join(zellen) + " |")
    return "\n".join(zeilen)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--modell", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    aufruf, arbeit = OE.server_aufruf()
    einbetter = I.Einbetter.festgelegt(aufruf, a.modell.resolve(), arbeitsordner=arbeit)
    alle = {}
    with tempfile.TemporaryDirectory() as t:
        for name, teile in SAETZE.items():
            dokumente, fragen = satz(teile)
            namen = schreibe(Path(t) / name / "ordner", dokumente)
            rag = R.OrdnerRag(Path(t) / name / "index", einbetter, mandant="m1", rollen=frozenset({"buero"}))
            rag.verknuepfe(Path(t) / name / "ordner")
            for groesse in ABSCHNITTE:
                I.ABSCHNITT_MAX = groesse
                I.loesche(rag.db)
                if not I.aktualisiere(rag.ordner, rag.db, einbetter):  # in diesem Prozess, damit die Größe gilt
                    raise SystemExit(f"{name}: nicht alles eingelesen")
                alle[f"{name}, Abschnitte bis {groesse}"] = messe(rag, fragen, namen)
                print(f"{name}: {len(fragen)} Fragen mit Abschnitten bis {groesse} gemessen", flush=True)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(alle, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(tabelle(alle))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
