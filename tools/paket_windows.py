#!/usr/bin/env python3
"""Erster Bau eines Windows-Pakets zum Prüfen: Anwendung, Python-Pakete, Texterkennung und Lizenztexte aus festgelegten Ständen, mit Prüfsumme je Datei. Kein Installationsprogramm, keine Freigabe.

    python tools/paket_windows.py bauen --aus PAKET --tesseract ORDNER --lxml RAD-ORDNER [--llama-quelle ORDNER]
    python tools/paket_windows.py pruefen --paket PAKET          läuft mit `python -S`: nur die Bibliotheken des Pakets und die des Interpreters
    python tools/paket_windows.py vergleich A/MANIFEST.json B/MANIFEST.json

Python selbst (einbettbare Fassung), Sprachmodell und llama-server gehören noch nicht zum Paket. Läuft im Arbeitsablauf paket-windows.yml.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPERRLISTE = ROOT / "core" / "paket_windows.lock"
ANWENDUNG = ("vyvy_core", "core", "vsae", "LICENSE", "NOTICE", "requirements.txt")
PLATTFORM = ["--only-binary=:all:", "--platform", "win_amd64", "--python-version", "3.12", "--implementation", "cp"]
NICHT_IM_PAKET = ("llama-cpp-python", "huggingface_hub")


def summe(datei: Path) -> str:
    return hashlib.sha256(datei.read_bytes()).hexdigest()


def pip(*args: str) -> None:
    subprocess.run([sys.executable, "-m", "pip", *args], check=True)


def pins() -> list[str]:
    zeilen = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    return [z.strip() for z in zeilen if "==" in z and z.split("==")[0].strip() not in NICHT_IM_PAKET]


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


def bauen(aus: Path, tesseract: Path, lxml: Path, llama: Path | None) -> None:
    if aus.exists():
        shutil.rmtree(aus)
    aus.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as zwischen:
        raeder = Path(zwischen) / "raeder"
        raeder.mkdir()
        raeder_holen(raeder)
        eigen = sorted(lxml.glob("lxml-*.whl"))
        if len(eigen) != 1:
            raise SystemExit(f"Genau ein selbst gebautes lxml-Rad erwartet in {lxml}, gefunden {len(eigen)}")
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
    sys.path.insert(0, str(ROOT / "tools"))
    import schriften_beschneiden

    schriften_beschneiden.beschneide(pakete / "reportlab" / "fonts")
    dateien = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", *ANWENDUNG], capture_output=True, check=True).stdout.decode("utf-8").split("\0")
    for name in filter(None, dateien):
        (aus / "anwendung" / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, aus / "anwendung" / name)
    erkennung = aus / "texterkennung"
    shutil.copytree(tesseract / "tessdata", erkennung / "tessdata")
    shutil.copy2(tesseract / "tesseract.exe", erkennung / "tesseract.exe")
    umgebung = {**os.environ, "PYTHONPATH": str(pakete), "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    befehl = [sys.executable, "-S", str(ROOT / "tools" / "lizenztexte.py"), "--ziel", str(aus / "lizenzen"), "--rust", "--vcpkg", str(tesseract / "installed")]
    subprocess.run([*befehl, *(["--llama-quelle", str(llama)] if llama else [])], check=True, env=umgebung)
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
    umgebung = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE", "COMSPEC")}
    system = [os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32")] if sys.platform == "win32" else ["/usr/bin", "/bin"]
    umgebung.update(PATH=os.pathsep.join([str(paket / "texterkennung"), *system]), TESSDATA_PREFIX=str(paket / "texterkennung" / "tessdata"),
                    PYTHONPATH=os.pathsep.join([str(paket / "pakete"), str(paket / "anwendung")]), PYTHONDONTWRITEBYTECODE="1")
    subprocess.run([sys.executable, "-S", str(Path(__file__).resolve()), "rauch", "--paket", str(paket)], check=True, env=umgebung, cwd=paket)


def rauch(paket: Path) -> None:
    from lxml import etree
    from PIL import Image, ImageDraw, ImageFont

    import pytesseract
    from vyvy_core import buerodatei
    from vyvy_core import dienst  # noqa: F401 - der Dienst muss sich laden lassen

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
    b.add_argument("--llama-quelle", type=Path)
    for name in ("pruefen", "rauch"):
        u.add_parser(name).add_argument("--paket", type=Path, required=True)
    v = u.add_parser("vergleich")
    v.add_argument("a", type=Path)
    v.add_argument("b", type=Path)
    a = p.parse_args(argv)
    if a.was == "bauen":
        bauen(a.aus.resolve(), a.tesseract.resolve(), a.lxml.resolve(), a.llama_quelle.resolve() if a.llama_quelle else None)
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
