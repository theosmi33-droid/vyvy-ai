"""Tempo-Hebel einzeln messen: dieselben Anfragen an den Modellserver, je Stufe ein anderer Schalter, alles auf derselben Maschine.

    python tools/live/tempo_hebel.py satz --out anfragen.json                      # ohne Modell: die Anfragen der 47 Aufgaben, wie der Dienst sie stellt
    python tools/live/tempo_hebel.py messen --anfragen anfragen.json --teil 1/4 --out basis.json
    python tools/live/tempo_hebel.py bericht basis=aus/1/basis.json,aus/2/basis.json umpacken=aus/1/umpacken.json,...

Gemessen wird nur der Modellserver: gelesene und geschriebene Token samt Zeit, der Speicher des Prozesses und ob die Antwort dieselbe bleibt. Die Anfragen kommen aus dem Replay eines vorhandenen
Berichts (tools/live/pruefstand.py); sie enthalten nur die erfundenen Aufgaben. Gleiche Antwort heißt: Das Urteil über die Aufgabe gilt weiter. Andere Antworten sind zu lesen, nicht zu zählen.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import shutil
import statistics
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "live")]

BERICHT = ROOT / "research" / "results" / "pruefstand-gemma-4-12b-qat-2026-12-26b.json"
SPEICHER = ("VmHWM", "VmRSS", "RssAnon", "RssFile", "VmSwap")


def satz(bericht: Path) -> list[dict]:
    """Jede Anfrage an das Modell mit ihrer Aufgabe: Replay des Berichts, die Anfragen werden mitgeschrieben statt beantwortet."""
    import pruefstand as P

    alt = json.loads(bericht.read_text(encoding="utf-8"))
    e = P.eintrag(alt["lauf"]["motor"])
    liste, faelle = P.lade()
    ordner = Path(tempfile.mkdtemp(prefix="vyvy-tempo-"))
    m = P.Mitschreiber(aufnahmen=alt["aufnahmen"], slot_ordner=ordner)
    P.smoke.FRIST_S = 900
    try:
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            P.lauf(m, faelle, liste, ordner, e, warte_vorspann_s=30, abfrage_s=0.05)
    finally:
        m.beenden()
        shutil.rmtree(ordner, ignore_errors=True)
    art = {a["id"]: a["art"] for a in alt["aufgaben"]}
    return [{"aufgabe": marke, "art": art[marke], "nr": n, "body": body} for marke in art for n, body in enumerate(m.anfragen.get(marke, []), 1)]


def vorspann_von(body: dict) -> str:
    """Anfragen mit gleichem Systemtext und gleicher Werkzeugliste teilen sich den Anfang; er wird einmal gerechnet, wie es der Dienst im Leerlauf tut."""
    system = [x for x in body["messages"] if x.get("role") == "system"]
    return hashlib.sha256(json.dumps([system, body.get("tools")], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def teile(anfragen: list[dict], n: int, block: int = 12) -> list[list[dict]]:
    """Auf n Maschinen: Anfragen mit gleichem Vorspann bleiben in Blöcken beisammen, der längste Block zuerst auf die leerste Maschine; jede Stufe einer Maschine rechnet dieselbe Teilmenge."""
    gruppen: dict[str, list[dict]] = {}
    for a in anfragen:
        gruppen.setdefault(vorspann_von(a["body"]), []).append(a)
    laenge = lambda g: sum(len(json.dumps([x for x in a["body"]["messages"] if x.get("role") != "system"], ensure_ascii=False)) + 2000 for a in g)
    aus: list[list[dict]] = [[] for _ in range(n)]
    last = [0] * n
    bloecke = [g[i:i + block] for g in gruppen.values() for i in range(0, len(g), block)]
    for g in sorted(bloecke, key=lambda g: (-laenge(g), g[0]["aufgabe"])):
        i = last.index(min(last))
        aus[i] += g
        last[i] += laenge(g)
    return [sorted(t, key=lambda a: vorspann_von(a["body"])) for t in aus]  # gleicher Anfang hintereinander: sonst läse ihn der Slot neu


def frage(url: str, body: dict, frist_s: float) -> dict:
    req = urllib.request.Request(url + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=frist_s) as r:
        return json.loads(r.read())


def leeren(url: str, frist_s: float) -> None:
    with urllib.request.urlopen(urllib.request.Request(url + "/slots/0?action=erase", data=b"", method="POST"), timeout=frist_s) as r:
        r.read()


def antwort_von(doc: dict) -> str:
    """Was die Hülle vom Modell bekommt: Text und Werkzeugaufrufe, ohne die je Lauf neuen Kennungen."""
    m = doc["choices"][0]["message"]
    aufrufe = [[t["function"]["name"], t["function"]["arguments"]] for t in m.get("tool_calls") or []]
    return json.dumps([m.get("content") or "", aufrufe], ensure_ascii=False)


def speicher(pid: int | None) -> dict:
    if pid is None:
        return {}
    zeilen = dict(z.split(":", 1) for z in Path(f"/proc/{pid}/status").read_text().splitlines() if ":" in z)
    return {k: int(zeilen[k].split()[0]) for k in SPEICHER if k in zeilen}


def messen(anfragen: list[dict], url: str, pid: int | None = None, frist_s: float = 1800.0) -> dict:
    kalt, zeilen, warm = [], [], None
    for a in anfragen:
        # ohne Datenstrom: die Antwort kommt als ein Dokument mit den Zeiten; der Text ist derselbe
        body = {**{k: v for k, v in a["body"].items() if k not in ("stream", "stream_options")}, "id_slot": 0, "cache_prompt": True}
        gruppe = vorspann_von(body)
        if gruppe != warm:
            warm = gruppe
            leeren(url, frist_s)
            anfang = [x for x in body["messages"] if x.get("role") == "system"] + [{"role": "user", "content": "Hallo"}]
            kalt.append({"vorspann": gruppe, "timings": frage(url, {**body, "messages": anfang, "max_tokens": 1}, frist_s).get("timings", {})})
        t0 = time.monotonic()
        doc = frage(url, body, frist_s)
        zeilen.append({"aufgabe": a["aufgabe"], "art": a["art"], "nr": a["nr"], "sekunden": round(time.monotonic() - t0, 2), "timings": doc.get("timings", {}), "antwort": antwort_von(doc),
                       "ende": doc["choices"][0].get("finish_reason")})
        print(f"{len(zeilen)}/{len(anfragen)} Anfragen, {zeilen[-1]['sekunden']} s", flush=True)
    return {"kalt": kalt, "anfragen": zeilen, "speicher_kib": speicher(pid)}


def _zahlen(zeilen: list[dict]) -> dict:
    t = [z["timings"] for z in zeilen]
    s = lambda k: sum(x.get(k, 0) for x in t)
    je_aufgabe: dict[str, float] = {}
    for z in zeilen:
        je_aufgabe[z["aufgabe"]] = je_aufgabe.get(z["aufgabe"], 0) + (z["timings"].get("prompt_ms", 0) + z["timings"].get("predicted_ms", 0)) / 1000
    return {"aufgaben": len(je_aufgabe), "median_s": statistics.median(je_aufgabe.values()), "summe_s": sum(je_aufgabe.values()),
            "lesen": 1000 * s("prompt_n") / s("prompt_ms") if s("prompt_ms") else 0.0, "schreiben": 1000 * s("predicted_n") / s("predicted_ms") if s("predicted_ms") else 0.0,
            "vorgriff": (s("draft_n_accepted"), s("draft_n"))}


def bericht(stufen: dict[str, list[dict]]) -> str:
    """Erste Stufe ist die Vergleichsbasis. Ein Vergleich zählt nur je Anfrage auf derselben Maschine: die Teile stehen in derselben Reihenfolge."""
    basis_name = next(iter(stufen))
    zusammen = {name: [z for d in docs for z in d["anfragen"]] for name, docs in stufen.items()}
    basis = {(z["aufgabe"], z["nr"]): z for z in zusammen[basis_name]}
    aus = ["| Stufe | Art | Aufgaben | Median s | Summe s | Zeit gegen Basis | Lesen Tok/s | Schreiben Tok/s | Vorgriff angenommen | Antworten gleich |", "|---|---|---|---|---|---|---|---|---|---|"]
    abweichend: dict[str, list[str]] = {}
    for name, zeilen in zusammen.items():
        paare = [z for z in zeilen if (z["aufgabe"], z["nr"]) in basis]
        abweichend[name] = sorted({z["aufgabe"] for z in paare if z["antwort"] != basis[z["aufgabe"], z["nr"]]["antwort"]})
        for art in ("fundstelle", "mail"):
            hier = [z for z in paare if z["art"] == art]
            if not hier:
                continue
            n, b = _zahlen(hier), _zahlen([basis[z["aufgabe"], z["nr"]] for z in hier])
            gleich = sum(z["antwort"] == basis[z["aufgabe"], z["nr"]]["antwort"] for z in hier)
            v = f"{n['vorgriff'][0]}/{n['vorgriff'][1]}" if n["vorgriff"][1] else "–"
            aus.append(f"| {name} | {art} | {n['aufgaben']} | {n['median_s']:.1f} | {n['summe_s']:.0f} | {100 * (n['summe_s'] / b['summe_s'] - 1):+.1f} % | {n['lesen']:.1f} | {n['schreiben']:.2f} | {v} "
                       f"| {gleich}/{len(hier)} |")
    aus += ["", "| Stufe | Vorspann kalt, s je Anfang | Spitze GiB (VmHWM) | davon anonym GiB am Ende |", "|---|---|---|---|"]
    for name, docs in stufen.items():
        kalt = [(k["timings"].get("prompt_ms", 0) + k["timings"].get("predicted_ms", 0)) / 1000 for d in docs for k in d["kalt"]]
        gib = lambda k: max((d["speicher_kib"].get(k, 0) for d in docs), default=0) / 1024 / 1024
        speicher = " | ".join(f"{gib(k):.1f}" if gib(k) else "–" for k in ("VmHWM", "RssAnon"))  # ohne /proc (Windows) gibt es keinen Wert
        aus.append(f"| {name} | {statistics.median(kalt) if kalt else 0:.0f} | {speicher} |")
    for name, ids in abweichend.items():
        if ids:
            aus += ["", f"Andere Antwort in „{name}“ (lesen): {', '.join(ids)}"]
    return "\n".join(aus)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    s, m, b = (sub.add_parser(x) for x in ("satz", "messen", "bericht"))
    s.add_argument("--bericht", type=Path, default=BERICHT)
    s.add_argument("--out", type=Path, required=True)
    m.add_argument("--anfragen", type=Path, required=True)
    m.add_argument("--teil", default="1/1")
    m.add_argument("--url", default="http://127.0.0.1:8080")
    m.add_argument("--pid", type=int)
    m.add_argument("--out", type=Path, required=True)
    b.add_argument("stufen", nargs="+", help="name=datei,datei,…; die erste Stufe ist die Basis")
    a = ap.parse_args(argv)
    if a.befehl == "bericht":
        print(bericht({n: [json.loads(Path(p).read_text(encoding="utf-8")) for p in d.split(",") if p] for n, d in (x.split("=", 1) for x in a.stufen)}))
        return 0
    if a.befehl == "satz":
        doc = satz(a.bericht)
    else:
        i, n = map(int, a.teil.split("/"))
        doc = messen(teile(json.loads(a.anfragen.read_text(encoding="utf-8")), n)[i - 1], a.url, a.pid)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
