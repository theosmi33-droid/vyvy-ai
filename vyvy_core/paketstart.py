"""Startet das ausgelieferte Windows-Paket: Modell beziehen (einmal, mit Prüfsumme), Modellserver und Dienst starten, die Seite im Browser öffnen.

    python -m vyvy_core.paketstart [--daten ORDNER] [--ordner ORDNER] [--ja] [--ohne-browser] [--fenster | --selbsttest | --messen]

Mit --fenster (so startet die Verknüpfung im Startmenü, über pythonw.exe) gibt es kein schwarzes Fenster: Fehlt etwas, fragt eine Seite im Browser (vyvy_core/einrichtung.py); beendet wird Vyvy auf der Seite. Ohne --fenster bleibt der Start in der Konsole wie bisher.

Das Paket bringt Python, den Modellserver, die Texterkennung und die Anwendung mit, aber keine Gewichte. Das Sprachmodell lädt dieses Programm beim ersten Start nach Rückfrage von der festgelegten Stelle
(core/lieferumfang.json: Repository, Revision, Größe, SHA-256). Weicht die Datei ab, startet nichts. Diese Abrufe sind die einzige Verbindung nach außen (über den Proxy des Rechners, falls einer eingestellt ist); sie senden keine Inhalte. Modellserver und Dienst hören nur auf diesem Rechner.
Die Ordnersuche ist freiwillig: Wer beim ersten Start zustimmt, erlaubt zusätzlich den Abruf von IBMs Original (core/ordner_einbetter.json); den Ordner verknüpft man auf der Seite. Daraus setzt vyvy_core/einbetter_bau.py die geprüfte Datei zusammen; ohne sie startet Vyvy ohne Ordnersuche und sagt das.
Eine Testfassung, keine Freigabe."""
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

from . import einbetter_bau, win_job

ANWENDUNG = Path(__file__).resolve().parents[1]
PAKET = ANWENDUNG.parent
FRIST_S = 600  # wie gemessen (core/live_start.json)
KONTEXT = 4096
BLOCK = 1 << 20
ENDUNG = ".exe" if os.name == "nt" else ""
OHNE_FENSTER = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW: Modellserver und Dienst bekommen kein eigenes Fenster
_DIREKT = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # zu Modellserver und Dienst nie über einen Proxy: Fragen und Texte bleiben auf diesem Rechner


class Abbruch(Exception):
    pass


def modellangaben() -> dict:
    umfang = json.loads((ANWENDUNG / "core" / "lieferumfang.json").read_text(encoding="utf-8"))
    return next(m for m in umfang["modelle"] if m["rolle"] == "Zeilenauswahl")


def adresse(m: dict) -> str:
    return f"https://huggingface.co/{m['repo']}/resolve/{m['revision']}/{m['datei']}"


def datenordner() -> Path:
    """Getrennt vom Programm (das Installationsprogramm legt es nach Vyvy\\App)."""
    basis = os.environ.get("LOCALAPPDATA")
    return Path(basis) / "Vyvy" / "Daten" if basis else Path.home() / ".local" / "share" / "vyvy"


def umziehen(alt: Path, neu: Path, sage=print) -> None:
    """Testfassungen davor legten alles direkt in %LOCALAPPDATA%\\Vyvy: Modelle, Berichte und den verknüpften Ordner einmal nach Daten holen, damit nichts neu geladen wird."""
    for name in ("modell", "messung", "ordner.txt"):
        if (alt / name).exists() and not (neu / name).exists():
            neu.mkdir(parents=True, exist_ok=True)
            os.replace(alt / name, neu / name)
            sage(f"Nach {neu} umgezogen: {name}")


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


def laden(url: str, ziel: Path, groesse: int, sage=print, oeffne=urllib.request.urlopen, je_block=None) -> None:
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
                if je_block is not None:  # die Seite zeigt den Stand und kann anhalten
                    je_block(da)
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


def einbetter_angaben() -> dict:
    return json.loads((ANWENDUNG / "core" / "ordner_einbetter.json").read_text(encoding="utf-8"))


