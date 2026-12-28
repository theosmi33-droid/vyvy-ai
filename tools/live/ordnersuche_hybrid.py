"""Vergleich zweier lokaler Wege gegen die Synonym-Lücke der Ordnersuche, auf frischen Unterlagen und Fragen.

    python tools/live/ordnersuche_hybrid.py begriffe --motor qwen --out begriffe-qwen.json
    python tools/live/ordnersuche_hybrid.py vektoren --modell granite --out vektoren-granite.json
    python tools/live/ordnersuche_hybrid.py auswerten --aus <Ordner mit diesen Dateien> --out ergebnis.json

Grundlage beider Wege ist die Volltextsuche in Wortstücken zu fünf Zeichen (ordnersuche_vorab.py, Spielart „teilstueck“).
  Weg 1: Das Sprachmodell nennt zusätzliche Suchwörter.
  Weg 2: Ein kleines Embedding-Modell ordnet die Abschnitte zusätzlich; beide Ranglisten werden zusammengeführt (Reciprocal Rank Fusion, k = 60).

Vor dem ersten Lauf festgelegt:
  Die Unterlagen nach Dateinamen geordnet, jede zweite gehört zu „entwicklung“, die übrigen zu „messung“. Alle liegen in einem Ordner; geteilt werden nur die Fragen.
  Varianten (Weg 1: Wörter mit ODER an die Frage oder als eigene Rangliste; Weg 2: welches Embedding-Modell) werden an „entwicklung“ gewählt: am wenigsten verfehlt bei 7.000 Zeichen, dann bei 3.000.
  Als Ergebnis zählt die gewählte Variante auf „messung“.
Kein Index-Modul für das Produkt: Der Index entsteht im Arbeitsspeicher und verfällt mit dem Lauf.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

import mikro_fundstelle as W  # noqa: E402
import ordnersuche_vorab as V  # noqa: E402

SATZ = ROOT / "research" / "acceptance" / "pruefstand" / "ordnersuche_frisch.json"
PORT = 8090
K = 60
GRENZEN = V.GRENZEN

SPRACHMODELLE = {
    "qwen": W.MODELLE["qwen"],
    "gemma": {"repo": "google/gemma-4-12B-it-qat-q4_0-gguf", "revision": "29d097773436b69ff9feafd636ab4cf873786537", "datei": "gemma-4-12b-it-qat-q4_0.gguf",
              "bytes": 6975879296, "sha256": "93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b", "lizenz": "Apache-2.0"},
}
EINBETTER = {
    # ibm-granite/granite-embedding-97m-multilingual-r2 (Apache 2.0); GGUF von Dritten, für ein Produkt aus dem Original selbst umzuwandeln.
    "granite": {"repo": "mykor/granite-embedding-97m-multilingual-r2-GGUF", "revision": "45ce642d3fab2033d167ec09641a159010f7d9d9", "datei": "granite-embedding-97M-multilingual-r2-Q8_0.gguf",
                "bytes": 115061088, "lizenz": "Apache-2.0", "extra": ["--pooling", "cls"], "frage": "{q}", "text": "{t}"},
    # google/embeddinggemma-2 (Apache 2.0); Vorsätze nach der Modellkarte.
    "embeddinggemma2": {"repo": "ggml-org/embeddinggemma-2-GGUF", "revision": "6ea3e3a309d12a4779cfda98b8c19800d2d5da71", "datei": "embeddinggemma-2-Q8_0.gguf",
                        "bytes": 309855456, "lizenz": "Apache-2.0", "extra": [], "frage": "task: search result | query: {q}", "text": "title: {d} | text: {t}"},
}

AUFTRAG = ("Du hilfst beim Suchen in deutschen Büro-Unterlagen. Zu einer Frage nennst du Wörter, die in der Textstelle mit der Antwort stehen könnten: "
           "Synonyme, Amts- und Fachausdrücke, andere Formulierungen und Zusammensetzungen. Beantworte die Frage nicht, nenne nur Suchwörter.")
SCHEMA = {"type": "object", "properties": {"woerter": {"type": "array", "items": {"type": "string", "maxLength": 40}, "maxItems": 12}}, "required": ["woerter"], "additionalProperties": False}


def lade_satz(pfad: Path = SATZ) -> tuple[list[dict], list[dict]]:
    """Abschnitte des ganzen Ordners und die Fragen mit ihrer Hälfte. Der Dateiname steht für alle Wege gleich mit im Text."""
    d = json.loads(pfad.read_text(encoding="utf-8"))
    dokumente = sorted(d["dokumente"], key=lambda x: x["datei"])
    haelfte = {x["datei"]: ("entwicklung" if i % 2 == 0 else "messung") for i, x in enumerate(dokumente)}
    teile = V.abschnitte([(x["datei"], z) for x in dokumente for z in x["zeilen"]])
    for a in teile:
        a["inhalt"] = a["text"]
        a["text"] = re.sub(r"[_.]+", " ", a["datei"].rsplit(".", 1)[0]) + "\n" + a["inhalt"]
    fragen = [{**f, "haelfte": haelfte[f["datei"]]} for f in d["fragen"]]
    return teile, fragen


def ohne_gemeinsames_stueck(frage: str, noetig: list[str]) -> bool:
    stuecke = re.findall(r'"([^"]+)"', V.anfrage(frage, "teilstueck"))
    ziel = " ".join(noetig).casefold()
    return not any(s in ziel for s in stuecke)


def rang_volltext(c, anfrage: str) -> list[int]:
    return [i for (i,) in c.execute("SELECT rowid FROM t WHERE t MATCH ? ORDER BY bm25(t), rowid", (anfrage,))] if anfrage else []


def zusammen(*raenge: list[int]) -> list[int]:
    punkte: dict[int, float] = {}
    for rang in raenge:
        for platz, i in enumerate(rang, 1):
            punkte[i] = punkte.get(i, 0.0) + 1.0 / (K + platz)
    return sorted(punkte, key=lambda i: (-punkte[i], i))


def waehle(rang: list[int], teile: list[dict], grenze: int) -> list[dict]:
    gewaehlt, laenge = [], 0
    for i in rang:
        if laenge + len(teile[i]["text"]) > grenze:
            break
        gewaehlt.append(teile[i])
        laenge += len(teile[i]["text"])
    return gewaehlt


def gefunden(rang: list[int], teile: list[dict], frage: dict, grenze: int) -> bool:
    da = V._glatt(" ".join(a["text"] for a in waehle(rang, teile, grenze) if a["datei"] == frage["datei"]))
    return all(V._glatt(t) in da for t in frage["noetig"])


# ---------------------------------------------------------------- Modellserver (nur im Prüflauf)


def _post(weg: str, daten: dict, frist: int = 600) -> dict:
    anfrage = urllib.request.Request(f"http://127.0.0.1:{PORT}{weg}", data=json.dumps(daten).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(anfrage, timeout=frist) as r:
        return json.load(r)


def _lade(m: dict, ziel: Path) -> Path:
    import hashlib

    subprocess.run([sys.executable, str(ROOT / "tools" / "hf_fetch_pinned.py"), "--repo", m["repo"], "--revision", m["revision"], "--pattern", m["datei"], "--out", str(ziel),
                    "--max-bytes", str(m["bytes"] + 1_000_000), "--verify-sha", "--workers", "1"], check=True)
    datei = next(ziel.rglob(m["datei"]))
    if datei.stat().st_size != m["bytes"]:
        raise SystemExit("Die Modelldatei hat nicht die festgelegte Größe.")
    if "sha256" in m:
        h = hashlib.sha256()
        with datei.open("rb") as f:
            for block in iter(lambda: f.read(1 << 22), b""):
                h.update(block)
        if h.hexdigest() != m["sha256"]:
            raise SystemExit("Die Modelldatei hat nicht die festgelegte Prüfsumme.")
    return datei


class Server:
    def __init__(self, datei: Path, extra: list[str], protokoll: Path) -> None:
        import live

        if os.environ.get("GITHUB_ACTIONS") != "true":
            raise SystemExit("Modelle laufen nur in einem Prüflauf auf GitHub, nicht auf eigenen Geräten.")
        if live.binaer_holen() != 0:
            raise SystemExit("Der Modellserver fehlt.")
        cpu, befehle = live.prozessor()
        aufruf, ordner = live.kern_aufruf(live.binaer_pfad(), "avx2", befehle)
        self.cpu, self.threads = cpu, live.threads()
        argv = [*aufruf, "-m", str(datei.resolve()), "-np", "1", "-t", str(self.threads), "--host", "127.0.0.1", "--port", str(PORT), "--cache-ram", "0", "--no-repack", *extra]
        with protokoll.open("wb") as log:
            self.p = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, cwd=ordner)
        ende = time.time() + 600
        while True:
            if self.p.poll() is not None or time.time() > ende:
                print(protokoll.read_text(errors="replace")[-3000:])
                raise SystemExit("Der Modellserver startet nicht.")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=3) as r:
                    if r.status == 200:
                        return
            except OSError:
                time.sleep(2)

    def speicher(self) -> dict:
        status = Path(f"/proc/{self.p.pid}/status").read_text(encoding="utf-8")
        return {n: round(int(m[1]) / 1024) for n in ("VmHWM", "RssAnon", "RssFile") if (m := re.search(rf"^{n}:\s+(\d+) kB", status, re.M))}  # MiB

    def stopp(self) -> None:
        self.p.terminate()
        try:
            self.p.wait(30)
        except subprocess.TimeoutExpired:
            self.p.kill()


def begriffe(motor: str, out: Path) -> None:
    _, fragen = lade_satz()
    server = Server(_lade(SPRACHMODELLE[motor], ROOT / "model-dl"), ["-c", "4096", "-b", "128", "-ub", "128", "--jinja", "--reasoning", "off"], out.with_suffix(".log"))
    aus = {}
    try:
        for n, f in enumerate(fragen, 1):
            start = time.perf_counter()
            r = _post("/v1/chat/completions", {"messages": [{"role": "system", "content": AUFTRAG}, {"role": "user", "content": f["frage"]}], "temperature": 0, "seed": 1, "max_tokens": 250,
                                              "response_format": {"type": "json_schema", "json_schema": {"name": "out", "strict": True, "schema": SCHEMA}}})
            s = time.perf_counter() - start
            try:
                woerter = [w for w in json.loads(r["choices"][0]["message"]["content"])["woerter"] if isinstance(w, str)]
            except (ValueError, KeyError, TypeError):
                woerter = []
            aus[f["id"]] = {"woerter": woerter, "s": round(s, 2)}
            if n % 20 == 0:
                print(f"{n} Fragen fertig", flush=True)
        out.write_text(json.dumps({"motor": motor, "datei": SPRACHMODELLE[motor]["datei"], "cpu": server.cpu, "threads": server.threads, "speicher_mib": server.speicher(), "fragen": aus},
                                  ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    finally:
        server.stopp()


def _einheit(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def vektoren(name: str, out: Path) -> None:
    m = EINBETTER[name]
    teile, fragen = lade_satz()
    server = Server(_lade(m, ROOT / "model-dl"), ["--embedding", "-c", "2048", "-b", "1024", "-ub", "1024", *m["extra"]], out.with_suffix(".log"))

    def ein(text: str) -> list[float]:
        return _einheit(_post("/v1/embeddings", {"input": text})["data"][0]["embedding"])

    def naehe(a: list[float], b: list[float]) -> float:
        return sum(x * y for x, y in zip(a, b))

    try:
        probe = ein(m["frage"].format(q="Wie beantrage ich Ferien?"))
        passt, fremd = (ein(m["text"].format(d="regelung", t=t)) for t in ("Der Urlaubsantrag ist schriftlich bei der Leitung einzureichen.", "Die Heizungsanlage wird jährlich im Herbst geprüft."))
        if naehe(probe, passt) <= naehe(probe, fremd):
            raise SystemExit("Das Embedding-Modell ordnet schon die Probe falsch: Einbindung prüfen, nicht messen.")
        start = time.perf_counter()
        matrix = [ein(m["text"].format(d=a["datei"].rsplit(".", 1)[0], t=a["inhalt"])) for a in teile]
        index_s = time.perf_counter() - start
        aus = {}
        for f in fragen:
            start = time.perf_counter()
            q = ein(m["frage"].format(q=f["frage"]))
            punkte = [naehe(q, v) for v in matrix]
            rang = sorted(range(len(matrix)), key=lambda i: (-punkte[i], i))
            aus[f["id"]] = {"rang": rang, "s": round(time.perf_counter() - start, 3)}
        out.write_text(json.dumps({"modell": name, "datei": m["datei"], "cpu": server.cpu, "threads": server.threads, "speicher_mib": server.speicher(), "abschnitte": len(teile),
                                   "index_s": round(index_s, 1), "dimension": len(matrix[0]), "fragen": aus}, ensure_ascii=False) + "\n", encoding="utf-8")
    finally:
        server.stopp()


# ---------------------------------------------------------------- Auswertung


def raenge(teile: list[dict], fragen: list[dict], worte: dict[str, dict], vek: dict[str, dict]) -> dict[str, dict[str, list[int]]]:
    """Verfahren → Frage-ID → Rangliste der Abschnitte."""
    c = V.index(teile, "trigram")
    aus: dict[str, dict[str, list[int]]] = {}
    for f in fragen:
        frage = V.anfrage(f["frage"], "teilstueck")
        grund = rang_volltext(c, frage)
        aus.setdefault("Grundlage: Wortstücke", {})[f["id"]] = grund
        for motor, d in worte.items():
            zusatz = V.anfrage(" ".join(d["fragen"][f["id"]]["woerter"]), "teilstueck")
            oder = " OR ".join(dict.fromkeys(x for x in f"{frage} OR {zusatz}".split(" OR ") if x))
            aus.setdefault(f"Weg 1 {motor}, ODER", {})[f["id"]] = rang_volltext(c, oder)
            aus.setdefault(f"Weg 1 {motor}, zwei Ranglisten", {})[f["id"]] = zusammen(grund, rang_volltext(c, zusatz))
        for name, d in vek.items():
            nur = d["fragen"][f["id"]]["rang"]
            aus.setdefault(f"nur {name}", {})[f["id"]] = nur
            aus.setdefault(f"Weg 2 {name}", {})[f["id"]] = zusammen(grund, nur)
            for motor, w in worte.items():
                zusatz = V.anfrage(" ".join(w["fragen"][f["id"]]["woerter"]), "teilstueck")
                aus.setdefault(f"zusätzlich: {motor} + {name}", {})[f["id"]] = zusammen(grund, rang_volltext(c, zusatz), nur)
    return aus


def zaehle(rang: dict[str, list[int]], teile: list[dict], fragen: list[dict], grenze: int) -> tuple[int, int]:
    return sum(not gefunden(rang[f["id"]], teile, f, grenze) for f in fragen), len(fragen)


def gewaehlt(alle: dict, teile: list[dict], fragen: list[dict], namen: list[str]) -> str:
    """Die Variante mit den wenigsten Fehlschlägen auf „entwicklung“."""
    entwicklung = [f for f in fragen if f["haelfte"] == "entwicklung"]
    return min(namen, key=lambda n: tuple(zaehle(alle[n], teile, entwicklung, g)[0] for g in GRENZEN))


def zeiten(werte: list[float]) -> str:
    w = sorted(werte)
    return f"{statistics.median(w):.2f} / {w[min(len(w) - 1, int(0.9 * len(w)))]:.2f}" if w else "–"


def bericht(teile: list[dict], fragen: list[dict], worte: dict, vek: dict) -> tuple[str, dict]:
    alle = raenge(teile, fragen, worte, vek)
    gruppen = {"alle": lambda f: True, "ohne gemeinsames Wortstück": lambda f: ohne_gemeinsames_stueck(f["frage"], f["noetig"]),
               "umschrieben": lambda f: f["art"] == "umschrieben", "zusammengesetzt": lambda f: f["art"] == "zusammengesetzt", "wörtlich": lambda f: f["art"] == "woertlich"}
    zahlen = {n: {h: {str(g): {k: zaehle(r, teile, [f for f in fragen if f["haelfte"] == h and t(f)], g) for k, t in gruppen.items()} for g in GRENZEN} for h in ("entwicklung", "messung")} for n, r in alle.items()}
    wahl = ["Grundlage: Wortstücke"]
    wahl += [gewaehlt(alle, teile, fragen, [f"Weg 1 {m}, ODER", f"Weg 1 {m}, zwei Ranglisten"]) for m in worte]
    if vek:
        wahl.append(gewaehlt(alle, teile, fragen, [f"Weg 2 {n}" for n in vek]))
    aus = [f"Ordner: {len({a['datei'] for a in teile})} Unterlagen, {len(teile)} Abschnitte, {sum(len(a['text']) for a in teile)} Zeichen. Fragen: {len(fragen)}.", ""]
    for h, liste, titel in (("messung", wahl, "Ergebnis: an „entwicklung“ gewählte Varianten, gemessen auf „messung“"), ("messung", list(alle), "Alle Varianten auf „messung“"), ("entwicklung", list(alle), "Alle Varianten auf „entwicklung“")):
        for g in GRENZEN:
            aus += [f"**{titel}, {g} Zeichen ans Modell**", "", "| Verfahren | " + " | ".join(f"{k} verfehlt" for k in gruppen) + " |", "|---" * (len(gruppen) + 1) + "|"]
            aus += [f"| {n} | " + " | ".join(W._quote(*zahlen[n][h][str(g)][k]) for k in gruppen) + " |" for n in liste]
            aus.append("")
    aus += ["**Aufwand** (Median / 90. Perzentil je Frage)", "", "| Baustein | Zusatz-Speicher MiB (Spitze / fest) | Zusatz-Zeit je Frage s | einmalig |", "|---|---|---|---|"]
    for m, d in worte.items():
        aus.append(f"| Suchwörter vom Modell {m} | 0 zusätzlich (Modell ist geladen: {d['speicher_mib'].get('VmHWM')} / {d['speicher_mib'].get('RssAnon')}) | {zeiten([x['s'] for x in d['fragen'].values()])} | – |")
    for n, d in vek.items():
        aus.append(f"| Embedding {n} | {d['speicher_mib'].get('VmHWM')} / {d['speicher_mib'].get('RssAnon')} | {zeiten([x['s'] for x in d['fragen'].values()])} | Index {d['abschnitte']} Abschnitte in {d['index_s']} s |")
    cpus = sorted({f"{d['cpu']}, {d['threads']} Threads" for d in [*worte.values(), *vek.values()]})
    aus += ["", "Maschinen: " + "; ".join(cpus) + " [Cloud, GitHub-Läufer, nur AVX2]."]
    return "\n".join(aus), {"abschnitte": len(teile), "fragen": len(fragen), "gewaehlt": wahl, "zahlen": zahlen}


def auswerten(quelle: Path, out: Path) -> None:
    teile, fragen = lade_satz()
    worte = {d["motor"]: d for d in (json.loads(p.read_text(encoding="utf-8")) for p in sorted(quelle.rglob("begriffe-*.json")))}
    vek = {d["modell"]: d for d in (json.loads(p.read_text(encoding="utf-8")) for p in sorted(quelle.rglob("vektoren-*.json")))}
    text, zahlen = bericht(teile, fragen, worte, vek)
    print(text)
    out.write_text(json.dumps(zahlen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    p = sub.add_parser("begriffe")
    p.add_argument("--motor", choices=list(SPRACHMODELLE), required=True)
    p = sub.add_parser("vektoren")
    p.add_argument("--modell", choices=list(EINBETTER), required=True)
    p = sub.add_parser("auswerten")
    p.add_argument("--aus", type=Path, required=True)
    for s in sub.choices.values():
        s.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    if a.befehl == "begriffe":
        begriffe(a.motor, a.out)
    elif a.befehl == "vektoren":
        vektoren(a.modell, a.out)
    else:
        auswerten(a.aus, a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
