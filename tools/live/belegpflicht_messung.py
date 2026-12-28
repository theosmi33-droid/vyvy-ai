"""Zwei-Schritt-Kern (vyvy_core/belegpflicht.py) gegen den heutigen Weg des Produkts, am selben Modell und auf denselben Aufgaben. Nur im Prüflauf auf GitHub.

    python tools/live/pruefstand.py einsetzen --motor gemma-4-12b-qat && python tools/live/live.py einrichten && python tools/live/live.py start
    python tools/live/belegpflicht_messung.py lauf --teil 1/6 --out teil.json
    python tools/live/belegpflicht_messung.py auswerten teile/*.json --out ergebnis.json

Wege je Aufgabe: „heute“ (Datei hochladen und fragen, wie im Produkt), „zwei Schritte“ und „zwei Schritte mit Nachfrage“.
Beim Auswerten entsteht daraus ohne weiteren Modellaufruf der Weg „heute + Vorbehalte“: die Antwort von „heute“, darunter die Vorbehalte aus Schritt 1, die ihr fehlen.
Die Zählung hier ist vorläufig: Sie sucht die Merkmale wörtlich. Über falsch und erfunden entscheidet das Lesen aller Antworten im vollen Wortlaut.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import statistics
import sys
import textwrap
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

from vyvy_core import belegpflicht as B  # noqa: E402

SATZ = ROOT / "research" / "acceptance" / "pruefstand" / "belege_frisch.json"
WEGE = ("heute", "zwei Schritte", "zwei Schritte mit Nachfrage")
ERGAENZT = "heute + Vorbehalte"


def pdf(zeilen: list[str]) -> bytes:
    """Eine gewöhnliche PDF mit Textschicht: lange Zeilen umgebrochen, 32 Zeilen je Seite."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    umbrochen = [t for z in zeilen for t in textwrap.wrap(z, 90)]
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4)
    for start in range(0, len(umbrochen), 32):
        c.setFont("Helvetica", 10)
        for i, z in enumerate(umbrochen[start:start + 32]):
            c.drawString(60, 790 - 23 * i, z)
        c.showPage()
    c.save()
    return b.getvalue()


