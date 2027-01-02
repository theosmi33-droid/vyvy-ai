"""Prüft „Vyvy-Setup.exe“ auf einem Windows, das weggeworfen werden darf (sie installiert und löscht unter dem angemeldeten Benutzer): installieren, aktualisieren, Start aus dem Installationsordner,
Verweigerung bei laufendem Programm, deinstallieren mit und ohne Daten; mit --netznachweis zusätzlich tools/netznachweis_windows.py aus dem Installationsordner. Nie auf einem Rechner mit echten Vyvy-Daten ausführen.

    python tools/installer_probe.py --setup Vyvy-Setup.exe --daten <Datenordner mit geladenen Modellen> --auf-diesem-wegwerfrechner"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

SCHLUESSEL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Vyvy"


def orte() -> dict[str, Path]:
    wurzel = Path(os.environ["LOCALAPPDATA"]) / "Vyvy"
    return {"wurzel": wurzel, "app": wurzel / "App", "daten": wurzel / "Daten", "start": Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Vyvy"}


def eintrag() -> dict | None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SCHLUESSEL) as k:
            return {n: winreg.QueryValueEx(k, n)[0] for n in ("DisplayName", "DisplayVersion", "InstallLocation", "UninstallString", "QuietUninstallString", "EstimatedSize")}
    except FileNotFoundError:
        return None


def pruefe(bedingung, was: str) -> None:
    if not bedingung:
        log = Path(os.environ.get("TEMP", "")) / "vyvy-setup.log"
        raise SystemExit(f"FEHLT {was}" + (f"\n{log.read_text(encoding='utf-8-sig', errors='replace')[-2000:]}" if log.is_file() else ""))
    print(f"ok    {was}")


def lauf(befehl, sekunden: float = 600) -> int:
    t0 = time.monotonic()
    code = subprocess.run(befehl, timeout=sekunden).returncode
    print(f"      Rückgabe {code} nach {time.monotonic() - t0:.0f} s")
    return code


def fensterstart(app: Path, daten: Path) -> None:
    """Der Weg der Verknüpfung „Vyvy“: ohne Konsole starten, auf der Einrichtungsseite einmal klicken (die Modelle sind schon da), Vyvy läuft, auf der Seite beenden."""
    direkt = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def ruf(url: str, doc=None, kopf=None) -> bytes:
        anfrage = urllib.request.Request(url, data=None if doc is None else json.dumps(doc).encode(), headers={"Content-Type": "application/json", **(kopf or {})})
        with direkt.open(anfrage, timeout=30) as r:
            return r.read()

    def adresse(bedingung, sekunden: float) -> str:
        ende = time.monotonic() + sekunden
        while time.monotonic() < ende and p.poll() is None:
            try:
                url = str(json.loads((daten / "laeuft.json").read_text(encoding="utf-8"))["url"])
                if bedingung(url):
                    return url
            except (OSError, ValueError, KeyError):
                pass
            time.sleep(1)
        protokoll = daten / "protokolle" / "start.log"
        raise SystemExit("FEHLT Start im Fenster" + (f"\n{protokoll.read_text(encoding='utf-8', errors='replace')[-2000:]}" if protokoll.is_file() else ""))

    p = subprocess.Popen([str(app / "python" / "pythonw.exe"), "-X", "utf8", "-m", "vyvy_core.paketstart", "--fenster", "--ohne-browser", "--daten", str(daten)])
    try:
        url = adresse(lambda u: u.startswith("http://127.0.0.1:"), 90)
        if "?s=" in url:
            basis, kennwort = url.split("/?s=")
            ruf(basis + "/laden", {"suche": True}, {"X-Vyvy-Einrichtung": kennwort})
        url = adresse(lambda u: u.startswith("http://127.0.0.1:") and "?s=" not in u, 600)
        pruefe(b'data-paket="ja"' in ruf(url + "/"), "Start ohne Konsole: Vyvy läuft und die Seite kennt das Windows-Paket")
        sitzung = json.loads(ruf(url + "/v1/sitzung", {}))["sitzung"]
        ruf(url + "/v1/beenden", {}, {"X-Vyvy-Sitzung": sitzung})
        pruefe(p.wait(120) == 0 and not (daten / "laeuft.json").exists(), "„Vyvy beenden“ auf der Seite beendet alle Teile")
    finally:
        if p.poll() is None:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--setup", type=Path, required=True)
    ap.add_argument("--daten", type=Path, required=True, help="Datenordner mit geladenen Modellen für den Selbsttest")
    ap.add_argument("--auf-diesem-wegwerfrechner", action="store_true", required=True)
    ap.add_argument("--netznachweis", type=Path, help="Ergebnisordner: aus dem installierten Stand jede Verbindung nach außen zählen (braucht Administratorrechte)")
    a = ap.parse_args(argv)
    o, setup = orte(), str(a.setup.resolve())
    pruefe(not o["wurzel"].exists() and eintrag() is None, "vorher ist nichts installiert")

    pruefe(lauf([setup, "/S"]) == 0, "still installiert")
    python = o["app"] / "python" / "python.exe"
    pruefe(python.is_file() and (o["app"] / "Vyvy starten.cmd").is_file() and (o["app"] / "Deinstallieren.exe").is_file(), "Programm liegt unter Vyvy\\App")
    pruefe(all((o["start"] / n).is_file() for n in ("Vyvy.lnk", "Vyvy messen.lnk", "Vyvy deinstallieren.lnk")), "drei Einträge im Startmenü")
    e = eintrag()
    pruefe(e and e["DisplayName"] == "Vyvy" and e["InstallLocation"] == str(o["app"]) and e["EstimatedSize"] > 1000, "Eintrag unter „Installierte Apps“")

    pruefe(lauf([str(python), "-B", "-X", "utf8", "-m", "vyvy_core.paketstart", "--ja", "--selbsttest", "--daten", str(a.daten)], 900) == 0, "Selbsttest aus dem Installationsordner")
    fensterstart(o["app"], a.daten)
    if a.netznachweis:
        nachweis = str(Path(__file__).with_name("netznachweis_windows.py"))
        pruefe(lauf([str(python), "-B", "-X", "utf8", nachweis, "--paket", str(o["app"]), "--modelle", str(a.daten / "modell"), "--aus", str(a.netznachweis)], 900) == 0, "aus dem installierten Stand keine Verbindung nach außen")

    (o["app"] / "alt-rest.txt").write_text("vom Stand davor", encoding="utf-8")
    pruefe(lauf([setup, "/S"]) == 0 and python.is_file() and not (o["app"] / "alt-rest.txt").exists(), "Update ersetzt den Programmordner ganz")

    schlaeft = subprocess.Popen([str(python), "-B", "-c", "import time; time.sleep(120)"])
    try:
        time.sleep(3)
        pruefe(lauf([setup, "/S"]) == 2 and python.is_file(), "bei laufendem Programm wird nichts angefasst")
        pruefe(lauf([str(o["app"] / "Deinstallieren.exe"), "/S"]) == 2 and python.is_file() and eintrag(), "auch nicht deinstalliert")
    finally:
        schlaeft.kill()
        schlaeft.wait(30)

    o["daten"].mkdir(parents=True, exist_ok=True)
    (o["daten"] / "bleibt.txt").write_text("Daten der Person", encoding="utf-8")
    pruefe(lauf(eintrag()["QuietUninstallString"]) == 0, "still deinstalliert")
    pruefe(not o["app"].exists() and not o["start"].exists() and eintrag() is None, "Programm, Startmenü und Eintrag sind weg")
    pruefe((o["daten"] / "bleibt.txt").is_file(), "die Daten sind geblieben")

    pruefe(lauf([setup, "/S"]) == 0, "erneut installiert")
    pruefe(lauf([str(o["app"] / "Deinstallieren.exe"), "/S", "/DATEN-LOESCHEN"]) == 0, "mit Daten deinstalliert")
    pruefe(not o["wurzel"].exists() and not o["start"].exists() and eintrag() is None, "nichts bleibt zurück")
    time.sleep(8)  # die hinausgeschobene Deinstallieren.exe wird kurz nach dem Ende gelöscht
    pruefe(not list(Path(os.environ["TEMP"]).glob("vyvy-deinstallieren-*.exe")), "auch nicht im Zwischenordner")
    return 0


if __name__ == "__main__":
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    sys.exit(main())
