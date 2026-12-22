#!/usr/bin/env python3
"""CPU-Hebel im A/B-Vergleich auf einem Rechner ohne GPU (Linux x86_64, 16 GB): derselbe Modellserver-Stand, dieselbe Frage zu demselben synthetischen Scan-PDF, je Lauf genau benannte Unterschiede.

    python tools/benchmark/cpu_levers.py vorbereiten                    Release und beide Modelldateien laden (feste Stände, SHA-256), Kopie des Releases nur mit AVX2 anlegen
    python tools/benchmark/cpu_levers.py bench  [--laeufe A,A2,B,C]     llama-bench pp512 und tg128
    python tools/benchmark/cpu_levers.py frage  [--laeufe A,B,C,C,B,A]  die Scan-Frage durch den echten Dienst (Auftragsweg, Weg N), Server je Lauf neu gestartet

Jeder Lauf hängt eine JSON-Zeile an ~/vyvy-live/cpu_levers.jsonl an. Die Zeiten je Modellaufruf kommen vom Server selbst (`timings`), gelesen von einem Zwischenstück auf 127.0.0.1 zwischen Dienst und Server.

Lauf A nimmt aus dem offiziellen Release nur den Rechenkern „haswell“ (AVX2, FMA, F16C, BMI2): derselbe Befehlssatz wie das Dienstabbild (tools/service/Dockerfile), nicht dasselbe Programm. A2 ist der heutige
Start im Codespace: dasselbe Release mit Auswahl des Rechenkerns beim Start. Grenzen: virtuelle Maschine mit Nachbarn, zwei echte Kerne, synthetische Datei; keine Aussage über einen Büro-PC.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "live"))
import live  # noqa: E402
import smoke  # noqa: E402

from vyvy_core import vorspann  # noqa: E402

FRAGE = "Lies die Datei scan-rechnung.pdf und nenne mir die Rechnungsnummer und den Gesamtbetrag."
SCAN_ZEILEN = ("Muster Bau GmbH", "Musterweg 1, 10115 Berlin", "", "Rechnung", "Rechnungsnummer: 4711", "Rechnungsdatum: 05.12.2026", "", "Fliesenarbeiten Bad", "Nettobetrag 1.000,00 Euro",
               "Umsatzsteuer 19 % 190,00 Euro", "Gesamtbetrag 1.190,00 Euro", "", "Zahlbar bis 19.12.2026")
MODELLE = {"q6": "Qwen3.5-9B-Q6_K.gguf", "q4": "Qwen3.5-9B-Q4_K_M.gguf"}
KV8 = ("-ctk", "q8_0", "-ctv", "q8_0")
LOOKUP = ("--spec-type", "ngram-simple", "--spec-ngram-simple-size-n", "6", "--spec-ngram-simple-size-m", "12", "--spec-draft-n-max", "12")
#: Name -> Rechenkerne des Releases ("avx2": nur haswell, "alle": Auswahl beim Start), Modell, Threads ("logisch" oder "physisch"), zusätzliche Schalter
LAEUFE: dict[str, dict] = {
    "A": {"kern": "avx2", "modell": "q6", "threads": "logisch", "extra": ()},
    "A2": {"kern": "alle", "modell": "q6", "threads": "logisch", "extra": ()},
    "B": {"kern": "alle", "modell": "q6", "threads": "physisch", "extra": KV8},
    "B4": {"kern": "alle", "modell": "q6", "threads": "logisch", "extra": KV8},
    "C": {"kern": "alle", "modell": "q4", "threads": "physisch", "extra": KV8},
    "C4": {"kern": "alle", "modell": "q4", "threads": "logisch", "extra": KV8},
    "CA": {"kern": "avx2", "modell": "q4", "threads": "logisch", "extra": ()},  # nur das Modell getauscht, Befehlssatz und Schalter des Dienstabbilds
    "D": {"kern": "avx2", "modell": "q6", "threads": "logisch", "extra": LOOKUP},  # wie A, dazu Prompt-Lookup
    "V": {"kern": "avx2", "modell": "q6", "threads": "logisch", "extra": (), "vorspann": True},  # wie A, dazu der vorgerechnete Vorspann (vyvy_core/vorspann.py)
    "VC": {"kern": "alle", "modell": "q4", "threads": "logisch", "extra": KV8, "vorspann": True},
}
PORT_SERVER, PORT_MITSCHRIFT = live.CFG["ports"]["modell"], 8090


def modell_angabe(kurz: str) -> dict:
    """Revision, Größe und SHA-256 aus der Herkunftsdatei des Repositorys: dieselbe Quelle für beide Quantisierungen."""
    prov = json.loads((ROOT / "research" / "provenance" / "qwen3.5-9b-gguf-unsloth.json").read_text(encoding="utf-8"))
    d = next(f for f in prov["files"] if f["path"] == MODELLE[kurz])
    return {"repo": prov["repo"], "revision": prov["revision"], "datei": d["path"], "bytes": d["bytes"], "sha256": d["sha256"], "lizenz": prov["license"]}


def kern_ordner(kern: str) -> Path:
    b = live.binaer_pfad().parent
    return b if kern == "alle" else b.with_name(b.name + "-avx2")


def geschwister(sysfs: Path = Path("/sys/devices/system/cpu")) -> list[list[int]]:
    """Die logischen Prozessoren je echtem Kern."""
    out = set()
    for f in sysfs.glob("cpu[0-9]*/topology/thread_siblings_list"):
        nummern: list[int] = []
        for teil in f.read_text().strip().split(","):
            a, _, b = teil.partition("-")
            nummern += range(int(a), int(b or a) + 1)
        out.add(tuple(sorted(nummern)))
    return [list(x) for x in sorted(out)]


def thread_schalter(art: str, kerne: list[list[int]], logisch: int) -> list[str]:
    """Physisch: ein Thread je echtem Kern, fest auf je einen logischen Prozessor gelegt. Logisch: wie der heutige Start (alle Prozessoren, die das System zeigt)."""
    if art == "logisch" or not kerne:
        return ["-t", str(logisch)]
    return ["-t", str(len(kerne)), "-C", hex(sum(1 << k[0] for k in kerne)), "--cpu-strict", "1"]


def server_argv(name: str, modell: Path, kerne: list[list[int]], logisch: int) -> list[str]:
    """Die Zeile des Produkts (live.server_befehl, mit den Pflicht-Flags der Isolation), geändert nur um die Unterschiede dieses Laufs."""
    lauf = LAEUFE[name]
    argv = live.server_befehl(str(kern_ordner(lauf["kern"]) / "llama-server"), str(modell), True, logisch)
    i = argv.index("-t")
    return [*argv[:i], *thread_schalter(lauf["threads"], kerne, logisch), *argv[i + 2:], *lauf["extra"]]


def bench_argv(name: str, modell: Path, kerne: list[list[int]], logisch: int, wiederholungen: int) -> list[str]:
    lauf = LAEUFE[name]
    extra = [x for x in lauf["extra"] if x in KV8]
    stapel = str(live.CFG["batch"])
    return [str(kern_ordner(lauf["kern"]) / "llama-bench"), "-m", str(modell), "-p", "512", "-n", "128", "-r", str(wiederholungen), "-b", stapel, "-ub", stapel, *thread_schalter(lauf["threads"], kerne, logisch), *extra, "-o", "json"]


def scan_pdf(ziel: Path) -> None:
    import reportlab
    from PIL import Image, ImageDraw, ImageFont

    bild = Image.new("L", (1654, 2339), 255)  # A4 bei 200 dpi, eine Seite, keine Textschicht
    z, font = ImageDraw.Draw(bild), ImageFont.truetype(str(Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"), 44)
    for i, zeile in enumerate(SCAN_ZEILEN):
        z.text((160, 200 + 90 * i), zeile, fill=0, font=font)
    bild.save(ziel, "PDF", resolution=200.0)


def sauber(text: str) -> bool:
    """Beide verlangten Angaben stehen da, kein anderer Eurobetrag als die der Rechnung."""
    betraege = set(re.findall(r"\d{1,3}(?:\.\d{3})*,\d{2}", text))
    return "4711" in text and "1.190,00" in betraege and betraege <= {"1.190,00", "1.000,00", "190,00"}


def maschine() -> dict:
    cpu = Path("/proc/cpuinfo").read_text()
    flags = set(re.search(r"^flags\s*:\s*(.*)$", cpu, re.M).group(1).split())
    return {"cpu": re.search(r"^model name\s*:\s*(.*)$", cpu, re.M).group(1), "logisch": os.cpu_count(), "kerne": geschwister(), "ram_gb": round(live.ram_gb(), 2),
            "befehlssatz": sorted(flags & {"avx2", "fma", "f16c", "bmi2", "avx_vnni", "avx512f", "avx512bw", "avx512dq", "avx512_vnni", "avx512_vbmi", "avx512_bf16", "amx_int8"})}


class Mitschrift:
    """Reicht Anfragen an den Modellserver weiter und merkt sich nur die Zeitangaben der Antworten, keinen Inhalt."""

    def __init__(self) -> None:
        self.aufrufe: list[dict] = []
        aufrufe = self.aufrufe

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _weiter(self):
                n = int(self.headers.get("Content-Length", "0"))
                req = urllib.request.Request(f"http://127.0.0.1:{PORT_SERVER}{self.path}", data=self.rfile.read(n) if n else None, method=self.command, headers={"Content-Type": "application/json"})
                try:
                    with urllib.request.urlopen(req, timeout=1800) as r:
                        code, raw = r.status, r.read()
                except urllib.error.HTTPError as e:
                    code, raw = e.code, e.read()
                if self.path.endswith("/chat/completions") and code == 200:
                    aufrufe.append(json.loads(raw).get("timings", {}))
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            do_GET = do_POST = _weiter

        self.httpd = ThreadingHTTPServer(("127.0.0.1", PORT_MITSCHRIFT), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def ende(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


class Speicher:
    """Spitzen des Modellservers (gesamt und ohne eingeblendete Datei) und kleinste verfügbare Menge des Systems, alle 0,5 s."""

    def __init__(self, pid: int) -> None:
        self.rss = self.anon = 0
        self.frei = 10**12
        self._ende = threading.Event()
        self._t = threading.Thread(target=self._lauf, args=(pid,), daemon=True)
        self._t.start()

    def _lauf(self, pid: int) -> None:
        def kb(datei: str, feld: str) -> int:
            m = re.search(rf"^{feld}:\s+(\d+) kB", Path(datei).read_text(), re.M)
            return int(m.group(1)) if m else 0

        while not self._ende.wait(0.5):
            try:
                self.rss, self.anon = max(self.rss, kb(f"/proc/{pid}/status", "VmRSS")), max(self.anon, kb(f"/proc/{pid}/status", "RssAnon"))
                self.frei = min(self.frei, kb("/proc/meminfo", "MemAvailable"))
            except OSError:
                return

    def werte(self) -> dict:
        self._ende.set()
        self._t.join()
        return {"spitze_rss_gb": round(self.rss / 1024**2, 2), "spitze_ohne_datei_gb": round(self.anon / 1024**2, 2), "kleinste_freie_menge_gb": round(self.frei / 1024**2, 2)}


def summe(aufrufe: list[dict]) -> dict:
    """Prefill und Erzeugung über alle Modellaufrufe einer Frage: Token durch Zeit, nicht der Mittelwert der Einzelraten."""
    def s(k: str) -> float:
        return sum(a.get(k) or 0 for a in aufrufe)

    return {"aufrufe": len(aufrufe), "prompt_token_gelesen": int(s("prompt_n")), "prompt_token_aus_cache": int(s("cache_n")), "prefill_s": round(s("prompt_ms") / 1000, 1), "token_erzeugt": int(s("predicted_n")),
            "erzeugung_s": round(s("predicted_ms") / 1000, 1), "prefill_tok_s": round(1000 * s("prompt_n") / s("prompt_ms"), 2) if s("prompt_ms") else None,
            "erzeugung_tok_s": round(1000 * s("predicted_n") / s("predicted_ms"), 2) if s("predicted_ms") else None, "entwurf_token": int(s("draft_n")), "entwurf_angenommen": int(s("draft_n_accepted"))}


def geladener_kern(log: str) -> str:
    m = re.search(r"libggml-cpu-(\w+)\.so", log)
    return m.group(1) if m else "unbekannt"


def notiere(satz: dict) -> None:
    satz = {"zeit": time.strftime("%Y-%m-%dT%H:%M:%S"), **satz}
    with open(live.HOME / "cpu_levers.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(satz, ensure_ascii=False) + "\n")
    print(json.dumps(satz, ensure_ascii=False), flush=True)


def vorbereiten() -> int:
    if (rc := live.binaer_holen()) != 0:
        return rc
    ziel = kern_ordner("avx2")
    if not ziel.is_dir():
        shutil.copytree(kern_ordner("alle"), ziel, symlinks=True, ignore=lambda _, namen: [n for n in namen if n.startswith("libggml-cpu-") and "haswell" not in n])
    ordner = live.HOME / "modelle"
    ordner.mkdir(parents=True, exist_ok=True)
    for kurz in MODELLE:
        m = modell_angabe(kurz)
        if not ((p := ordner / m["datei"]).is_file() and p.stat().st_size == m["bytes"]):
            live.lauf([sys.executable, str(ROOT / "tools" / "hf_fetch_pinned.py"), "--repo", m["repo"], "--revision", m["revision"], "--pattern", m["datei"], "--out", str(ordner), "--max-bytes", str(m["bytes"] + 1_000_000), "--verify-sha", "--workers", "1"])
        if live.sha256(ordner / m["datei"]) != m["sha256"]:
            print(f"{m['datei']}: falsche Prüfsumme", file=sys.stderr)
            return 3
        print(f"{m['datei']}: SHA-256 stimmt", flush=True)
    return 0


def bench(name: str, wiederholungen: int) -> None:
    modell = live.HOME / "modelle" / MODELLE[LAEUFE[name]["modell"]]
    argv = bench_argv(name, modell, geschwister(), os.cpu_count() or 2, wiederholungen)
    r = subprocess.run(argv, capture_output=True, text=True)
    if r.returncode != 0:
        notiere({"art": "bench", "lauf": name, "fehler": r.stderr[-600:]})
        return
    werte = {("pp512" if x["n_prompt"] else "tg128"): {"tok_s": round(x["avg_ts"], 2), "streuung": round(x["stddev_ts"], 2)} for x in json.loads(r.stdout)}
    notiere({"art": "bench", "lauf": name, "kern": geladener_kern(r.stderr), "schalter": " ".join(argv[3:]), **werte})


def frage(name: str) -> None:
    live.stop()
    modell = live.HOME / "modelle" / MODELLE[LAEUFE[name]["modell"]]
    logdatei = live.HOME / "logs" / f"hebel-{name}.log"
    logdatei.parent.mkdir(parents=True, exist_ok=True)
    live.slot_ordner().mkdir(mode=0o700, parents=True, exist_ok=True)
    argv = server_argv(name, modell, geschwister(), os.cpu_count() or 2)
    with open(logdatei, "wb") as lf:
        server = subprocess.Popen(argv, stdout=lf, stderr=subprocess.STDOUT)
    mit = Mitschrift()
    os.environ.update(VYVY_EXTERN=f"http://127.0.0.1:{PORT_MITSCHRIFT}", VYVY_PROFIL="alltag", VYVY_SLOT_ORDNER=str(live.slot_ordner()) if LAEUFE[name].get("vorspann") else "")
    try:
        if live.start() != 0:
            notiere({"art": "frage", "lauf": name, "fehler": logdatei.read_text(errors="replace")[-600:]})
            return
        ram = Speicher(server.pid)
        url = f"http://127.0.0.1:{live.CFG['ports']['dienst']}"
        smoke.FRIST_S = 1500
        if LAEUFE[name].get("vorspann"):  # erst warten, bis der Dienst in Ruhe vorgerechnet hat; dann ist die Frage der Alltagsfall
            t0 = time.monotonic()
            while len(list(live.slot_ordner().glob("vorspann-*"))) < len(vorspann.HAEUFIG) and time.monotonic() - t0 < 1500:
                time.sleep(1)
            time.sleep(3)
            notiere({"art": "vorspann", "lauf": name, "vorrechnen_s": round(time.monotonic() - t0 - 3, 1), "je_aufruf": [{k: a.get(k) for k in ("prompt_n", "cache_n")} for a in mit.aufrufe],
                     "dateien_mb": sorted(round(p.stat().st_size / 1024**2, 1) for p in live.slot_ordner().glob("vorspann-*"))})
        sitzung = smoke.rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"]
        pdf = live.HOME / "scan-rechnung.pdf"
        scan_pdf(pdf)
        req = urllib.request.Request(url + "/v1/hochladen", data=pdf.read_bytes(), method="POST", headers={"X-Vyvy-Sitzung": sitzung, "X-Vyvy-Dateiname": pdf.name})
        urllib.request.urlopen(req, timeout=120).read()
        mit.aufrufe.clear()
        t0 = time.monotonic()
        code, d = smoke.frage(url, sitzung, FRAGE, abfrage_s=1.0)
        dauer = round(time.monotonic() - t0, 1)
        text = d.get("text", "")
        notiere({"art": "frage", "lauf": name, "kern": geladener_kern(Path(f"/proc/{server.pid}/maps").read_text()), "http": code, "dauer_s": dauer, **summe(mit.aufrufe), **ram.werte(), "sauber": sauber(text), "antwort": text or d.get("fehler", ""),
                 "je_aufruf": [{k: a.get(k) for k in ("prompt_n", "cache_n", "predicted_n")} for a in mit.aufrufe]})
    finally:
        live.stop()
        server.terminate()
        server.wait(timeout=60)
        mit.ende()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("befehl", choices=["vorbereiten", "bench", "frage"])
    ap.add_argument("--laeufe", default="A,A2,B,C", help="Kommaliste aus " + ", ".join(LAEUFE))
    ap.add_argument("-r", "--wiederholungen", type=int, default=3)
    a = ap.parse_args(argv)
    if a.befehl == "vorbereiten":
        return vorbereiten()
    namen = a.laeufe.split(",")
    if unbekannt := [n for n in namen if n not in LAEUFE]:
        ap.error(f"unbekannte Läufe: {', '.join(unbekannt)}")
    notiere({"art": "maschine", **maschine()})
    for n in namen:
        bench(n, a.wiederholungen) if a.befehl == "bench" else frage(n)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
