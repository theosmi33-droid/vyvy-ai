"""Startet das ausgelieferte Windows-Paket: Modell beziehen (einmal, mit Prüfsumme), Modellserver und Dienst starten, die Seite im Browser öffnen.

    python -m vyvy_core.paketstart [--daten ORDNER] [--ordner ORDNER] [--ja] [--ohne-browser] [--selbsttest | --messen]

Das Paket bringt Python, den Modellserver, die Texterkennung und die Anwendung mit, aber keine Gewichte. Das Sprachmodell lädt dieses Programm beim ersten Start nach Rückfrage von der festgelegten Stelle
(core/lieferumfang.json: Repository, Revision, Größe, SHA-256). Weicht die Datei ab, startet nichts. Dieser Abruf ist die einzige Verbindung nach außen (über den Proxy des Rechners, falls einer eingestellt ist); er sendet keine Inhalte. Modellserver und Dienst hören nur auf diesem Rechner.
Die Ordnersuche braucht zusätzlich die Datei aus core/ordner_einbetter.json; fehlt sie, startet Vyvy ohne Ordnersuche und sagt das.
Eine Testfassung, kein Installationsprogramm, keine Freigabe."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

from . import win_job

ANWENDUNG = Path(__file__).resolve().parents[1]
PAKET = ANWENDUNG.parent
FRIST_S = 600  # wie gemessen (core/live_start.json)
KONTEXT = 4096
BLOCK = 1 << 20
ENDUNG = ".exe" if os.name == "nt" else ""
_DIREKT = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # zu Modellserver und Dienst nie über einen Proxy: Fragen und Texte bleiben auf diesem Rechner


class Abbruch(Exception):
    pass


def modellangaben() -> dict:
    umfang = json.loads((ANWENDUNG / "core" / "lieferumfang.json").read_text(encoding="utf-8"))
    return next(m for m in umfang["modelle"] if m["rolle"] == "Zeilenauswahl")


def adresse(m: dict) -> str:
    return f"https://huggingface.co/{m['repo']}/resolve/{m['revision']}/{m['datei']}"


def datenordner() -> Path:
    basis = os.environ.get("LOCALAPPDATA")
    return Path(basis) / "Vyvy" if basis else Path.home() / ".local" / "share" / "vyvy"


def pruefsumme(datei: Path) -> str:
    h = hashlib.sha256()
    with datei.open("rb") as f:
        while block := f.read(BLOCK):
            h.update(block)
    return h.hexdigest()


def stimmt(datei: Path, m: dict) -> bool:
    """Größe und SHA-256 wie festgelegt. Nach bestandener Prüfung erspart ein Vermerk (Größe und Änderungszeit) das Nachrechnen bei jedem Start."""
    if not datei.is_file() or datei.stat().st_size != m["bytes"]:
        return False
    vermerk, stand = datei.with_name(datei.name + ".geprueft"), f"{datei.stat().st_size} {datei.stat().st_mtime_ns} {m['sha256']}"
    if vermerk.is_file() and vermerk.read_text(encoding="utf-8") == stand:
        return True
    if pruefsumme(datei) != m["sha256"]:
        return False
    vermerk.write_text(stand, encoding="utf-8")
    return True


def laden(url: str, ziel: Path, groesse: int, sage=print, oeffne=urllib.request.urlopen) -> None:
    """Nach `ziel` laden, ein angefangener Abruf wird fortgesetzt. Nie mehr Bytes als festgelegt."""
    da = ziel.stat().st_size if ziel.is_file() else 0
    if da >= groesse:
        ziel.unlink()
        da = 0
    anfrage = urllib.request.Request(url, headers={"Range": f"bytes={da}-"} if da else {})
    with oeffne(anfrage, timeout=60) as antwort:
        if da and getattr(antwort, "status", 200) != 206:  # die Gegenstelle setzt nicht fort: von vorn
            da = 0
        gemeldet = -1
        with ziel.open("ab" if da else "wb") as f:
            while block := antwort.read(BLOCK):
                da += len(block)
                if da > groesse:
                    raise Abbruch("Die Gegenstelle schickt mehr, als die Datei groß sein darf. Abgebrochen.")
                f.write(block)
                if (prozent := da * 100 // groesse) // 5 != gemeldet // 5:
                    sage(f"  {prozent} % von {groesse / 1e9:.1f} GB")
                    gemeldet = prozent


def modell_bereitstellen(ordner: Path, m: dict, ja: bool = False, lies=input, sage=print, hole=laden) -> Path:
    ordner.mkdir(parents=True, exist_ok=True)
    ziel = ordner / m["datei"]
    if stimmt(ziel, m):
        return ziel
    if ziel.exists():
        raise Abbruch(f"{ziel} entspricht nicht der festgelegten Datei (Größe oder Prüfsumme). Bitte löschen und neu starten.")
    sage(f"Das Sprachmodell fehlt: {m['name']}, {m['bytes'] / 1e9:.1f} GB, Lizenz {m['lizenz']}.\nQuelle: {adresse(m)}\nHerkunft: {m['herkunft']}.\nZiel: {ziel}")
    if not ja and lies("Jetzt herunterladen? [j/N] ").strip().lower() not in ("j", "ja"):
        raise Abbruch("Ohne Sprachmodell startet Vyvy nicht. Die Datei kann auch von Hand an das Ziel gelegt werden.")
    teil = ziel.with_name(ziel.name + ".teil")
    hole(adresse(m), teil, m["bytes"], sage)
    if teil.stat().st_size != m["bytes"] or pruefsumme(teil) != m["sha256"]:
        teil.unlink()
        raise Abbruch("Die geladene Datei hat nicht die festgelegte Prüfsumme und wurde gelöscht. Bitte neu starten.")
    os.replace(teil, ziel)
    if not stimmt(ziel, m):
        raise Abbruch("Die Datei ließ sich nach dem Laden nicht bestätigen.")
    return ziel


def server_befehl(server: Path, modell: Path, port: int, slots: Path, faeden: int) -> list[str]:
    """Die Einstellungen, mit denen gemessen wird (tools/live/mikro_fundstelle.Server)."""
    return [str(server), "-m", str(modell), "-c", str(KONTEXT), "-np", "1", "-t", str(faeden), "-b", "128", "-ub", "128", "--jinja", "--reasoning", "off",
            "--host", "127.0.0.1", "--port", str(port), "--cache-ram", "0", "--no-repack", "--slot-save-path", str(slots)]


def dienst_befehl(port: int, daten: Path, slots: Path, ordner: Path | None = None, einbetter: Path | None = None, server: Path | None = None) -> list[str]:
    befehl = [sys.executable, "-m", "vyvy_core.dienst", "--host", "127.0.0.1", "--port", str(port), "--pack", "qwen3.5-4b", "--mandant", "live", "--nativ",
              "--frist", str(FRIST_S), "--daten", str(daten), "--slot-ordner", str(slots), "--aktionen"]
    if ordner and einbetter:
        befehl += ["--ordner", str(ordner), "--ordner-modell", str(einbetter), "--ordner-server", str(server)]
    return befehl


def freier_port(wunsch: int) -> int:
    for port in (wunsch, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return s.getsockname()[1]
    raise Abbruch("Kein freier Anschluss auf diesem Rechner.")


def warte_auf(url: str, prozess: subprocess.Popen, protokoll: Path, name: str, sekunden: float = FRIST_S) -> None:
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende and prozess.poll() is None:
        try:
            with _DIREKT.open(url + "/health", timeout=3) as r:
                if r.status == 200:
                    return
        except OSError:
            time.sleep(1)
    schluss = protokoll.read_text(encoding="utf-8", errors="replace")[-2000:] if protokoll.is_file() else ""
    raise Abbruch(f"{name} ist nicht gestartet. Protokoll: {protokoll}\n{schluss}")


def umgebung(server_url: str, daten: Path) -> dict[str, str]:
    u = {**os.environ, "VYVY_SERVER_URL": server_url, "VYVY_DATEN": str(daten), "PYTHONUTF8": "1"}
    if (erkennung := PAKET / "texterkennung").is_dir():
        u["PATH"] = str(erkennung) + os.pathsep + u.get("PATH", "")
        u["TESSDATA_PREFIX"] = str(erkennung / "tessdata")
    return u


def rufe(url: str, pfad: str, doc: dict, kopf: dict | None = None, sekunden: float = FRIST_S) -> dict:
    anfrage = urllib.request.Request(url + pfad, data=json.dumps(doc).encode(), headers={"Content-Type": "application/json", **(kopf or {})}, method="POST")
    with _DIREKT.open(anfrage, timeout=sekunden) as r:
        return json.loads(r.read())


def selbsttest(url: str, sage=print) -> None:
    """Zwei Fragen durch das laufende Paket: eine rechnet das Programm, eine beantwortet das Sprachmodell."""
    kopf = {"X-Vyvy-Sitzung": rufe(url, "/v1/sitzung", {})["sitzung"]}
    for frage, erwartet in (("Auf welches Datum fällt der Karfreitag 2027?", "26.03.2027"), ("Wie heißt die Hauptstadt von Frankreich? Antworte in einem Satz.", "Paris")):
        t0 = time.monotonic()
        a = rufe(url, "/v1/antwort", {"frage": frage}, kopf)
        sage(f"Selbsttest ({time.monotonic() - t0:.1f} s): {frage} -> {a.get('status')}: {a.get('text', '')[:200]}")
        if erwartet not in a.get("text", ""):
            raise Abbruch(f"Selbsttest nicht bestanden: „{erwartet}“ fehlt in der Antwort.")
    sage("Selbsttest bestanden.")


def starte(a: argparse.Namespace, sage=print) -> int:
    server = PAKET / "llama" / f"llama-server{ENDUNG}"
    if not server.is_file():
        raise Abbruch(f"Der Modellserver fehlt: {server}. Dieses Programm läuft nur aus dem vollständigen Paket.")
    basis = (a.daten or datenordner()).resolve()
    modell = modell_bereitstellen(basis / "modell", modellangaben(), ja=a.ja, sage=sage)
    daten, slots, protokolle = basis / "daten", basis / "slots", basis / "protokolle"
    for o in (daten, slots, protokolle):
        o.mkdir(parents=True, exist_ok=True)
    einbetter = None
    if a.ordner:
        k = json.loads((ANWENDUNG / "core" / "ordner_einbetter.json").read_text(encoding="utf-8"))
        einbetter = basis / "modell" / k["datei"]
        if not stimmt(einbetter, k):
            sage(f"Ohne Ordnersuche: {einbetter} fehlt oder passt nicht zur Prüfsumme.")
            einbetter = None
    port_modell, port_dienst = freier_port(8080), freier_port(8000)
    url_modell, url = f"http://127.0.0.1:{port_modell}", f"http://127.0.0.1:{port_dienst}"
    u = umgebung(url_modell, daten)
    kinder: list[subprocess.Popen] = []
    bindungen = []  # Windows: Die Job-Objekte beenden die Kinder mit, auch wenn das Fenster geschlossen wird
    try:
        for befehl, name, adresse_ in ((server_befehl(server, modell, port_modell, slots, os.cpu_count() or 2), "Der Modellserver", url_modell),
                                       (dienst_befehl(port_dienst, daten, slots, a.ordner, einbetter, server), "Der Dienst", url)):
            protokoll = protokolle / ("modellserver.log" if adresse_ == url_modell else "dienst.log")
            sage(f"{name} startet …")
            with protokoll.open("wb") as f:
                p = subprocess.Popen(befehl, stdout=f, stderr=subprocess.STDOUT, env=u, cwd=ANWENDUNG)
            kinder.append(p)
            if win_job.available():
                bindungen.append(win_job.confine(p.pid, 0, ohne_grenze=True)["job"])
            warte_auf(adresse_, p, protokoll, name)
        sage(f"Vyvy läuft: {url}\nDieses Fenster offen lassen. Beenden mit Strg+C.")
        if a.selbsttest:
            selbsttest(url, sage)
            return 0
        if a.messen:  # eigener Prozess mit der Umgebung des Dienstes (Texterkennung im Suchpfad); sein Speicher zählt mit
            return subprocess.run([sys.executable, "-m", "vyvy_core.paketmessung", "--server", url_modell, "--aus", str(basis / "messung"), "--wurzel", str(os.getpid())], env=u, cwd=ANWENDUNG).returncode
        if not a.ohne_browser:
            webbrowser.open(url)
        while all(p.poll() is None for p in kinder):
            time.sleep(2)
        raise Abbruch(f"Ein Teil von Vyvy hat sich beendet. Protokolle: {protokolle}")
    except KeyboardInterrupt:
        sage("Beendet.")
        return 0
    finally:
        for p in reversed(kinder):
            p.terminate()
        for p in kinder:
            try:
                p.wait(20)
            except subprocess.TimeoutExpired:
                p.kill()
        for b in bindungen:
            if b is not None:
                b.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Vyvy starten")
    ap.add_argument("--daten", type=Path, help="Ordner für Modell, Sitzungen und Protokolle")
    ap.add_argument("--ordner", type=Path, help="Ordner, in dem Arbeitsordner freigegeben werden können")
    ap.add_argument("--ja", action="store_true", help="den Abruf des Sprachmodells ohne Rückfrage erlauben")
    ap.add_argument("--ohne-browser", action="store_true")
    ap.add_argument("--selbsttest", action="store_true", help="zwei Fragen stellen und beenden")
    ap.add_argument("--messen", action="store_true", help="40 Fragen an erfundene Unterlagen stellen, Zeit und Speicher messen und beenden")
    a = ap.parse_args(argv)
    for strom in (sys.stdout, sys.stderr):
        if hasattr(strom, "reconfigure"):
            strom.reconfigure(errors="replace")
    try:
        return starte(a)
    except (Abbruch, OSError) as e:
        print(f"Abgebrochen: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
