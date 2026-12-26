#!/usr/bin/env python3
"""Live-Start des Assistenten in einem Codespace (oder auf jedem Linux-Rechner): Einrichten einmal, Starten mit einem Befehl, Prüfen, Beenden.

    bash tools/live/start.sh             richtet ein, wenn nötig, und startet Modellserver und Dienst
    python tools/live/live.py einrichten Bibliotheken, vorgebautes Modellserver-Release laden (gepinnt, SHA-256), Modell laden und gegen die SHA-256 prüfen; mit --bauen stattdessen aus dem Quelltext bauen
    python tools/live/live.py start      Modellserver (mit den Pflicht-Flags, Slots im Arbeitsspeicher) und Dienst starten; VYVY_EXTERN=http://127.0.0.1:<port> nimmt einen schon laufenden Server
    python tools/live/live.py status     läuft es, und was sagt /health
    python tools/live/live.py stop       beendet beide, die Slots werden vorher gelöscht (Sitzungen enden)

Kein Geheimnis, kein Konto, kein ausgehender Verkehr außer den einmaligen Downloads beim Einrichten (vorgebautes Release des Modellservers von GitHub, Modell von Hugging Face, beides mit festem Stand und Prüfsumme).
Der Dienst hört nur auf 127.0.0.1; erreichbar wird er im Codespace über die private Portweiterleitung (nur das angemeldete GitHub-Konto). Konfiguration: core/live_start.json.

Schalter in der Umgebung, die am Modellserver etwas ändern (ohne Angabe bleibt alles, wie es ist):
    VYVY_VORSPANN_ORDNER=<Ordner>  wo die Kopien des Vorspanns liegen, die einen Neustart überstehen (sonst <VYVY_LIVE_DIR>/vorspann); leer: keine Kopien (vyvy_core/vorspann.py)
    VYVY_KERN=avx2|avx512|amx      Rechenkern der CPU; sonst wählt der Modellserver selbst, nur AMX (Intel-Server) nimmt der Start aus. Gemessen am 9B Q6_K: AVX-512 liest 1,5- bis 2-mal so schnell wie AVX2;
                                   beim Erzeugen ist es auf AMD gleich schnell, auf Intel Xeon langsamer (2,8 statt 3,8 Token/s). AMX ist nicht schneller als AVX-512 und braucht 13,3 statt 7,9 GB
    VYVY_REPACK=aus                Gewichte beim Laden nicht umpacken. Einzelmessung auf AVX2: Q4_K_M las so 15,7 statt 13,7 Token/s
    VYVY_VORGRIFF=wiederholung     Der Modellserver rät die nächsten Wörter aus dem Text desselben Platzes und prüft sie in einem Zug. Ohne Angabe aus; nur zum Messen
    VYVY_VORGRIFF=dflash           Ein kleiner Entwurfsmodell-Zusatz (Pfad in VYVY_DRAFTER) schlägt Wörter vor, das große Modell prüft sie. Ohne Angabe aus; nur zum Messen
    VYVY_LADEN=ohne-mmap           Die Modelldatei wird gelesen statt eingeblendet. Ohne Angabe aus; nur zum Messen
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

CFG = json.loads((ROOT / "core" / "live_start.json").read_text(encoding="utf-8"))
HOME = Path(os.environ.get("VYVY_LIVE_DIR", str(Path.home() / "vyvy-live")))
OCR_HILFE = "Ubuntu: apt-get install tesseract-ocr tesseract-ocr-deu; macOS: brew install tesseract tesseract-lang"
NICHT_NOETIG = {"llama-cpp-python", "huggingface_hub"}  # die Laufzeit ist der Modellserver, geladen wird mit tools/hf_fetch_pinned.py
#: Wahl -> Bibliotheken libggml-cpu-<Name>.so und was die CPU dafür können muss (llama.cpp, ggml/src/CMakeLists.txt und cpu-feats.cpp)
KERNE = {"avx2": ("haswell",), "avx512": ("skylakex", "cannonlake", "cascadelake", "cooperlake", "icelake", "zen4"), "amx": ("sapphirerapids",)}
AVX2 = {"avx2", "fma", "f16c", "bmi2"}
_AVX512 = AVX2 | {"avx512f", "avx512cd", "avx512vl", "avx512dq", "avx512bw"}
BEFEHLE = {"avx2": AVX2, "avx512": _AVX512, "amx": _AVX512 | {"amx_int8"}}
LADER = Path("/lib64/ld-linux-x86-64.so.2")


#: llama.cpp docs/speculative.md, Stand core/live_start.json. Nie ngram-mod oder --spec-default: deren Tabelle teilen sich alle Plätze, also alle Gespräche
VORGRIFF = {"wiederholung": ["--spec-type", "ngram-simple", "--spec-ngram-simple-size-n", "5", "--spec-ngram-simple-size-m", "16"],
            "dflash": ["--spec-type", "draft-dflash", "--spec-draft-n-max", "4", "-md"]}  # der Pfad des Drafters kommt aus VYVY_DRAFTER


def sha256(pfad: Path) -> str:
    h = hashlib.sha256()
    with pfad.open("rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def modell_cfg() -> dict:
    """Das Modell dieses Starts: ohne Profil das Referenzmodell, mit VYVY_PROFIL (oder --profil) das Profil aus core/live_start.json (alltag = Qwen3.5-9B Q6_K)."""
    name = os.environ.get("VYVY_PROFIL", "").strip()
    if not name:
        return CFG["modell"]
    if name not in CFG.get("profile", {}):
        raise SystemExit(f"Unbekanntes Profil „{name}“. Gültig: {', '.join(sorted(CFG.get('profile', {})))} (ohne Profil gilt das Referenzmodell).")
    return CFG["profile"][name]


def modell_pfad() -> Path:
    return Path(os.environ.get("VYVY_MODELL_ORDNER", str(HOME / "modelle"))) / modell_cfg()["datei"]


def _hat_dev_shm() -> bool:
    return os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK)


def slot_ordner() -> Path:
    """Linux: /dev/shm (Arbeitsspeicher). Ohne /dev/shm (macOS): ein privater Ordner im Temp-Verzeichnis dieses Benutzers; stop() löscht ihn, im Arbeitsspeicher liegt er dort nicht."""
    if _hat_dev_shm():
        return Path(CFG["slot_ordner"])
    return Path(tempfile.gettempdir()) / f"vyvy-slots-{os.getuid()}"


def binaer_cfg() -> dict:
    """Das vorgebaute Release: ohne Angabe die CPU-Fassung; mit VYVY_VULKAN=1 (oder --vulkan) die Fassung für integrierte Grafik. Beide wählen den Rechenkern der CPU beim Start, und ohne nutzbares
    Vulkan-Gerät rechnet auch die zweite auf der CPU. Die Grafiktreiber (libvulkan1, Mesa) bringt der Rechner mit, sie werden nicht installiert. Tempo mit echter iGPU: ungemessen."""
    return CFG["server"]["binaer_vulkan" if os.environ.get("VYVY_VULKAN") == "1" else "binaer"]


def binaer_pfad() -> Path:
    b = binaer_cfg()
    return HOME / "llama-bin" / b.get("ordner", b["release"]) / b["wurzel"] / "llama-server"


def gebaut_pfad() -> Path:
    return HOME / "llama.cpp" / "build" / "bin" / "llama-server"


def server_pfad() -> Path:
    """Vorrang: VYVY_SERVER_BIN, dann das geprüfte Release, dann der selbst gebaute Server."""
    if "VYVY_SERVER_BIN" in os.environ:
        return Path(os.environ["VYVY_SERVER_BIN"])
    return binaer_pfad() if binaer_pfad().is_file() or not gebaut_pfad().is_file() else gebaut_pfad()


def modell_ok(pfad: Path | None = None) -> bool:
    """Die Datei ist da, hat die Größe und die SHA-256 des Plans: nur dann wird sie geladen und gestartet. Ein Vermerk neben der Datei (Größe, Änderungszeit, Prüfsumme) erspart bei den
    nächsten Starts das erneute Lesen von mehreren GB; ändert sich Größe oder Zeit, gilt er nicht mehr. Ist der Ordner schreibgeschützt (Container), wird jedes Mal geprüft."""
    p = pfad or modell_pfad()
    cfg = modell_cfg()
    if not (p.is_file() and p.stat().st_size == cfg["bytes"]):
        return False
    vermerk = p.with_name(p.name + ".geprueft")
    stand = {"bytes": p.stat().st_size, "mtime_ns": p.stat().st_mtime_ns, "sha256": cfg["sha256"]}
    try:
        if json.loads(vermerk.read_text(encoding="utf-8")) == stand:
            return True
    except (OSError, ValueError):
        pass
    if sha256(p) != cfg["sha256"]:
        return False
    try:
        vermerk.write_text(json.dumps(stand), encoding="utf-8")
    except OSError:
        pass
    return True


def threads() -> int:
    """Die logischen Prozessoren, auf denen dieser Prozess laufen darf (Container mit --cpuset-cpus, taskset, systemd AllowedCPUs); os.cpu_count() nennt alle des Rechners."""
    return len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 2


def wahl(name: str, *gueltig: str) -> str:
    """Ein Schalter aus der Umgebung; ohne Angabe oder bei einem unbekannten Wert gilt „auto“."""
    wert = os.environ.get(name, "").strip().lower() or "auto"
    if wert in ("auto", *gueltig):
        return wert
    print(f"Hinweis: {name}={wert} ist unbekannt (gültig: auto, {', '.join(gueltig)}); es gilt auto.", file=sys.stderr)
    return "auto"


def prozessor(cpuinfo: Path = Path("/proc/cpuinfo")) -> tuple[str, set[str]]:
    """Name und Befehlssätze der CPU; außerhalb von Linux x86_64 ohne Befehlssätze."""
    try:
        text = cpuinfo.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    name, flags = re.search(r"^model name\s*:\s*(.+)$", text, re.M), re.search(r"^flags\s*:\s*(.+)$", text, re.M)
    return name[1] if name else platform.machine(), set(flags[1].split()) if flags else set()


def kern_aufruf(server_bin: Path, kern: str, befehle: set[str]) -> tuple[list[str], Path | None]:
    """Aufruf und Arbeitsordner des Modellservers für den gewünschten Rechenkern (KERNE); geht es hier nicht, ein Hinweis und der gewöhnliche Aufruf.

    Der Server nimmt den besten Rechenkern aus zwei Ordnern: dem seines Programms, aufgelöst über /proc/self/exe, und dem Arbeitsordner (ggml-backend-reg.cpp). Startet ihn der Lader des Systems, zeigt
    /proc/self/exe auf den Lader, und es zählt nur der Arbeitsordner mit Links auf die gewünschten Bibliotheken. Eine Kopie des Programms ginge im Container nicht: /opt/llama ist schreibgeschützt, und auf dem
    flüchtigen Speicher von Docker (tmpfs, immer noexec) startet kein Programm; einem Link in den Programmordner folgt er."""
    if kern == "auto":
        return [str(server_bin)], None
    quelle = server_bin.resolve().parent
    kerne = [p for k in KERNE[kern] if (p := quelle / f"libggml-cpu-{k}.so").is_file()]
    if not BEFEHLE[kern] <= befehle:
        grund = f"diese CPU kann {dict(avx2='AVX2', avx512='AVX-512', amx='AMX')[kern]} nicht"
    elif not kerne or not LADER.is_file():
        grund = "dieser Modellserver bringt keine wählbaren Rechenkerne mit"
    else:
        ordner = HOME / "kern" / kern
        ordner.mkdir(parents=True, exist_ok=True)
        for p in ordner.iterdir():
            if p.is_symlink():
                p.unlink()
        for p in [*kerne, *(p for p in quelle.glob("libggml-*.so") if not p.name.startswith("libggml-cpu-"))]:
            (ordner / p.name).symlink_to(p)
        aufruf = [str(LADER), str(server_bin.resolve())]
        if subprocess.run([*aufruf, "--version"], capture_output=True, cwd=ordner).returncode == 0:
            return aufruf, ordner
        grund = "der Modellserver startet so nicht"
    print(f"Hinweis: VYVY_KERN={kern} geht hier nicht, {grund}. Der Modellserver wählt den Rechenkern selbst.", file=sys.stderr)
    return [str(server_bin)], None


def kern_zeile(cpu: str, befehle: set[str], pid: int, kern: str, umpacken: bool) -> str:
    """Der Satz für das Protokoll. Der Rechenkern ist der, den der laufende Modellserver wirklich geladen hat."""
    try:
        geladen = re.search(r"libggml-cpu-([\w.]+)\.so", Path(f"/proc/{pid}/maps").read_text(encoding="utf-8", errors="replace"))
    except OSError:
        geladen = None
    satz = next((t for t, noetig in (("AVX-512 mit VNNI", BEFEHLE["avx512"] | {"avx512_vnni"}), ("AVX-512", BEFEHLE["avx512"]), ("AVX2 mit VNNI", AVX2 | {"avx_vnni"}), ("AVX2", AVX2)) if noetig <= befehle),
                "ohne AVX2" if befehle else "nicht ermittelt")
    return (f"Rechenkern: CPU {cpu}, Befehlssatz {satz}, gewählt {geladen[1] if geladen else 'fest eingebaut'} ({kern if kern.startswith('automatisch') else 'VYVY_KERN=' + kern}), "
            f"Umpacken der Gewichte {'an' if umpacken else 'aus'}.")


def vorspann_stand(argv: list[str], version: str) -> dict:
    """Wozu eine Kopie des Vorspanns gehört (vyvy_core/vorspann.py): Modell, Modellserver, Kontext je Slot, KV-Typ. Nennt der Server keinen Stand, bleibt er leer, und es gibt keine Kopie."""
    zeile = next((z.strip() for z in version.splitlines() if z.startswith("version:") and "unknown" not in z), "")
    kv = [argv[argv.index(s) + 1] if s in argv else os.environ.get(f"LLAMA_ARG_CACHE_TYPE_{s[-1].upper()}", "f16") for s in ("-ctk", "-ctv")]
    return {"modell": modell_cfg()["sha256"], "server": zeile, "kontext": int(CFG["kontext_je_slot"]), "kv": "/".join(kv)}


def server_befehl(server_bin: str, modell: str, mit_reasoning_flag: bool, threads: int) -> list[str]:
    """Die Zeile des Modellservers: nur Loopback, Slots im Arbeitsspeicher, die Pflicht-Flags der Isolation, Kontext = Slots × Kontext je Slot. Die Stapelgröße (-b, -ub) ist klein, damit ein Abbruch greift: der Server prüft zwischen zwei Stapeln, ob der Auftrag noch gewollt ist (Messung 21.12.2026, 9B ohne GPU, Standardstapel: 57 s bis zur Freigabe)."""
    from vyvy_core.slot_broker import flags_missing

    n, ctx = int(CFG["slots"]), int(CFG["kontext_je_slot"])
    vorgriff = wahl("VYVY_VORGRIFF", *VORGRIFF)
    drafter = [os.environ["VYVY_DRAFTER"]] if vorgriff == "dflash" else []
    argv = [server_bin, "-m", modell, "-c", str(n * ctx), "-np", str(n), "-t", str(threads), "-b", str(CFG["batch"]), "-ub", str(CFG["batch"]), "--jinja", *(["--reasoning", "off"] if mit_reasoning_flag else []), "--host", "127.0.0.1",
            "--port", str(CFG["ports"]["modell"]), "--slot-save-path", str(slot_ordner()), "--cache-ram", "0", "--no-cache-idle-slots", *(["--no-repack"] if wahl("VYVY_REPACK", "aus") == "aus" else []),
            *(["--load-mode", "none"] if wahl("VYVY_LADEN", "ohne-mmap") == "ohne-mmap" else []), *VORGRIFF.get(vorgriff, []), *drafter]
    if (fehlt := flags_missing(argv)):
        raise SystemExit(f"Der Serverbefehl enthält die Pflicht-Flags nicht: {fehlt}")
    return argv


def lauf(argv: list[str], **kw) -> None:
    print("+", " ".join(argv), flush=True)
    subprocess.run(argv, check=True, **kw)


def archiv_ok(pfad: Path) -> bool:
    b = binaer_cfg()
    return pfad.is_file() and pfad.stat().st_size == b["bytes"] and sha256(pfad) == b["sha256"]


def binaer_holen(quelle: str | None = None) -> int:
    """Das vorgebaute Release laden (feste Größe und SHA-256), erst nach der Prüfung entpacken; Pfade aus dem Archiv dürfen den Zielordner nicht verlassen."""
    b = binaer_cfg()
    if binaer_pfad().is_file():
        return 0
    if quelle is None and (platform.system(), platform.machine()) != ("Linux", "x86_64"):
        print(f"Das vorgebaute Release gilt für {b['plattform']}; hier mit --bauen aus dem Quelltext einrichten.", file=sys.stderr)
        return 5
    ziel = HOME / "llama-bin" / b.get("ordner", b["release"])
    ziel.mkdir(parents=True, exist_ok=True)
    archiv = ziel / b["datei"]
    if not archiv_ok(archiv):
        teil = archiv.with_suffix(archiv.suffix + ".teil")
        print("+ Laden:", b["url"], flush=True)
        with urllib.request.urlopen(quelle or b["url"], timeout=60) as r, teil.open("wb") as f:
            shutil.copyfileobj(r, f)
        teil.replace(archiv)
    if not archiv_ok(archiv):
        archiv.unlink(missing_ok=True)
        print("Das Archiv hat nicht die gepinnte Größe oder Prüfsumme und wurde gelöscht.", file=sys.stderr)
        return 4
    try:
        with tarfile.open(archiv) as t:
            t.extractall(ziel, filter="data")
    except tarfile.TarError as e:
        print(f"Das Archiv lässt sich nicht sicher entpacken: {e}", file=sys.stderr)
        return 4
    if not binaer_pfad().is_file():
        print("Im Archiv fehlt llama-server.", file=sys.stderr)
        return 4
    return 0


def server_bauen() -> int:
    server = HOME / "llama.cpp"
    if not (server / ".git").is_dir():
        lauf(["git", "init", "-q", str(server)])
        lauf(["git", "-C", str(server), "remote", "add", "origin", f"https://github.com/{CFG['server']['repo']}"])
    lauf(["git", "-C", str(server), "fetch", "-q", "--depth", "1", "origin", CFG["server"]["commit"]])
    lauf(["git", "-C", str(server), "checkout", "-q", "--detach", "FETCH_HEAD"])
    if subprocess.run(["git", "-C", str(server), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip() != CFG["server"]["commit"]:
        print("Der ausgecheckte Stand weicht vom gepinnten ab.", file=sys.stderr)
        return 2
    if not gebaut_pfad().is_file():
        lauf(["cmake", "-S", str(server), "-B", str(server / "build"), "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release", "-DGGML_NATIVE=ON", "-DLLAMA_CURL=OFF", "-DLLAMA_BUILD_TESTS=OFF", "-DLLAMA_BUILD_EXAMPLES=OFF"])
        lauf(["cmake", "--build", str(server / "build"), "-j", str(threads()), "--target", "llama-server"])
    return 0


def ocr_bereit() -> bool:
    return bool(shutil.which("tesseract")) and _hat_sprachdaten()


def _hat_sprachdaten() -> bool:
    try:
        antwort = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return False
    return "deu" in antwort.stdout.split()


def ocr_einrichten() -> bool:
    """Das Programm tesseract mit den deutschen Sprachdaten (Systemvoraussetzung der Texterkennung für Scan-PDFs): holt es einmal beim Einrichten (apt, Apache-2.0), wenn es fehlt. Ein Fehlschlag
    bricht die Einrichtung nie ab; ohne Tesseract bleiben Scan-Seiten leer, mit Hinweis."""
    if ocr_bereit():
        return True
    if platform.system() == "Darwin":
        if not shutil.which("brew"):
            return False
        befehle = [["brew", "install", "tesseract", "tesseract-lang"]]
    else:
        befehle = [["apt-get", "update", "-qq"], ["apt-get", "install", "-y", "-qq", "--no-install-recommends", "tesseract-ocr", "tesseract-ocr-deu"]]
    for befehl in befehle:
        try:
            if subprocess.run(befehl if platform.system() == "Darwin" or os.geteuid() == 0 else ["sudo", "-n", *befehl], capture_output=True, text=True, timeout=900).returncode != 0 and "update" not in befehl:  # frische Abbilder haben leere Paketlisten; eine gestörte Fremdquelle beim update entscheidet nicht, erst install
                return False
        except (OSError, subprocess.SubprocessError):
            return False
    return ocr_bereit()


def einrichten(bauen: bool = False) -> int:
    if not os.environ.get("VYVY_EXTERN") and (hinweis := ram_hinweis()):
        print(f"Einrichtung abgebrochen, bevor etwas geladen wird: {hinweis}", file=sys.stderr)
        return 7
    HOME.mkdir(parents=True, exist_ok=True)
    pins = [z.strip() for z in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines() if "==" in z and z.split("==")[0].strip() not in NICHT_NOETIG]
    lauf([sys.executable, "-m", "pip", "install", "--quiet", *pins])
    if not ocr_einrichten():
        print(f"Hinweis: tesseract mit deu fehlt; Scan-PDFs bleiben ungelesen ({OCR_HILFE}).", file=sys.stderr)
    if (rc := server_bauen() if bauen else binaer_holen()) != 0:
        return rc
    if not modell_ok():
        m = modell_cfg()
        ordner = Path(os.environ.get("VYVY_MODELL_ORDNER", str(HOME / "modelle")))
        ordner.mkdir(parents=True, exist_ok=True)
        lauf([sys.executable, str(ROOT / "tools" / "hf_fetch_pinned.py"), "--repo", m["repo"], "--revision", m["revision"], "--pattern", m["datei"], "--out", str(ordner),
              "--max-bytes", str(m["bytes"] + 1_000_000), "--verify-sha", "--workers", "1"])
        if not modell_ok():
            modell_pfad().unlink(missing_ok=True)
            print("Die Modelldatei hat nicht die gepinnte Prüfsumme und wurde gelöscht.", file=sys.stderr)
            return 3
    print("Einrichtung fertig.")
    return 0


def warte(url: str, bis: float) -> bool:
    while time.time() < bis:
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                if r.status == 200:
                    return True
        except OSError:
            pass
        time.sleep(2)
    return False


def lebt(pidfile: Path) -> bool:
    try:
        os.kill(int(pidfile.read_text()), 0)
        return True
    except (OSError, ValueError):
        return False


BEENDET = 8  # Rückgabe von `start`: der Modellserver oder der Dienst hat sich beim Start beendet


def beendet(name: str, prozess: subprocess.Popen | None) -> bool:
    """Ein eigener Kindprozess bliebe nach seinem Ende in der Prozesstabelle stehen und gälte für `lebt` weiter als lebend; einer aus einem früheren Start ist kein Kind mehr, da zählt seine PID."""
    return prozess.poll() is not None if prozess else not lebt(HOME / f"{name}.pid")


def warte_auf(name: str, prozess: subprocess.Popen | None, url: str, bis: float) -> bool:
    """Wie `warte`, aber ohne Rest der Frist, sobald der Prozess nicht mehr da ist."""
    while time.time() < bis and not beendet(name, prozess):
        if warte(url, min(bis, time.time() + 1)):
            return True
    return False


def melde_ende(name: str, ab: int) -> int:
    """Der Satz mit Ursache und Ausweg, dazu die letzten Zeilen des Protokolls seit diesem Start; ohne die PID-Datei beginnt der nächste Start von vorn."""
    (HOME / f"{name}.pid").unlink(missing_ok=True)
    log = HOME / "logs" / f"{name}.log"
    try:
        with log.open("rb") as f:
            f.seek(ab)
            zeilen = f.read()[-20_000:].decode("utf-8", "replace").splitlines()[-15:]
    except OSError:
        zeilen = []
    if name == "modell":
        satz = "Der Modellserver hat sich beim Laden beendet (mögliche Ursache: zu wenig freier Arbeitsspeicher); bitte den Speicher prüfen, die letzten Zeilen des Protokolls ansehen und danach erneut „start“ aufrufen."
    else:
        satz = f"Der Dienst hat sich beim Start beendet (mögliche Ursache: Port {CFG['ports']['dienst']} ist schon belegt); bitte die letzten Zeilen des Protokolls ansehen, die Ursache beheben und danach erneut „start“ aufrufen."
    print(f"{satz} Protokoll: {log}", *(f"  {z}" for z in zeilen), sep="\n", file=sys.stderr, flush=True)
    return BEENDET


def speichergrenzen() -> list[float]:
    """Die Grenzen (Byte) der eigenen cgroup (v2) und aller über ihr: im Container steht sie an der Wurzel, in einer Gruppe von systemd weiter unten."""
    try:
        pfad = next((z[3:] for z in Path("/proc/self/cgroup").read_text().splitlines() if z.startswith("0::")), "")
    except OSError:
        pfad = ""
    teile = [] if ".." in pfad else [t for t in pfad.split("/") if t]
    grenzen = []
    for n in range(len(teile) + 1):
        try:
            grenze = Path("/sys/fs/cgroup", *teile[:n], "memory.max").read_text().strip()
        except OSError:
            continue
        if grenze.isdigit():
            grenzen.append(float(grenze))
    return grenzen


def ram_gb() -> float:
    """Arbeitsspeicher dieses Rechners, oder die engste Grenze, die für diesen Prozess gesetzt ist (Container, systemd)."""
    try:
        if platform.system() == "Darwin":
            gesamt = float(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=10).stdout.strip())
        else:
            gesamt = min(float(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")), *speichergrenzen(), float("inf"))
        return gesamt / 1024**3
    except (OSError, ValueError, subprocess.SubprocessError):
        return float("inf")  # nicht messbar: nicht blockieren


RAM_TOLERANZ = 0.9  # Rechner melden weniger als aufgedruckt (Firmware, Grafikanteil): ein 16-GB-Rechner zeigt 15,3 bis 15,9 GiB; Messung Codespace 21.12.2026: 15.993 MB


def ram_hinweis() -> str:
    """Leer, wenn der Arbeitsspeicher für das gewählte Modell reicht (oder die Prüfung ausdrücklich aus ist); sonst die Meldung mit Ausweg."""
    cfg = modell_cfg()
    ram, noetig = ram_gb(), float(cfg.get("ram_min_gb", 0))
    if ram >= noetig * RAM_TOLERANZ or os.environ.get("VYVY_RAM_PRUEFUNG") == "aus":
        return ""
    profil = os.environ.get("VYVY_PROFIL", "").strip()
    return (f"{cfg['datei']} braucht mindestens {noetig:.0f} GB Arbeitsspeicher, dieser Rechner hat {ram:.1f} GB. Das Modell würde im Swap laufen (gemessen: 8 GB, 9B Q6_K, rund 4 Token/s "
            f"bei der Prompt-Verarbeitung, Antworten über fünf Minuten). Auf diesem Rechner: ohne --profil starten (Referenzmodell Qwen3.5-4B, 2,7 GB)"
            + (f"; das Profil {profil} gehört auf einen Rechner mit mindestens {noetig:.0f} GB" if profil else "") + ". Wer es trotzdem will: VYVY_RAM_PRUEFUNG=aus.")


def start_frist_s() -> float:
    """Wie lange der Start auf den Modellserver wartet (Standard 1800 s; Messung 21.12.2026: das erste Laden des 9B auf dem Mac dauerte fast elf Minuten)."""
    try:
        return max(30.0, float(os.environ.get("VYVY_START_FRIST_S", "1800")))
    except ValueError:
        return 1800.0


def vorspann_schalter() -> list[str]:
    ordner = os.environ.get("VYVY_VORSPANN_ORDNER", str(HOME / "vorspann")).strip()
    try:
        return ["--vorspann-ordner", os.path.abspath(ordner), "--vorspann-stand", (HOME / "modell.stand").read_text(encoding="utf-8")] if ordner else []
    except OSError:
        return []


def start(allein: bool = False) -> int:
    """`allein`: niemand sonst sieht nach den Prozessen (Aufruf von der Kommandozeile), also bricht der Start mit BEENDET ab, wenn sich einer beendet. Im Container tut das tools/service/entry.py; es braucht dafür
    Code 1 und die PID-Datei."""
    HOME.mkdir(parents=True, exist_ok=True)
    (HOME / "logs").mkdir(exist_ok=True)
    kinder: dict[str, subprocess.Popen] = {}
    ab = {n: (HOME / "logs" / f"{n}.log").stat().st_size if (HOME / "logs" / f"{n}.log").is_file() else 0 for n in ("modell", "dienst")}
    extern = os.environ.get("VYVY_EXTERN", "")
    modell_url = extern or f"http://127.0.0.1:{CFG['ports']['modell']}"
    gestartet = 0
    if not ocr_bereit():
        text = f"tesseract mit den deutschen Sprachdaten (deu) fehlt: Scan-PDFs würden leer bleiben. Installieren: {OCR_HILFE}."
        if os.environ.get("VYVY_OCR_PFLICHT") == "1":
            print(f"Start abgebrochen: {text}", file=sys.stderr)
            return 6
        print(f"Hinweis: {text}", file=sys.stderr)
    if not extern and not lebt(HOME / "modell.pid"):
        cfg = modell_cfg()
        if (hinweis := ram_hinweis()):
            print(f"Start abgebrochen: {hinweis}", file=sys.stderr)
            return 7
        bin_ = server_pfad()
        pfad = modell_pfad()
        if not bin_.is_file():
            print(f"Der Modellserver (llama-server) fehlt: {bin_}. Einrichten: python tools/live/live.py einrichten (auf macOS und arm64 mit --bauen).", file=sys.stderr)
            return 2
        if not pfad.is_file():
            print(f"Die Modelldatei fehlt: {pfad} ({cfg['bytes'] / 1e9:.1f} GB, SHA-256 gepinnt). Einrichten lädt und prüft sie: python tools/live/live.py einrichten.", file=sys.stderr)
            return 2
        if not modell_ok():
            print(f"Die Modelldatei {pfad} hat nicht die gepinnte Größe oder Prüfsumme und wird nicht gestartet. Löschen und neu einrichten.", file=sys.stderr)
            return 2
        slot_ordner().mkdir(mode=0o700, parents=True, exist_ok=True)
        cpu, befehle = prozessor()
        kern = wahl("VYVY_KERN", *KERNE)
        ohne_amx = kern == "auto" and "amx_int8" in befehle  # der Modellserver nähme sonst den Kern mit AMX: 13,3 statt 7,9 GB beim 9B, auf 16 GB lagert der Rechner dann aus
        aufruf, arbeitsordner = kern_aufruf(bin_, "avx512" if ohne_amx else kern, befehle)
        hilfe = subprocess.run([str(bin_), "--help"], capture_output=True, text=True).stdout
        version = subprocess.run([str(bin_), "--version"], capture_output=True, text=True)
        argv = server_befehl(str(bin_), os.path.abspath(pfad), "--reasoning" in hilfe, threads())
        with open(HOME / "logs" / "modell.log", "ab") as lf:
            p = kinder["modell"] = subprocess.Popen([*aufruf, *argv[1:]], stdout=lf, stderr=subprocess.STDOUT, cwd=arbeitsordner, start_new_session=True)
        (HOME / "modell.pid").write_text(str(p.pid))
        (HOME / "modell.stand").write_text(json.dumps(vorspann_stand(argv, version.stdout + version.stderr)))  # gilt, solange dieser Server läuft, auch wenn nur der Dienst neu startet
        gestartet = p.pid
        print("Modellserver startet (Laden dauert einige Minuten) …", flush=True)
    bis, aufsicht = time.time() + start_frist_s(), allein and not extern
    if not (warte_auf("modell", kinder.get("modell"), modell_url + "/health", bis) if aufsicht else warte(modell_url + "/health", bis)):
        if aufsicht and beendet("modell", kinder.get("modell")):
            return melde_ende("modell", ab["modell"])
        print(f"Der Modellserver ist nach {start_frist_s():.0f} s noch nicht gesund. Er kann noch laden (das erste Laden eines großen Modells dauert bei kaltem Dateicache oder voller Platte lange): "
              f"mit „python tools/live/live.py status“ nachsehen und danach erneut „start“ aufrufen, oder die Frist mit VYVY_START_FRIST_S verlängern. Protokoll: {HOME / 'logs' / 'modell.log'}", file=sys.stderr)
        return 1
    if gestartet:
        zeile = kern_zeile(cpu, befehle, gestartet, "automatisch" if arbeitsordner is None else "automatisch, ohne AMX" if ohne_amx else kern, "--no-repack" not in argv)
        print(zeile, flush=True)
        with open(HOME / "logs" / "modell.log", "a", encoding="utf-8") as lf:
            print(zeile, file=lf)
    if not lebt(HOME / "dienst.pid"):
        env = {**os.environ, "VYVY_SERVER_URL": modell_url, "VYVY_DATEN": str(HOME / "daten")}
        with open(HOME / "logs" / "dienst.log", "ab") as lf:
            p = kinder["dienst"] = subprocess.Popen([sys.executable, "-m", "vyvy_core.dienst", "--host", os.environ.get("VYVY_DIENST_HOST", "127.0.0.1"), "--port", str(CFG["ports"]["dienst"]), "--pack", modell_cfg()["paket"], "--mandant", "live", "--frist", str(CFG["frist_s"]), *([] if extern else ["--slot-ordner", str(slot_ordner()), *vorspann_schalter()]), *(["--nativ"] if os.environ.get("VYVY_NATIV", "1") != "0" else [])],
                                 stdout=lf, stderr=subprocess.STDOUT, cwd=ROOT, env=env, start_new_session=True)
        (HOME / "dienst.pid").write_text(str(p.pid))
    adresse, bis = f"http://127.0.0.1:{CFG['ports']['dienst']}/health", time.time() + 60
    if not (warte_auf("dienst", kinder.get("dienst"), adresse, bis) if allein else warte(adresse, bis)):
        if allein and beendet("dienst", kinder.get("dienst")):
            return melde_ende("dienst", ab["dienst"])
        print("Der Dienst wurde nicht gesund; siehe", HOME / "logs" / "dienst.log", file=sys.stderr)
        return 1
    name, domain = os.environ.get("CODESPACE_NAME"), os.environ.get("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN")
    adresse = f"https://{name}-{CFG['ports']['dienst']}.{domain}/" if name and domain else f"http://127.0.0.1:{CFG['ports']['dienst']}/"
    print(f"Läuft. Im Browser öffnen: {adresse}")
    if name and domain:
        print("Im Codespace: Reiter „Ports“, Port 8000 (privat, nur Ihr GitHub-Konto). Prüfen: python tools/live/smoke.py")
    else:
        print("Prüfen: python tools/live/smoke.py; beenden: bash tools/live/start.sh stop")
    return 0


def stoppe(name: str) -> None:
    pid = HOME / f"{name}.pid"
    if lebt(pid):
        os.kill(int(pid.read_text()), signal.SIGTERM)  # der Dienst löscht beim Ende die Slots aller Sitzungen
        for _ in range(60):
            if not lebt(pid):
                break
            time.sleep(0.5)
    pid.unlink(missing_ok=True)


def stop() -> int:
    stoppe("dienst")
    stoppe("modell")
    shutil.rmtree(slot_ordner(), ignore_errors=True)
    print("Beendet; Slots gelöscht.")
    return 0


def status() -> int:
    for n, port in (("modell", CFG["ports"]["modell"]), ("dienst", CFG["ports"]["dienst"])):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
                print(f"{n}: läuft ({r.status})")
        except OSError:
            print(f"{n}: nicht erreichbar")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("befehl", choices=["einrichten", "start", "status", "stop"])
    ap.add_argument("--profil", default="", help="Modellprofil aus core/live_start.json (alltag = Qwen3.5-9B Q6_K); ohne Angabe das Referenzmodell. Gleichwertig: VYVY_PROFIL")
    ap.add_argument("--vulkan", action="store_true", help="vorgebautes Release mit Vulkan für integrierte Grafik (Linux x86_64), ohne Gerät läuft es auf der CPU; am echten Büro-PC ungemessen. Gleichwertig: VYVY_VULKAN=1")
    ap.add_argument("--bauen", action="store_true", help="Modellserver aus dem Quelltext bauen (dauert im Codespace 30 bis 45 Minuten) statt das geprüfte Release zu laden")
    a = ap.parse_args(argv)
    if a.vulkan:
        os.environ["VYVY_VULKAN"] = "1"
    if a.profil:
        os.environ["VYVY_PROFIL"] = a.profil
    modell_cfg()  # ein unbekanntes Profil scheitert hier mit den gültigen Namen, nicht erst nach dem Einrichten
    if a.befehl == "einrichten":
        return einrichten(a.bauen)
    return {"start": lambda: start(allein=True), "status": status, "stop": stop}[a.befehl]()


if __name__ == "__main__":
    raise SystemExit(main())
