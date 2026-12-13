#!/usr/bin/env python3
"""Build and install the consumer package of the engine: ONE zip, ONE folder, ONE private Python environment, one start command.

    python tools/package_app.py build  --out vyvy-app.zip
    python tools/package_app.py install --zip vyvy-app.zip --app-dir DIR          unpack, create the private environment, install the pinned dependency (cryptography), write the start command
    python tools/package_app.py remove  --app-dir DIR                              remove the program folder (the person's data folder is another place and is not touched)

The person needs no knowledge of Python: the installer creates its own environment inside the program folder. The start commands are `vyvy` (macOS, Linux) and `vyvy.cmd` (Windows); both run
`python -m vyvy_core.product`. No model is part of the package: a signed model package is provided separately (`setup --package`), checked by signature and hash before anything is installed.
What this is NOT: a signed installer for the operating system (MSI, MSIX, notarised app). That needs the owner's certificates; see research/RELEASE_BLOCKERS.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import venv
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INCLUDE = ("vyvy_core", "core", "schemas", "grammars")
APP_REQUIREMENTS = ["cryptography==51.0.1"]  # what the consumer entry needs; model runtimes are optional and come with their own package
SKIP = {"__pycache__", ".pytest_cache"}


def git_revision() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=20).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def build(out: Path) -> dict:
    files = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for top in INCLUDE:
            for p in sorted((ROOT / top).rglob("*")):
                if p.is_file() and not (set(p.parts) & SKIP) and p.suffix != ".pyc":
                    z.write(p, p.relative_to(ROOT).as_posix())
                    files.append(p.relative_to(ROOT).as_posix())
        meta = {"revision": git_revision(), "files": len(files), "requirements": APP_REQUIREMENTS}
        z.writestr("APP_INFO.json", json.dumps(meta, indent=1))
    return {"zip": str(out), "bytes": out.stat().st_size, "sha256": hashlib.sha256(out.read_bytes()).hexdigest(), **meta}


def python_of(app_dir: Path) -> Path:
    return app_dir / "env" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def install(zip_path: Path, app_dir: Path) -> dict:
    if app_dir.exists() and any(app_dir.iterdir()):
        raise SystemExit("Der Programmordner ist nicht leer; es wird nichts überschrieben.")
    app_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():  # nothing may leave the folder (no absolute path, no ..)
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise SystemExit(f"Unzulässiger Pfad im Paket: {name}")
        z.extractall(app_dir / "app")
    venv.EnvBuilder(with_pip=True, clear=False).create(app_dir / "env")
    py = python_of(app_dir)
    subprocess.run([str(py), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", *APP_REQUIREMENTS], check=True, timeout=900)
    app = app_dir / "app"
    if os.name == "nt":
        (app_dir / "vyvy.cmd").write_text(f'@echo off\r\nset PYTHONPATH={app}\r\n"{py}" -m vyvy_core.product %*\r\n', encoding="utf-8")
        start = app_dir / "vyvy.cmd"
    else:
        start = app_dir / "vyvy"
        start.write_text(f'#!/bin/sh\nPYTHONPATH="{app}" exec "{py}" -m vyvy_core.product "$@"\n', encoding="utf-8")
        start.chmod(0o755)
    return {"app_dir": str(app_dir), "start": str(start), "python": str(py)}


def remove(app_dir: Path) -> dict:
    if not (app_dir / "app" / "APP_INFO.json").exists():
        raise SystemExit("Das ist kein Programmordner von VYVY; es wird nichts gelöscht.")
    shutil.rmtree(app_dir)
    return {"removed": str(app_dir)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["build", "install", "remove"])
    ap.add_argument("--out", type=Path, default=Path("vyvy-app.zip"))
    ap.add_argument("--zip", type=Path)
    ap.add_argument("--app-dir", type=Path)
    a = ap.parse_args()
    if a.command == "build":
        rep = build(a.out)
    elif a.command == "install":
        rep = install(a.zip, a.app_dir)
    else:
        rep = remove(a.app_dir)
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
