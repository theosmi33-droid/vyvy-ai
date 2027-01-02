#!/usr/bin/env python3
"""Startbares Windows-Testpaket: Anwendung, Python (einbettbare Fassung), Python-Pakete, llama-server, Texterkennung und Lizenztexte aus festgelegten Ständen, mit Prüfsumme je Datei. Kein Installationsprogramm, keine Freigabe.

    python tools/paket_windows.py bauen --aus PAKET --tesseract ORDNER --lxml BAU-ORDNER --llama-quelle ORDNER --llama-bau ORDNER --rezept DATEI
    python tools/paket_windows.py pruefen --paket PAKET          läuft mit dem Python des Pakets
    python tools/paket_windows.py vergleich A/MANIFEST.json B/MANIFEST.json

Das Sprachmodell gehört nicht zum Paket: „Vyvy starten.cmd“ lädt es beim ersten Start mit Prüfsumme (vyvy_core/paketstart.py). Läuft im Arbeitsablauf paket-windows.yml.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "tools"))
from lizenztexte import LAUFZEIT  # noqa: E402
SPERRLISTE = ROOT / "core" / "paket_windows.lock"
ANWENDUNG = ("vyvy_core", "core", "vsae", "LICENSE", "NOTICE", "requirements.txt")
PLATTFORM = ["--only-binary=:all:", "--platform", "win_amd64", "--python-version", "3.14", "--implementation", "cp"]
NICHT_IM_PAKET = ("llama-cpp-python", "huggingface_hub")


def summe(datei: Path) -> str:
    return hashlib.sha256(datei.read_bytes()).hexdigest()


def pip(*args: str) -> None:
    subprocess.run([sys.executable, "-m", "pip", *args], check=True)


def pins() -> list[str]:
    zeilen = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    return [z.strip() for z in zeilen if "==" in z and z.split("==")[0].strip() not in NICHT_IM_PAKET]


def visual_studio(*frage: str) -> str:
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    return subprocess.run([str(vswhere), "-latest", "-products", "*", *frage], capture_output=True, text=True, check=True).stdout.strip().splitlines()[0]


def redist_ordner(vs: Path) -> list[Path]:
    """Die Ordner der weitergabefähigen Laufzeit in der neuesten Fassung dieser Visual-Studio-Installation."""
    fassungen = [p for p in (vs / "VC" / "Redist" / "MSVC").glob("[0-9]*") if (p / "x64").is_dir()]
    if not fassungen:
        raise SystemExit(f"Keine weitergabefähige Microsoft-Laufzeit unter {vs}")
    neueste = max(fassungen, key=lambda p: tuple(int(x) for x in p.name.split(".")))
    return sorted((neueste / "x64").glob("Microsoft.VC*.CRT")) + sorted((neueste / "x64").glob("Microsoft.VC*.OpenMP"))


def abhaengigkeiten(datei: Path, dumpbin: str) -> list[str]:
    ausgabe = subprocess.run([dumpbin, "/nologo", "/dependents", str(datei)], capture_output=True, text=True, errors="replace", check=True).stdout
    return [z.strip() for z in ausgabe.splitlines() if re.fullmatch(r"\s+\S+\.dll\s*", z, re.I)]


def laufzeit_beilegen(programm: Path, ordner: list[Path], abhaengig) -> list[str]:
    """Was das Programm von der Microsoft-Laufzeit braucht, unverändert aus VC\\Redist daneben legen (nie aus System32, nie aus dem Repository)."""
    vorrat = {p.name.lower(): p for o in ordner for p in o.glob("*.dll")}
    offen, dabei = [programm], {}
    while offen:
        for name in abhaengig(offen.pop()):
            klein = name.lower()
            if klein in dabei or not LAUFZEIT.match(klein):
                continue
            if klein not in vorrat:
                raise SystemExit(f"{name} gehört zur Microsoft-Laufzeit, liegt aber nicht in VC\\Redist")
            ziel = programm.parent / vorrat[klein].name
            shutil.copyfile(vorrat[klein], ziel)
            if summe(ziel) != summe(vorrat[klein]):
                raise SystemExit(f"{name} ist nicht unverändert angekommen")
            dabei[klein] = ziel
            offen.append(ziel)
    if not dabei:
        raise SystemExit("tesseract.exe verlangt keine Microsoft-Laufzeit als Datei: Bauart (Triplet) prüfen")
    return sorted(p.name for p in dabei.values())


def rad_name(rad: Path) -> tuple[str, str]:
    name, version = rad.name.split("-")[:2]
    return re.sub(r"[-_.]+", "-", name).lower(), version


def raeder_holen(ziel: Path) -> None:
    """Aus der Sperrliste mit Prüfsummen; fehlt sie, wird sie hier erzeugt (und muss dann eingecheckt werden)."""
    if SPERRLISTE.is_file():
        pip("download", "-q", "--no-deps", "--require-hashes", *PLATTFORM, "-d", str(ziel), "-r", str(SPERRLISTE))
        return
    print("Keine Sperrliste: die indirekten Pakete werden neu aufgelöst.", flush=True)
    liste = ziel.parent / "pins.txt"
    liste.write_text("\n".join(pins()) + "\n", encoding="utf-8")
    pip("download", "-q", *PLATTFORM, "-d", str(ziel), "-r", str(liste))
    zeilen = [f"{n}=={v} --hash=sha256:{summe(r)}" for r in sorted(ziel.glob("*.whl")) for n, v in [rad_name(r)] if n != "lxml"]
    SPERRLISTE.write_text("# Pakete des Windows-Pakets mit Prüfsumme; lxml fehlt, es wird selbst gebaut (tools/lxml_eigenbau.py)\n" + "\n".join(zeilen) + "\n", encoding="utf-8")


def python_beilegen(ordner: Path, angaben: dict, holer=None) -> None:
    """Die amtliche einbettbare Fassung mit fester Prüfsumme. Die ._pth-Datei bestimmt allein, wo sie sucht: keine Pakete und keine Umgebungsvariablen des Rechners."""
    daten = (holer or (lambda url: urllib.request.urlopen(url, timeout=300).read()))(angaben["url"])
    if hashlib.sha256(daten).hexdigest() != angaben["sha256"]:
        raise SystemExit(f"Python: Prüfsumme {hashlib.sha256(daten).hexdigest()} statt {angaben['sha256']}")
    ordner.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(daten)) as archiv:
        archiv.extractall(ordner)
    kurz = "python" + "".join(angaben["version"].split(".")[:2])
    (ordner / f"{kurz}._pth").write_bytes(f"{kurz}.zip\r\n.\r\n..\\pakete\r\n..\\anwendung\r\n".encode("ascii"))


def laufzeit_ergaenzen(dateien: list[Path], ziel: Path, ordner: list[Path], abhaengig) -> list[str]:
    """Fehlt einem Programm oder einer Bibliothek eine Datei der Microsoft-Laufzeit, kommt sie unverändert aus VC\\Redist in `ziel` (neben das Programm, das startet).
    Umbenannte Kopien, die ein Python-Paket selbst mitbringt, bleiben, wo sie sind."""
    vorrat = {p.name.lower(): p for o in ordner for p in o.glob("*.dll")}
    mitgebracht = {p.name.lower() for d in dateien for p in d.parent.parent.rglob("*.dll") if re.search(r"-[0-9a-f]{8,}\.dll$", p.name, re.I)}
    da = lambda o: {p.name.lower() for p in o.glob("*") if p.is_file()}  # noqa: E731 - Windows unterscheidet Groß und Klein nicht, die Prüfung auch anderswo nicht
    offen, dabei = list(dateien), []
    while offen:
        datei = offen.pop()
        for name in abhaengig(datei):
            klein = name.lower()
            if not LAUFZEIT.match(klein) or klein in mitgebracht or klein in da(datei.parent) or klein in da(ziel):
                continue
            if klein not in vorrat:
                raise SystemExit(f"{datei.name} braucht {name}; die Datei liegt nicht in VC\\Redist")
            neu = ziel / vorrat[klein].name
            shutil.copyfile(vorrat[klein], neu)
            if summe(neu) != summe(vorrat[klein]):
                raise SystemExit(f"{name} ist nicht unverändert angekommen")
            dabei.append(neu.name)
            offen.append(neu)
    return sorted(dabei)


STARTEN = """@echo off
chcp 65001 >nul
"%~dp0python\\python.exe" -X utf8 -m vyvy_core.paketstart %*
if errorlevel 1 pause
"""
MESSEN = """@echo off
chcp 65001 >nul
"%~dp0python\\python.exe" -X utf8 -m vyvy_core.paketstart --messen %*
pause
"""
LIESMICH = """Vyvy – Testpaket für Windows (64 Bit, ab Windows 10 Version 1903, 8 GB Arbeitsspeicher)

