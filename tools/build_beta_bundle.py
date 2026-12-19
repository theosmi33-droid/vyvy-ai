#!/usr/bin/env python3
"""Baut das Programmpaket der persönlichen Windows-Beta (Entwicklungsversion) zusammen.

Eingaben (alle vom Arbeitsablauf bereitgestellt): die eingebettete Python-Umgebung (Zip, SHA-256 fest vorgegeben), die vorher installierten Pakete (`--site-packages`), die selbst gebaute
llama-server.exe des festgelegten Laufzeit-Commits. Es kommt keine Modelldatei ins Paket (sie bleibt im privaten Archiv und wird auf dem Rechner einmal bereitgestellt) und kein Zugangsdatum.

    python tools/build_beta_bundle.py --embed embed.zip --embed-sha256 <hex> --site-packages dir --server llama-server.exe --commit <runtime-commit> --out dist
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vyvy_core.windows_start import BETA_VERSION  # noqa: E402

NAME = "Vyvy-Beta"

STARTDATEI = (
    "@echo off\r\n"
    "setlocal\r\n"
    "chcp 65001 >nul\r\n"
    "set PYTHONUTF8=1\r\n"
    "set PYTHONIOENCODING=utf-8\r\n"
    "title VYVY - Entwicklungsversion\r\n"
    'cd /d "%~dp0"\r\n'
    '"%~dp0python\\python.exe" -m vyvy_core.windows_start %*\r\n'
    "set RC=%ERRORLEVEL%\r\n"
    'if not "%RC%"=="0" if not defined VYVY_KEIN_PAUSE (\r\n'
    "  echo.\r\n"
    "  echo VYVY wurde beendet. Bitte die Meldung oben lesen.\r\n"
    "  pause\r\n"
    ")\r\n"
    "exit /b %RC%\r\n"
)

MESSDATEI = (
    "@echo off\r\n"
    "setlocal\r\n"
    "chcp 65001 >nul\r\n"
    "set PYTHONUTF8=1\r\n"
    "set PYTHONIOENCODING=utf-8\r\n"
    "title VYVY - Messung\r\n"
    'cd /d "%~dp0"\r\n'
    '"%~dp0python\\python.exe" -m vyvy_core.windows_messung %*\r\n'
    "echo.\r\n"
    "pause\r\n"
)

LIES_MICH = """VYVY – Entwicklungsversion (persönliche Beta), Version {version}

Das ist ein Entwicklungsstand für Ihren eigenen Rechner. Er ist nicht freigegeben und nicht veröffentlicht.
Das Sprachmodell ist das eingefrorene Edge-Modell und bleibt unverändert; alle Prüfungen (Prüfsumme der Modelldatei,
Ressourcenprüfung, Schutz des Modellprozesses) sind aktiv. Antworten bitte immer prüfen.

STARTEN
  Doppelklick auf „Vyvy starten.bat“. Es öffnet sich ein Fenster. Fragen eingeben, Eingabetaste drücken.
  Eine leere Zeile oder das Schließen des Fensters beendet VYVY und den Modellprozess.

MESSEN (Tempo und Speicher dieses Rechners)
  Doppelklick auf „Vyvy messen.bat“. Es lädt das Modell, stellt einige feste, erfundene Aufgaben und schreibt Ergebnis und Zusammenfassung
  in den Ordner „%LOCALAPPDATA%\\VYVY\\messung“ (Dateien „messung-…​.txt“ und „.json“). Dauer etwa 5 bis 10 Minuten; währenddessen den Rechner
  möglichst nichts anderes tun lassen. Nichts wird gesendet; die Dateien können Sie selbst weitergeben.

ERSTER START (einmalig)
  Die Modelldatei (2,4 GB) liegt nicht im Paket, sondern in Ihrem privaten Archiv. Beim ersten Start fragt VYVY:
    j  – VYVY holt sie mit dem GitHub-Werkzeug „gh“ (nur lesend, mit Ihrer eigenen Anmeldung „gh auth login“).
    n  – oder legen Sie die beiden Dateien des Releases „archiv-2026-12-14“ mit „48203573862“ und „q40-ple-q3.gguf.part-00“
         sowie „…part-01“ von Hand in den Ordner „%LOCALAPPDATA%\\VYVY\\modelle“. VYVY setzt sie dann zusammen.
  VYVY prüft Größe und SHA-256 gegen das Betriebsprofil. Weicht etwas ab, wird die Datei nicht verwendet und nichts neu erzeugt.
  Danach läuft alles ohne Internet. Ab dem Start des Modells sperrt VYVY jede Verbindung außer zum eigenen Rechner.

