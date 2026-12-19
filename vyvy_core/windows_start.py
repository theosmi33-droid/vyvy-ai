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
BETA_VERSION = "0.1.0-beta.3"  # eindeutige Nummer des Pakets; zusammen mit dem Quelltext-Commit aus bundle.json im Banner und im Paketnamen
TITEL = "VYVY – Entwicklungsversion"
KEINE_QUELLE_WERT = product.KEINE_QUELLE
BANNER = (
    "=" * 72
    + "\n VYVY – ENTWICKLUNGSVERSION (persönliche Beta, nicht freigegeben)\n"
    + " Antworten bitte prüfen. Alles läuft auf diesem Rechner, ohne Internet.\n"
    + "=" * 72
)


def versionszeile(app: Path) -> str:
    """Version und Stand des Pakets für das Fenster: die Nummer steht im Code, der Quelltext-Commit und der Laufzeit-Commit in bundle.json."""
    try:
        info = json.loads((app / "bundle.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        info = {}
    return f" Version {BETA_VERSION}, Stand {str(info.get('quelle') or 'unbekannt')[:8]}, Laufzeit {str(info.get('laufzeit_commit') or 'unbekannt')[:8]}"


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


class TeileDefekt(Abbruch):
    """Die Teile sind unvollständig (art "groesse", etwa ein unterbrochener Abruf) oder stimmen nicht mit dem Profil überein (art "sha")."""

    def __init__(self, nachricht: str, art: str) -> None:
        super().__init__(nachricht)
        self.art = art


def gb(n: float) -> str:
    return f"{n / 1e9:.1f}".replace(".", ",") + " GB"


def speicher_pruefen(ordner: Path, benoetigt: int) -> None:
    """Genug freier Platz, bevor etwas geschrieben wird; die Meldung nennt beide Zahlen."""
    ordner.mkdir(parents=True, exist_ok=True)
    frei = shutil.disk_usage(ordner).free
    if frei < benoetigt:
        raise Abbruch(f"Zu wenig freier Speicherplatz in {ordner}: {gb(frei)} frei, {gb(benoetigt)} nötig. Bitte Platz schaffen und VYVY noch einmal starten; bereits Vorhandenes bleibt erhalten.")


def zusammensetzen(teile: list[Path], ziel: Path, profil: dict, schreibe=print) -> None:
    """Fügt die Teile zur Modelldatei zusammen und prüft Größe und SHA-256 gegen das Betriebsprofil; bei Abweichung wird nichts abgelegt (`TeileDefekt`), bei Schreibfehlern (Platte voll, gesperrt) `Abbruch`."""
    erwartet_groesse, erwartet_sha = profil["model"]["bytes"], profil["model"]["sha256"]
    summe = sum(p.stat().st_size for p in teile)
    if summe != erwartet_groesse:
        raise TeileDefekt(f"Die Teile haben zusammen {summe} Byte, erwartet sind {erwartet_groesse}: der Abruf ist unvollständig.", "groesse")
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
            raise TeileDefekt("Die zusammengesetzte Datei hat nicht die Prüfsumme (SHA-256) des Betriebsprofils. Sie wird nicht verwendet, und es wird keine Datei neu erzeugt.", "sha")
        os.replace(tmp, ziel)
    except OSError as e:
        raise Abbruch(f"Die Modelldatei konnte nicht geschrieben werden ({type(e).__name__}: {e}). Ist die Platte voll oder der Ordner gesperrt?") from e
    finally:
        tmp.unlink(missing_ok=True)


def gh_bereit(ordner: Path) -> str:
    """Pfad zu `gh`, wenn es installiert und angemeldet ist; sonst `Abbruch` mit dem Weg von Hand."""
    gh = shutil.which("gh")
    if gh is None:
        raise Abbruch(_anleitung_handarbeit(ordner, "Das GitHub-Werkzeug `gh` ist nicht installiert."))
    if subprocess.run([gh, "auth", "status"], capture_output=True, text=True).returncode != 0:  # noqa: S603
        raise Abbruch(_anleitung_handarbeit(ordner, "`gh` ist nicht angemeldet (einmal `gh auth login`)."))
    return gh


def per_gh_holen(ordner: Path, schreibe=print) -> None:
    """Holt die Teile aus dem privaten Archiv des Eigentümers: nur lesend, mit der eigenen Anmeldung der Person am GitHub-Werkzeug `gh`. Kein Zugangsdatum wird gespeichert oder ausgegeben."""
    gh = gh_bereit(ordner)
    schreibe(f"Einmalig: die Modelldatei (2,4 GB) wird aus dem privaten Archiv {ARCHIV} geholt, nur lesend …")
    ordner.mkdir(parents=True, exist_ok=True)
    lauf = subprocess.run([gh, "release", "download", ARCHIV_RELEASE, "--repo", ARCHIV, "--pattern", f"artifact-{TEIL_KENNUNG}*{TEIL_ENDUNG}*", "--dir", str(ordner), "--clobber"], text=True)  # noqa: S603
    if lauf.returncode != 0:
        raise Abbruch(_anleitung_handarbeit(ordner, "Der Abruf mit `gh` ist fehlgeschlagen oder wurde unterbrochen (kein Internet? Zugriff auf das Archiv?). Es bleibt nichts Halbes zurück, der nächste Start beginnt neu."))


def _anleitung_handarbeit(ordner: Path, grund: str) -> str:
    return (f"{grund}\nPer Hand: im Browser angemeldet das Release {ARCHIV_RELEASE} von https://github.com/{ARCHIV}/releases öffnen, die Dateien mit '{TEIL_KENNUNG}' und "
            f"'{TEIL_ENDUNG}00', '{TEIL_ENDUNG}01' herunterladen und in diesen Ordner legen:\n  {ordner}\nDann Vyvy noch einmal starten.")


def _teile_entfernen(teile: list[Path]) -> None:
    for t in teile:
        t.unlink(missing_ok=True)


def modell_bereitstellen(modelldir: Path, profil: dict, lies=input, schreibe=print, hole=None) -> Path:
    """Die geprüfte Modelldatei, bereitgestellt aus Teilen von Hand (im Ordner) oder aus einem früheren Abruf (`laden`) oder, mit Zustimmung, durch einen Abruf. Alles Eigene, das defekt ist, wird
    verworfen (eine halbe Datei wird beiseitegelegt, nie als Modell benutzt); Dateien, die die Person selbst hingelegt hat, bleiben unangetastet. Es wird nichts neu erzeugt."""
    hole = hole or per_gh_holen
    modelldir.mkdir(parents=True, exist_ok=True)
    ziel = modelldir / profil["model"]["file"]
    groesse = profil["model"]["bytes"]
    ziel.with_suffix(".gguf.tmp").unlink(missing_ok=True)  # Rest eines unterbrochenen Zusammensetzens
    if ziel.is_file():
        if ziel.stat().st_size == groesse:
            return ziel
        defekt = ziel.with_suffix(".gguf.defekt")
        os.replace(ziel, defekt)
        schreibe(f"Die Modelldatei hatte die falsche Größe ({ziel.stat().st_size if ziel.exists() else defekt.stat().st_size} statt {groesse} Byte) und wurde als {defekt.name} beiseitegelegt.")
    laden = modelldir / "laden"
    eigene = teile_finden(laden)
    von_hand = teile_finden(modelldir)
    for teile, gehoert_uns in ((von_hand, False), (eigene, True)):
        if not teile:
            continue
        speicher_pruefen(modelldir, int(groesse * 1.05))
        try:
            zusammensetzen(teile, ziel, profil, schreibe)
            if gehoert_uns:
                _teile_entfernen(teile)
            return ziel
        except TeileDefekt as e:
            if not gehoert_uns:
                raise Abbruch(f"{e}\nDie von Hand abgelegten Teile bleiben unverändert in {modelldir}; bitte vollständig neu herunterladen.") from e
            _teile_entfernen(teile)
            schreibe(f"{e} Der frühere Abruf wird verworfen.")
    try:
        antwort = lies("Die Modelldatei fehlt. Einmalig aus Ihrem privaten Archiv holen (nur lesend, 2,4 GB)? [j/n] ").strip().lower()
    except EOFError:
        antwort = "n"  # ohne Eingabemöglichkeit wird nichts heruntergeladen
    if antwort not in ("j", "ja"):
        raise Abbruch(_anleitung_handarbeit(modelldir, "Ohne Modelldatei kann VYVY nicht starten."))
    speicher_pruefen(modelldir, int(groesse * 2.1))  # Teile und zusammengesetzte Datei liegen kurz nebeneinander
    for versuch in (1, 2):
        _teile_entfernen(teile_finden(laden))
        hole(laden, schreibe)
        teile = teile_finden(laden)
        if not teile:
            raise Abbruch(_anleitung_handarbeit(modelldir, "Nach dem Abruf fehlen die Teile."))
        try:
            zusammensetzen(teile, ziel, profil, schreibe)
        except TeileDefekt as e:
            _teile_entfernen(teile)
            if e.art == "groesse" and versuch == 1:
                schreibe(f"{e} Neuer Versuch …")
                continue
            raise Abbruch(f"{e}\nDie geholten Teile wurden entfernt; der nächste Start holt sie neu. Bleibt es dabei, stimmt das Archiv nicht mit dem Profil überein.") from e
        _teile_entfernen(teile)
        return ziel
    raise Abbruch(_anleitung_handarbeit(modelldir, "Die Teile ließen sich nicht vollständig holen."))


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
    state.update(profile=profil["id"], mode="model", class_=profil["class"], qualified=False, backend="llama_url", server_url=url, entwicklungsversion=True, datenquelle=product.KEINE_QUELLE,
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
class Hochgefahren:
    """Der laufende Modellserver mit seinem Wächter. Der Wächter (`Runtime.tick`) läuft in einem eigenen Faden und bringt einen abgestürzten Server innerhalb des Neustartbudgets des Supervisors zurück."""

    def __init__(self, rt: Runtime, schreibe) -> None:
        self.rt, self.schreibe = rt, schreibe
        self.stopp = threading.Event()
        self.faden = threading.Thread(target=self._wache, daemon=True)
        self.faden.start()

    def _wache(self) -> None:
        while not self.stopp.is_set():
            try:
                self.rt.tick()
            except Exception as e:  # der Wächter darf das Gespräch nie mit einer Ausnahme beenden
                self.schreibe(f"[Wächter] {type(e).__name__}: {e}")
            self.stopp.wait(2.0)

    def bereit(self, warte_s: float) -> bool:
        ende = time.monotonic() + warte_s
        while time.monotonic() < ende and self.rt.sup.state not in (NORMAL, "CORE_ONLY"):
            time.sleep(0.5)
        return self.rt.sup.state == NORMAL and http_health(self.rt.url)

    def beenden(self) -> bool:
        """Wächter anhalten, Modellprozess beenden; True, wenn der Prozess nachweislich weg ist."""
        self.stopp.set()
        self.faden.join(timeout=5)
        self.rt.stop("Beenden")
        return not self.rt.sup.alive()


def hochfahren(profil: dict, server: Path, modell: Path, data: Path, schreibe=print, port: int | None = None, runtime_kwargs: dict | None = None) -> Hochgefahren | int:
    """Prüft und startet den Modellserver unter dem Produktstartweg (Entwicklungsfreigabe). Gibt den laufenden Server zurück oder den Beendigungscode 2 (darf nicht starten, Grund ist ausgegeben)."""
    (data / "logs").mkdir(parents=True, exist_ok=True)
    rt = Runtime(profil, str(server), str(modell), port or freier_port(), allow_development=True, server_log=str(data / "logs" / "server.log"), workdir=data / "lauf", **(runtime_kwargs or {}))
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
    return Hochgefahren(rt, schreibe)


def _serverlog(data: Path) -> str:
    pfad = data / "logs" / "server.log"
    return pfad.read_text(encoding="utf-8", errors="replace") if pfad.is_file() else ""


def modellaufrufe(data: Path) -> int:
    """Wie oft der Server eine Anfrage an das Modell bearbeitet hat, aus seinem eigenen Protokoll (`launch_slot_ … processing task`): der Beleg, dass wirklich das Modell gerufen wurde."""
    return _serverlog(data).count("processing task")


def lokale_anfrage(url: str, nachrichten: list[dict], max_tokens: int = 32, zusatz: dict | None = None, timeout: float = 300) -> dict:
    """Eine einzelne Chat-Anfrage an den lokalen Server (nur 127.0.0.1), ohne den Kern des Produkts; gibt die ganze Antwort des Servers zurück. Die einzige Stelle dieses Moduls, die den lokalen Server anspricht."""
    import urllib.request

    body = json.dumps({"messages": nachrichten, "max_tokens": max_tokens, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False}, **(zusatz or {})}).encode()
    req = urllib.request.Request(url + "/v1/chat/completions", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310  (nur 127.0.0.1)
        return json.loads(r.read())


def direkte_antwort(url: str, text: str = "Antworte mit einem kurzen deutschen Satz: Wie heißt die Hauptstadt von Frankreich?") -> str:
    """Eine einzelne Chat-Anfrage an den lokalen Server, ohne den Kern des Produkts: nur die Frage, ob das Modell technisch antwortet."""
    return str(lokale_anfrage(url, [{"role": "user", "content": text}], 32)["choices"][0]["message"].get("content") or "")


def pruefen(profil: dict, server: Path, modell: Path, data: Path, frage: str = "Wie viel sind 15 Prozent von 200 Euro?", erwartet: str = "30", schreibe=print, warte_s: float = 600.0, runtime_kwargs: dict | None = None) -> dict:
    """Selbsttest in getrennten Stufen; jede Stufe sagt nur das, was sie belegt:
      server_gestartet    der Prozess wurde vom Produktstartweg gestartet und lebt
      modell_geladen      der Wächter meldet NORMAL und /health antwortet (Modell tatsächlich geladen)
      modellaufruf        der Server hat im Protokoll mindestens eine Anfrage bearbeitet (das Modell wurde gerufen)
      antwort_technisch   die direkte Chat-Anfrage lieferte HTTP 200 und einen nichtleeren Text
      antwort_fachlich    das Produkt antwortete auf `frage` mit Status answered und `erwartet` im Text (None: nicht geprüft)
      keine_demodaten     ohne Datenquelle sagt das Produkt "nicht mit VYVY verbunden" und nennt keinen Testtermin
    `ok` heißt: Start, Laden, Modellaufruf, technische Antwort und keine Demodaten sind wahr und der Server ist beendet; `fachlich_ok` ist davon getrennt."""
    stufen: dict = {"server_gestartet": False, "modell_geladen": False, "modellaufruf": 0, "antwort_technisch": False, "antwort_fachlich": None, "keine_demodaten": None}
    befund: dict = {"stufen": stufen, "produkt": {}, "server_beendet": None, "meldung": ""}
    lauf = hochfahren(profil, server, modell, data, schreibe, runtime_kwargs=runtime_kwargs)
    if isinstance(lauf, int):
        befund.update(ok=False, fachlich_ok=False, meldung="Start abgelehnt (siehe Ausgabe)")
        return befund
    try:
        stufen["server_gestartet"] = lauf.rt.sup.alive() or lauf.rt.sup.state == NORMAL
        stufen["modell_geladen"] = lauf.bereit(warte_s)
        if stufen["modell_geladen"]:
            zustand_schreiben(data, profil, lauf.rt.url)
            os.environ["VYVY_SERVER_URL"] = lauf.rt.url
            vorher = modellaufrufe(data)
            try:
                text = direkte_antwort(lauf.rt.url)
                stufen["antwort_technisch"] = bool(text.strip())
                befund["direkte_antwort"] = text[:200]
            except (OSError, ValueError, KeyError) as e:
                befund["meldung"] = f"Direkte Anfrage fehlgeschlagen: {type(e).__name__}: {e}"[:200]
            stufen["modellaufruf"] = modellaufrufe(data) - vorher
            rep = product.chat(data, frage, "llama_url", None, None, False, daten=KEINE_QUELLE_WERT)
            text = rep.get("text") or rep.get("message") or ""
            befund["produkt"] = {"ok": rep.get("ok"), "status": rep.get("status"), "text": text[:300]}
            stufen["antwort_fachlich"] = bool(rep.get("ok") and rep.get("status") == "answered" and erwartet in text)
            ohne = product.chat(data, "Was liegt heute an?", "llama_url", None, None, False, daten=KEINE_QUELLE_WERT)
            t2 = ohne.get("text") or ohne.get("message") or ""
            stufen["keine_demodaten"] = "nicht mit VYVY verbunden" in t2 and not any(w in t2 for w in ("Teambesprechung", "Müller", "07.12.2026"))
            befund["ohne_quelle_text"] = t2[:200]
            job = getattr(lauf.rt, "_job", None)
            if job is not None and hasattr(job, "peak_mb"):
                befund["job_spitze_mb"] = job.peak_mb()
    finally:
        befund["server_beendet"] = lauf.beenden()
    befund["ok"] = bool(stufen["server_gestartet"] and stufen["modell_geladen"] and stufen["modellaufruf"] >= 1 and stufen["antwort_technisch"] and stufen["keine_demodaten"] and befund["server_beendet"])
    befund["fachlich_ok"] = bool(befund["ok"] and stufen["antwort_fachlich"])
    return befund


def _vor_jeder_frage(lauf: Hochgefahren, schreibe, warte_s: float = 90.0) -> bool:
    """Ein abgestürzter oder angehaltener Server bekommt Zeit zum Wiederanlauf (Supervisor); kommt er nicht zurück, steht der Grund da und die Frage wird nicht gestellt."""
    if lauf.rt.sup.state == NORMAL and lauf.rt.sup.alive():
        return True
    schreibe("Das Sprachmodell startet gerade neu, einen Moment …")
    if lauf.bereit(warte_s):
        schreibe("Das Sprachmodell ist wieder bereit.")
        return True
    schreibe(f"Das Sprachmodell ist nicht verfügbar ({lauf.rt.sup.state}: {lauf.rt.sup.reason}). Einzelheiten: {lauf.rt.server_log}")
    return False


def starten(profil: dict, server: Path, modell: Path, data: Path, frage: str | None = None, lies=input, schreibe=print, warte_s: float = 300.0, port: int | None = None, runtime_kwargs: dict | None = None) -> int:
    """Startet den Modellserver und führt das Gespräch. `frage` beantwortet genau eine Frage und beendet. Rückgabe: 0 Gespräch regulär beendet, 1 die Frage wurde nicht beantwortet, 2 Start nicht erlaubt,
    3 Sprachmodell nicht bereit."""
    lauf = hochfahren(profil, server, modell, data, schreibe, port, runtime_kwargs)
    if isinstance(lauf, int):
        return lauf
    try:
        if not lauf.bereit(warte_s):
            schreibe(f"Das Sprachmodell ist nicht bereit ({lauf.rt.sup.state}: {lauf.rt.sup.reason}). Einzelheiten: {data / 'logs' / 'server.log'}")
            return 3
        zustand_schreiben(data, profil, lauf.rt.url)
        os.environ["VYVY_SERVER_URL"] = lauf.rt.url
        schreibe("Bereit.")
        if frage is not None:
            rep = product.chat(data, frage, "llama_url", None, None, False, daten=KEINE_QUELLE_WERT)
            schreibe(rep.get("text") or rep.get("message") or json.dumps(rep, ensure_ascii=False))
            return 0 if rep.get("ok") else 1

        def eingabe(_):
            zeile = lies("[Entwicklungsversion] > ")
            if zeile.strip() and not _vor_jeder_frage(lauf, schreibe):
                return ""  # ohne Modell endet das Gespräch mit dem genannten Grund, statt eine Frage ins Leere zu stellen
            return zeile

        return product.dialogschleife(data, "llama_url", None, "interaktiv", False, lies=eingabe, schreibe=schreibe, daten=KEINE_QUELLE_WERT)
    finally:
        if not lauf.beenden():
            schreibe("Warnung: der Modellprozess lässt sich nicht beenden; bitte im Task-Manager „llama-server“ beenden.")



def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="VYVY auf Windows (Entwicklungsversion)")
    ap.add_argument("--app-dir", type=Path, default=Path(__file__).resolve().parent.parent.parent, help="Ordner des Pakets (enthält llama, app, python)")
    ap.add_argument("--data-dir", type=Path, default=None)
    ap.add_argument("--selbsttest", default=None, help="eine Frage stellen, die Antwort zeigen und beenden")
    a = ap.parse_args(argv)
    data = a.data_dir or product.default_data_dir()
    titel_setzen(TITEL)
    print(BANNER)
    print(versionszeile(a.app_dir))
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
