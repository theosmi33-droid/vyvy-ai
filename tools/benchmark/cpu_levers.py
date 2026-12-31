#!/usr/bin/env python3
"""CPU-Hebel im A/B-Vergleich auf einem Rechner ohne GPU (Linux x86_64, 16 GB): derselbe Modellserver-Stand, dieselbe Frage zu demselben synthetischen Scan-PDF, je Lauf genau benannte Unterschiede.

    python tools/benchmark/cpu_levers.py vorbereiten                    Release und beide Modelldateien laden (feste Stände, SHA-256), Kopie des Releases nur mit AVX2 anlegen
    python tools/benchmark/cpu_levers.py bench  [--laeufe A,A2,B,C]     llama-bench pp512 und tg128
    python tools/benchmark/cpu_levers.py frage  [--laeufe A,B,C,C,B,A]  die Scan-Frage durch den echten Dienst (Auftragsweg, Weg N), Server je Lauf neu gestartet
    python tools/benchmark/cpu_levers.py vorbereiten --modell 4b|q6|q5|q4   Einrichtung des Produkts (Bibliotheken, Texterkennung, Release) mit genau einem Modell
    python tools/benchmark/cpu_levers.py matrix --klasse k1|k2|k3 [--modell q6|q5|q4] [--begrenzen]   Hardware-Matrix: Kaltstart, Warmstart, Scan-Frage, Arbeitsspeicher und Swap einer Rechnerklasse

Jeder Lauf hängt eine JSON-Zeile an ~/vyvy-live/cpu_levers.jsonl an. Die Zeiten je Modellaufruf kommen vom Server selbst (`timings`), gelesen von einem Zwischenstück auf 127.0.0.1 zwischen Dienst und Server.

Lauf A nimmt aus dem offiziellen Release nur den Rechenkern „haswell“ (AVX2, FMA, F16C, BMI2): derselbe Befehlssatz wie das Dienstabbild (tools/service/Dockerfile), nicht dasselbe Programm. A2 ist der heutige
Start im Codespace: dasselbe Release mit Auswahl des Rechenkerns beim Start. Grenzen: virtuelle Maschine mit Nachbarn, zwei echte Kerne, synthetische Datei; keine Aussage über einen Büro-PC.

Begriffe der Hardware-Matrix (gestartet wird mit live.start(), also mit dem Startweg des Produkts; geändert sind nur Port und Threads der Serverzeile):
  Kaltstart     Seitencache der Modelldatei nachgewiesen leer (mincore; dazu die Lesemenge des Modellservers), keine Platten-Kopie des Vorspanns. Zeit vom Startbefehl bis /health des Dienstes 200 und bis alle
                Vorspann-Fassungen im Slot-Ordner liegen. Download, Prüfsumme und Einrichtung zählen nicht, sie stehen getrennt da.
  Warmstart     geordnetes Beenden, sofortiger Neustart, dieselben zwei Zeiten. Ohne Platten-Kopie (VYVY_VORSPANN_ORDNER) rechnet der Dienst den Vorspann neu.
  Vergleich     nur auf einer CPU mit AVX-512: dieselbe Maschine noch einmal mit dem AVX2-Kern (Seitencache warm, Vorspann neu gerechnet), dazu llama-bench mit beiden Kernen.
  Arbeitsspeicher  „gesamt“ enthält die eingeblendete Modelldatei, die das System bei Bedarf verdrängt. Der Dienst zählt ohne das kurz laufende Programm der Texterkennung; die Gruppe (cgroup) zählt alles, auch
                den Dateicache und dieses Messprogramm.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import http.client
import json
import math
import os
import re
import select
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import zip_longest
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
MODELLE = {"q6": "Qwen3.5-9B-Q6_K.gguf", "q5": "Qwen3.5-9B-Q5_K_M.gguf", "q4": "Qwen3.5-9B-Q4_K_M.gguf", "4b": "Qwen3.5-4B-Q4_K_M.gguf"}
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

PROC, CGROUP = Path("/proc"), Path("/sys/fs/cgroup")
#: Was die Maschine oder ihre Begrenzung zeigen muss, sonst wird nicht gemessen. GB = 1024³ Byte; Rechner melden weniger als aufgedruckt. „grenze_gb“: diese Klasse lässt sich auf einer größeren Maschine nachstellen
KLASSEN: dict[str, dict] = {
    "k1": {"titel": "Klasse 1 (2 vCPU, 8 GB)", "vcpu": 2, "ram_gb": (7.2, 8.1), "modelle": ("4b",), "grenze_gb": 8},
    "k2": {"titel": "Klasse 2 (4 vCPU, 16 GB)", "vcpu": 4, "ram_gb": (14.4, 17.0), "modelle": ("q6", "q5", "q4")},
    "k3": {"titel": "Klasse 3 (8 vCPU, 16 bis 32 GB)", "vcpu": 8, "ram_gb": (14.4, 34.0), "modelle": ("q6", "q5", "q4")},
}
AVX512 = {"avx512f", "avx512bw", "avx512dq", "avx512vl"}  # ohne diese vier lädt das Release keinen AVX-512-Kern
AVX2_KERNE = {"haswell", "alderlake"}
SLOT_BEDARF = int(1.5 * 1024**3)  # vier Vorspann-Dateien zu höchstens 280 MB (9B, gemessen 22.12.2026) und Reserve
KALT_ANTEIL = 0.01  # höchstens so viel der Modelldatei darf vor einem Kaltstart noch im Seitencache liegen
RUHE_S = 2.0  # so lange darf sich an den Vorspann-Dateien nichts mehr ändern, dann sind sie fertig geschrieben
VORSPANN_FRIST_S = 1500
#: Was der begrenzte Prozess aus der Umgebung braucht; alles andere (auch jedes Geheimnis) bleibt draußen, denn es stünde in der Prozessliste
UMGEBUNG = ("PATH", "HOME", "LANG", "LC_ALL", "LD_LIBRARY_PATH", "VYVY_LIVE_DIR", "VYVY_MODELL_ORDNER", "GITHUB_STEP_SUMMARY", "GITHUB_RUN_ID", "LAUFNUMMER")


def modell_angabe(kurz: str) -> dict:
    """Revision, Größe und SHA-256 aus der Herkunftsdatei des Repositorys: dieselbe Quelle für alle Quantisierungen."""
    prov = json.loads((ROOT / "research" / "provenance" / f"qwen3.5-{'4b' if kurz == '4b' else '9b'}-gguf-unsloth.json").read_text(encoding="utf-8"))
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


def bench_zeile(kern: str, modell: Path, wiederholungen: int, schalter: list[str]) -> list[str]:
    stapel = str(live.CFG["batch"])
    return [str(kern_ordner(kern) / "llama-bench"), "-m", str(modell), "-p", "512", "-n", "128", "-r", str(wiederholungen), "-b", stapel, "-ub", stapel, *schalter, "-o", "json"]


def bench_argv(name: str, modell: Path, kerne: list[list[int]], logisch: int, wiederholungen: int) -> list[str]:
    lauf = LAEUFE[name]
    return bench_zeile(lauf["kern"], modell, wiederholungen, [*thread_schalter(lauf["threads"], kerne, logisch), *(x for x in lauf["extra"] if x in KV8)])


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
            "befehlssatz": sorted(flags & {"avx2", "fma", "f16c", "bmi2", "avx_vnni", "avx512f", "avx512bw", "avx512dq", "avx512vl", "avx512_vnni", "avx512_vbmi", "avx512_bf16", "amx_int8"})}


class Mitschrift:
    """Reicht Anfragen an den Modellserver weiter und merkt sich nur die Zeitangaben der Antworten, keinen Inhalt. Ein Abbruch des Dienstes geht weiter: sonst rechnete der Server neben der nächsten Frage her."""

    def __init__(self, horcht: int | None = None, ziel: int | None = None) -> None:
        self.aufrufe: list[dict] = []
        self.laufend, self.seit = 0, 0.0  # Modellaufrufe, die gerade rechnen; was vor `seit` begann, zählt nicht
        self._lock = threading.Lock()
        mit = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _getrennt(self) -> bool:
                try:
                    return bool(select.select([self.connection], [], [], 0)[0]) and self.connection.recv(1, socket.MSG_PEEK) == b""
                except OSError:
                    return True

            def _weiter(self):
                n = int(self.headers.get("Content-Length", "0"))
                inhalt, beginn, modellaufruf = self.rfile.read(n) if n else None, time.perf_counter(), self.path.endswith("/chat/completions")
                conn = http.client.HTTPConnection("127.0.0.1", ziel or PORT_SERVER, timeout=1800)
                antwort: list = [502, b"{}"]  # so lange der Modellserver noch nicht horcht
                fertig = threading.Event()

                def lauf() -> None:
                    try:
                        conn.request(self.command, self.path, body=inhalt, headers={"Content-Type": "application/json"})
                        r = conn.getresponse()
                        antwort[:] = r.status, r.read()
                    except (OSError, http.client.HTTPException):
                        pass
                    finally:
                        fertig.set()

                mit.zaehle(modellaufruf)
                try:
                    threading.Thread(target=lauf, daemon=True).start()
                    while not fertig.wait(0.1):
                        if self._getrennt():
                            with contextlib.suppress(OSError):
                                if conn.sock is not None:
                                    conn.sock.shutdown(socket.SHUT_RDWR)
                            return
                finally:
                    mit.zaehle(-modellaufruf)
                    conn.close()
                code, raw = antwort
                if modellaufruf and code == 200:
                    mit.merke(beginn, json.loads(raw).get("timings", {}))
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            do_GET = do_POST = _weiter

        self.httpd = ThreadingHTTPServer(("127.0.0.1", PORT_MITSCHRIFT if horcht is None else horcht), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def zaehle(self, n: int) -> None:
        with self._lock:
            self.laufend += n

    def merke(self, beginn: float, zeiten: dict) -> None:
        if beginn >= self.seit:
            self.aufrufe.append(zeiten)

    def leeren(self) -> None:
        self.seit = time.perf_counter()  # fein genug auch unter Windows (dort zählt monotonic in Schritten von 15 ms)
        self.aufrufe.clear()

    def ende(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def zaehler(datei: Path) -> dict[str, int]:
    """„Name Zahl“ oder „Name: Zahl kB“ je Zeile (/proc/meminfo, /proc/vmstat, /proc/<pid>/status, memory.stat); leer, wenn es die Datei nicht gibt."""
    try:
        return {m[1]: int(m[2]) for m in re.finditer(r"^(\w+):?\s+(\d+)(?: kB)?$", datei.read_text(), re.M)}
    except OSError:
        return {}


def zahl(datei: Path) -> int | None:
    try:
        return int(datei.read_text())
    except (OSError, ValueError):  # auch „max“: keine Grenze
        return None


class Speicher:
    """Spitzen von Modellserver, Dienst und Slot-Dateien, kleinste verfügbare Menge und Swap des Systems, alle 0,5 s; in einer cgroup dazu deren eigene Zähler."""

    def __init__(self, pids: Callable[[], dict[str, int | None]], slots: Path | None = None, gruppe: Path | None = None, proc: Path = PROC) -> None:
        self.pids, self.slots, self.gruppe, self.proc = pids, slots, gruppe, proc
        self.hoch: dict[str, int] = {}  # Höchstwerte in kB; was sich nicht lesen ließ, fehlt
        self.frei: int | None = None
        self.start = zaehler(proc / "vmstat")
        self.swap_start = self._swap(zaehler(proc / "meminfo"))
        self.lies()
        self._ende = threading.Event()
        self._t = threading.Thread(target=self._lauf, daemon=True)
        self._t.start()

    @staticmethod
    def _swap(m: dict[str, int]) -> int | None:
        return m["SwapTotal"] - m["SwapFree"] if {"SwapTotal", "SwapFree"} <= m.keys() else None

    def _lauf(self) -> None:
        while not self._ende.wait(0.5):
            self.lies()

    def _merke(self, name: str, kb: int | None) -> None:
        if kb is not None:
            self.hoch[name] = max(self.hoch.get(name, 0), kb)

    def lies(self) -> None:
        zusammen = 0
        for name, pid in self.pids().items():
            z = zaehler(self.proc / str(pid) / "status") if pid else {}
            self._merke(name, z.get("VmHWM"))
            self._merke(name + "_anon", z.get("RssAnon"))
            zusammen += z.get("VmRSS", 0)
        if self.slots is not None:
            belegt = 0
            for p in self.slots.glob("*"):
                with contextlib.suppress(OSError):  # der Dienst löscht Slot-Dateien, während hier gezählt wird
                    belegt += 0 if p.is_symlink() else p.stat().st_size // 1024  # ein Link zeigt auf die Platten-Kopie
            self._merke("slots", belegt)
            zusammen += belegt
        self._merke("zusammen", zusammen or None)
        m = zaehler(self.proc / "meminfo")
        self.frei = min((x for x in (self.frei, m.get("MemAvailable")) if x is not None), default=None)
        self._merke("swap", self._swap(m))
        if self.gruppe is not None:
            g, swap = zaehler(self.gruppe / "memory.stat"), zahl(self.gruppe / "memory.swap.current")
            self._merke("fest", (g["anon"] + g["shmem"]) // 1024 if "anon" in g else None)
            self._merke("gruppe_swap", None if swap is None else swap // 1024)

    def werte(self) -> dict:
        self._ende.set()
        self._t.join()

        def gb(kb: int | None) -> float | None:
            return None if kb is None else round(kb / 1024**2, 2)

        def byte(datei: str) -> float | None:
            n = zahl(self.gruppe / datei)
            return None if n is None else gb(n // 1024)

        h, jetzt = self.hoch, zaehler(self.proc / "vmstat")
        werte = {"spitze_rss_gb": gb(h.get("server")), "spitze_ohne_datei_gb": gb(h.get("server_anon")), "spitze_dienst_gb": gb(h.get("dienst")), "spitze_slots_gb": gb(h.get("slots")), "spitze_zusammen_gb": gb(h.get("zusammen")),
                 "kleinste_freie_menge_gb": gb(self.frei), "swap": None}
        if self.swap_start is not None and "pswpin" in self.start and "pswpin" in jetzt:
            werte["swap"] = {"groesse_gb": gb(zaehler(self.proc / "meminfo")["SwapTotal"]), "belegt_start_gb": gb(self.swap_start), "belegt_max_gb": gb(h["swap"]),
                             "seiten_ein": jetzt["pswpin"] - self.start["pswpin"], "seiten_aus": jetzt["pswpout"] - self.start["pswpout"]}
        if self.gruppe is not None and (self.gruppe / "memory.stat").is_file():
            e = zaehler(self.gruppe / "memory.events")
            werte["gruppe"] = {"grenze_gb": byte("memory.max"), "spitze_gb": byte("memory.peak"), "nicht_verdraengbar_gb": gb(h.get("fest")), "swap_grenze_gb": byte("memory.swap.max"), "swap_belegt_max_gb": gb(h.get("gruppe_swap")),
                               "an_der_grenze": e.get("max", 0), "oom_kill": e.get("oom_kill", 0)}
        return werte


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


def notiere(satz: dict) -> dict:
    satz = {"zeit": time.strftime("%Y-%m-%dT%H:%M:%S"), **satz}
    with open(live.HOME / "cpu_levers.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(satz, ensure_ascii=False) + "\n")
    print(json.dumps(satz, ensure_ascii=False), flush=True)
    return satz


def avx2_kopie() -> None:
    ziel = kern_ordner("avx2")
    if not ziel.is_dir():
        shutil.copytree(kern_ordner("alle"), ziel, symlinks=True, ignore=lambda _, namen: [n for n in namen if n.startswith("libggml-cpu-") and "haswell" not in n])


def vorbereiten(kurz: str = "") -> int:
    if kurz:  # die Einrichtung des Produkts, nur mit dem Modell dieses Auftrags
        t0 = time.monotonic()
        modell_waehlen(kurz)
        if (rc := live.einrichten()) != 0:
            return rc
        avx2_kopie()
        notiere({"art": "einrichtung", "modell": kurz, "dauer_s": round(time.monotonic() - t0, 1)})
        return 0
    if (rc := live.binaer_holen()) != 0:
        return rc
    avx2_kopie()
    ordner = live.HOME / "modelle"
    ordner.mkdir(parents=True, exist_ok=True)
    for kurz in ("q6", "q4"):
        m = modell_angabe(kurz)
        if not ((p := ordner / m["datei"]).is_file() and p.stat().st_size == m["bytes"]):
            live.lauf([sys.executable, str(ROOT / "tools" / "hf_fetch_pinned.py"), "--repo", m["repo"], "--revision", m["revision"], "--pattern", m["datei"], "--out", str(ordner), "--max-bytes", str(m["bytes"] + 1_000_000), "--verify-sha", "--workers", "1"])
        if live.sha256(ordner / m["datei"]) != m["sha256"]:
            print(f"{m['datei']}: falsche Prüfsumme", file=sys.stderr)
            return 3
        print(f"{m['datei']}: SHA-256 stimmt", flush=True)
    return 0


def bench_lauf(argv: list[str]) -> dict:
    r = subprocess.run(argv, capture_output=True, text=True)
    if r.returncode != 0:
        return {"fehler": r.stderr[-600:]}
    werte = {("pp512" if x["n_prompt"] else "tg128"): {"tok_s": round(x["avg_ts"], 2), "streuung": round(x["stddev_ts"], 2)} for x in json.loads(r.stdout)}
    return {"kern": geladener_kern(r.stderr), "schalter": " ".join(argv[3:]), **werte}


def bench(name: str, wiederholungen: int) -> None:
    modell = live.HOME / "modelle" / MODELLE[LAEUFE[name]["modell"]]
    notiere({"art": "bench", "lauf": name, **bench_lauf(bench_argv(name, modell, geschwister(), os.cpu_count() or 2, wiederholungen))})


def scan_frage(mit: Mitschrift) -> dict:
    """Eine neue Sitzung, das Scan-PDF, die Frage: Dauer, Tempo aus den Zeitangaben des Servers und die geprüfte Antwort."""
    url = f"http://127.0.0.1:{live.CFG['ports']['dienst']}"
    smoke.FRIST_S = 1500
    sitzung = smoke.rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"]
    pdf = live.HOME / "scan-rechnung.pdf"
    scan_pdf(pdf)
    req = urllib.request.Request(url + "/v1/hochladen", data=pdf.read_bytes(), method="POST", headers={"X-Vyvy-Sitzung": sitzung, "X-Vyvy-Dateiname": pdf.name})
    urllib.request.urlopen(req, timeout=120).read()
    lief = mit.laufend > 0
    mit.leeren()
    t0 = time.monotonic()
    code, d = smoke.frage(url, sitzung, FRAGE, abfrage_s=1.0)
    dauer = round(time.monotonic() - t0, 1)
    aufrufe = list(mit.aufrufe)
    smoke.rufe(url, "/v1/sitzung", "DELETE", sitzung=sitzung)
    text = d.get("text", "")
    return {"http": code, "dauer_s": dauer, **summe(aufrufe), "sauber": sauber(text), "antwort": text or d.get("fehler", ""), "vorrechnen_unterbrochen": lief,
            "je_aufruf": [{k: a.get(k) for k in ("prompt_n", "cache_n", "predicted_n")} for a in aufrufe]}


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
        ram = Speicher(lambda: {"server": server.pid})
        if LAEUFE[name].get("vorspann"):  # erst warten, bis der Dienst in Ruhe vorgerechnet hat; dann ist die Frage der Alltagsfall
            v = vorspann_abwarten(time.monotonic(), vorspann.MAX_IM_SPEICHER, VORSPANN_FRIST_S)  # dieser Weg hat keine Kopie auf der Platte
            notiere({"art": "vorspann", "lauf": name, "vorrechnen_s": v["bereit_s"], "je_aufruf": [{k: a.get(k) for k in ("prompt_n", "cache_n")} for a in mit.aufrufe], "dateien_mb": v["dateien_mb"]})
        kern = geladener_kern(Path(f"/proc/{server.pid}/maps").read_text())
        notiere({"art": "frage", "lauf": name, "kern": kern, **scan_frage(mit), **ram.werte()})
    finally:
        beende()
        server.terminate()
        server.wait(timeout=60)
        mit.ende()


# ---- Hardware-Matrix: was die Maschine wirklich hergibt ----
def gruppe(proc: Path = PROC, wurzel: Path = CGROUP) -> Path | None:
    """Die cgroup (v2) dieses Prozesses. live.ram_gb() liest nur die Wurzel: das stimmt im Container, nicht in einer Gruppe von systemd-run."""
    try:
        pfad = next(z[3:] for z in (proc / "self" / "cgroup").read_text().splitlines() if z.startswith("0::"))
    except (OSError, StopIteration):
        return None
    eigene = wurzel / pfad.strip("/")
    return eigene if ".." not in pfad and eigene.is_dir() else wurzel if wurzel.is_dir() else None


def begrenzung(proc: Path = PROC, wurzel: Path = CGROUP) -> dict:
    """Die engste Grenze zwischen der eigenen Gruppe und der Wurzel; None: keine. „cpu_zeit“ ist ein Zeitanteil in Kernen, die erlaubten vCPU nennt nutzbare_vcpu()."""
    eigene = g = gruppe(proc, wurzel)
    enge: dict[str, list[float]] = {"memory.max": [], "memory.swap.max": [], "cpu.max": []}
    while g is not None:
        for datei, werte in enge.items():
            with contextlib.suppress(OSError):
                teile = (g / datei).read_text().split()
                if teile and teile[0].isdigit():
                    werte.append(int(teile[0]) / (int(teile[1]) if datei == "cpu.max" else 1024**3))
        g = None if g == wurzel else g.parent
    ram, swap, cpu = (round(min(w), 2) if w else None for w in enge.values())
    return {"gruppe": None if eigene is None else "/" + eigene.relative_to(wurzel).as_posix().strip("."), "ram_gb": ram, "swap_gb": swap, "cpu_zeit": cpu}


def nutzbare_vcpu() -> list[int]:
    """Die logischen Prozessoren, auf denen dieser Prozess laufen darf; os.cpu_count() sieht eine Begrenzung nicht."""
    return sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else list(range(os.cpu_count() or 1))


def klasse_passt(klasse: str, vcpu: int, ram: float) -> str:
    """Leer, wenn die Maschine zur Klasse passt; sonst der Grund."""
    k = KLASSEN[klasse]
    von, bis = k["ram_gb"]
    if vcpu == k["vcpu"] and von <= ram <= bis:
        return ""
    return f"{k['titel']}: hier sind {vcpu} vCPU und {_z(ram)} GB nutzbar, die Klasse verlangt {k['vcpu']} vCPU und {_z(von)} bis {_z(bis)} GB. Eine Messung unter diesem Namen wäre falsch."


def cpu_auswahl(kerne: list[list[int]], n: int) -> list[int]:
    """Erst je ein Thread auf jedem echten Kern, dann die zweiten."""
    return sorted([c for reihe in zip_longest(*kerne) for c in reihe if c is not None][:n])


def begrenzt_argv(klasse: str, kerne: list[list[int]], befehl: list[str], umgebung, uid: int, gid: int) -> list[str]:
    """Derselbe Befehl als eigener Benutzer in einer Gruppe von systemd: die Kerne, den Arbeitsspeicher und den Swap der Klasse, mehr nicht."""
    k = KLASSEN[klasse]
    if len(cpus := cpu_auswahl(kerne, k["vcpu"])) < k["vcpu"]:
        raise SystemExit(f"Die Topologie zeigt nur {len(cpus)} Prozessoren, die Klasse braucht {k['vcpu']}.")
    return ["sudo", "-n", "systemd-run", "--scope", "--quiet", "--collect", f"--uid={uid}", f"--gid={gid}", "-p", "AllowedCPUs=" + ",".join(map(str, cpus)), "-p", f"MemoryMax={k['grenze_gb'] * 1024**3}",
            "-p", "MemorySwapMax=0", "env", *(f"{n}={umgebung[n]}" for n in UMGEBUNG if n in umgebung), *befehl]


def _z(x: float | None, einheit: str = "", stellen: int = 1) -> str:
    return "–" if x is None else f"{x:.{stellen}f}".replace(".", ",") + (f" {einheit}" if einheit else "")


def beschreibe(vcpu: list[int], kerne: list[list[int]], maschine_vcpu: int, ram: float, grenze: dict) -> str:
    """Was gemessen wird und was davon eine Begrenzung ist, in einem Satz."""
    belegt = [b for k in kerne if (b := set(k) & set(vcpu))]
    je = {len(b) for b in belegt}
    threads = {frozenset({1}): "je ein Thread", frozenset({2}): "je zwei Threads"}.get(frozenset(je), "ungleich viele Threads")
    ort = f"auf {len(belegt)} echten Kernen ({threads})" if len(belegt) != 1 else f"auf 1 echten Kern ({threads.removeprefix('je ')})"
    text = f"{len(vcpu)} {f'von {maschine_vcpu} ' if len(vcpu) < maschine_vcpu else ''}vCPU ({', '.join(map(str, vcpu))}) {ort if belegt else 'ohne lesbare Topologie'}, {_z(ram)} GB Arbeitsspeicher"
    if len(vcpu) == maschine_vcpu and grenze["ram_gb"] is None and grenze["cpu_zeit"] is None:
        return text + ", nicht begrenzt (ganze Maschine)"
    teile = ["Kerne" if len(vcpu) < maschine_vcpu else "", "Arbeitsspeicher" if grenze["ram_gb"] is not None else "", f"Rechenzeit auf {_z(grenze['cpu_zeit'])} Kerne" if grenze["cpu_zeit"] is not None else ""]
    return text + f"; begrenzt durch eine Gruppe (cgroup): {', '.join(t for t in teile if t)}" + (", Swap gesperrt" if grenze["swap_gb"] == 0 else "") + ". Das Betriebssystem läuft außerhalb der Grenze"


def dateisystem(pfad: Path, mounts: Path = PROC / "mounts") -> str:
    try:
        orte = [z.split()[1:3] for z in mounts.read_text().splitlines()]
    except OSError:
        return "unbekannt"
    passend = [(len(ort), art) for ort, art in orte if pfad.is_relative_to(ort)]
    return max(passend, key=lambda x: x[0])[1] if passend else "unbekannt"


def slot_ordner_waehlen(kandidaten: list[Path], frei: Callable[[Path], int] = lambda p: shutil.disk_usage(p).free, mounts: Path = PROC / "mounts") -> dict:
    """Der erste Ordner mit Platz für alle Vorspann-Dateien, sonst der mit dem meisten Platz. Im Codespace hat /dev/shm nur 64 MB: dann liegen die Slots auf der Platte, und das steht im Ergebnis."""
    stand = []
    for p in kandidaten:
        da = next(x for x in (p, *p.parents) if x.exists())
        stand.append({"pfad": str(p), "dateisystem": dateisystem(da, mounts), "frei": frei(da)})
    wahl = next((x for x in stand if x["frei"] >= SLOT_BEDARF), max(stand, key=lambda x: x["frei"]))
    grund = "" if wahl is stand[0] else f"{stand[0]['pfad']} hat nur {_z(stand[0]['frei'] / 1024**3, 'GB', 2)} frei, gebraucht werden {_z(SLOT_BEDARF / 1024**3, 'GB')}"
    return {"pfad": wahl["pfad"], "dateisystem": wahl["dateisystem"], "frei_gb": round(wahl["frei"] / 1024**3, 2), "im_arbeitsspeicher": wahl["dateisystem"] in ("tmpfs", "ramfs"), "grund": grund}


def modell_waehlen(kurz: str) -> None:
    """Stellt den Live-Start auf dieses Modell; für Q4_K_M und Q5_K_M des 9B gibt es kein Profil des Produkts, es entsteht nur in diesem Prozess."""
    if kurz == "4b":
        os.environ.pop("VYVY_PROFIL", None)
        return
    os.environ["VYVY_PROFIL"] = "alltag"
    if kurz != "q6":
        live.CFG["profile"][f"matrix-{kurz}"] = {**live.CFG["profile"]["alltag"], **{k: v for k, v in modell_angabe(kurz).items() if k != "lizenz"}}
        os.environ["VYVY_PROFIL"] = f"matrix-{kurz}"


def schalter_da(name: str) -> bool:
    return any(name in (ROOT / datei).read_text(encoding="utf-8") for datei in ("tools/live/live.py", "vyvy_core/dienst.py"))


def kern_einstellen(kern: str, repack: str) -> dict:
    """Rechenkern und Umpackung über die Schalter des Starts; solange er sie nicht kennt, über die gefilterte Ordnerkopie und --no-repack."""
    for k in ("VYVY_SERVER_BIN", "VYVY_KERN", "VYVY_REPACK"):
        os.environ.pop(k, None)
    weg = "Auswahl des Modellservers"
    if schalter_da("VYVY_KERN"):
        os.environ["VYVY_KERN"] = kern
        weg = "VYVY_KERN"
    elif kern == "avx2":
        os.environ["VYVY_SERVER_BIN"] = str(kern_ordner("avx2") / "llama-server")
        weg = "gefilterte Ordnerkopie"
    von_hand = repack == "aus" and not schalter_da("VYVY_REPACK")
    if repack == "aus" and not von_hand:
        os.environ["VYVY_REPACK"] = "aus"
    return {"weg": weg, "repack_von_hand": von_hand}


def varianten(befehlssatz: list[str]) -> list[str]:
    return ["auto", "avx2"] if AVX512 <= set(befehlssatz) else ["auto"]


def kern_stimmt(kern: str, geladen: str) -> bool:
    return geladen in AVX2_KERNE if kern == "avx2" else geladen != "unbekannt"


def server_zeile(argv: list[str], threads: int, port: int, ohne_repack: bool) -> list[str]:
    neu = list(argv)
    neu[neu.index("-t") + 1], neu[neu.index("--port") + 1] = str(threads), str(port)
    return neu + (["--no-repack"] if ohne_repack and "--no-repack" not in neu else [])


@contextlib.contextmanager
def produktstart(threads: int, ram: float, ohne_repack: bool) -> Iterator[None]:
    """live.start() bleibt der Startweg des Produkts. Geändert: der Modellserver hört auf dem Port hinter der Mitschrift, und er bekommt die Threads und die RAM-Prüfung die Menge, die die Begrenzung wirklich lässt."""
    befehl, ram_gb = live.server_befehl, live.ram_gb
    live.server_befehl = lambda *a, **k: server_zeile(befehl(*a, **k), threads, PORT_MITSCHRIFT, ohne_repack)
    live.ram_gb = lambda: ram
    try:
        yield
    finally:
        live.server_befehl, live.ram_gb = befehl, ram_gb


# ---- Hardware-Matrix: Kaltstart ----
def im_cache(pfad: Path) -> float | None:
    """Anteil der Datei, der im Seitencache liegt (mincore); None: nicht messbar."""
    if sys.platform == "win32":
        return None
    try:
        n = pfad.stat().st_size
        fd = os.open(pfad, os.O_RDONLY)
    except OSError:
        return None
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        libc.mmap.restype, libc.mmap.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
        libc.munmap.argtypes, libc.mincore.argtypes = [ctypes.c_void_p, ctypes.c_size_t], [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
        adresse = libc.mmap(None, n, 1, 1, fd, 0)  # PROT_READ, MAP_SHARED
        if adresse in (None, ctypes.c_void_p(-1).value):
            return None
        try:
            seiten = (ctypes.c_ubyte * -(-n // os.sysconf("SC_PAGE_SIZE")))()
            return round(sum(b & 1 for b in bytes(seiten)) / len(seiten), 4) if libc.mincore(adresse, n, seiten) == 0 else None
        finally:
            libc.munmap(adresse, n)
    finally:
        os.close(fd)


def _drop_caches(_: Path) -> None:
    schalter = PROC / "sys" / "vm" / "drop_caches"
    if schalter.exists():
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run([*([] if os.geteuid() == 0 else ["sudo", "-n"]), "sh", "-c", f"echo 1 > {schalter}"], capture_output=True, timeout=120)


def _fadvise(pfad: Path) -> None:
    if hasattr(os, "posix_fadvise"):
        fd = os.open(pfad, os.O_RDONLY)
        try:
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        finally:
            os.close(fd)


def cache_leeren(pfad: Path) -> dict:
    """Leert den Seitencache des ganzen Rechners, ersatzweise nur den der Modelldatei, und misst nach. „kalt“ nur, wenn der Rest nachgewiesen höchstens KALT_ANTEIL ist."""
    vorher = nachher = im_cache(pfad)
    if hasattr(os, "sync"):
        os.sync()  # nur geschriebene Seiten lassen sich verwerfen
    for name, leeren in (("drop_caches", _drop_caches), ("posix_fadvise", _fadvise)):
        leeren(pfad)
        nachher = im_cache(pfad)
        if nachher is not None and nachher <= KALT_ANTEIL:
            return {"vorher": vorher, "nachher": nachher, "weg": name, "kalt": True}
    return {"vorher": vorher, "nachher": nachher, "weg": "nicht gelungen", "kalt": False}


# ---- Hardware-Matrix: Start, Warten, Beenden ----
def _gesund(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


class Startuhr:
    """Sekunden vom Startbefehl bis /health 200 von Modellserver und Dienst, alle 0,2 s selbst gefragt: live.start() schaut nur alle 2 s nach."""

    def __init__(self) -> None:
        self.zeiten: dict[str, float | None] = {"modell_bereit_s": None, "dienst_bereit_s": None}
        self._ende = threading.Event()
        self.t0 = time.monotonic()
        self._t = threading.Thread(target=self._lauf, daemon=True)
        self._t.start()

    def _lauf(self) -> None:
        for name, port in (("modell_bereit_s", PORT_MITSCHRIFT), ("dienst_bereit_s", live.CFG["ports"]["dienst"])):  # der Dienst startet erst, wenn der Modellserver antwortet
            while not _gesund(f"http://127.0.0.1:{port}/health"):
                if self._ende.wait(0.2):
                    return
            self.zeiten[name] = round(time.monotonic() - self.t0, 1)

    def ende(self) -> dict:
        self._t.join(5)
        self._ende.set()
        return self.zeiten


def vorspann_abwarten(t0: float, soll: int, frist: float) -> dict:
    """Wartet, bis `soll` Vorspann-Dateien im Slot-Ordner liegen und ruhen; gezählt wird bis zur letzten Änderung. Gilt gleich, ob der Dienst sie rechnet oder von der Platte holt."""
    stand: dict[str, int] = {}
    letzte = time.monotonic()
    bereit = None
    while bereit is None and time.monotonic() - t0 < frist:
        neu = {}
        for p in live.slot_ordner().glob("vorspann-*"):
            if p.suffix in (".bin", ".platte"):  # .platte: ein Link auf die Platten-Kopie
                with contextlib.suppress(OSError):
                    neu[p.stem] = p.stat().st_size
        if neu != stand:
            stand, letzte = neu, time.monotonic()
        elif len(stand) >= soll and min(stand.values()) > 0 and time.monotonic() - letzte >= RUHE_S:
            bereit = round(letzte - t0, 1)
        time.sleep(0.1)
    return {"bereit_s": bereit, "dateien": len(stand), "dateien_mb": sorted(round(n / 1024**2, 1) for n in stand.values())}


def soll_fassungen() -> int:
    """Wie viele Fassungen der Dienst bereitlegt: alle nur mit Kopie auf der Platte (dafür muss der Modellserver seinen Stand nennen), sonst so viele, wie im Arbeitsspeicher bleiben dürfen."""
    try:
        platte = bool(os.environ.get("VYVY_VORSPANN_ORDNER")) and bool(json.loads((live.HOME / "modell.stand").read_text(encoding="utf-8"))["server"])
    except (OSError, ValueError, KeyError):
        platte = False
    return len(vorspann.HAEUFIG) if platte else vorspann.MAX_IM_SPEICHER


def _pid(name: str) -> int | None:
    return zahl(live.HOME / f"{name}.pid")


def _sammle_ein(pid: int) -> None:
    with contextlib.suppress(ChildProcessError):
        os.waitpid(pid, 0)


def beende(namen: tuple[str, ...] = ("dienst", "modell")) -> float:
    """Das geordnete Beenden des Produkts. Hier sind die Prozesse Kinder dieses Programms: ohne Einsammeln blieben sie als Zombie stehen, und live.stoppe() wartete je 30 s."""
    for pid in filter(None, map(_pid, namen)):
        threading.Thread(target=_sammle_ein, args=(pid,), daemon=True).start()
    t0 = time.monotonic()
    live.stop() if "modell" in namen else live.stoppe("dienst")
    return round(time.monotonic() - t0, 1)


def dienst_ohne_vorspann() -> int:
    """Nur der Dienst neu, vor demselben warmen Modellserver, ohne Slot-Ordner: dann rechnet er nichts vor, und jedes Gespräch liest alles selbst."""
    beende(("dienst",))
    neu = {"VYVY_EXTERN": f"http://127.0.0.1:{PORT_SERVER}", "VYVY_SLOT_ORDNER": "", "VYVY_VORSPANN_ORDNER": ""}
    alt = {k: os.environ.get(k) for k in neu}
    os.environ.update(neu)
    try:
        return live.start()
    finally:
        for k, v in alt.items():
            os.environ.pop(k, None) if v is None else os.environ.update({k: v})


def _text(pfad: Path) -> str:
    try:
        return pfad.read_text(errors="replace")
    except OSError:
        return ""


def durchgang(kern: str, phasen: tuple[str, ...], repack: str, threads: int, ram: float, begrenzt: Path | None, fragen: int, merke: Callable[[dict], None]) -> None:
    """Eine Reihe von Starts mit demselben Rechenkern: je Start die Zeiten, der Vorspann, die Fragen und die Speicherspitzen; am Ende die Frage ohne Vorspann."""
    einst, modell = kern_einstellen(kern, repack), live.modell_pfad()
    mit = Mitschrift(horcht=PORT_SERVER, ziel=PORT_MITSCHRIFT)
    ablage = tempfile.TemporaryDirectory(prefix="matrix-vorspann-", dir=live.HOME)  # leer: ein Kaltstart findet keine Platten-Kopie, und der Vergleichskern rechnet selbst
    os.environ["VYVY_VORSPANN_ORDNER"] = ablage.name
    try:
        with produktstart(threads, ram, einst["repack_von_hand"]):
            for phase in phasen:
                def satz(art: str, werte: dict) -> None:
                    merke({"art": art, "variante": kern, "phase": phase, **werte})  # noqa: B023 - wird nur in dieser Runde benutzt

                beenden_s = beende()
                cache = cache_leeren(modell) if phase == "kalt" else {"nachher": im_cache(modell)}
                mit.leeren()
                speicher = Speicher(lambda: {"server": _pid("modell"), "dienst": _pid("dienst")}, live.slot_ordner(), begrenzt)
                uhr = Startuhr()
                rc = live.start()
                zeiten = uhr.ende()
                if rc != 0:
                    satz("speicher", speicher.werte())
                    satz("fehler", {"text": f"Start mit Code {rc}: {_text(live.HOME / 'logs' / 'modell.log')[-400:]}"})
                    return
                proc = PROC / str(_pid("modell"))
                zeile = _text(proc / "cmdline").split("\0")
                geladen = geladener_kern(_text(proc / "maps"))
                gelesen = zaehler(proc / "io").get("read_bytes")
                satz("start", {"beenden_s": beenden_s, **zeiten, "seitencache": cache, "gelesen_gb": None if gelesen is None else round(gelesen / 1024**3, 2), "datei_gb": round(modell.stat().st_size / 1024**3, 2), "kern": geladen, "kern_weg": einst["weg"], "schalter": " ".join(zeile[3:]).strip()})
                if not kern_stimmt(kern, geladen) or ("-t" in zeile and zeile[zeile.index("-t") + 1] != str(threads)):
                    satz("fehler", {"text": f"verlangt: Kern {kern}, {threads} Threads; geladen: {geladen}, Zeile: {' '.join(zeile[3:])}"})
                    return
                v = vorspann_abwarten(uhr.t0, soll_fassungen(), VORSPANN_FRIST_S)
                satz("vorspann", {**v, "quelle": "neu gerechnet" if mit.aufrufe else "von der Platte", "je_aufruf": [{k: a.get(k) for k in ("prompt_n", "cache_n")} for a in mit.aufrufe]})
                plan = ["bereit"] * (1 if phase == "warm" else fragen) if v["bereit_s"] is not None else []
                if not plan:
                    satz("fehler", {"text": f"Der Vorspann war nach {VORSPANN_FRIST_S} s nicht bereit ({v['dateien']} Dateien)"})
                if phase == phasen[-1]:
                    plan.append("ohne")
                for art in plan:
                    if art == "ohne" and (rc := dienst_ohne_vorspann()) != 0:
                        satz("fehler", {"text": f"Dienst ohne Vorspann: Code {rc}"})
                        break
                    f = scan_frage(mit)
                    satz("frage", {"vorspann": art, "vorspann_genutzt": bool(f["je_aufruf"]) and (f["je_aufruf"][0]["cache_n"] or 0) > 1000, "kern": geladen, **f})
                satz("speicher", speicher.werte())
    finally:
        beende()
        mit.ende()
        ablage.cleanup()


# ---- Hardware-Matrix: Ergebnis ----
PHASEN = {"kalt": "Kaltstart", "warm": "Warmstart", "vergleich": "Start für den Vergleich (Seitencache warm, keine Platten-Kopie)"}


def _swap_text(saetze: list[dict]) -> str:
    s = [x["swap"] for x in saetze if x["swap"]]
    if len(s) < len(saetze):
        return "nicht messbar"
    g = [x["gruppe"] for x in saetze if "gruppe" in x]
    ein, aus, hoch = sum(x["seiten_ein"] for x in s), sum(x["seiten_aus"] for x in s), max(x["belegt_max_gb"] for x in s)
    in_gruppe = max((x["swap_belegt_max_gb"] or 0 for x in g), default=0)
    da = f"vorhanden {_z(s[0]['groesse_gb'], 'GB')}" + (", für die Gruppe gesperrt" if any(x["swap_grenze_gb"] == 0 for x in g) else "")
    if ein == aus == 0 and in_gruppe == 0 and hoch <= s[0]["belegt_start_gb"] + 0.01:
        return f"kein Swap benutzt ({da})"
    return f"**Swap im System benutzt**: höchstens {_z(hoch, 'GB', 2)}, Seiten ein {ein}, aus {aus}" + (f"; in der Gruppe {_z(in_gruppe, 'GB', 2)}" if g else "") + f" ({da})"


def tabelle(saetze: list[dict]) -> str:
    """Kurzfassung für die Zusammenfassung des Laufs. „–“: nicht gemessen; „nicht erreicht“: gemessen, aber nicht fertig geworden."""
    m = next(x for x in saetze if x["art"] == "maschine")
    spalten = list(dict.fromkeys(x["variante"] for x in saetze if x.get("variante")))

    def hole(v: str, art: str, **passt) -> list[dict]:
        return [x for x in saetze if x["art"] == art and x.get("variante") == v and all(x.get(k) == w for k, w in passt.items())]

    def zeit(v: str, art: str, phase: str, feld: str) -> str:
        t = hole(v, art, phase=phase)
        zusatz = f" ({t[0]['quelle']}, {t[0]['dateien']} Dateien)" if t and art == "vorspann" else ""
        return ("nicht erreicht" if t[0].get(feld) is None else _z(t[0][feld], "s")) + zusatz if t else "–"

    def cache(v: str) -> str:
        t = hole(v, "start", phase="kalt")
        if not t:
            return "–"
        c = t[0]["seitencache"]
        rest = "nicht messbar" if c["nachher"] is None else _z(100 * c["nachher"], "%")
        return ("" if c["kalt"] else "**nicht belegt kalt**: ") + f"{rest} ({c['weg']}), danach {_z(t[0]['gelesen_gb'], stellen=2)} von {_z(t[0]['datei_gb'], 'GB', 2)} gelesen"

    def fragen(v: str, art: str) -> str:
        t = hole(v, "frage", vorspann=art)
        if not t:
            return "–"
        richtig = sum(x["http"] == 200 and x["sauber"] for x in t)
        urteil = f"{richtig} von {len(t)} richtig" if len(t) > 1 else "Antwort richtig" if richtig else "Antwort falsch"
        lief = sum(x.get("vorrechnen_unterbrochen", False) for x in t)
        return f"{' / '.join(_z(x['dauer_s']) for x in t)} s; {urteil}" + (f"; {lief} davon {'unterbrach' if lief == 1 else 'unterbrachen'} das Vorrechnen" if lief else "") + ("; Vorspann nicht genutzt" if art == "bereit" and not all(x.get("vorspann_genutzt", True) for x in t) else "")

    def tempo(v: str, art: str) -> str:
        t = [x for x in hole(v, "frage", vorspann=art) if x["prefill_tok_s"] and x["erzeugung_tok_s"]]
        return " / ".join(_z(statistics.median(x[k] for x in t)) for k in ("prefill_tok_s", "erzeugung_tok_s")) if t else "–"

    def bench_werte(v: str) -> str:
        t = [x for x in hole(v, "bench") if "pp512" in x]
        return " / ".join(f"{_z(t[0][k]['tok_s'])} ± {_z(t[0][k]['streuung'], stellen=2)}" for k in ("pp512", "tg128")) if t else "–"

    def spitze(v: str, *felder: str, art=max) -> str:
        t = hole(v, "speicher")
        return " / ".join(_z(art((x[f] for x in t if x[f] is not None), default=None), stellen=2) for f in felder) + " GB" if t else "–"

    def in_gruppe(v: str) -> str:
        t = [x["gruppe"] for x in hole(v, "speicher") if "gruppe" in x]
        if not t:
            return "–"
        return (f"{_z(max((x['spitze_gb'] for x in t if x['spitze_gb'] is not None), default=None))} von {_z(t[0]['grenze_gb'], 'GB')}, nicht verdrängbar {_z(max((x['nicht_verdraengbar_gb'] for x in t if x['nicht_verdraengbar_gb'] is not None), default=None), 'GB')}; "
                f"{t[-1]['an_der_grenze']}-mal an der Grenze, {t[-1]['oom_kill']} Prozesse vom System beendet")

    da = [p for p in PHASEN if any(x.get("phase") == p for x in saetze)]
    zeilen: list[tuple[str, Callable[[str], str]]] = []
    for p in da:
        zeilen += [(f"{PHASEN[p]}: Dienst antwortet nach", lambda v, p=p: zeit(v, "start", p, "dienst_bereit_s")), (f"{PHASEN[p]}: Vorspann vollständig nach", lambda v, p=p: zeit(v, "vorspann", p, "bereit_s"))]
    zeilen += [("Modelldatei vor dem Kaltstart im Seitencache", cache), ("Scan-Frage ohne Vorspann", lambda v: fragen(v, "ohne")), ("Scan-Frage mit bereitem Vorspann", lambda v: fragen(v, "bereit")),
               ("Lesen / Erzeugen ohne Vorspann, Token/s", lambda v: tempo(v, "ohne")), ("Lesen / Erzeugen mit Vorspann, Token/s (Median)", lambda v: tempo(v, "bereit"))]
    if any(x["art"] == "bench" for x in saetze):
        zeilen.append(("llama-bench pp512 / tg128, Token/s", bench_werte))
    zeilen += [("Modellserver, Spitze gesamt / ohne eingeblendete Datei", lambda v: spitze(v, "spitze_rss_gb", "spitze_ohne_datei_gb")), ("Dienst / Slot-Dateien, Spitze", lambda v: spitze(v, "spitze_dienst_gb", "spitze_slots_gb")),
               ("Alles zusammen, Spitze", lambda v: spitze(v, "spitze_zusammen_gb")), ("Kleinste verfügbare Menge im System", lambda v: spitze(v, "kleinste_freie_menge_gb", art=min))]
    if any("gruppe" in x for x in saetze if x["art"] == "speicher"):
        zeilen.append(("Gruppe (cgroup), Spitze mit Dateicache", in_gruppe))
    zeilen.append(("Swap", lambda v: _swap_text(t) if (t := hole(v, "speicher")) else "–"))

    s, e = m["slot_ordner"], next((x for x in saetze if x["art"] == "einrichtung"), None)
    kopf = [f"### Hardware-Matrix: {KLASSEN[m['klasse']]['titel']}, {m['datei']}", "", f"- CPU: {m['cpu']}; AVX-512: {'ja' if len(varianten(m['befehlssatz'])) > 1 else 'nein'}", f"- Umfang: {m['befund']}",
            f"- Slot-Ordner: `{s['pfad']}` ({s['dateisystem']}, {'im Arbeitsspeicher' if s['im_arbeitsspeicher'] else 'nicht im Arbeitsspeicher'})" + (f"; {s['grund']}" if s["grund"] else ""),
            f"- Stand: {m['stand']}; Platten-Kopie des Vorspanns im Programm: {'ja' if m['platten_kopie'] else 'nein'}; Umpackung: {m.get('repack', 'auto')}", f"- Download, Prüfung und Einrichtung (nicht mitgezählt): {_z(e['dauer_s'], 's') if e else '–'}",
            *(f"- **Fehler** ({x.get('variante', '')}, {x.get('phase', x['art'])}): {' '.join((x.get('text') or x.get('fehler', '')).split())[-300:]}" for x in saetze if x["art"] == "fehler" or "fehler" in x), ""]
    namen = [f"Kern {next((x['kern'] for x in hole(v, 'start')), '?')} ({'Auswahl beim Start' if v == 'auto' else 'AVX2 erzwungen'})" for v in spalten]
    tafel = [f"| Messung | {' | '.join(namen)} |", "|---|" + "---|" * len(spalten), *(f"| {titel} | {' | '.join(wert(v) for v in spalten)} |" for titel, wert in zeilen)] if spalten else []
    return "\n".join([*kopf, *tafel, "", "Virtuelle Maschine mit Nachbarn und eine synthetische Datei: kein Messwert eines Büro-PCs. Verschiedene Aufträge laufen auf verschiedenen Maschinen; vergleichbar sind nur gleiche CPUs.", ""])


def _einrichtung(kurz: str) -> list[dict]:
    zeilen = [json.loads(z) for z in _text(live.HOME / "cpu_levers.jsonl").splitlines() if '"einrichtung"' in z]
    return [z for z in zeilen if z.get("modell") == kurz][-1:]


def matrix(klasse: str, kurz: str, repack: str = "auto", fragen: int = 2, wiederholungen: int = 3) -> int:
    """0: vollständig gemessen; 1: etwas fehlt (steht im Ergebnis); 2: gar nicht erst begonnen. Eine falsche Antwort des Modells ist ein Befund, kein Fehler des Werkzeugs."""
    grenze, vcpu = begrenzung(), nutzbare_vcpu()
    threads = min(len(vcpu), math.ceil(grenze["cpu_zeit"])) if grenze["cpu_zeit"] else len(vcpu)
    ram = min(live.ram_gb(), grenze["ram_gb"] or math.inf)
    if grund := klasse_passt(klasse, threads, ram):
        print(grund, file=sys.stderr)
        return 2
    modell_waehlen(kurz)
    if not (live.server_pfad().is_file() and live.modell_ok() and live.ocr_bereit()):
        print(f"Modellserver, Modell oder Texterkennung fehlt: zuerst python tools/benchmark/cpu_levers.py vorbereiten --modell {kurz}", file=sys.stderr)
        return 2
    beende()  # im Codespace läuft der Live-Start schon; seine Slots liegen noch im üblichen Ordner
    os.environ.setdefault("VYVY_START_FRIST_S", "600")  # stürzt der Modellserver ab, wartet der Start nicht 30 Minuten
    slots = slot_ordner_waehlen([Path(live.CFG["slot_ordner"]), live.HOME / "slots"])
    live.CFG["slot_ordner"] = slots["pfad"]
    saetze, m = _einrichtung(kurz), maschine()

    def merke(satz: dict) -> None:
        saetze.append(notiere({"klasse": klasse, "modell": kurz, **satz}))

    stand = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip() or "unbekannt"
    merke({"art": "maschine", "datei": live.modell_pfad().name, **m, "ram_gb": round(ram, 2), "threads": threads, "vcpu_nutzbar": vcpu, "begrenzung": grenze, "befund": beschreibe(vcpu, m["kerne"], m["logisch"], ram, grenze), "slot_ordner": slots, "repack": repack,
           "stand": stand, "kern_schalter": schalter_da("VYVY_KERN"), "platten_kopie": schalter_da("VYVY_VORSPANN_ORDNER"), "lauf": os.environ.get("GITHUB_RUN_ID", ""), "laufnummer": os.environ.get("LAUFNUMMER", "")})
    kerne = varianten(m["befehlssatz"])
    begrenzt = gruppe() if grenze["ram_gb"] is not None else None
    try:
        for kern in kerne:
            try:
                durchgang(kern, ("kalt", "warm") if kern == "auto" else ("vergleich",), repack, threads, ram, begrenzt, fragen, merke)
            except Exception as e:  # noqa: BLE001 - der Rest wird trotzdem gemessen, der Fehler steht im Ergebnis
                merke({"art": "fehler", "variante": kern, "text": f"{type(e).__name__}: {e}"})
        for kern in kerne if len(kerne) > 1 else ():
            merke({"art": "bench", "variante": kern, **bench_lauf(bench_zeile("avx2" if kern == "avx2" else "alle", live.modell_pfad(), wiederholungen, ["-t", str(threads), *(["--repack", "0"] if repack == "aus" else [])]))})
    finally:
        text = tabelle(saetze)
        print(text, flush=True)
        if ziel := os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(ziel, "a", encoding="utf-8") as f:
                f.write(text + "\n")
    return 1 if any("fehler" in (x["art"], *x) or x.get("http", 200) != 200 for x in saetze) else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("befehl", choices=["vorbereiten", "bench", "frage", "matrix"])
    ap.add_argument("--laeufe", default="A,A2,B,C", help="Kommaliste aus " + ", ".join(LAEUFE))
    ap.add_argument("-r", "--wiederholungen", type=int, default=3, help="Wiederholungen von llama-bench")
    ap.add_argument("--klasse", choices=list(KLASSEN), help="matrix: " + "; ".join(f"{k} = {v['titel']}" for k, v in KLASSEN.items()))
    ap.add_argument("--modell", choices=list(MODELLE), default="", help="matrix und vorbereiten: 4b = Referenzmodell Qwen3.5-4B Q4_K_M, q6, q5 und q4 = Qwen3.5-9B; matrix nimmt ohne Angabe das erste der Klasse")
    ap.add_argument("--repack", choices=["auto", "aus"], default="auto", help="matrix: „aus“ lässt die Gewichte ungepackt (nur bei Q4_K_M ein Unterschied)")
    ap.add_argument("--fragen", type=int, default=2, help="matrix: Wiederholungen der Scan-Frage mit bereitem Vorspann vor dem Warmstart (danach folgt noch eine)")
    ap.add_argument("--begrenzen", action="store_true", help="matrix: Klasse 1 auf einer größeren Maschine nachstellen (cgroup über systemd-run, braucht sudo ohne Passwort); für k2 und k3 ohne Wirkung")
    a = ap.parse_args(argv)
    if a.befehl == "vorbereiten":
        return vorbereiten(a.modell)
    if a.befehl == "matrix":
        if not a.klasse:
            ap.error("matrix braucht --klasse")
        kurz = a.modell or KLASSEN[a.klasse]["modelle"][0]
        if kurz not in KLASSEN[a.klasse]["modelle"]:
            ap.error(f"{a.klasse} misst nur {', '.join(KLASSEN[a.klasse]['modelle'])}")
        if a.fragen < 2:
            ap.error("--fragen braucht mindestens 2, sonst ist keine Streuung sichtbar")
        if a.begrenzen and "grenze_gb" in KLASSEN[a.klasse]:
            selbst = [sys.executable, str(Path(__file__).resolve()), *(x for x in (sys.argv[1:] if argv is None else argv) if x != "--begrenzen")]
            zeile = begrenzt_argv(a.klasse, geschwister(), selbst, os.environ, os.getuid(), os.getgid())
            sys.stdout.flush()
            os.execvp(zeile[0], zeile)
        return matrix(a.klasse, kurz, a.repack, a.fragen, a.wiederholungen)
    namen = a.laeufe.split(",")
    if unbekannt := [n for n in namen if n not in LAEUFE]:
        ap.error(f"unbekannte Läufe: {', '.join(unbekannt)}")
    notiere({"art": "maschine", **maschine()})
    for n in namen:
        bench(n, a.wiederholungen) if a.befehl == "bench" else frage(n)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
