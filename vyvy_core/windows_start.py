"""Startweg der persönlichen Windows-Beta (Entwicklungsversion): ein Doppelklick, ein Fenster.

Eigentümerentscheid 18.12.2026: die Entwicklungsfreigabe (`allow_development`) gilt ausschließlich für die persönliche Windows-Beta; das eingefrorene Edge-Modell bleibt unverändert, alle Schutz- und
Integritätsprüfungen des Produktstartwegs (`runtime_launcher`: Profil, SHA-256 und Größe der Modelldatei, Ressourcenprüfung, Job-Objekt, Supervisor) bleiben aktiv, die Anwendung nennt sich sichtbar
Entwicklungsversion, es gibt keine Veröffentlichung und keine Release-Freigabe; die unabhängige Abnahme bleibt Pflicht.

Reihenfolge: Einzelinstanz, Serverdatei prüfen, Modelldatei bereitstellen (einmalig, aus dem privaten Archiv, nur lesend; weicht SHA-256 oder Größe ab, wird abgebrochen, nie neu erzeugt), danach
Offlinewächter, Modellserver starten, Gespräch am Terminal. Beim Beenden wird der Modellserver beendet (Job-Objekt mit KILL_ON_JOB_CLOSE).

    python -m vyvy_core.windows_start [--app-dir ORDNER] [--data-dir ORDNER] [--selbsttest FRAGE]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import product
from .runtime_launcher import Runtime, StartRefused, file_sha256, load_profile
from .supervisor import NORMAL, http_health

KLASSE = "edge-4gb"  # die Beta nutzt das Hauptprofil der Edge-Klasse; welches Modell das ist, steht allein in core/operating_profiles.json
ARCHIV = "theosmi33-droid/vyvy-archive"
ARCHIV_RELEASE = "archiv-2026-12-14"
TEIL_KENNUNG = "48203573862"  # Lauf, aus dem die Edge-Modelldatei im Archiv stammt (Release-Anhänge artifact-48203573862…q40-ple-q3.gguf.part-NN)
TEIL_ENDUNG = "q40-ple-q3.gguf.part-"
TITEL = "VYVY – Entwicklungsversion"
BANNER = (
    "=" * 72
    + "\n VYVY – ENTWICKLUNGSVERSION (persönliche Beta, nicht freigegeben)\n"
    + " Antworten bitte prüfen. Alles läuft auf diesem Rechner, ohne Internet.\n"
    + "=" * 72
)


def profil_id() -> str:
    from . import operating_profile

    treffer = [p["id"] for p in operating_profile.load()["profiles"] if p["class"] == KLASSE and p["role"] == "main"]
    if len(treffer) != 1:
        raise StartRefused(f"Die Klasse {KLASSE} hat kein eindeutiges Hauptprofil")
    return treffer[0]


class Abbruch(Exception):
    """Der Start wird beendet; die Nachricht sagt der Person, was zu tun ist."""


# ---- Offline ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
_LOKAL = ("127.0.0.1", "::1", "localhost")


def offline_waechter() -> None:
    """Ab hier darf dieser Prozess keine Verbindung zu einer anderen Adresse als dem eigenen Rechner aufbauen: eine Verbindung dorthin ist ein Fehler, nie ein stiller Zugriff. Gilt für alle Sockets
    des Prozesses (also auch für Bibliotheken); der einmalige Abruf des Modells läuft vorher in einem eigenen Prozess."""
    original, original_ex = socket.socket.connect, socket.socket.connect_ex

    def _pruefe(adresse):
        if isinstance(adresse, tuple) and adresse and str(adresse[0]) not in _LOKAL:
            raise OSError(f"Offlinebetrieb: Verbindung zu {adresse[0]} ist nicht erlaubt")

    def connect(self, adresse):
        if self.family != getattr(socket, "AF_UNIX", -1):
            _pruefe(adresse)
        return original(self, adresse)

    def connect_ex(self, adresse):
        if self.family != getattr(socket, "AF_UNIX", -1):
            _pruefe(adresse)
        return original_ex(self, adresse)

    socket.socket.connect, socket.socket.connect_ex = connect, connect_ex
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        os.environ.pop(name, None)
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", NO_PROXY="127.0.0.1,localhost")


# ---- Modelldatei --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def teile_finden(ordner: Path) -> list[Path]:
    """Die Teile der Edge-Modelldatei im Ordner, nach Nummer sortiert; nur lückenlos ab 00, sonst leer."""
    kandidaten = {}
    for p in ordner.glob("*"):
        n = p.name
        if TEIL_KENNUNG in n and TEIL_ENDUNG in n:
            nummer = n.rsplit(TEIL_ENDUNG, 1)[1]
            if nummer.isdigit():
                kandidaten[int(nummer)] = p
    if not kandidaten or sorted(kandidaten) != list(range(len(kandidaten))):
        return []
    return [kandidaten[i] for i in sorted(kandidaten)]


def zusammensetzen(teile: list[Path], ziel: Path, profil: dict, schreibe=print) -> None:
    """Fügt die Teile zur Modelldatei zusammen und prüft Größe und SHA-256 gegen das Betriebsprofil; bei Abweichung wird nichts abgelegt."""
    erwartet_groesse, erwartet_sha = profil["model"]["bytes"], profil["model"]["sha256"]
    summe = sum(p.stat().st_size for p in teile)
    if summe != erwartet_groesse:
        raise Abbruch(f"Die heruntergeladenen Teile haben zusammen {summe} Byte, erwartet sind {erwartet_groesse}. Bitte alle Teile vollständig herunterladen.")
    ziel.parent.mkdir(parents=True, exist_ok=True)
    tmp = ziel.with_suffix(".gguf.tmp")
    h = hashlib.sha256()
    schreibe(f"Modelldatei wird aus {len(teile)} Teilen zusammengesetzt und geprüft (etwa eine Minute) …")
    try:
        with tmp.open("wb") as aus:
            for teil in teile:
                with teil.open("rb") as ein:
                    for block in iter(lambda: ein.read(1 << 22), b""):
                        h.update(block)
                        aus.write(block)
        if h.hexdigest() != erwartet_sha:
            raise Abbruch("Die Modelldatei hat nicht die erwartete Prüfsumme (SHA-256). Sie wird nicht verwendet; es wird auch keine neue Datei erzeugt.")
        os.replace(tmp, ziel)
    finally:
        tmp.unlink(missing_ok=True)


def per_gh_holen(ordner: Path, schreibe=print) -> None:
    """Holt die Teile aus dem privaten Archiv des Eigentümers: nur lesend, mit der eigenen Anmeldung der Person am GitHub-Werkzeug `gh`. Kein Zugangsdatum wird gespeichert oder ausgegeben."""
    gh = shutil.which("gh")
    if gh is None:
        raise Abbruch(_anleitung_handarbeit(ordner, "Das GitHub-Werkzeug `gh` ist nicht installiert."))
    schreibe(f"Einmalig: die Modelldatei (2,4 GB) wird aus dem privaten Archiv {ARCHIV} geholt, nur lesend …")
    ordner.mkdir(parents=True, exist_ok=True)
    lauf = subprocess.run([gh, "release", "download", ARCHIV_RELEASE, "--repo", ARCHIV, "--pattern", f"artifact-{TEIL_KENNUNG}*{TEIL_ENDUNG}*", "--dir", str(ordner), "--clobber"], text=True)  # noqa: S603
    if lauf.returncode != 0:
        raise Abbruch(_anleitung_handarbeit(ordner, "Der Abruf mit `gh` ist fehlgeschlagen (ist `gh auth login` erfolgt?)."))


def _anleitung_handarbeit(ordner: Path, grund: str) -> str:
    return (f"{grund}\nPer Hand: im Browser angemeldet das Release {ARCHIV_RELEASE} von https://github.com/{ARCHIV}/releases öffnen, die Dateien mit '{TEIL_KENNUNG}' und "
            f"'{TEIL_ENDUNG}00', '{TEIL_ENDUNG}01' herunterladen und in diesen Ordner legen:\n  {ordner}\nDann Vyvy noch einmal starten.")


def modell_bereitstellen(modelldir: Path, profil: dict, lies=input, schreibe=print) -> Path:
    ziel = modelldir / profil["model"]["file"]
    if ziel.is_file():
        if ziel.stat().st_size != profil["model"]["bytes"]:
            raise Abbruch(f"Die Modelldatei {ziel} hat die falsche Größe. Sie wird nicht verwendet; bitte löschen und neu bereitstellen.")
        return ziel
    teile = teile_finden(modelldir)
    if not teile:
        try:
            antwort = lies("Die Modelldatei fehlt. Einmalig aus Ihrem privaten Archiv holen (nur lesend, 2,4 GB)? [j/n] ").strip().lower()
        except EOFError:
            antwort = "n"  # ohne Eingabemöglichkeit wird nichts heruntergeladen
        if antwort not in ("j", "ja"):
            raise Abbruch(_anleitung_handarbeit(modelldir, "Ohne Modelldatei kann VYVY nicht starten."))
        per_gh_holen(modelldir, schreibe)
        teile = teile_finden(modelldir)
        if not teile:
            raise Abbruch(_anleitung_handarbeit(modelldir, "Nach dem Abruf fehlen die Teile."))
    zusammensetzen(teile, ziel, profil, schreibe)
    return ziel


# ---- Server, Einzelinstanz, Zustand ---------------------------------------------------------------------------------------------------------------------------------------------------------
def server_pruefen(app: Path) -> Path:
    server = app / "llama" / "llama-server.exe"
    info = app / "bundle.json"
    if not server.is_file() or not info.is_file():
        raise Abbruch(f"Das Programmpaket ist unvollständig ({server} fehlt). Bitte das Paket neu entpacken.")
    erwartet = json.loads(info.read_text(encoding="utf-8")).get("server_sha256")
    if not erwartet or file_sha256(server) != erwartet:
        raise Abbruch("Die Serverdatei weicht von der Prüfsumme im Paket ab. Sie wird nicht gestartet.")
    return server


class Einzelinstanz:
    """Genau ein VYVY je Datenordner: zwei Modellprozesse gleichzeitig würden den Arbeitsspeicher sprengen."""

    def __init__(self, data: Path) -> None:
        self.pfad = data / "start.lock"
        self.datei = None

    def __enter__(self):
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        self.datei = open(self.pfad, "a+b")  # noqa: SIM115
        try:
            if sys.platform == "win32":
                import msvcrt

                self.datei.seek(0)
                msvcrt.locking(self.datei.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.datei.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            self.datei.close()
            raise Abbruch("VYVY läuft schon in einem anderen Fenster. Bitte dieses Fenster schließen.") from e
        return self

    def __exit__(self, *a):
        if self.datei:
            self.datei.close()


def freier_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def zustand_schreiben(data: Path, profil: dict, url: str) -> None:
    host = product.hardware.detect_host()
    state = product.load_state(data) or {"schema_version": product.STATE_VERSION, "created_at": product.now(), "packages": []}
    state.update(profile=profil["id"], mode="model", class_=profil["class"], qualified=False, backend="llama_url", server_url=url, entwicklungsversion=True,
                 host={"os": host.os, "ram_gb": round(host.ram_bytes / 1e9, 1) if host.ram_bytes else None, "cores": host.physical_cores})
    product.save_state(data, state)


def titel_setzen(text: str) -> None:
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.kernel32.SetConsoleTitleW(text)
        except (AttributeError, OSError):
            pass


# ---- Lauf ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def starten(profil: dict, server: Path, modell: Path, data: Path, frage: str | None = None, lies=input, schreibe=print, warte_s: float = 300.0, port: int | None = None, runtime_kwargs: dict | None = None) -> int:
    """Startet den Modellserver unter dem Produktstartweg (Entwicklungsfreigabe) und führt das Gespräch. `frage` beantwortet genau eine Frage und beendet (Selbsttest)."""
    (data / "logs").mkdir(parents=True, exist_ok=True)
    port = port or freier_port()
    rt = Runtime(profil, str(server), str(modell), port, allow_development=True, server_log=str(data / "logs" / "server.log"), workdir=data / "lauf", **(runtime_kwargs or {}))
    try:
        bericht = rt.prepare()
    except StartRefused as e:
        schreibe(f"VYVY startet nicht: {e}")
        return 2
    if not bericht["check"]["ok"]:
        schreibe("VYVY startet auf diesem Rechner nicht, weil die Voraussetzungen nicht erfüllt sind:\n  - " + "\n  - ".join(bericht["check"]["problems"]))
        return 2
    schreibe("Sprachmodell wird geladen (bei der ersten Nutzung einige Minuten) …")
    rt.start()
    stopp = threading.Event()

    def wache():
        while not stopp.is_set():
            try:
                rt.tick()
            except Exception as e:  # der Wächter darf das Gespräch nie mit einer Ausnahme beenden
                schreibe(f"[Wächter] {type(e).__name__}: {e}")
            stopp.wait(2.0)

    wachthread = threading.Thread(target=wache, daemon=True)
    wachthread.start()
    try:
        ende = time.monotonic() + warte_s
        while rt.sup.state != NORMAL and time.monotonic() < ende:
            if rt.sup.state == "CORE_ONLY":
                break
            time.sleep(1.0)
        if rt.sup.state != NORMAL or not http_health(rt.url):
            schreibe(f"Das Sprachmodell ist nicht bereit ({rt.sup.state}: {rt.sup.reason}). Einzelheiten: {data / 'logs' / 'server.log'}")
            return 3
        zustand_schreiben(data, profil, rt.url)
        os.environ["VYVY_SERVER_URL"] = rt.url
        schreibe("Bereit.")
        if frage is not None:
            rep = product.chat(data, frage, "llama_url", None, None, False)
            schreibe(rep.get("text") or rep.get("message") or json.dumps(rep, ensure_ascii=False))
            return 0 if rep.get("ok") else 1
        return product.dialogschleife(data, "llama_url", None, "interaktiv", False, lies=lambda _: lies("[Entwicklungsversion] > "), schreibe=schreibe)
    finally:
        stopp.set()
        wachthread.join(timeout=5)
        rt.stop("Beenden")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="VYVY auf Windows (Entwicklungsversion)")
    ap.add_argument("--app-dir", type=Path, default=Path(__file__).resolve().parent.parent.parent, help="Ordner des Pakets (enthält llama, app, python)")
    ap.add_argument("--data-dir", type=Path, default=None)
    ap.add_argument("--selbsttest", default=None, help="eine Frage stellen, die Antwort zeigen und beenden")
    a = ap.parse_args(argv)
    data = a.data_dir or product.default_data_dir()
    titel_setzen(TITEL)
    print(BANNER)
    try:
        profil = load_profile(profil_id())
        with Einzelinstanz(data):
            server = server_pruefen(a.app_dir)
            modell = modell_bereitstellen(data / "modelle", profil)
            offline_waechter()
            return starten(profil, server, modell, data, a.selbsttest)
    except Abbruch as e:
        print(f"\n{e}")
        return 1
    except StartRefused as e:
        print(f"\nVYVY startet nicht: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