WO LIEGEN DIE DATEN
  %LOCALAPPDATA%\\VYVY  (Modelldatei, Gespräche, Protokolle in „logs“). Zum Entfernen: Paketordner und diesen Ordner löschen.

VORAUSSETZUNGEN
  Windows 10 oder 11 (64 Bit), 8 GB Arbeitsspeicher (ein Rechner mit 8 GB meldet oft etwas weniger; VYVY startet ab 7,2 GB),
  Prozessor mit AVX2, mindestens 2 physische Kerne, etwa 3 GB freier Speicherplatz für die Modelldatei (plus 2,4 GB, solange die Teile daneben liegen).
  Erfüllt der Rechner das nicht, startet VYVY nicht und nennt den Grund.

WAS VYVY JETZT KANN
  Fragen beantworten, rechnen (Prozent, Mehrwertsteuer, Angebote), Texte und Mails entwerfen, Zahlen und Texte aus den Dateien
  prüfen, die Sie VYVY geben. Es nutzt das Datum und die Zeitzone Ihres Rechners.
  Kalender, Aufgaben, Postfach und Dokumentablage sind nicht verbunden. Fragen danach beantwortet VYVY mit „noch nicht
  mit VYVY verbunden“ und erfindet keine Termine, E-Mails, Kunden oder Dokumente.

BEKANNTE GRENZEN
  Auf Windows ist dieses Profil noch nicht gemessen. Der Speicherschutz läuft über ein Windows-Job-Objekt.
  Die Oberfläche ist ein Fenster mit Zeileneingabe. Die unabhängige Abnahme steht aus.
"""


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def bauen(a: argparse.Namespace) -> dict:
    embed = Path(a.embed)
    if sha256(embed) != a.embed_sha256:
        raise SystemExit("Die eingebettete Python-Umgebung hat nicht die vorgegebene Prüfsumme")
    out = Path(a.out)
    wurzel = out / NAME
    if wurzel.exists():
        raise SystemExit(f"{wurzel} existiert schon")
    py = wurzel / "python"
    py.mkdir(parents=True)
    with zipfile.ZipFile(embed) as z:
        z.extractall(py)
    pth = next(py.glob("python*._pth"), None)
    if pth is None:
        raise SystemExit("Keine ._pth-Datei in der eingebetteten Python-Umgebung")
    stamm = pth.name.split("._pth")[0]
    pth.write_text(f"{stamm}.zip\n.\n..\\app\n..\\site-packages\n", encoding="utf-8")
    shutil.copytree(a.site_packages, wurzel / "site-packages", ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "tests"))
    app = wurzel / "app"
    for ordner in ("vyvy_core", "core"):
        shutil.copytree(ROOT / ordner, app / ordner, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (wurzel / "llama").mkdir()
    server = wurzel / "llama" / "llama-server.exe"
    shutil.copy2(a.server, server)
    (wurzel / "Vyvy starten.bat").write_bytes(STARTDATEI.encode("ascii"))
    (wurzel / "Vyvy messen.bat").write_bytes(MESSDATEI.encode("ascii"))
    (wurzel / "LIES MICH.txt").write_text(LIES_MICH.replace("{version}", BETA_VERSION).replace("\n", "\r\n"), encoding="utf-8-sig")
    info = {
        "name": "VYVY Entwicklungsversion (persönliche Beta)",
        "version": BETA_VERSION,
        "freigegeben": False,
        "profil": "edge-4gb/main/gemma-4-e2b-q40-ple-q3",
        "laufzeit_commit": a.commit,
        "server_sha256": sha256(server),
        "python_embed": {"datei": embed.name, "sha256": a.embed_sha256},
        "quelle": a.source_commit,
    }
    (wurzel / "bundle.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    archiv = out / f"{NAME}-{BETA_VERSION}-Windows.zip"
    with zipfile.ZipFile(archiv, "w", zipfile.ZIP_DEFLATED) as z:
        for datei in sorted(wurzel.rglob("*")):
            if datei.is_file():
                z.write(datei, Path(NAME) / datei.relative_to(wurzel))
    info["zip"], info["zip_sha256"], info["zip_bytes"] = archiv.name, sha256(archiv), archiv.stat().st_size
    return info


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--embed", required=True)
    ap.add_argument("--embed-sha256", required=True)
    ap.add_argument("--site-packages", required=True)
    ap.add_argument("--server", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--source-commit", default="")
    ap.add_argument("--out", required=True)
    print(json.dumps(bauen(ap.parse_args()), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
