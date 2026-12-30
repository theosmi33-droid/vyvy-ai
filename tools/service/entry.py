#!/usr/bin/env python3
"""Einstieg des Containers.

    entry.py             prüft die Voraussetzungen, startet Modellserver und Dienst wie `tools/live/live.py start` und bleibt im Vordergrund, bis der Container ein Ende verlangt (SIGTERM) oder einer der beiden stirbt
    entry.py pruefen     prüft nur (Adresse und Token, Arbeitsspeicher, Modelldatei) und sagt in einem Satz, was fehlt; Exit 0 oder 2
    entry.py einrichten  lädt einmal die Modelldatei für diesen Rechner (gepinnter Stand, SHA-256); nur dieser Aufruf braucht ein Netz

Beim Ende werden beide beendet und die Slots gelöscht (live.stop); ein sterbender Prozess beendet den Container mit Exit 1, damit der Orchestrator ihn neu startet statt einen halben Dienst weiterlaufen zu lassen.
Modellwahl: VYVY_PROFIL gewinnt (alltag oder referenz), sonst entscheidet der Arbeitsspeicher des Rechners. Mit Grafik (Ziel dienst_vulkan) fällt der Server genau einmal auf die CPU zurück."""

from __future__ import annotations

import ipaddress
import math
import os
import platform
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools" / "live"))
sys.path.insert(0, str(ROOT))
import live  # noqa: E402
import weiterleiter  # noqa: E402

GROSS = "alltag"
KLEIN = "referenz"  # nur hier ein Name: live.py kennt das Referenzmodell als „kein Profil“
LADEN = "„docker compose run --rm einrichten“ (im Ordner tools/service)"
RESERVE_GB = 2.5  # neben den Gewichten: Slots im Arbeitsspeicher (bis 1,25 GB), Kontext, Dienst, Texterkennung. Gemessen 21.12.2026 beim 9B ohne Vorspann: höchstens 8,0 GB zusammen, davon 7,5 GB Gewichte
TOKEN_MIN = 16
GEWAEHLT = "VYVY_PROFIL_GEWAEHLT"  # merkt sich über den Einstieg hinaus, dass das kleinere Modell eine Entscheidung war
GRAFIK_KNOTEN = Path("/dev/dri")
GERAET = re.compile(r"^\s+(Vulkan\d+): (.+) \(\d+ MiB, \d+ MiB free\)\s*$", re.M)
NACHBILDUNG = re.compile(r"llvmpipe|lavapipe|softpipe|swiftshader", re.I)


