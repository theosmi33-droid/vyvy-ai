"""Was bringt das Lesen in zwei Stufen, und mit welcher Einstellung liest der Modellserver die Eingabe am schnellsten? Echtes Embedding- und Sprachmodell über die erfundenen Unterlagen der Ordnersuche.

    python tools/live/ordner_tempo.py prefill --modell F.gguf --out aus/prefill.json
    python tools/live/ordner_tempo.py stufen --modell F.gguf --je 24 --fremd 12 --out aus/stufen.json
beide nur im Prüflauf auf GitHub (Sprachmodell vorher einsetzen und einrichten).

stufen: jede Frage zweimal durch `ordner_rag.antworte`, in einem Durchgang und in zwei Stufen, ohne gespeicherten Vorspann. Fremde Fragen sind die des anderen Satzes: Dazu sollte in diesem Ordner nichts gezeigt werden
(die Themen überschneiden sich teils; aussagekräftig ist der Unterschied zwischen beiden Arten des Lesens).
prefill: dieselben vier Anfragen je Einstellung (die erste zählt nicht); gemessen wird nur das Einlesen und der Speicher, ohne Speichergrenze."""

from __future__ import annotations

import argparse
import json
import random
import re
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

SAETZE = ("synonym", "lang")
WEGE = {"ein Durchgang": None, "zwei Stufen": R.STUFE_1}