1. Installiert: „Vyvy“ im Startmenü öffnen. Beim ersten Mal führt eine Seite im Browser durch die Einrichtung: Sprachmodell (rund 2,7 GB) und Ordnersuche (rund 195 MB) herunterladen oder von einem USB-Stick einlesen.
   Jede Datei wird mit einer Prüfsumme kontrolliert. Beendet wird Vyvy auf der Seite unten unter „Einstellungen“.
2. Als ZIP erhalten: den ganzen Ordner auf die Festplatte entpacken und „Vyvy starten.cmd“ doppelt anklicken. Dieser Weg fragt im Fenster; das Fenster offen lassen, schließen beendet Vyvy.

Außer dem Abruf der Modelle, dem Sie vorher zustimmen, geht nichts ins Netz. Modell, Sitzungen und Protokolle liegen unter %LOCALAPPDATA%\\Vyvy\\Daten, getrennt vom Programm.

Messen (nur zum Testen): Vyvy schließen, Browser und Virenschutz laufen lassen, „Vyvy messen.cmd“ doppelt anklicken. 40 Fragen an erfundene Unterlagen,
dann dieselben Unterlagen über die Ordnersuche (ihr Modell wird nach Rückfrage geladen). Bericht unter %LOCALAPPDATA%\\Vyvy\\Daten\\messung. Eigene Dateien werden nicht gelesen.