def rezeptdatei() -> Path:
    return ANWENDUNG / "core" / "ordner_einbetter.rezept"  # entsteht beim Paketbau, nie im Repository


def suchordner(basis: Path, angegeben: Path | None, sage=print) -> Path | None:
    """Der eine Ordner, in dem Arbeitsordner freigegeben werden können: der angegebene oder der zuletzt auf der Seite verknüpfte. Gefragt wird auf der Seite, nicht im Fenster."""
    merk = basis / "ordner.txt"
    wahl = str(angegeben) if angegeben is not None else merk.read_text(encoding="utf-8").strip() if merk.is_file() else ""
    if not wahl:
        return None
    pfad = Path(wahl).expanduser().resolve()
    if not pfad.is_dir() or basis.is_relative_to(pfad):
        sage(f"Kein Ordner verknüpft: {pfad} ist kein Ordner oder enthält die Daten von Vyvy selbst.")
        return None
    basis.mkdir(parents=True, exist_ok=True)
    merk.write_text(str(pfad), encoding="utf-8")
    return pfad


def einbetter_bereitstellen(ordner: Path, ja: bool = False, lies=input, sage=print, hole=laden, baue=einbetter_bau.baue) -> Path | None:
    """Die geprüfte Datei für die Ordnersuche, oder None: dann startet Vyvy ohne sie."""
    k = einbetter_angaben()
    ziel = ordner / k["datei"]
    if stimmt(ziel, k):
        return ziel
    if ziel.exists() or not rezeptdatei().is_file():
        sage(f"Ohne Ordnersuche: {ziel} passt nicht zur Prüfsumme." if ziel.exists() else "Ohne Ordnersuche: Dieses Paket bringt das Rezept dafür nicht mit.")
        return None
    o = {**k["original"], "repo": k["repo"], "revision": k["revision"]}
    sage(f"Für die Ordnersuche fehlt ihr Modell: IBMs Original, {o['bytes'] / 1e6:.0f} MB, Lizenz {k['lizenz']}.\nQuelle: {adresse(o)}\nDaraus setzt dieser Rechner die geprüfte Datei zusammen; das dauert einen Moment.")
    if not ja and lies("Jetzt herunterladen? [j/N] ").strip().lower() not in ("j", "ja"):
        sage("Ohne Ordnersuche.")
        return None
    quelle = ordner / "original" / o["datei"]
    quelle.parent.mkdir(parents=True, exist_ok=True)
    if not stimmt(quelle, o):
        teil = quelle.with_name(quelle.name + ".teil")
        hole(adresse(o), teil, o["bytes"], sage)
        if teil.stat().st_size != o["bytes"] or pruefsumme(teil) != o["sha256"]:
            teil.unlink()
            sage("Ohne Ordnersuche: Die geladene Datei hat nicht die festgelegte Prüfsumme und wurde gelöscht.")
            return None
        os.replace(teil, quelle)
    t0 = time.monotonic()
    try:
        baue(rezeptdatei(), quelle, ziel, k["sha256"], sage)
    except einbetter_bau.BauFehler as e:
        sage(f"Ohne Ordnersuche: {e}")
        return None
    sage(f"  zusammengesetzt und geprüft in {time.monotonic() - t0:.0f} s")
    for rest in (quelle, quelle.with_name(quelle.name + ".geprueft")):
        rest.unlink(missing_ok=True)
    quelle.parent.rmdir()
    return ziel if stimmt(ziel, k) else None


def server_befehl(server: Path, modell: Path, port: int, slots: Path, faeden: int) -> list[str]:
    """Die Einstellungen, mit denen gemessen wird (tools/live/mikro_fundstelle.Server)."""
    return [str(server), "-m", str(modell), "-c", str(KONTEXT), "-np", "1", "-t", str(faeden), "-b", "128", "-ub", "128", "--jinja", "--reasoning", "off",
            "--host", "127.0.0.1", "--port", str(port), "--cache-ram", "0", "--no-repack", "--slot-save-path", str(slots)]


