"""Warum dauert die Ordnerfrage so lange, und was bringt ein kleineres Fenster? Echtes Embedding- und Sprachmodell über die erfundenen Unterlagen der Ordnersuche.

    python tools/live/ordner_tempo.py lauf --modell F.gguf --je 12 --out aus/tempo.json      nur im Prüflauf auf GitHub (Sprachmodell vorher einsetzen und einrichten)

Je Frage wird einmal gesucht und dann bei jeder Fenstergröße neu gewählt. Gemessen: Suchzeit, Einlesen der Anfrage durch das Modell (prefill) und Erzeugen getrennt, ob die nötigen Zeilen im Fenster stehen
und ob das Modell sie nennt. Der Vorspann des Servers bleibt zwischen den Aufrufen gespeichert, wie im Produkt."""

from __future__ import annotations

import argparse
import json
import random
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

import ordner_suche as OS  # noqa: E402

from vyvy_core import mikro_fundstelle as MF  # noqa: E402
from vyvy_core import ordner_index as I  # noqa: E402
from vyvy_core import ordner_rag as R  # noqa: E402

FENSTER = (6000, 4500, 3500)


def gewaehlt(zeilen: list[dict], wahl: list[int] | None, datei: str, noetig: list[str]) -> bool:
    return bool(wahl) and OS.enthaelt([zeilen[n - 1] for n in wahl], datei, noetig)


def tabelle(werte: list[dict]) -> str:
    aus = ["| Fenster | Fragen | nötige Zeilen im Fenster | vom Modell genannt | Suche Median s | Einlesen der Anfrage Median s | Erzeugen Median s | gesamt Median s | gesamt längste s | Token je Anfrage |", "|---" * 10 + "|"]
    for f in dict.fromkeys(w["fenster"] for w in werte):
        x = [w for w in werte if w["fenster"] == f]
        med = lambda k: statistics.median(w[k] for w in x)  # noqa: E731
        aus.append(f"| {f} | {len(x)} | {sum(w['da'] for w in x)} | {sum(w['genannt'] for w in x)} | {med('suche_s'):.1f} | {med('prefill_s'):.1f} | {med('erzeugen_s'):.1f} | {med('gesamt_s'):.1f} | {max(w['gesamt_s'] for w in x):.1f} | {med('token'):.0f} |")
    return "\n".join(aus)


def lauf(modell_datei: Path, je: int, out: Path) -> None:
    import mikro_fundstelle as W
    import ordner_einbetter as OE

    from vyvy_core.llm import LlamaServer

    aufruf, arbeit = OE.server_aufruf()
    einbetter = I.Einbetter.festgelegt(aufruf, modell_datei.resolve(), arbeitsordner=arbeit)
    out.parent.mkdir(parents=True, exist_ok=True)
    werte: list[dict] = []
    doc = {"commit": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip(), "werte": werte}
    with tempfile.TemporaryDirectory() as t:
        aufgaben = []
        for name in ("synonym", "lang"):
            dokumente, fragen = OS.satz((name,))
            namen = OS.schreibe(Path(t) / name / "ordner", dokumente)
            rag = R.OrdnerRag(Path(t) / name / "index", einbetter, mandant="m1", rollen=frozenset({"buero"}))
            rag.verknuepfe(Path(t) / name / "ordner")
            rag.indexiere_start()
            if not rag.warte(1800):
                raise SystemExit(f"{name}: nicht alles eingelesen: {rag.fehler}")
            for f in random.Random(17).sample(fragen, min(je, len(fragen))):
                t0 = time.monotonic()
                passagen = rag.search(OS.WER, f["frage"], k=R.STELLEN)
                aufgaben.append((f, namen[f["datei"]], passagen, time.monotonic() - t0))
        server = W.Server(out.with_suffix(".server.log"))  # erst jetzt: beim Einlesen und Suchen läuft kein Sprachmodell
        modell = LlamaServer(f"http://127.0.0.1:{W.PORT}", 600)
        try:
            for fenster in FENSTER:
                for f, datei, passagen, suche_s in aufgaben:
                    u = R.unterlagen(passagen, f["frage"], [], OS.HEUTE, fenster)
                    nachrichten = MF.nachrichten(u.zeilen, f["frage"], [], OS.HEUTE)
                    t0, wahl, tm, token = time.monotonic(), None, {}, 0
                    try:
                        c = modell.complete(nachrichten, schema=MF.schema(len(u.zeilen)), max_tokens=120)
                        wahl, tm, token = MF.lies_wahl(c.text, len(u.zeilen)), c.timings or {}, c.prompt_tokens or 0
                    except OSError as e:
                        print(f"{f['id']}: {type(e).__name__}", flush=True)
                    s = time.monotonic() - t0
                    werte.append({"id": f["id"], "fenster": fenster, "da": OS.enthaelt(u.zeilen, datei, f["noetig"]), "genannt": gewaehlt(u.zeilen, wahl, datei, f["noetig"]), "wahl": wahl, "suche_s": round(suche_s, 2),
                                  "prefill_s": round(tm.get("prompt_ms", 0) / 1000, 2), "erzeugen_s": round(tm.get("predicted_ms", 0) / 1000, 2), "modell_s": round(s, 2), "gesamt_s": round(s + suche_s, 2), "token": token})
                    doc["speicher_gib"] = server.speicher()
                    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
                    print(json.dumps(werte[-1], ensure_ascii=False), flush=True)
        finally:
            server.stopp()
    print(tabelle(werte))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    la = sub.add_parser("lauf")
    la.add_argument("--modell", type=Path, required=True)
    la.add_argument("--je", type=int, default=12, help="Fragen je Satz (zwei Sätze)")
    la.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    lauf(a.modell, a.je, a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
