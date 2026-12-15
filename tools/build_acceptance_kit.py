#!/usr/bin/env python3
"""Assembles the acceptance kit for ONE system: the two programs of the profile's runtime (llama-server, llama-bench) built at its pinned commit, the product code that tools/office_acceptance.py needs, a plain
German instruction and a launcher. Contains NO model file (the file comes from the owner's private archive) and no credentials.

    python tools/build_acceptance_kit.py --bin build/bin --system windows-x64 --out vyvy-abnahmepaket-windows-x64.zip

The kit is a zip with a fixed layout; its content is listed with SHA-256 in SHA256SUMS.txt inside the zip.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODE_DIRS = ("vyvy_core", "tools", "core")
PROGRAMS = ("llama-server", "llama-bench")

README = """Vyvy AI – Abnahmepaket für einen Büro-Rechner ({system})

Was das ist: ein Test, der misst, ob dieser Rechner die KI von Vyvy trägt. Er verändert nichts am Rechner, installiert nichts und schickt nichts weg. Am Ende steht eine Datei mit dem Ergebnis, die Sie uns zurückgeben.

Das brauchen Sie:
1. Python 3.12 (python.org) und einmalig den Befehl:  pip install psutil
2. Die Modelldatei Ihrer Klasse (Edge: Gemma E2B, Professional: Gemma E4B) aus dem privaten Archiv, Dateiname q40-ple-q3.gguf. Der Test prüft, ob es die richtige Datei ist.
3. Etwa 20 Minuten Zeit. Schließen Sie während des Tests andere große Programme.

So geht es:
{how}

Was danach passiert: Der Test wählt die Klasse nach dem Arbeitsspeicher, misst die Erzeugungsgeschwindigkeit (Ziel: mindestens 30 Wörter-Teile je Sekunde), startet das Modell wie im Produkt, beantwortet einen ersten Chat, beendet es und startet es neu. Das Ergebnis steht in vyvy-abnahme.json und vyvy-abnahme-chat.json.

Bitte schicken Sie beide Dateien und nennen Sie das Gerät (Hersteller, Modell, Arbeitsspeicher, ob zwei Speichermodule steckten). Ein Bericht belegt nur diese eine Maschine und ist keine Freigabe des Produkts.
"""


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def how_to(system: str) -> str:
    if system.startswith("windows"):
        return "   Doppelklick auf abnahme.cmd und die Datei q40-ple-q3.gguf in das Fenster ziehen, dann die Eingabetaste.\n   (Oder in der Eingabeaufforderung:  abnahme.cmd C:\\Pfad\\q40-ple-q3.gguf)"
    return "   Im Terminal:  sh abnahme.sh /Pfad/zu/q40-ple-q3.gguf"


def launcher(system: str) -> tuple[str, str]:
    if system.startswith("windows"):
        return "abnahme.cmd", "@echo off\r\nset GGUF=%~1\r\nif \"%GGUF%\"==\"\" set /p GGUF=Pfad der Modelldatei: \r\npython tools\\office_acceptance.py --gguf \"%GGUF%\" --bench bin\\llama-bench.exe --server bin\\llama-server.exe --out vyvy-abnahme.json\r\npause\r\n"
    return "abnahme.sh", "#!/bin/sh\ncd \"$(dirname \"$0\")\"\npython3 tools/office_acceptance.py --gguf \"$1\" --bench bin/llama-bench --server bin/llama-server --out vyvy-abnahme.json\n"


def find_program(bin_dir: Path, name: str) -> Path:
    for cand in (bin_dir / name, bin_dir / f"{name}.exe", bin_dir / "Release" / f"{name}.exe"):
        if cand.is_file():
            return cand
    raise SystemExit(f"{name} fehlt in {bin_dir}")


def build(bin_dir: Path, system: str, out: Path, root: Path = ROOT) -> dict:
    files: dict[str, Path] = {}
    for prog in PROGRAMS:
        p = find_program(bin_dir, prog)
        files[f"bin/{p.name}"] = p
    for d in CODE_DIRS:
        for p in sorted((root / d).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and p.suffix in (".py", ".json", ".md", ".txt", ".jinja"):
                files[p.relative_to(root).as_posix()] = p
    name, text = launcher(system)
    sums = {rel: sha256(p) for rel, p in files.items()}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, p in files.items():
            z.write(p, rel)
        z.writestr("LIES-MICH.txt", README.format(system=system, how=how_to(system)))
        z.writestr(name, text)
        z.writestr("SHA256SUMS.txt", "".join(f"{h}  {rel}\n" for rel, h in sorted(sums.items())))
    return {"system": system, "files": len(files) + 3, "bytes": out.stat().st_size, "programs": {k: sums[k] for k in sums if k.startswith("bin/")}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bin", type=Path, required=True)
    ap.add_argument("--system", required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    print(json.dumps(build(a.bin, a.system, a.out), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