def einstellungen(logisch: int) -> dict[str, dict[str, str]]:
    kerne = str(max(1, logisch // 2))
    return {"wie bisher gemessen": {}, "ubatch 32 (Betriebsprofil)": {"-ub": "32"}, "ubatch 512": {"-b": "512", "-ub": "512"},
            f"{kerne} Threads": {"-t": kerne}, f"{kerne} Threads, Einlesen mit {logisch}": {"-t": kerne, "-tb": str(logisch)}}


def zeilen_der_anfrage(nachrichten: list[dict]) -> list[dict]:
    """Die nummerierten Zeilen, wie das Modell sie bekam: damit sich die gewählten Nummern zuordnen lassen."""
    datei, aus = "", []
    for z in nachrichten[1]["content"].split("\n"):
        if z.startswith("Datei: "):
            datei = z[7:]
        elif re.match(r"\d+: ", z):
            aus.append({"datei": datei, "text": z.split(": ", 1)[1]})
    return aus


class Merker:
    """Reicht an das Modell durch, ohne gespeicherten Vorspann, und behält je Aufruf Zeilen und Zeiten."""

    liest_mit = True

    def __init__(self, modell) -> None:
        self.modell, self.rufe = modell, []

    def complete(self, nachrichten, **kw):
        t0 = time.monotonic()
        c = self.modell.complete(nachrichten, cache=False, **kw)
        self.rufe.append({"zeilen": zeilen_der_anfrage(nachrichten), "s": round(time.monotonic() - t0, 2), "token": c.prompt_tokens, "prefill_s": round((c.timings or {}).get("prompt_ms", 0) / 1000, 2)})
        return c


def frage_einmal(rag, merker: Merker, f: dict, datei: str | None, stufe1: int | None) -> dict:
    """Eine Ordnerfrage wie im Dienst. `datei` None: eine fremde Frage."""
    merker.rufe, rag.fenster, vorschau = [], R.FENSTER_MAX, []
    t0 = time.monotonic()
    e = R.antworte(rag, merker, OS.WER, f["frage"], OS.HEUTE, stufe1=stufe1, melde=lambda m: vorschau.append(time.monotonic() - t0) if m["art"] == "vorschau" else None)
    s = time.monotonic() - t0
    gewaehlt = [merker.rufe[-1]["zeilen"][n - 1] for n in e.wahl] if e.status == "ok" else []
    return {"id": f["id"], "eigen": datei is not None, "status": e.status, "gesamt_s": round(s, 2), "vorschau_s": round(vorschau[0], 2) if vorschau else None, "stufen": len(merker.rufe),
            "da": datei is not None and OS.enthaelt([z for r in merker.rufe for z in r["zeilen"]], datei, f["noetig"]), "genannt": bool(gewaehlt) and datei is not None and OS.enthaelt(gewaehlt, datei, f["noetig"]),
            "rufe": [{k: v for k, v in r.items() if k != "zeilen"} for r in merker.rufe]}


def tabelle(werte: list[dict]) -> str:
    aus = ["| Lesen | Fragen | Anzahl | nötige Zeilen gelesen | nötige Zeilen genannt | anderes gezeigt | nichts gezeigt | Zeit oder Fehler | Median s | 90 % s | längste s | nach Stufe 1 fertig |", "|---" * 12 + "|"]
    for weg in dict.fromkeys(w["weg"] for w in werte):
        for eigen, art in ((True, "zum Ordner"), (False, "fremde"), (None, "alle")):
            x = [w for w in werte if w["weg"] == weg and (eigen is None or w["eigen"] == eigen)]
            if not x:
                continue
            zeiten = sorted(w["gesamt_s"] for w in x)
            aus.append(f"| {weg} | {art} | {len(x)} | {sum(w['da'] for w in x)} | {sum(w['genannt'] for w in x)} | {sum(w['status'] == 'ok' and not w['genannt'] for w in x)} | {sum(w['status'] == 'keine' for w in x)} | "
                       f"{sum(w['status'] not in ('ok', 'keine') for w in x)} | {statistics.median(zeiten):.1f} | {zeiten[max(0, -(-len(zeiten) * 9 // 10) - 1)]:.1f} | {zeiten[-1]:.1f} | {sum(w['stufen'] == 1 for w in x)} |")
    vorschau = [w["vorschau_s"] for w in werte if w["vorschau_s"] is not None]
    if vorschau:
        aus.append(f"\nVorschau aus der Suche nach Median {statistics.median(vorschau):.1f} s, längstens {max(vorschau):.1f} s (Embedding-Modell je Frage gestartet, Sprachmodell geladen).")
    return "\n".join(aus)


def _ordner(t: Path, einbetter, name: str):
    dokumente, fragen = OS.satz((name,))
    namen = OS.schreibe(t / name / "ordner", dokumente)
    rag = R.OrdnerRag(t / name / "index", einbetter, mandant="m1", rollen=frozenset({"buero"}))
    rag.verknuepfe(t / name / "ordner")
    rag.gib_frei(".")
    rag.indexiere_start()
    if not rag.warte(1800):
        raise SystemExit(f"{name}: nicht alles eingelesen: {rag.fehler}")
    return rag, namen, fragen


def _einbetter(modell_datei: Path):
    import ordner_einbetter as OE

    aufruf, arbeit = OE.server_aufruf()
    return I.Einbetter.festgelegt(aufruf, modell_datei.resolve(), arbeitsordner=arbeit)


def _schreibe(out: Path, doc: dict) -> None:
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _kopf() -> dict:
    return {"commit": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip(), "werte": []}


def stufen(modell_datei: Path, je: int, fremd: int, out: Path) -> None:
    import mikro_fundstelle as W

    from vyvy_core.llm import LlamaServer

    einbetter, doc = _einbetter(modell_datei), _kopf()
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        ordner = {name: _ordner(Path(t), einbetter, name) for name in SAETZE}
        server = W.Server(out.with_suffix(".server.log"))  # erst jetzt: beim Einlesen läuft kein Sprachmodell
        merker = Merker(LlamaServer(f"http://127.0.0.1:{W.PORT}", 600))
        try:
            for name, andere in (SAETZE, SAETZE[::-1]):
                rag, namen, fragen = ordner[name]
                aufgaben = [(f, namen[f["datei"]]) for f in random.Random(17).sample(fragen, min(je, len(fragen)))]
                aufgaben += [(f, None) for f in random.Random(23).sample(ordner[andere][2], min(fremd, len(ordner[andere][2])))]
                for nr, (f, datei) in enumerate(aufgaben):
                    for weg in list(WEGE)[:: 1 if nr % 2 else -1]:  # abwechselnd, wer zuerst dran ist
                        doc["werte"].append({"weg": weg, "satz": name, **frage_einmal(rag, merker, f, datei, WEGE[weg])})
                        print(json.dumps(doc["werte"][-1], ensure_ascii=False), flush=True)
                        doc["speicher_gib"] = server.speicher()
                        _schreibe(out, doc)
        finally:
            server.stopp()
    print(tabelle(doc["werte"]))


def prefill(modell_datei: Path, out: Path) -> None:
    import live
    import mikro_fundstelle as W

    from vyvy_core.llm import LlamaServer

    einbetter, doc = _einbetter(modell_datei), _kopf()
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        rag, _, fragen = _ordner(Path(t), einbetter, "lang")
        anfragen = []
        for f in random.Random(31).sample(fragen, 4):
            u = R.unterlagen(rag.search(OS.WER, f["frage"], k=R.STELLEN), f["frage"], [], OS.HEUTE)
            anfragen.append((MF.nachrichten(u.zeilen, f["frage"], [], OS.HEUTE), MF.schema(len(u.zeilen))))
        for titel, ersetze in einstellungen(live.threads()).items():
            server = W.Server(out.with_suffix(".server.log"), ersetze=ersetze)
            modell = LlamaServer(f"http://127.0.0.1:{W.PORT}", 600)
            try:
                for nr, (nachrichten, schema) in enumerate(anfragen):
                    c = modell.complete(nachrichten, schema=schema, max_tokens=1, cache=False)
                    if nr:  # die erste Anfrage lädt die Seiten der Modelldatei
                        tm = c.timings or {}
                        doc["werte"].append({"einstellung": titel, "token": tm.get("prompt_n", 0), "s": round(tm.get("prompt_ms", 0) / 1000, 2), "speicher_gib": server.speicher()})
                        print(json.dumps(doc["werte"][-1], ensure_ascii=False), flush=True)
                        _schreibe(out, doc)
            finally:
                server.stopp()
    print("| Einstellung | Token je Sekunde beim Einlesen | fest belegt GiB | höchstens im RAM GiB |\n|---|---|---|---|")
    for titel in dict.fromkeys(w["einstellung"] for w in doc["werte"]):
        x = [w for w in doc["werte"] if w["einstellung"] == titel]
        print(f"| {titel} | {sum(w['token'] for w in x) / max(0.001, sum(w['s'] for w in x)):.1f} | {max(w['speicher_gib'].get('RssAnon', 0) for w in x)} | {max(w['speicher_gib'].get('VmHWM', 0) for w in x)} |")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    for name in ("prefill", "stufen"):
        la = sub.add_parser(name)
        la.add_argument("--modell", type=Path, required=True)
        la.add_argument("--out", type=Path, required=True)
        if name == "stufen":
            la.add_argument("--je", type=int, default=24, help="Fragen zum Ordner je Satz (zwei Sätze)")
            la.add_argument("--fremd", type=int, default=12, help="Fragen des anderen Satzes je Satz")
    a = ap.parse_args(argv)
    if a.befehl == "prefill":
        prefill(a.modell, a.out)
    else:
        stufen(a.modell, a.je, a.fremd, a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
