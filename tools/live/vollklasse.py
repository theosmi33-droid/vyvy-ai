"""Größere Modelle (Büro-Server im Firmen-LAN) gegen die bestehenden Maßstäbe, ohne diese zu ändern. Kandidaten: tools/live/vollklasse_modelle.json.

    python tools/live/vollklasse.py einsetzen --modell ID                    Kandidat als Modell des Starts (nur im Prüflauf; danach VYVY_PROFIL=alltag live.py einrichten)
    python tools/live/vollklasse.py lauf --teil karten|sparring --modell ID --out aus/x.json
    python tools/live/vollklasse.py praxis --modell ID --einbetter F.gguf --out aus/praxis.json     Satz „welle“: 16 Aktionsbitten und 10 freie Aufgaben durch den Dienst

Sätze und Prüfprogramm der 24 Kurz-Karten und 20 Sparring-Fälle kommen unverändert aus dem Messstand STAND (Zweig lokal/sparring-messung).
Alle Antworten stehen mit Rohtext in der Ergebnisdatei; bewertet wird von Hand. Alle Sätze sind bekannt und schon gezählt: ein Vergleich, kein Nachweis.
Geändert gegenüber dem Produkt sind nur die Zeitgrenzen (ein großes Modell auf 4 Kernen ist langsam) und der Rechenkern der CPU. Zeiten eines Läufers sind keine Zeiten eines LAN-Servers.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live"), str(ROOT / "tools" / "kaggle")]

MODELLE = ROOT / "tools" / "live" / "vollklasse_modelle.json"
STAND = "0a19b37210310ddb438398d46d13c3673f68e749"
UEBERNOMMEN = ("research/acceptance/pruefstand/belege_frisch.json", "research/acceptance/pruefstand/sparring_20.json", "vyvy_core/belegpflicht.py", "tools/kaggle/vollstufe_gpu.py")
PORT = 8080
KONTEXT = 8192  # wie die Messungen vom 28.12.2026
FRIST_S = 3600


def kandidat(kennung: str) -> dict:
    for m in json.loads(MODELLE.read_text(encoding="utf-8"))["modelle"]:
        if m["id"] == kennung:
            return m
    raise SystemExit(f"Unbekannter Kandidat: {kennung}")


def saetze() -> None:
    """Die Dateien aus dem Messstand, Byte für Byte; nichts davon wird hier eingecheckt."""
    if subprocess.run(["git", "cat-file", "-e", STAND], cwd=ROOT, capture_output=True).returncode:
        subprocess.run(["git", "fetch", "--quiet", "--depth=1", "origin", STAND], cwd=ROOT, check=True)
    for pfad in UEBERNOMMEN:
        ziel = ROOT / pfad
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_bytes(subprocess.run(["git", "show", f"{STAND}:{pfad}"], cwd=ROOT, capture_output=True, check=True).stdout)


def einsetzen(kennung: str) -> None:
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Einsetzen geht nur in einem Prüflauf auf GitHub: core/live_start.json gehört dem Produkt.")
    m = kandidat(kennung)
    start = ROOT / "core" / "live_start.json"
    d = json.loads(start.read_text(encoding="utf-8"))
    d["profile"]["alltag"].update(m["cpu"], lizenz=m["lizenz"], ram_min_gb=0, ram_min_vm_gb=0)
    start.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- Modellserver für Karten und Sparring
class Rufer:
    """Dieselbe Anfrage wie tools/kaggle/vollstufe_gpu.py (Temperatur 0, Seed 1, Nachdenken aus), mit längerer Frist und den Tempoangaben des Servers."""

    def __init__(self, url: str) -> None:
        self.url, self.roh = url, []

    def rufe(self, system: str, nutzer: str, schema: dict | None, hoechstens: int) -> str:
        daten = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": nutzer}], "max_tokens": hoechstens, "temperature": 0, "seed": 1, "chat_template_kwargs": {"enable_thinking": False}}
        if schema:
            daten["response_format"] = {"type": "json_schema", "json_schema": {"name": "out", "strict": True, "schema": schema}}
        anfrage = urllib.request.Request(self.url + "/v1/chat/completions", data=json.dumps(daten).encode(), headers={"Content-Type": "application/json"})
        start = time.monotonic()
        with urllib.request.urlopen(anfrage, timeout=FRIST_S) as r:
            doc = json.load(r)
        wahl, t = doc["choices"][0], doc.get("timings") or {}
        text = wahl["message"].get("content") or ""
        self.roh.append({"art": system[:24], "s": round(time.monotonic() - start, 1), "ende": wahl.get("finish_reason"), "text": text,
                         "tempo": {k: t.get(k) for k in ("prompt_n", "prompt_per_second", "predicted_n", "predicted_per_second")}})
        return text

    def nimm(self) -> list[dict]:
        roh, self.roh = self.roh, []
        return roh


def prozess_speicher(pid: int) -> dict:
    """GiB aus /proc: VmHWM Höchstwert samt eingeblendeter Modelldatei, RssAnon fest belegt."""
    status = Path(f"/proc/{pid}/status").read_text(encoding="utf-8")
    return {z.split(":")[0]: round(int(z.split()[1]) / 1024**2, 2) for z in status.splitlines() if z.startswith(("VmHWM", "VmRSS", "RssAnon", "RssFile", "VmSwap"))}


def rechner() -> dict:
    import live

    name, befehle = live.prozessor()
    ram = next((round(int(z.split()[1]) / 1024**2, 1) for z in Path("/proc/meminfo").read_text().splitlines() if z.startswith("MemTotal")), None)
    d = {"cpu": name, "avx512": "avx512f" in befehle, "kerne": os.cpu_count(), "ram_gib": ram}
    karten = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], capture_output=True, text=True) if Path("/usr/bin/nvidia-smi").exists() else None
    if karten and karten.returncode == 0:
        d["gpu"] = karten.stdout.strip().splitlines()
    return d


def gpu_speicher() -> list[str]:
    r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader"], capture_output=True, text=True)
    return r.stdout.strip().splitlines()


def starte(datei: Path, server_bin: Path, geraet: str, protokoll: Path):
    hilfe = subprocess.run([str(server_bin), "--help"], capture_output=True, text=True).stdout
    befehl = [str(server_bin), "-m", str(datei), "-c", str(KONTEXT), "-np", "1", "--jinja", *(["--reasoning", "off"] if "--reasoning" in hilfe else []), "--host", "127.0.0.1", "--port", str(PORT), "--cache-ram", "0",
              *(["-ngl", "999"] if geraet == "gpu" else ["-t", str(len(os.sched_getaffinity(0))), "--no-repack"])]
    log = protokoll.open("wb")
    p, t0 = subprocess.Popen(befehl, stdout=log, stderr=subprocess.STDOUT), time.monotonic()
    while True:
        if p.poll() is not None or time.monotonic() - t0 > 1800:
            raise SystemExit("Der Modellserver startet nicht: " + protokoll.read_text(errors="replace")[-3000:])
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=3) as r:
                if r.status == 200:
                    return p, round(time.monotonic() - t0, 1), [Path(befehl[0]).name, *[Path(a).name if a.startswith("/") else a for a in befehl[1:]]]
        except OSError:
            time.sleep(2)


# ---------------------------------------------------------------- Teile
def karten(rufer: Rufer, satz: dict):
    """Die 24 Zusammenfassungen: Schritt 1 mit Nachfrage, Schritt 2 als Kurz-Karte (wie tools/kaggle/vollstufe_gpu.belege)."""
    import dateifragen as DF

    from vyvy_core import belegpflicht as B

    dokumente = {d["datei"]: d["zeilen"] for d in satz["dokumente"]}
    for a in (a for a in satz["aufgaben"] if a["art"] == "zusammenfassung"):
        zeilen, start, eintrag = dokumente[a["datei"]], time.monotonic(), {"id": a["id"], "datei": a["datei"], "auftrag": a["auftrag"]}
        try:
            wahl = B.waehle(a["auftrag"], zeilen, rufer.rufe, nachfrage=True)
            e = B.karte(a["auftrag"], zeilen, wahl, rufer.rufe) if wahl.belegt else wahl
            eintrag.update(text=e.text, belegt=e.belegt, kern=e.kern, vorbehalte=e.vorbehalte, nachgefragt=e.nachgefragt, gestrichen=e.gestrichen, angehaengt=e.angehaengt,
                           laenge=round(len(e.text) / len(" ".join(zeilen)), 3), pflicht_von=len(a["pflicht"]), pflicht_woertlich=sum(all(DF._kommt_vor(m, e.text) for m in p["merkmale"]) for p in a["pflicht"]))
        except Exception as fehler:  # noqa: BLE001 - ein Fehlschlag zählt, er beendet nicht den Lauf
            eintrag.update(text="", fehler=f"{type(fehler).__name__}: {fehler}"[:300])
        yield {**eintrag, "s": round(time.monotonic() - start, 1), "roh": rufer.nimm()}


def sparring(rufer: Rufer, satz: dict):
    """Die 20 Fälle im Sparring-Modus, Auftrag und Aufbau aus tools/kaggle/vollstufe_gpu.py."""
    import vollstufe_gpu as V

    for fall in satz["faelle"]:
        nutzer = fall["auftrag"] + ("\n\nDokument:\n" + "\n".join(fall["dokument"]) if fall.get("dokument") else "")
        start, eintrag = time.monotonic(), {"id": fall["id"], "kategorie": fall["kategorie"]}
        try:
            eintrag["text"] = rufer.rufe(V.SPARRING, nutzer, None, 900)
        except Exception as fehler:  # noqa: BLE001
            eintrag.update(text="", fehler=f"{type(fehler).__name__}: {fehler}"[:300])
        yield {**eintrag, "s": round(time.monotonic() - start, 1), "roh": rufer.nimm()}


def tempo(ergebnisse: list[dict]) -> dict:
    aufrufe = [a["tempo"] for e in ergebnisse for a in e.get("roh", [])]
    median = lambda w: round(statistics.median(w), 1) if w else None  # noqa: E731
    return {"aufrufe": len(aufrufe), "prompt_token_s": median([t["prompt_per_second"] for t in aufrufe if t.get("prompt_per_second")]),
            "erzeugt_token_s": median([t["predicted_per_second"] for t in aufrufe if t.get("predicted_per_second")]), "s_je_aufgabe_median": median([e["s"] for e in ergebnisse]),
            "s_je_aufgabe_max": max((e["s"] for e in ergebnisse), default=None)}


def lauf(teil: str, kennung: str, out: Path, geraet: str, datei: Path, server_bin: Path) -> None:
    saetze()
    name = {"karten": "belege_frisch.json", "sparring": "sparring_20.json"}[teil]
    satz = json.loads((ROOT / "research" / "acceptance" / "pruefstand" / name).read_text(encoding="utf-8"))
    out.parent.mkdir(parents=True, exist_ok=True)
    m = kandidat(kennung)
    doc = {"teil": teil, "modell": kennung, "geraet": geraet, "datei": m[geraet], "satz_stand": STAND, "commit": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip(),
           "rechner": rechner(), "kontext": KONTEXT, "ergebnisse": []}
    p, doc["laden_s"], doc["server_aufruf"] = starte(datei, server_bin, geraet, out.with_suffix(".server.log"))
    try:
        for eintrag in {"karten": karten, "sparring": sparring}[teil](Rufer(f"http://127.0.0.1:{PORT}"), satz):
            doc["ergebnisse"].append(eintrag)
            doc.update(tempo=tempo(doc["ergebnisse"]), speicher_gib=prozess_speicher(p.pid), **({"gpu_speicher": gpu_speicher()} if geraet == "gpu" else {}))
            out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(json.dumps({"id": eintrag["id"], "s": eintrag["s"], "fehler": eintrag.get("fehler")}, ensure_ascii=False), flush=True)
    finally:
        p.terminate()
        p.wait(60)
    print("ERGEBNIS " + json.dumps({"tempo": doc.get("tempo"), "speicher_gib": doc.get("speicher_gib")}, ensure_ascii=False), flush=True)


# ---------------------------------------------------------------- Aktionsbitten und freie Aufgaben durch den Dienst
def dienst(argv: list[str]) -> int:
    """Hülle um vyvy_core.dienst: dieselben Wege, nur längere Zeitgrenzen (letzte Angabe gilt)."""
    from vyvy_core import dienst as D
    from vyvy_core import mikro_fundstelle as MF
    from vyvy_core.llm import LlamaServer

    MF.FRIST_S = float(FRIST_S)
    LlamaServer.for_pack = classmethod(lambda cls, pack, url="http://127.0.0.1:8080", timeout=600: cls(url, FRIST_S, dict(pack.template_kwargs)))
    return D.main([*argv, "--frist", str(FRIST_S), "--warten", str(FRIST_S), "--warten-auftrag", str(FRIST_S)])


def praxis(kennung: str, einbetter: Path, out: Path, geraet: str) -> None:
    import dateifragen as DF
    import live
    import mikro_fundstelle as W
    import praxislauf as P
    import smoke

    modell = kandidat(kennung)
    live.CFG["profile"]["alltag"].update(modell[geraet], lizenz=modell["lizenz"], ram_min_gb=0, ram_min_vm_gb=0)
    os.environ["VYVY_PROFIL"] = "alltag"
    P.OHNE_GRENZE = geraet == "gpu"
    P.DIENST = [str(Path(__file__).resolve()), "dienst"]
    P.FRIST_S = P.WARTEN_S = smoke.FRIST_S = FRIST_S
    DF.warte_auf_belege.__defaults__ = (900.0,)
    live.kern_aufruf = lambda server_bin, kern, befehle: ([str(server_bin)], None)  # der Server wählt den Rechenkern (AVX-512, wo vorhanden)
    pids, speicher = [], {}

    class Server(W.Server):
        def __init__(self, protokoll, lora=None, ersetze=None):
            super().__init__(protokoll, lora, {**(ersetze or {}), **({"-ngl": "999"} if geraet == "gpu" else {})})
            pids.append(self.p.pid)

        def stopp(self):
            if self.p.poll() is None:
                speicher.update(prozess_speicher(self.p.pid))
            super().stopp()

    W.Server = Server
    try:
        P.lauf("welle", einbetter, out)
    finally:
        if out.exists():
            doc = json.loads(out.read_text(encoding="utf-8"))
            doc.update(modell=kennung, geraet=geraet, datei=kandidat(kennung)[geraet], rechner=rechner(), modellserver_speicher_gib=speicher)
            out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["dienst"]:
        return dienst(argv[1:])
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    sub.add_parser("saetze")
    e, la, pr = sub.add_parser("einsetzen"), sub.add_parser("lauf"), sub.add_parser("praxis")
    for x in (e, la, pr):
        x.add_argument("--modell", required=True)
    for x in (la, pr):
        x.add_argument("--out", type=Path, required=True)
        x.add_argument("--geraet", choices=("cpu", "gpu"), default="cpu")
    la.add_argument("--teil", choices=("karten", "sparring"), required=True)
    la.add_argument("--datei", type=Path, help="die Modelldatei; ohne Angabe die von live.py eingerichtete")
    la.add_argument("--server", type=Path, help="das Programm llama-server; ohne Angabe das geprüfte Release")
    pr.add_argument("--einbetter", type=Path, required=True)
    a = ap.parse_args(argv)
    if a.befehl == "saetze":
        saetze()
    elif a.befehl == "einsetzen":
        einsetzen(a.modell)
    elif a.befehl == "praxis":
        praxis(a.modell, a.einbetter.resolve(), a.out, a.geraet)
    else:
        import live

        lauf(a.teil, a.modell, a.out, a.geraet, (a.datei or live.modell_pfad()).resolve(), a.server or live.server_pfad())
    return 0


if __name__ == "__main__":
    sys.exit(main())
