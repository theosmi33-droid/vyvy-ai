#!/usr/bin/env python3
"""Live-Start des Assistenten in einem Codespace (oder auf jedem Linux-Rechner): Einrichten einmal, Starten mit einem Befehl, Prüfen, Beenden.

    bash tools/live/start.sh             richtet ein, wenn nötig, und startet Modellserver und Dienst
    python tools/live/live.py einrichten Bibliotheken, vorgebautes Modellserver-Release laden (gepinnt, SHA-256), Modell laden und gegen die SHA-256 prüfen; mit --bauen stattdessen aus dem Quelltext bauen
    python tools/live/live.py start      Modellserver (mit den Pflicht-Flags, Slots im Arbeitsspeicher) und Dienst starten; VYVY_EXTERN=http://127.0.0.1:<port> nimmt einen schon laufenden Server
    python tools/live/live.py status     läuft es, und was sagt /health
    python tools/live/live.py stop       beendet beide, die Slots werden vorher gelöscht (Sitzungen enden)

Kein Geheimnis, kein Konto, kein ausgehender Verkehr außer den einmaligen Downloads beim Einrichten (vorgebautes Release des Modellservers von GitHub, Modell von Hugging Face, beides mit festem Stand und Prüfsumme).
Der Dienst hört nur auf 127.0.0.1; erreichbar wird er im Codespace über die private Portweiterleitung (nur das angemeldete GitHub-Konto). Konfiguration: core/live_start.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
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


def server_befehl(server_bin: str, modell: str, mit_reasoning_flag: bool, threads: int) -> list[str]:
    """Die Zeile des Modellservers: nur Loopback, Slots im Arbeitsspeicher, die Pflicht-Flags der Isolation, Kontext = Slots × Kontext je Slot. Die Stapelgröße (-b, -ub) ist klein, damit ein Abbruch greift: der Server prüft zwischen zwei Stapeln, ob der Auftrag noch gewollt ist (Messung 21.12.2026, 9B ohne GPU, Standardstapel: 57 s bis zur Freigabe)."""
    from vyvy_core.slot_broker import flags_missing

    n, ctx = int(CFG["slots"]), int(CFG["kontext_je_slot"])
    argv = [server_bin, "-m", modell, "-c", str(n * ctx), "-np", str(n), "-t", str(threads), "-b", str(CFG["batch"]), "-ub", str(CFG["batch"]), "--jinja", *(["--reasoning", "off"] if mit_reasoning_flag else []), "--host", "127.0.0.1",
            "--port", str(CFG["ports"]["modell"]), "--slot-save-path", str(slot_ordner()), "--cache-ram", "0", "--no-cache-idle-slots"]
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
        lauf(["cmake", "--build", str(server / "build"), "-j", str(os.cpu_count() or 2), "--target", "llama-server"])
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


def ram_gb() -> float:
    """Arbeitsspeicher dieses Rechners (im Container das Limit, wenn eines gesetzt ist)."""
    try:
        if platform.system() == "Darwin":
            gesamt = float(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=10).stdout.strip())
        else:
            gesamt = float(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"))
            try:
                grenze = Path("/sys/fs/cgroup/memory.max").read_text().strip()
                if grenze.isdigit():
                    gesamt = min(gesamt, float(grenze))
            except OSError:
                pass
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


def start() -> int:
    HOME.mkdir(parents=True, exist_ok=True)
    (HOME / "logs").mkdir(exist_ok=True)
    extern = os.environ.get("VYVY_EXTERN", "")
    modell_url = extern or f"http://127.0.0.1:{CFG['ports']['modell']}"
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
        hilfe = subprocess.run([str(bin_), "--help"], capture_output=True, text=True).stdout
        argv = server_befehl(str(bin_), str(modell_pfad()), "--reasoning" in hilfe, os.cpu_count() or 2)
        with open(HOME / "logs" / "modell.log", "ab") as lf:
            p = subprocess.Popen(argv, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
        (HOME / "modell.pid").write_text(str(p.pid))
        print("Modellserver startet (Laden dauert einige Minuten) …", flush=True)
    if not warte(modell_url + "/health", time.time() + start_frist_s()):
        print(f"Der Modellserver ist nach {start_frist_s():.0f} s noch nicht gesund. Er kann noch laden (das erste Laden eines großen Modells dauert bei kaltem Dateicache oder voller Platte lange): "
              f"mit „python tools/live/live.py status“ nachsehen und danach erneut „start“ aufrufen, oder die Frist mit VYVY_START_FRIST_S verlängern. Protokoll: {HOME / 'logs' / 'modell.log'}", file=sys.stderr)
        return 1
    if not lebt(HOME / "dienst.pid"):
        env = {**os.environ, "VYVY_SERVER_URL": modell_url, "VYVY_DATEN": str(HOME / "daten")}
        with open(HOME / "logs" / "dienst.log", "ab") as lf:
            p = subprocess.Popen([sys.executable, "-m", "vyvy_core.dienst", "--host", os.environ.get("VYVY_DIENST_HOST", "127.0.0.1"), "--port", str(CFG["ports"]["dienst"]), "--pack", modell_cfg()["paket"], "--mandant", "live", "--frist", str(CFG["frist_s"]), *([] if extern else ["--slot-ordner", str(slot_ordner())]), *(["--nativ"] if os.environ.get("VYVY_NATIV", "1") != "0" else [])],
                                 stdout=lf, stderr=subprocess.STDOUT, cwd=ROOT, env=env, start_new_session=True)
        (HOME / "dienst.pid").write_text(str(p.pid))
    if not warte(f"http://127.0.0.1:{CFG['ports']['dienst']}/health", time.time() + 60):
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
    return {"start": start, "status": status, "stop": stop}[a.befehl]()


if __name__ == "__main__":
    raise SystemExit(main())