def konsolenpython() -> str:
    """Für die Kindprozesse: unter Windows das python.exe neben pythonw.exe, damit ihre Ausgaben im Protokoll landen."""
    p = Path(sys.executable)
    return str(p.with_name("python.exe")) if p.name.lower() == "pythonw.exe" else sys.executable


def dienst_befehl(port: int, daten: Path, slots: Path, ordner: Path | None = None, einbetter: Path | None = None, server: Path | None = None, merken: Path | None = None, oberflaeche: bool = False) -> list[str]:
    befehl = [konsolenpython(), "-m", "vyvy_core.dienst", "--host", "127.0.0.1", "--port", str(port), "--pack", "qwen3.5-4b", "--mandant", "live", "--nativ",
              "--frist", str(FRIST_S), "--daten", str(daten), "--slot-ordner", str(slots), "--aktionen", "--dateien-woertlich"]
    if einbetter:
        befehl += ["--ordner-modell", str(einbetter), "--ordner-server", str(server)]
        if ordner:
            befehl += ["--ordner", str(ordner)]
        if merken:
            befehl += ["--ordner-merken", str(merken)]
    if oberflaeche:
        befehl += ["--paket-oberflaeche"]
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


def rufe(url: str, pfad: str, doc: dict | None, kopf: dict | None = None, sekunden: float = FRIST_S) -> dict:
    """POST mit `doc`, ohne `doc` GET."""
    anfrage = urllib.request.Request(url + pfad, data=None if doc is None else json.dumps(doc).encode(), headers={"Content-Type": "application/json", **(kopf or {})})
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


PROBE_SATZ = "Die Kündigungsfrist für die Lagerhalle beträgt sieben Monate zum Quartalsende."


def warte_eingelesen(url: str, kopf: dict, frist_s: float) -> dict:
    """Bis alles Freigegebene eingelesen ist oder als unlesbar feststeht; liefert den Stand des Ordners."""
    ende = time.monotonic() + frist_s
    while True:
        stand = rufe(url, "/v1/ordner", None, kopf)
        if not stand["liest_ein"] and "Datei" in stand["stand"] and "noch eingelesen" not in stand["stand"]:
            return stand
        if stand["fehler"] or time.monotonic() > ende:
            raise Abbruch(f"Der Ordner wurde nicht eingelesen. {stand['fehler'] or stand['stand']}")
        time.sleep(1)


def selbsttest_ordner(url: str, sage=print, frist_s: float = 300.0) -> None:
    """Die Ordnersuche durch das laufende Paket, nur an dem eigenen Probeordner: freigeben, einlesen lassen, fragen."""
    kopf = {"X-Vyvy-Sitzung": rufe(url, "/v1/sitzung", {})["sitzung"]}
    t0 = time.monotonic()
    rufe(url, "/v1/ordner/freigabe", {"ordner": ".", "bestaetigt": True}, kopf)
    warte_eingelesen(url, kopf, frist_s)
    a = rufe(url, "/v1/ordner", {"frage": "Welche Kündigungsfrist gilt für die Lagerhalle?"}, kopf)
    sage(f"Selbsttest Ordnersuche ({time.monotonic() - t0:.1f} s): {a.get('status')}: {a.get('text', '')[:200]}")
    if "sieben Monate" not in a.get("text", ""):
        raise Abbruch("Selbsttest nicht bestanden: Die Zeile aus dem Probeordner fehlt in der Antwort.")


