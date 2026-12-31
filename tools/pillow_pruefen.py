#!/usr/bin/env python3
"""Was steckt in dem installierten Pillow-Rad wirklich drin, und ist etwas davon unter GPL oder LGPL? Die Lizenzdatei des Pakets nennt beide; geprüft werden die Dateien selbst.

    python tools/pillow_pruefen.py --aus BERICHT.json

Geprüft wird: jede mitgelieferte Binärdatei (Name, Größe, eingebundene Bibliotheken, Symbole, soweit lesbar), ob libimagequant (GPL) eingebaut ist, ob FriBiDi (LGPL) mitgeliefert oder nur zur Laufzeit
gesucht wird, ob Werkzeugcode von XZ Utils (getopt_long, LGPL) enthalten ist, und ob in einer Datei ein GPL- oder LGPL-Hinweis steht. Rückgabe 1, wenn etwas davon mitgeliefert wird.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from importlib import metadata
from pathlib import Path

HINWEIS = re.compile(rb"GNU (?:Lesser |Library )?General Public|\b[AL]?GPL(?:v[23])?[-+ ]")
NAMEN_VERBOTEN = re.compile(r"(?i)imagequant|fribidi|libiconv|libintl|readline|x264|x265")
SYMBOLE = {"libimagequant": r"^_?liq_", "FriBiDi": r"^_?fribidi_(log2vis|get_bidi_types|shape)", "getopt_long": r"^_?getopt_long"}


def werkzeug(name: str) -> str | None:
    if name == "dumpbin" and sys.platform == "win32":
        treffer = sorted(Path(r"C:\Program Files\Microsoft Visual Studio").glob("*/*/VC/Tools/MSVC/*/bin/Hostx64/x64/dumpbin.exe"))
        return str(treffer[-1]) if treffer else None
    return shutil.which(name)


def ausgabe(befehl: list[str]) -> str:
    return subprocess.run(befehl, capture_output=True, text=True, errors="replace", check=False).stdout


def abhaengigkeiten(datei: Path) -> list[str]:
    if sys.platform == "win32":
        return re.findall(r"(?m)^\s+(\S+\.dll)\s*$", ausgabe([werkzeug("dumpbin"), "/nologo", "/dependents", str(datei)]))
    if sys.platform == "darwin":
        return [z.split(" (")[0].strip() for z in ausgabe(["otool", "-L", str(datei)]).splitlines()[1:]]
    return re.findall(r"\(NEEDED\)\s+Shared library: \[([^\]]+)\]", ausgabe(["readelf", "-d", str(datei)]))


def definierte_symbole(datei: Path) -> list[str] | None:
    """Die in der Datei selbst definierten Funktionen; unter Windows bleiben ohne Programmdatenbank nur die ausgeführten (Exporte)."""
    if sys.platform == "win32":
        return re.findall(r"(?m)^\s+\d+\s+[0-9A-F]+\s+[0-9A-F]{8}\s+(\S+)", ausgabe([werkzeug("dumpbin"), "/nologo", "/exports", str(datei)]))
    zeilen = ausgabe(["nm", "-U", str(datei)] if sys.platform == "darwin" else ["nm", "--defined-only", str(datei)])
    zeilen += ausgabe(["nm", "-gU", str(datei)] if sys.platform == "darwin" else ["nm", "-D", "--defined-only", str(datei)])
    return sorted({z.split()[-1] for z in zeilen.splitlines() if len(z.split()) >= 3 and z.split()[-2] in "tTwW"})


def pruefe() -> dict:
    from PIL import features

    dist = metadata.distribution("pillow")
    binaer, befunde = [], []
    for eintrag in sorted(dist.files or [], key=str):
        pfad, datei = str(eintrag).replace("\\", "/"), Path(dist.locate_file(eintrag))
        if not datei.is_file() or not (re.search(r"\.(so|pyd|dll|dylib)$", pfad) or ".so." in pfad):
            continue
        daten = datei.read_bytes()
        symbole = definierte_symbole(datei) or []
        gefunden = {name: [s for s in symbole if re.search(m, s)][:5] for name, m in SYMBOLE.items()}
        hinweise = sorted({daten[max(0, t.start() - 60):t.end() + 60].decode("latin-1").replace("\0", " ").strip() for t in HINWEIS.finditer(daten)})[:5]
        binaer.append({"datei": pfad, "bytes": len(daten), "abhaengigkeiten": abhaengigkeiten(datei), "symbole_geprueft": len(symbole), "treffer": {k: v for k, v in gefunden.items() if v}, "lizenzhinweise": hinweise})
        if NAMEN_VERBOTEN.search(Path(pfad).name):
            befunde.append(f"{pfad}: Bibliothek mit geschütztem Namen mitgeliefert")
        befunde += [f"{pfad}: Symbole von {k} enthalten ({', '.join(v)})" for k, v in gefunden.items() if v]
        befunde += [f"{pfad}: Lizenzhinweis in der Datei: {h}" for h in hinweise]
    merkmale = {n: features.check(n) for n in ("libimagequant", "raqm", "fribidi", "harfbuzz", "freetype2", "littlecms2", "webp", "jpg", "zlib", "libtiff", "jpg_2000", "xcb", "avif") if n in features.modules or n in features.features or n in features.codecs}
    if merkmale.get("libimagequant"):
        befunde.append("Pillow meldet libimagequant (GPL) als eingebaut")
    return {"plattform": sys.platform, "pillow": dist.version, "merkmale": merkmale, "versionen": {n: features.version(n) for n, da in merkmale.items() if da},
            "binaerdateien": binaer, "dateien_gesamt": len(dist.files or []), "befunde": befunde}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--aus", type=Path, required=True)
    a = p.parse_args(argv)
    bericht = pruefe()
    a.aus.parent.mkdir(parents=True, exist_ok=True)
    a.aus.write_text(json.dumps(bericht, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("pillow", bericht["pillow"], "Merkmale:", bericht["merkmale"])
    print(len(bericht["binaerdateien"]), "Binärdateien:", ", ".join(Path(b["datei"]).name for b in bericht["binaerdateien"]))
    for b in bericht["befunde"]:
        print("BEFUND:", b)
    return 1 if bericht["befunde"] else 0


if __name__ == "__main__":
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