def _zahl(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


# ---- Voraussetzungen

def rechner_gb() -> float:
    """Der Arbeitsspeicher des Rechners (bei Docker Desktop: der virtuellen Maschine), ohne die Grenze des Containers. live.ram_gb() nimmt das Kleinere von beiden: für die Modellwahl wäre das falsch."""
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3


def unter_windows() -> bool:
    """Docker Desktop mit WSL2: Der Container sieht den Kern der virtuellen Maschine („…-microsoft-standard-WSL2“)."""
    return "microsoft" in platform.release().lower()


def bedarf_gb(cfg: dict) -> float:
    return float(cfg.get("ram_min_vm_gb") if unter_windows() and cfg.get("ram_min_vm_gb") else cfg["ram_min_gb"])


def waehle_profil() -> None:
    wunsch = os.environ.get("VYVY_PROFIL", "").strip()
    if wunsch == KLEIN:
        del os.environ["VYVY_PROFIL"]
        os.environ[GEWAEHLT] = KLEIN
    elif not wunsch and rechner_gb() >= bedarf_gb(live.CFG["profile"][GROSS]) * live.RAM_TOLERANZ:
        os.environ["VYVY_PROFIL"] = GROSS


def windows_mangel() -> str:
    """Windows gibt WSL2 ab Werk nur die Hälfte des Arbeitsspeichers. Auf einem PC mit 16 GB liefe deshalb still das kleinere Modell, das in der Abnahme schlechter abschneidet: Das entscheidet die Person."""
    gross = live.CFG["profile"][GROSS]
    if not unter_windows() or os.environ.get(GEWAEHLT) or os.environ.get("VYVY_RAM_PRUEFUNG") == "aus" or rechner_gb() >= bedarf_gb(gross) * live.RAM_TOLERANZ:
        return ""
    return (f"Windows gibt Docker nur {_zahl(rechner_gb())} GB Arbeitsspeicher, das größere Modell braucht {bedarf_gb(gross):.0f} GB. Hat der PC mindestens 16 GB: in der Datei %UserProfile%\\.wslconfig die Zeilen "
            f"[wsl2] und memory={bedarf_gb(gross):.0f}GB eintragen, dann wsl --shutdown ausführen und Docker Desktop neu starten. Soll bewusst das kleinere, schwächere Modell laufen: VYVY_PROFIL={KLEIN} in die Datei .env schreiben.")


def einzelplatz() -> bool:
    """Compose nennt in VYVY_ADRESSE dieselbe Adresse, die es veröffentlicht: leer oder Loopback heißt, nur dieser Rechner kommt heran. Ein Name statt einer Adresse gilt nie als dieser Rechner."""
    adresse = os.environ.get("VYVY_ADRESSE")
    if adresse is None:
        return False
    try:
        return not adresse or ipaddress.ip_address(adresse).is_loopback
    except ValueError:
        return False


def adresse_mangel() -> str:
    if "VYVY_ADRESSE" not in os.environ:
        return ""
    if einzelplatz():
        os.environ["VYVY_DIENST_HOST"] = "127.0.0.1"
        return ""
    os.environ["VYVY_DIENST_HOST"] = "0.0.0.0"  # hier verlangt auch der Dienst selbst ein Token
    if len(os.environ.get("VYVY_DIENST_TOKEN", "")) < TOKEN_MIN:
        return f"Unter {os.environ['VYVY_ADRESSE']} ist Vyvy für andere Rechner erreichbar, dafür fehlt in der Datei .env der Schlüssel VYVY_DIENST_TOKEN, oder er ist kürzer als {TOKEN_MIN} Zeichen."
    return ""


def rechner_mangel() -> str:
    cfg, rechner = live.modell_cfg(), rechner_gb()
    if (windows := windows_mangel()):
        return windows
    if os.environ.get("VYVY_RAM_PRUEFUNG") == "aus" or rechner >= bedarf_gb(cfg) * live.RAM_TOLERANZ:
        return ""
    ausweg = " Ohne VYVY_PROFIL wählt Vyvy das kleinere Modell." if os.environ.get("VYVY_PROFIL") == GROSS else ""
    return f"{cfg['datei']} braucht einen Rechner mit mindestens {cfg['ram_min_gb']} GB Arbeitsspeicher, hier sind es {_zahl(rechner)} GB.{ausweg}"


def grenze_mangel() -> str:
    cfg, grenze = live.modell_cfg(), live.ram_gb()
    bedarf = cfg["bytes"] / 1024**3 + RESERVE_GB
    if os.environ.get("VYVY_RAM_PRUEFUNG") == "aus" or grenze >= bedarf:
        return ""
    return f"Die Speichergrenze des Containers ({_zahl(grenze)} GB) ist zu eng für {cfg['datei']}: VYVY_SPEICHER={math.ceil(bedarf)}g oder mehr setzen."


def _da(cfg: dict) -> bool:
    pfad = live.modell_pfad().with_name(cfg["datei"])
    return pfad.is_file() and pfad.stat().st_size == cfg["bytes"]


def modell_mangel() -> str:
    """Nur Vorhandensein und Größe; die SHA-256 prüft live.start() vor jedem Start."""
    cfg = live.modell_cfg()
    if _da(cfg):
        return ""
    satz = f"Die Modelldatei {cfg['datei']} für diesen Rechner ({_zahl(rechner_gb())} GB Arbeitsspeicher) fehlt oder ist unvollständig: {LADEN} lädt und prüft sie ({_zahl(cfg['bytes'] / 1e9)} GB)."
    klein, gross = live.CFG["modell"], live.CFG["profile"][GROSS]
    if cfg is klein and _da(gross):
        satz += f" Die vorhandene Datei {gross['datei']} gehört zum größeren Modell und braucht {gross['ram_min_gb']} GB."
    elif cfg is gross and _da(klein):
        satz += f" Vorhanden ist {klein['datei']}: mit VYVY_PROFIL={KLEIN} startet Vyvy mit diesem kleineren Modell."
    return satz


def vorpruefung() -> str:
    """Leer, wenn alles da ist, sonst der eine Satz mit dem Ausweg."""
    wunsch = os.environ.get("VYVY_PROFIL", "")
    if wunsch and wunsch not in live.CFG["profile"]:
        return f"Unbekanntes VYVY_PROFIL „{wunsch}“. Gültig: {GROSS}, {KLEIN} oder leer (dann entscheidet der Arbeitsspeicher)."
    if os.environ.get("VYVY_EXTERN"):
        return adresse_mangel()
    return adresse_mangel() or rechner_mangel() or grenze_mangel() or modell_mangel()


# ---- Einmaliges Laden

def einrichten() -> int:
    if (mangel := rechner_mangel()):
        print(f"Nichts geladen: {mangel}", file=sys.stderr)
        return 2
    m, pfad = live.modell_cfg(), live.modell_pfad()
    if not live.modell_ok():
        print(f"Lade {m['datei']} ({_zahl(m['bytes'] / 1e9)} GB) von huggingface.co. Bis zum Ende erscheint keine weitere Zeile.", flush=True)
        rc = subprocess.run([sys.executable, str(ROOT / "tools" / "hf_fetch_pinned.py"), "--repo", m["repo"], "--revision", m["revision"], "--pattern", m["datei"], "--out", str(pfad.parent),
                             "--max-bytes", str(m["bytes"] + 1_000_000), "--verify-sha", "--workers", "1"], check=False).returncode
        if rc == 4:
            print("Die Übertragung ist abgebrochen. Denselben Befehl noch einmal aufrufen: er macht dort weiter.", file=sys.stderr)
            return rc
        if rc == 2:
            print(f"Nichts geladen: gebraucht werden rund {_zahl(m['bytes'] * 1.15 / 1e9)} GB freier Platz (Angaben in der Zeile darüber).", file=sys.stderr)
            return rc
        if rc not in (0, 3):  # von außen beendet (etwa an der Speichergrenze des Containers): was da ist, ist ein Anfang und keine falsche Datei
            print(f"Das Laden wurde abgebrochen (Code {rc}); vielleicht reichte der Arbeitsspeicher nicht. Denselben Befehl noch einmal aufrufen: er macht dort weiter.", file=sys.stderr)
            return 4
        if not live.modell_ok():
            pfad.unlink(missing_ok=True)
            print("Die Modelldatei hat nicht die festgelegte Prüfsumme und wurde gelöscht.", file=sys.stderr)
            return 3
    print(f"{m['datei']} liegt bereit und ist geprüft. Starten: docker compose up -d", flush=True)
    return 0


# ---- Grafik mit einmaligem Rückfall auf die CPU

def grafik_geraete() -> tuple[list[tuple[str, str]], str]:
    """Die Grafikgeräte, die der Modellserver selbst nennt, als (Kennung, Name), und wenn es keine gibt der Grund."""
    try:
        p = subprocess.run([str(live.server_pfad()), "--list-devices"], capture_output=True, text=True, errors="replace", timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return [], "die Abfrage der Geräte ist gescheitert"
    if p.returncode != 0:
        return [], "die Abfrage der Geräte ist abgestürzt"
    alle = GERAET.findall(p.stdout)
    if (echte := [g for g in alle if not NACHBILDUNG.search(g[1])]):
        return echte, ""
    if alle:
        return [], "es gibt nur eine Nachbildung der Grafik durch die CPU"
    knoten = sorted(GRAFIK_KNOTEN.glob("renderD*"))
    if knoten and not any(os.access(k, os.R_OK | os.W_OK) for k in knoten):
        return [], f"dem Container fehlen die Rechte an {knoten[0]} (VYVY_GRAFIK_GRUPPE prüfen)"
    return [], "kein nutzbares Grafikgerät gefunden"


def nur_cpu(grund: str) -> None:
    print(f"Grafik: {grund}; der Modellserver rechnet auf der CPU.", flush=True)
    os.environ["LLAMA_ARG_DEVICE"] = "none"
    os.environ["VK_DRIVER_FILES"] = "/ohne-grafiktreiber"  # der Vulkan-Lader nimmt nur diese (fehlende) Datei: auch ein abstürzender Treiber wird nicht mehr geladen


def grafik_waehlen() -> bool:
    """True, wenn der Server mit Grafik startet. Ohne die Grafikbibliothek neben dem Server (Standardabbild) bleibt alles, wie es war."""
    if os.environ.get("VYVY_EXTERN") or not (live.server_pfad().parent / "libggml-vulkan.so").is_file():
        return False
    geraete, grund = grafik_geraete()
    if not geraete:
        nur_cpu(grund)
        return False
    os.environ["LLAMA_ARG_DEVICE"] = ",".join(kennung for kennung, _ in geraete)
    print(f"Grafik: {', '.join(name for _, name in geraete)}", flush=True)
    return True


# ---- Betrieb

def _pid(name: str) -> Path:
    return live.HOME / f"{name}.pid"


def ernte(schluss: threading.Event) -> None:
    """Holt beendete Kindprozesse ab. Ohne das stünden sie weiter in der Prozesstabelle, und live.lebt() hielte sie für lebend: ein Absturz bliebe unbemerkt, und das Beenden wartete je Prozess 30 s."""
    while hasattr(os, "WNOHANG") and not schluss.wait(0.2):  # nur dort gibt es beendete Prozesse abzuholen
        for name in ("modell", "dienst"):
            try:
                os.waitpid(int(_pid(name).read_text()), os.WNOHANG)
            except (OSError, ValueError):
                pass


def gestorben(name: str) -> bool:
    return _pid(name).exists() and not live.lebt(_pid(name))


def begleitet(warte, ende: threading.Event):
    """Das Warten auf die Gesundheit endet auch, wenn ein Prozess stirbt oder der Container beendet wird, nicht erst mit der Frist von 30 Minuten."""
    def neu(url: str, bis: float) -> bool:
        while time.time() < bis and not ende.is_set() and not gestorben("modell") and not gestorben("dienst"):
            if warte(url, min(bis, time.time() + 2)):
                return True
        return False
    return neu


def halten(ende: threading.Event, pruefe_alle_s: float = 2.0) -> int:
    """Bleibt, bis `ende` gesetzt ist (0) oder ein Prozess nicht mehr lebt (1)."""
    extern = bool(os.environ.get("VYVY_EXTERN"))
    while not ende.wait(pruefe_alle_s):
        if not live.lebt(_pid("dienst")) or (not extern and not live.lebt(_pid("modell"))):
            print("Der Modellserver oder der Dienst hat sich beendet.", file=sys.stderr, flush=True)
            return 1
    return 0


def eigene_adresse() -> str:
    return socket.gethostbyname(socket.gethostname())


def starten() -> int:
    rc = live.start()
    if rc == 1 and gestorben("modell"):  # mit dem Container verschwände das Protokoll; Inhalte von Gesprächen stehen nicht darin (Kanari-Prüfung in service-check.yml)
        zeilen = (live.HOME / "logs" / "modell.log").read_text(encoding="utf-8", errors="replace").splitlines()[-15:]
        print("Der Modellserver hat sich beim Start beendet. Seine letzten Zeilen:", *zeilen, sep="\n  ", file=sys.stderr, flush=True)
    return rc


def betreiben(ende: threading.Event) -> int:
    grafik = grafik_waehlen()
    while True:
        rc = starten() or halten(ende)
        dienst_tot = gestorben("dienst")
        live.stop()
        if ende.is_set():
            return 0
        if rc != 1 or not grafik or dienst_tot:
            return rc
        grafik = False
        nur_cpu("Start oder Betrieb damit gescheitert")


def main(argv: list[str] | None = None) -> int:
    befehl = argv or ["start"]
    if befehl not in (["start"], ["pruefen"], ["einrichten"]):
        print("Gültig: ohne Angabe (Start), pruefen, einrichten.", file=sys.stderr)
        return 2
    waehle_profil()
    if befehl == ["einrichten"]:
        return einrichten()
    if (mangel := vorpruefung()):
        print(f"Start abgebrochen: {mangel}", file=sys.stderr, flush=True)
        return 2
    if befehl == ["pruefen"]:
        print(f"Alles da: {live.modell_cfg()['datei']}, Rechner mit {_zahl(rechner_gb())} GB Arbeitsspeicher.")
        return 0
    os.environ["VYVY_RAM_PRUEFUNG"] = "aus"  # oben geprüft; live.start() nähme die Grenze des Containers für den Speicher des Rechners
    ende, schluss = threading.Event(), threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: ende.set())
    live.warte = begleitet(live.warte, ende)
    if einzelplatz():
        port = live.CFG["ports"]["dienst"]
        weiterleiter.im_hintergrund((eigene_adresse(), port), ("127.0.0.1", port))
    threading.Thread(target=ernte, args=(schluss,), daemon=True).start()
    try:
        return betreiben(ende)
    finally:
        schluss.set()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