def starte(a: argparse.Namespace, sage=print, seite=None) -> int:
    """`seite`: die Einrichtungsseite beim Start im Fenster; ihre Zustimmung ist dann schon erfolgt, gefragt wird hier nichts mehr."""
    server = PAKET / "llama" / f"llama-server{ENDUNG}"
    if not server.is_file():
        raise Abbruch(f"Der Modellserver fehlt: {server}. Dieses Programm läuft nur aus dem vollständigen Paket.")
    basis = (a.daten or datenordner()).resolve()
    if not a.daten and basis.name == "Daten":
        umziehen(basis.parent, basis, sage=sage)
    nein = {"lies": lambda _: "n"} if seite is not None else {}  # ohne Konsole kann niemand antworten: Was die Seite nicht geholt hat, wird nicht geladen
    modell = modell_bereitstellen(basis / "modell", modellangaben(), ja=a.ja, sage=sage, **nein)
    daten, slots, protokolle = basis / "sitzungen", basis / "slots", basis / "protokolle"  # nicht „daten“: Windows hielte es für denselben Namen wie den Ordner darüber
    for o in (daten, slots, protokolle):
        o.mkdir(parents=True, exist_ok=True)
    ordner, einbetter = None, None
    probe = a.selbsttest and rezeptdatei().is_file()
    if probe:  # nur eigener Probeordner und eigene Daten: Die Freigaben der Person bleiben, wie sie sind
        from .paketmessung import _docx

        daten, ordner = basis / "selbsttest-daten", basis / "selbsttest-ordner"
        daten.mkdir(parents=True, exist_ok=True)
        ordner.mkdir(parents=True, exist_ok=True)
        _docx(ordner / "mietvertrag.docx", ["Mietvertrag Lagerhalle", PROBE_SATZ])
    elif a.messen and rezeptdatei().is_file():  # ebenfalls eigener Ordner und eigene Daten
        daten, ordner = basis / "messung-daten", basis / "messung-ordner"
        daten.mkdir(parents=True, exist_ok=True)
        ordner.mkdir(parents=True, exist_ok=True)
    elif not a.messen:
        ordner = suchordner(basis, a.ordner, sage=sage)
    merken = None if a.messen or a.selbsttest else basis / "ordner.txt"
    if ordner or (merken and rezeptdatei().is_file()):
        einbetter = einbetter_bereitstellen(basis / "modell", a.ja if seite is None else seite.suche is not False, sage=sage, **nein)
        if einbetter is None and probe:
            raise Abbruch("Selbsttest nicht bestanden: Die Ordnersuche lässt sich nicht einrichten.")
        ordner = ordner if einbetter else None
    port_modell, port_dienst = freier_port(8080), freier_port(8000)
    url_modell, url = f"http://127.0.0.1:{port_modell}", f"http://127.0.0.1:{port_dienst}"
    u = umgebung(url_modell, daten)
    kinder: list[subprocess.Popen] = []
    bindungen = []  # Windows: Die Job-Objekte beenden die Kinder mit, auch wenn das Fenster geschlossen wird
    try:
        for befehl, name, adresse_ in ((server_befehl(server, modell, port_modell, slots, os.cpu_count() or 2), "Der Modellserver", url_modell),
                                       (dienst_befehl(port_dienst, daten, slots, ordner, einbetter, server, merken, oberflaeche=seite is not None), "Der Dienst", url)):
            protokoll = protokolle / ("modellserver.log" if adresse_ == url_modell else "dienst.log")
            sage(f"{name} startet …")
            with protokoll.open("wb") as f:
                p = subprocess.Popen(befehl, stdout=f, stderr=subprocess.STDOUT, env=u, cwd=ANWENDUNG, creationflags=OHNE_FENSTER if seite is not None else 0)
            kinder.append(p)
            if win_job.available():
                bindungen.append(win_job.confine(p.pid, 0, ohne_grenze=True)["job"])
            warte_auf(adresse_, p, protokoll, name)
        sage(f"Vyvy läuft: {url}\nDieses Fenster offen lassen. Beenden mit Strg+C.")
        if a.selbsttest:
            selbsttest(url, sage)
            if probe:
                selbsttest_ordner(url, sage)
            return 0
        if a.messen:  # eigener Prozess mit der Umgebung des Dienstes (Texterkennung im Suchpfad); sein Speicher zählt mit
            mit_ordner = ["--dienst", url, "--ordner", str(ordner)] if ordner else []
            return subprocess.run([sys.executable, "-m", "vyvy_core.paketmessung", "--server", url_modell, "--aus", str(basis / "messung"), "--wurzel", str(os.getpid()), *mit_ordner], env=u, cwd=ANWENDUNG).returncode
        if seite is not None:  # die offene Einrichtungsseite leitet selbst weiter
            merke_laufend(basis, url)
            seite.url, seite.phase = url, "bereit"
        elif not a.ohne_browser:
            webbrowser.open(url)
        while all(p.poll() is None for p in kinder) and not (seite is not None and seite.ende.is_set()):
            time.sleep(1)
        if seite is not None and (seite.ende.is_set() or kinder[-1].poll() == 0):  # „Vyvy beenden“ auf der Seite: der Dienst geht ordentlich
            sage("Beendet.")
            return 0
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


