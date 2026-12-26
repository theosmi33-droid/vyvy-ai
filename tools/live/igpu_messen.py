#!/usr/bin/env python3
"""Ein Befehl misst auf einem Büro-PC, ob die integrierte Grafik schneller ist als der Prozessor (Windows oder Linux, x86_64, nur Python nötig).

    python tools/live/igpu_messen.py --modell <Pfad zur GGUF-Datei>

Lädt das geprüfte llama.cpp mit Vulkan (feste Prüfsumme), stellt dem Modellserver nacheinander dieselben sechs erfundenen Büroaufgaben und schreibt eine Tabelle: erst nur Prozessor, dann
Grafik mit und ohne Flash Attention, dann ohne „cooperative matrix“ (bekannte Ursache für langsames Lesen auf Intel-Grafik); mit --openvino noch Intel OpenVINO. Es verlässt nichts den Rechner; aus dem Netz kommt nur das Programm.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tempo_hebel as T  # noqa: E402

CFG = json.loads((ROOT / "core" / "live_start.json").read_text(encoding="utf-8"))
ANFRAGEN = Path(__file__).resolve().parent / "igpu_anfragen.json"
PORT = 8099  # nicht der Anschluss des laufenden Assistenten
#: (System, Maschine) -> Programm; Linux ist derselbe Stand wie live.py --vulkan
PROGRAMME = {
    ("Linux", "x86_64"): {k: CFG["server"]["binaer_vulkan"][k] for k in ("datei", "url", "bytes", "sha256")},
    ("Windows", "AMD64"): {"datei": "llama-b13065-bin-win-vulkan-x64.zip", "url": "https://github.com/ggml-org/llama.cpp/releases/download/b13065/llama-b13065-bin-win-vulkan-x64.zip",
                           "bytes": 38721064, "sha256": "facb79388575c4ebec51f78b570627956d55ca35ad5d7e8ddb66b42c6b068321"},
}
R = "https://github.com/ggml-org/llama.cpp/releases/download/b13065/"
#: dasselbe Release mit OpenVINO 2026.5 (Laufzeit liegt bei, der Grafiktreiber nicht); nur mit --openvino
OPENVINO = {
    ("Linux", "x86_64"): {"datei": "llama-b13065-bin-ubuntu-openvino-2026.5-x64.tar.gz", "bytes": 124157661, "sha256": "00005de15b8459d76ca4f2cd659c4807ac1d96a7b7f269264c1c9522ac3f1a34"},
    ("Windows", "AMD64"): {"datei": "llama-b13065-bin-win-openvino-2026.5-x64.zip", "bytes": 107657015, "sha256": "884a17bb4a88de3ff657489b0c53637fbfed49cb0ec8de61b03f3613a4b16dfa"},
}
#: Name -> (Zusätze zur Serverzeile, Zusätze zur Umgebung); die erste Stufe ist der Vergleich
STUFEN = {
    "prozessor": (["--device", "none", "-ngl", "0"], {}),
    "grafik": (["-ngl", "99", "-fa", "on"], {}),
    "grafik-ohne-flash": (["-ngl", "99", "-fa", "off"], {}),
    "grafik-ohne-coopmat": (["-ngl", "99", "-fa", "on"], {"GGML_VK_DISABLE_COOPMAT": "1"}),
    "openvino-grafik": (["-ngl", "99"], {"GGML_OPENVINO_DEVICE": "GPU"}),  # eigenes Programm; wählt das Gerät nur über die Umgebung
}


def programm_holen(p: dict, ziel: Path, quelle: str | None = None) -> Path:
    """Archiv laden, Größe und SHA-256 prüfen, erst dann entpacken."""
    ziel.mkdir(parents=True, exist_ok=True)
    archiv = ziel / p["datei"]
    if not archiv.is_file():
        print("Lade:", p["url"], flush=True)
        with urllib.request.urlopen(quelle or p["url"], timeout=120) as r, archiv.open("wb") as f:
            while block := r.read(1 << 20):
                f.write(block)
    if archiv.stat().st_size != p["bytes"] or hashlib.sha256(archiv.read_bytes()).hexdigest() != p["sha256"]:
        archiv.unlink()
        raise SystemExit("Das Archiv hat nicht die erwartete Größe oder Prüfsumme und wurde gelöscht.")
    if p["datei"].endswith(".zip"):
        with zipfile.ZipFile(archiv) as z:
            z.extractall(ziel)
    else:
        with tarfile.open(archiv) as t:
            t.extractall(ziel, filter="data")
    name = "llama-server.exe" if platform.system() == "Windows" else "llama-server"
    treffer = sorted(ziel.rglob(name))
    if not treffer:
        raise SystemExit("Im Archiv fehlt llama-server.")
    return treffer[0]


def befehl(server: str, modell: str, threads: int, slots: str, zusatz: list[str]) -> list[str]:
    """Dieselben Einstellungen wie im Betrieb (core/live_start.json), dazu der Schalter der Stufe."""
    n, ctx = int(CFG["slots"]), int(CFG["kontext_je_slot"])
    return [server, "-m", modell, "-c", str(n * ctx), "-np", str(n), "-t", str(threads), "-b", str(CFG["batch"]), "-ub", str(CFG["batch"]), "--jinja", "--reasoning", "off", "--host", "127.0.0.1",
            "--port", str(PORT), "--slot-save-path", slots, "--cache-ram", "0", "--no-cache-idle-slots", *zusatz]


def grafik_von(server: str) -> list[str]:
    """Die Vulkan-Geräte, die das Programm selbst nennt (--list-devices); im Protokoll des Servers stehen sie nur mit Debug-Ausgabe."""
    aus = subprocess.run([server, "--list-devices"], capture_output=True, text=True, errors="replace", timeout=120).stdout
    return re.findall(r"^\s*Vulkan\d+: (.+?) \(\d+ MiB", aus, re.MULTILINE)


def warte(prozess: subprocess.Popen, url: str, frist_s: float) -> bool:
    ende = time.monotonic() + frist_s
    while time.monotonic() < ende and prozess.poll() is None:
        try:
            with urllib.request.urlopen(url + "/health", timeout=5) as r:
                if r.status == 200:
                    return True
        except OSError:
            pass
        time.sleep(1)
    return False


def stufe(name: str, server: str, modell: str, anfragen: list[dict], out: Path, threads: int, start_frist_s: float = 900.0) -> dict | None:
    zusatz, umgebung = STUFEN[name]
    url = f"http://127.0.0.1:{PORT}"
    log = out / f"{name}.log"
    with tempfile.TemporaryDirectory(prefix="vyvy-igpu-") as slots, log.open("wb") as f:
        p = subprocess.Popen(befehl(server, modell, threads, slots, zusatz), stdout=f, stderr=subprocess.STDOUT, env={**os.environ, **umgebung})
        try:
            if not warte(p, url, start_frist_s):
                return None
            doc = T.messen(anfragen, url, p.pid if Path("/proc").is_dir() else None)
        except OSError as e:
            print(f"Stufe {name} abgebrochen: {e}", file=sys.stderr)
            return None
        finally:
            p.terminate()
            try:
                p.wait(timeout=60)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
    (out / f"{name}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return doc


def messen(server: str, modell: str, out: Path, threads: int, openvino: str | None = None) -> str:
    out.mkdir(parents=True, exist_ok=True)
    anfragen = json.loads(ANFRAGEN.read_text(encoding="utf-8"))
    geraete = grafik_von(server)
    fertig, fehlt = {}, [] if geraete else ["Keine Grafik über Vulkan gefunden: gemessen ist nur der Prozessor. Grafiktreiber prüfen."]
    plan = [(n, server) for n in (STUFEN if geraete else ["prozessor"]) if n != "openvino-grafik"]
    for name, programm in plan + ([("openvino-grafik", openvino)] if openvino else []):
        print(f"== Stufe {name}", flush=True)
        doc = stufe(name, programm, modell, anfragen, out, threads)
        if doc is None:
            fehlt.append(f"Stufe {name} ist nicht durchgelaufen, siehe {name}.log")
        else:
            fertig[name] = [doc]
    kopf = [f"Rechner: {platform.system()} {platform.machine()}, {threads} Threads", f"Grafik: {', '.join(geraete) or 'keine gefunden'}", f"Modell: {Path(modell).name}", ""]
    text = "\n".join(kopf + ([T.bericht(fertig)] if fertig else []) + [""] + fehlt).rstrip() + "\n"
    (out / "bericht.txt").write_text(text, encoding="utf-8")
    return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--modell", type=Path, required=True)
    ap.add_argument("--server", type=Path, help="vorhandenes llama-server statt Laden")
    ap.add_argument("--out", type=Path, default=Path("igpu-messung"))
    ap.add_argument("--openvino", action="store_true", help="zusätzlich mit OpenVINO auf Intel-Grafik messen (lädt noch einmal gut 100 MB)")
    ap.add_argument("--threads", type=int, default=os.cpu_count() or 2)
    a = ap.parse_args(argv)
    if not a.modell.is_file():
        print(f"Die Modelldatei fehlt: {a.modell}", file=sys.stderr)
        return 2
    ziel = (platform.system(), platform.machine())
    if ziel not in PROGRAMME and (a.server is None or a.openvino):
        print(f"Für {ziel[0]} {ziel[1]} ist kein Programm hinterlegt; mit --server ein eigenes angeben (ohne --openvino).", file=sys.stderr)
        return 5
    server = a.server or programm_holen(PROGRAMME[ziel], a.out / "programm" / "vulkan")
    openvino = programm_holen({**OPENVINO[ziel], "url": R + OPENVINO[ziel]["datei"]}, a.out / "programm" / "openvino") if a.openvino else None
    print(messen(str(server.resolve()), str(a.modell.resolve()), a.out, a.threads, str(openvino.resolve()) if openvino else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