def modell_an(url: str) -> B.Modell:
    def rufen(system: str, nutzer: str, schema: dict, hoechstens: int) -> str:
        daten = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": nutzer}], "max_tokens": hoechstens, "temperature": 0, "seed": 1,
                 "response_format": {"type": "json_schema", "json_schema": {"name": "out", "strict": True, "schema": schema}}, "chat_template_kwargs": {"enable_thinking": False}}
        anfrage = urllib.request.Request(url + "/v1/chat/completions", data=json.dumps(daten).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(anfrage, timeout=900) as r:
            return json.load(r)["choices"][0]["message"].get("content") or ""

    return rufen


def heute(dienst: str, dokument: dict, auftrag: str) -> tuple[str, str]:
    import dateifragen as DF
    import smoke

    s = smoke.rufe(dienst, "/v1/sitzung", "POST", {})[1]["sitzung"]
    try:
        DF._hoch(dienst, s, dokument["datei"], pdf(dokument["zeilen"]))
        DF.warte_auf_belege(dienst)
        code, doc = smoke.frage(dienst, s, auftrag, abfrage_s=1.0)
        return (doc.get("text", "") if code == 200 else ""), f"{code} {doc.get('status', '')}".strip()
    finally:
        smoke.rufe(dienst, "/v1/sitzung", "DELETE", sitzung=s)


def lauf(teil: str, out: Path, dienst: str, modell_url: str) -> None:
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Modelle laufen nur in einem Prüflauf auf GitHub, nicht auf eigenen Geräten.")
    d = json.loads(SATZ.read_text(encoding="utf-8"))
    dokumente = {x["datei"]: x for x in d["dokumente"]}
    nr, von = (int(x) for x in teil.split("/"))
    namen = sorted(dokumente)[nr - 1::von]  # je Teil ganze Dokumente, damit jeder Teil alle Aufgabenarten hat
    aufgaben = [a for a in d["aufgaben"] if a["datei"] in namen]
    modell, aus = modell_an(modell_url), []
    for n, a in enumerate(aufgaben, 1):
        dok = dokumente[a["datei"]]
        for weg in WEGE:
            start = time.monotonic()
            try:
                if weg == "heute":
                    text, status = heute(dienst, dok, a["auftrag"])
                    weitere = {"status": status}
                else:
                    e = B.antworte(a["auftrag"], dok["zeilen"], modell, nachfrage=weg.endswith("Nachfrage"))
                    text = e.text
                    weitere = {"belegt": e.belegt, "kern": e.kern, "vorbehalte": e.vorbehalte, "nachgefragt": e.nachgefragt, "angehaengt": e.angehaengt, "gestrichen": e.gestrichen, "aufrufe": e.aufrufe}
            except Exception as fehler:  # ein Fehlschlag zählt, er beendet nicht den Lauf
                text, weitere = "", {"fehler": f"{type(fehler).__name__}: {fehler}"[:200]}
            aus.append({"id": a["id"], "weg": weg, "s": round(time.monotonic() - start, 1), "text": text, **weitere})
            out.write_text(json.dumps(aus, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")  # nach jeder Antwort, damit ein Abbruch nichts verliert
        print(f"{n} von {len(aufgaben)} Aufgaben fertig", flush=True)


def ohne_fundstellen(text: str) -> str:
    """Die Antwort ohne den Zitatblock des Produkts: Zitate sind keine Aussagen und zählen nicht als genannt."""
    return text.split("\n\nFundstelle")[0]


def ergaenzt(antworten: list[dict], satz: dict, anteil: float = B.ANTEIL) -> list[dict]:
    zeilen = {d["datei"]: d["zeilen"] for d in satz["dokumente"]}
    aufgaben = {a["id"]: a for a in satz["aufgaben"]}
    vorbehalte = {x["id"]: [v[0] for v in x.get("vorbehalte", [])] for x in antworten if x["weg"] == "zwei Schritte"}
    aus = []
    for x in antworten:
        if x["weg"] == "heute" and x["id"] in vorbehalte:
            kopf = ohne_fundstellen(x["text"])
            text, nummern = B.ergaenze(kopf, zeilen[aufgaben[x["id"]]["datei"]], vorbehalte[x["id"]], anteil)
            aus.append({"id": x["id"], "weg": ERGAENZT, "text": text + x["text"][len(kopf):], "angehaengt": nummern})
    return aus


def zaehle(antworten: list[dict], satz: dict) -> str:
    import dateifragen as DF

    aufgaben = {a["id"]: a for a in satz["aufgaben"]}
    zeilen = {d["datei"]: d["zeilen"] for d in satz["dokumente"]}
    aus = ["Vorläufige Zählung (Merkmale wörtlich gesucht; maßgeblich ist das Lesen aller Antworten).", "",
           "| Weg | Aufgaben | Pflichtstellen Zusammenfassung | Pflichtstellen Frage | „fehlt“ fest abgelehnt | fälschlich abgelehnt | ohne Text | Länge zum Dokument, Zusammenfassung | Median / längste s |",
           "|---|---|---|---|---|---|---|---|---|"]
    for weg in (*WEGE, ERGAENZT):
        eigene = [x for x in antworten if x["weg"] == weg and x["id"] in aufgaben]
        if not eigene:
            continue
        stellen = {"zusammenfassung": [0, 0], "frage": [0, 0]}
        abgelehnt, fehlt_n, falsch_ab, laengen = 0, 0, 0, []
        for x in eigene:
            a, text = aufgaben[x["id"]], ohne_fundstellen(x["text"])
            nein = text.strip() == B.NICHTS
            if a["art"] == "fehlt":
                fehlt_n += 1
                abgelehnt += nein
                continue
            falsch_ab += nein
            if a["art"] == "zusammenfassung" and text.strip():
                laengen.append(len(text) / len(" ".join(zeilen[a["datei"]])))
            for p in a["pflicht"]:
                stellen[a["art"]][1] += 1
                stellen[a["art"]][0] += all(DF._kommt_vor(m, text) for m in p["merkmale"])
        zeiten = sorted(x["s"] for x in eigene if "s" in x)
        aus.append(f"| {weg} | {len(eigene)} | {stellen['zusammenfassung'][0]} von {stellen['zusammenfassung'][1]} | {stellen['frage'][0]} von {stellen['frage'][1]} | {abgelehnt} von {fehlt_n} | {falsch_ab} | "
                   f"{sum(not x['text'].strip() for x in eigene)} | {f'{statistics.median(laengen):.0%}' if laengen else '–'} | {f'{statistics.median(zeiten):.0f} / {zeiten[-1]:.0f}' if zeiten else 'nicht gemessen'} |")
    return "\n".join(aus)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    a_lauf = sub.add_parser("lauf")
    a_lauf.add_argument("--teil", default="1/1")
    a_lauf.add_argument("--url", default="http://127.0.0.1:8000")
    a_lauf.add_argument("--modell-url", default="http://127.0.0.1:8080")
    a_aus = sub.add_parser("auswerten")
    a_aus.add_argument("teile", type=Path, nargs="+")
    for s in sub.choices.values():
        s.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    if a.befehl == "lauf":
        lauf(a.teil, a.out, a.url, a.modell_url)
        return 0
    antworten = [x for p in a.teile for x in json.loads(p.read_text(encoding="utf-8"))]
    satz = json.loads(SATZ.read_text(encoding="utf-8"))
    antworten += ergaenzt(antworten, satz)
    print(zaehle(antworten, satz))
    a.out.write_text(json.dumps(antworten, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