Ordnersuche (freiwillig): Beim ersten Start fragt Vyvy, ob dafür IBMs Modell geladen werden darf (rund 195 MB, mit Prüfsumme; es wird auf diesem Rechner zusammengesetzt).
Den Ordner verknüpfen Sie danach auf der Seite unter „Arbeitsordner“, dort auch einen anderen. Gelesen wird darin nur, was Sie dort freigeben.

Dies ist eine Testfassung, keine Freigabe. Die Lizenztexte stehen im Ordner „lizenzen“.
"""


def _im_zeichen(x: float, y: float) -> tuple[int, int, int, int]:
    """Farbe an einem Punkt des Zeichens (Raster 256 × 256): weißes V auf der Markenfarbe, Ecken rund."""
    dx, dy = max(40 - x, 0, x - 216), max(40 - y, 0, y - 216)
    if not (8 <= x <= 248 and 8 <= y <= 248) or dx * dx + dy * dy > 32 * 32:
        return (0, 0, 0, 0)
    v, innen = ((58, 64), (100, 64), (128, 156), (156, 64), (198, 64), (148, 196), (108, 196)), False
    for (x1, y1), (x2, y2) in zip(v, v[1:] + v[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            innen = not innen
    return (255, 255, 255, 255) if innen else (15, 76, 92, 255)


def _bildpunkte(n: int) -> list[list[tuple[int, int, int, int]]]:
    """n × n Punkte in RGBA, je Punkt aus 4 × 4 Proben gemittelt."""
    zeilen = []
    for j in range(n):
        zeile = []
        for i in range(n):
            proben = [_im_zeichen((i + (a + 0.5) / 4) * 256 / n, (j + (b + 0.5) / 4) * 256 / n) for a in range(4) for b in range(4)]
            deckung = sum(p[3] for p in proben)
            zeile.append((*(round(sum(p[k] * p[3] for p in proben) / deckung) if deckung else 0 for k in range(3)), round(deckung / 16)))
        zeilen.append(zeile)
    return zeilen


def _png(punkte) -> bytes:
    def teil(art: bytes, daten: bytes) -> bytes:
        return struct.pack(">I", len(daten)) + art + daten + struct.pack(">I", zlib.crc32(art + daten))

    n = len(punkte)
    roh = b"".join(b"\x00" + bytes(w for p in z for w in p) for z in punkte)
    return b"\x89PNG\r\n\x1a\n" + teil(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0)) + teil(b"IDAT", zlib.compress(roh, 9)) + teil(b"IEND", b"")


def _dib(punkte) -> bytes:
    n = len(punkte)
    farben = b"".join(bytes((p[2], p[1], p[0], p[3])) for z in reversed(punkte) for p in z)
    return struct.pack("<IiiHHIIiiII", 40, n, 2 * n, 1, 32, 0, len(farben), 0, 0, 0, 0) + farben + bytes((n + 31) // 32 * 4 * n)


def symbol(ziel: Path) -> None:
    """Das Zeichen im Startmenü, hier gezeichnet (keine fremde Vorlage, keine Bibliothek: Der Bau-Rechner hat keine Bildbibliothek)."""
    bilder = [(n, (_png if n == 256 else _dib)(_bildpunkte(n))) for n in (16, 24, 32, 48, 64, 256)]
    ort, verzeichnis = 6 + 16 * len(bilder), b""
    for n, daten in bilder:
        verzeichnis += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(daten), ort)
        ort += len(daten)
    ziel.write_bytes(struct.pack("<HHH", 0, 1, len(bilder)) + verzeichnis + b"".join(d for _, d in bilder))


def startdateien(aus: Path) -> None:
    (aus / "Vyvy starten.cmd").write_bytes(STARTEN.replace("\n", "\r\n").encode("ascii"))
    (aus / "Vyvy messen.cmd").write_bytes(MESSEN.replace("\n", "\r\n").encode("ascii"))
    (aus / "LIESMICH.txt").write_bytes(b"\xef\xbb\xbf" + LIESMICH.replace("\n", "\r\n").encode("utf-8"))


def bauen(aus: Path, tesseract: Path, lxml: Path, llama: Path, llama_bau: Path, rezept: Path) -> None:
    if aus.exists():
        shutil.rmtree(aus)
    aus.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as zwischen:
        raeder = Path(zwischen) / "raeder"
        raeder.mkdir()
        raeder_holen(raeder)
        eigen = sorted((lxml / "rad").glob("lxml-*.whl"))
        if len(eigen) != 1:
            raise SystemExit(f"Genau ein selbst gebautes lxml-Rad erwartet in {lxml / 'rad'}, gefunden {len(eigen)}")
        for rad in raeder.glob("lxml-*.whl"):
            rad.unlink()
        shutil.copy2(eigen[0], raeder / eigen[0].name)
        pakete = aus / "pakete"
        pip("install", "-q", "--no-deps", "--no-compile", "--no-index", "--target", str(pakete), *[str(r) for r in sorted(raeder.glob("*.whl"))])
    shutil.rmtree(pakete / "bin", ignore_errors=True)  # Startdateien mit dem Pfad des Baurechners
    for spur in [*pakete.glob("*.dist-info/direct_url.json"), *pakete.glob("lxml/**/*.map")]:  # Pfad des Baurechners; Zuordnung des Binders
        spur.unlink()
    for verzeichnis in pakete.glob("*.dist-info/RECORD"):  # nennt sonst Entferntes samt Prüfsumme, die je Bau anders ist
        zeilen = verzeichnis.read_bytes().splitlines(keepends=True)
        verzeichnis.write_bytes(b"".join(z for z in zeilen if (pakete / z.split(b",")[0].decode("utf-8").strip('"')).is_file()))
    # nur Bitstream Vera: die übrigen Schriften von reportlab, darunter eine unter GPL, kommen nicht ins Paket
    import schriften_beschneiden

    schriften_beschneiden.beschneide(pakete / "reportlab" / "fonts")
    dateien = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", *ANWENDUNG], capture_output=True, check=True).stdout.decode("utf-8").split("\0")
    for name in filter(None, dateien):
        (aus / "anwendung" / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, aus / "anwendung" / name)
    shutil.copy2(rezept, aus / "anwendung" / "core" / "ordner_einbetter.rezept")  # Kopf und Herkunft je Gewicht, keine Gewichte (tools/live/ordner_einbetter.py rezept)
    erkennung = aus / "texterkennung"
    shutil.copytree(tesseract / "tessdata", erkennung / "tessdata")
    shutil.copy2(tesseract / "tesseract.exe", erkennung / "tesseract.exe")
    dumpbin = visual_studio("-find", r"VC\Tools\MSVC\**\bin\Hostx64\x64\dumpbin.exe")
    ordner = redist_ordner(Path(visual_studio("-property", "installationPath")))
    dabei = laufzeit_beilegen(erkennung / "tesseract.exe", ordner, lambda datei: abhaengigkeiten(datei, dumpbin))
    print("Microsoft-Laufzeit neben tesseract.exe:", ", ".join(dabei), "aus", ordner[0].parents[1].name, flush=True)
    umfang = json.loads((ROOT / "core" / "lieferumfang.json").read_text(encoding="utf-8"))
    python_beilegen(aus / "python", umfang["python_windows"])
    server = aus / "llama"
    server.mkdir()
    for datei in [llama_bau / "llama-server.exe", *sorted(llama_bau.glob("*.dll"))]:
        shutil.copy2(datei, server / datei.name)
    if not list(server.glob("ggml-cpu-*.dll")):
        raise SystemExit("llama.cpp: die Fassungen für verschiedene Prozessoren (ggml-cpu-*.dll) fehlen im Bau")
    abhaengig = lambda datei: abhaengigkeiten(datei, dumpbin)  # noqa: E731
    for ziel, dateien_ in ((server, [p for p in server.iterdir() if p.suffix.lower() in (".exe", ".dll")]),
                           (aus / "python", [p for o in (aus / "python", pakete) for p in o.rglob("*") if p.suffix.lower() in (".exe", ".dll", ".pyd")])):
        print(f"Microsoft-Laufzeit ergänzt in {ziel.name}:", ", ".join(laufzeit_ergaenzen(dateien_, ziel, ordner, abhaengig)) or "nichts", flush=True)
    startdateien(aus)
    if not (aus / "python" / "pythonw.exe").is_file():
        raise SystemExit("Im Python des Pakets fehlt pythonw.exe: Ohne sie öffnet der Start ein schwarzes Fenster.")
    symbol(aus / "vyvy.ico")
    umgebung = {**os.environ, "PYTHONPATH": str(pakete), "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    befehl = [sys.executable, "-S", str(ROOT / "tools" / "lizenztexte.py"), "--ziel", str(aus / "lizenzen"), "--rust", "--vcpkg", str(tesseract / "installed"), "--paket", str(aus),
              "--llama-quelle", str(llama), "--python", str(aus / "python"), "--eigenbau", str(lxml)]
    subprocess.run(befehl, check=True, env=umgebung)
    shutil.copy2(SPERRLISTE, aus / "sperrliste.lock")
    manifest = {p.relative_to(aus).as_posix(): {"bytes": p.stat().st_size, "sha256": summe(p)} for p in sorted(aus.rglob("*")) if p.is_file()}
    (aus / "MANIFEST.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print(f"{len(manifest)} Dateien, {sum(x['bytes'] for x in manifest.values()) / 1e6:.1f} MB")


ZEILEN = ("Gebäudereinigung Müller GmbH", "Schloßstraße 12, 80331 München", "Rechnung Nr. 2026-117", "Unterhaltsreinigung für die Büroräume", "Gesamtbetrag 1.190,00 EUR", "Fällig bis 15.01.2027")


def pruefen(paket: Path) -> None:
    """Die Prüfung läuft in einem eigenen Prozess mit `python -S`: was nicht im Paket liegt, ist nicht da."""
    paket = paket.resolve()
    manifest = json.loads((paket / "MANIFEST.json").read_text(encoding="utf-8"))
    falsch = [n for n, x in manifest.items() if not (paket / n).is_file() or summe(paket / n) != x["sha256"]]
    if falsch:
        raise SystemExit(f"Dateien passen nicht zum Manifest: {falsch[:5]}")
    umgebung = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE", "COMSPEC", "LOCALAPPDATA")}
    system = [os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32")] if sys.platform == "win32" else ["/usr/bin", "/bin"]
    umgebung.update(PATH=os.pathsep.join([str(paket / "texterkennung"), *system]), TESSDATA_PREFIX=str(paket / "texterkennung" / "tessdata"),
                    PYTHONPATH=os.pathsep.join([str(paket / "pakete"), str(paket / "anwendung")]), PYTHONDONTWRITEBYTECODE="1")
    eigen = paket / "python" / "python.exe"  # unter Windows prüft das Python des Pakets; anderswo der Interpreter ohne seine Pakete
    python = [str(eigen), "-X", "utf8", "-B"] if sys.platform == "win32" else [sys.executable, "-S"]
    subprocess.run([*python, str(Path(__file__).resolve()), "rauch", "--paket", str(paket)], check=True, env=umgebung, cwd=paket)


def rauch(paket: Path) -> None:
    from lxml import etree
    from PIL import Image, ImageDraw, ImageFont

    import pytesseract
    from vyvy_core import buerodatei
    from vyvy_core import dienst, einbetter_bau, paketmessung, paketstart  # noqa: F401 - Dienst, Start und Messung müssen sich laden lassen

    for datei in (Path(etree.__file__), Path(dienst.__file__)):
        if paket not in datei.resolve().parents:
            raise SystemExit(f"Nicht aus dem Paket geladen: {datei}")
    print("Sprachmodell laut Paket:", paketstart.modellangaben()["datei"])
    plan, _ = einbetter_bau.lies_rezept(paketstart.rezeptdatei().read_bytes())
    if plan["sha256"] != paketstart.einbetter_angaben()["sha256"]:
        raise SystemExit("Das Rezept der Ordnersuche gehört nicht zur festgelegten Datei.")
    print("Rezept der Ordnersuche:", len(plan["gewichte"]), "Gewichte")
    if sys.platform == "win32":
        subprocess.run([str(paket / "llama" / "llama-server.exe"), "--version"], check=True)

    programm = Path(shutil.which("tesseract") or "")
    if paket not in programm.resolve().parents:
        raise SystemExit(f"tesseract kommt nicht aus dem Paket: {programm}")
    print("tesseract", pytesseract.get_tesseract_version(), "Sprachen:", pytesseract.get_languages(config=""))
    print("lxml", etree.__version__, "Merkmale:", sorted(etree.LIBXML_FEATURES))
    schrift = ImageFont.truetype(str(paket / "pakete" / "reportlab" / "fonts" / "Vera.ttf"), 40)
    bild = Image.new("L", (1654, 2339), 255)
    zeichnen = ImageDraw.Draw(bild)
    for i, zeile in enumerate(ZEILEN):
        zeichnen.text((160, 200 + 90 * i), zeile, font=schrift, fill=0)
    with tempfile.TemporaryDirectory() as ordner:
        pdf = Path(ordner) / "scan.pdf"
        bild.save(pdf, "PDF", resolution=200)
        ergebnis = buerodatei.lies_pdf(pdf)
    text = ergebnis["seiten"][0]
    print("Erkannt:", text, "Hinweise:", ergebnis["hinweise"], sep="\n")
    fehlt = [z for z in ZEILEN if " ".join(z.split()) not in " ".join(text.split())]
    if ergebnis["ocr_seiten"] != [1] or fehlt:
        raise SystemExit(f"Rauchtest der Texterkennung nicht bestanden, nicht wörtlich erkannt: {fehlt}")
    print(f"Rauchtest bestanden: alle {len(ZEILEN)} Zeilen wörtlich erkannt, mit Umlauten und ß.")


def vergleich(a: Path, b: Path) -> None:
    x, y = (json.loads(p.read_text(encoding="utf-8")) for p in (a, b))
    anders = sorted(n for n in x.keys() | y.keys() if x.get(n, {}).get("sha256") != y.get(n, {}).get("sha256"))
    print(f"{len(x)} und {len(y)} Dateien, {len(anders)} verschieden")
    for n in anders:
        print("  verschieden:", n)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    u = p.add_subparsers(dest="was", required=True)
    b = u.add_parser("bauen")
    b.add_argument("--aus", type=Path, required=True)
    b.add_argument("--tesseract", type=Path, required=True)
    b.add_argument("--lxml", type=Path, required=True)
    b.add_argument("--llama-quelle", type=Path, required=True)
    b.add_argument("--llama-bau", type=Path, required=True)
    b.add_argument("--rezept", type=Path, required=True)
    for name in ("pruefen", "rauch"):
        u.add_parser(name).add_argument("--paket", type=Path, required=True)
    v = u.add_parser("vergleich")
    v.add_argument("a", type=Path)
    v.add_argument("b", type=Path)
    a = p.parse_args(argv)
    if a.was == "bauen":
        bauen(a.aus.resolve(), a.tesseract.resolve(), a.lxml.resolve(), a.llama_quelle.resolve(), a.llama_bau.resolve(), a.rezept.resolve())
    elif a.was == "pruefen":
        pruefen(a.paket)
    elif a.was == "rauch":
        rauch(a.paket.resolve())
    else:
        vergleich(a.a, a.b)


if __name__ == "__main__":
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(encoding="utf-8", errors="replace")
    main()