def merke_laufend(basis: Path, url: str) -> None:
    (basis / "laeuft.json").write_text(json.dumps({"url": url}), encoding="utf-8")


def laeuft_schon(basis: Path) -> str:
    """Die Adresse eines schon laufenden Vyvy, sonst leer: Ein zweiter Klick im Startmenü öffnet nur die Seite."""
    try:
        url = str(json.loads((basis / "laeuft.json").read_text(encoding="utf-8"))["url"])
        if not url.startswith("http://127.0.0.1:"):
            return ""
        with _DIREKT.open(url, timeout=3) as r:
            return url if b"Vyvy" in r.read(4096) else ""
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def starte_im_fenster(a: argparse.Namespace) -> int:
    """Start ohne Konsole. Alles, was sonst im Fenster stünde, geht ins Protokoll; was die Person wissen muss, steht auf der Seite."""
    from . import einrichtung

    basis = (a.daten or datenordner()).resolve()
    if not a.daten and basis.name == "Daten":
        umziehen(basis.parent, basis, sage=lambda _: None)
    (basis / "protokolle").mkdir(parents=True, exist_ok=True)
    if sys.stdout is None or sys.stderr is None:  # pythonw.exe
        sys.stdout = sys.stderr = (basis / "protokolle" / "start.log").open("w", encoding="utf-8", errors="replace", buffering=1)
    if url := laeuft_schon(basis):
        if not a.ohne_browser:
            webbrowser.open(url)
        return 0
    e = einrichtung.Einrichtung(basis)
    httpd, adresse_ = einrichtung.oeffne(e)
    try:
        merke_laufend(basis, adresse_)
        if not a.ohne_browser:
            webbrowser.open(adresse_)
        if not e.etwas_fehlt():
            e.phase = "starten"
            e.bereit.set()
        if not einrichtung.warte(e):
            return 0
        try:
            return starte(a, seite=e)
        except (Abbruch, OSError) as fehler:
            print(f"Abgebrochen: {fehler}", file=sys.stderr)
            e.phase, e.meldung = "fehler", "Vyvy konnte nicht starten. " + str(fehler).split("\n")[0]
            e.gesehen = time.monotonic()
            while not e.ende.wait(1) and time.monotonic() - e.gesehen < einrichtung.LEERLAUF_S:  # die Meldung bleibt lesbar, solange die Seite offen ist
                pass
            return 1
    finally:
        (basis / "laeuft.json").unlink(missing_ok=True)
        httpd.shutdown()
        httpd.server_close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Vyvy starten")
    ap.add_argument("--daten", type=Path, help="Ordner für Modell, Sitzungen und Protokolle")
    ap.add_argument("--ordner", type=Path, help="Ordner, in dem Arbeitsordner freigegeben werden können")
    ap.add_argument("--ja", action="store_true", help="den Abruf des Sprachmodells ohne Rückfrage erlauben")
    ap.add_argument("--ohne-browser", action="store_true")
    ap.add_argument("--fenster", action="store_true", help="ohne Konsole: Einrichtung und Beenden auf der Seite im Browser")
    ap.add_argument("--selbsttest", action="store_true", help="zwei Fragen stellen und beenden")
    ap.add_argument("--messen", action="store_true", help="40 Fragen an erfundene Unterlagen stellen, Zeit und Speicher messen und beenden")
    a = ap.parse_args(argv)
    if a.fenster and not (a.selbsttest or a.messen):
        return starte_im_fenster(a)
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
