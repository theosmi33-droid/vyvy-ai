#!/usr/bin/env python3
"""Die Texterkennung für Tests und Windows-Paket: tesseract aus den Quellen (vcpkg) und die deutschen Sprachdaten, beides mit festem Stand aus core/lieferumfang.json.

    python tools/texterkennung_bau.py windows --arbeit ORDNER --aus ORDNER    baut tesseract.exe und legt Lizenzdateien und Einstellungsdateien daneben
    python tools/texterkennung_bau.py sprachdaten --aus ORDNER                holt deu.traineddata samt Lizenz nach ORDNER/tessdata

Läuft in den Arbeitsabläufen, nicht auf einem Arbeitsplatzrechner (der Bau dauert etwa eine Viertelstunde).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def vorgabe() -> dict:
    return json.loads((ROOT / "core" / "lieferumfang.json").read_text(encoding="utf-8"))["windows_tesseract"]


def lauf(*befehl) -> None:
    subprocess.run([str(x) for x in befehl], check=True)


def hole_stand(repo: str, commit: str, ziel: Path, *dateien: str) -> None:
    """Genau ein Commit: git prüft die Inhalte gegen die Kennung. Mit Dateinamen werden nur diese Dateien übertragen."""
    ziel.mkdir(parents=True)
    lauf("git", "init", "-q", ziel)
    lauf("git", "-C", ziel, "remote", "add", "origin", repo)
    lauf("git", "-C", ziel, "fetch", "-q", "--depth", "1", *(["--filter=blob:none"] if dateien else []), "origin", commit)
    lauf("git", "-C", ziel, "checkout", "-q", "FETCH_HEAD", *(["--", *dateien] if dateien else []))


def windows(arbeit: Path, aus: Path) -> None:
    v = vorgabe()
    quelle, triplet = arbeit / "vcpkg", v["triplet"]
    hole_stand("https://github.com/microsoft/vcpkg", v["vcpkg_commit"], quelle)
    lauf("cmd", "/c", quelle / "bootstrap-vcpkg.bat", "-disableMetrics")
    (arbeit / "triplets").mkdir()
    eigen = (quelle / "triplets" / f"{triplet}.cmake").read_text(encoding="utf-8")
    (arbeit / "triplets" / f"{triplet}.cmake").write_text(eigen + '\nset(VCPKG_BUILD_TYPE release)\nset(VCPKG_C_FLAGS "/Brepro")\nset(VCPKG_CXX_FLAGS "/Brepro")\nset(VCPKG_LINKER_FLAGS "/Brepro")\n', encoding="utf-8")
    # [core] schaltet die Zusätze ab, die die Texterkennung nicht braucht (Archivformate, Verschlüsselung); sonst zieht vcpkg sie mit
    lauf(quelle / "vcpkg.exe", "install", "tesseract", "libarchive[core]", "tiff[core,jpeg,zip]", f"--triplet={triplet}", f"--overlay-triplets={arbeit / 'triplets'}", "--clean-after-build")
    installiert = quelle / "installed"
    aus.mkdir(parents=True, exist_ok=True)
    shutil.copy2(installiert / triplet / "tools" / "tesseract" / "tesseract.exe", aus / "tesseract.exe")
    shutil.copytree(installiert / "vcpkg" / "info", aus / "installed" / "vcpkg" / "info", dirs_exist_ok=True)
    for share in (installiert / triplet / "share").iterdir():
        for name in ("copyright", "vcpkg.spdx.json"):
            if (share / name).is_file():
                (aus / "installed" / triplet / "share" / share.name).mkdir(parents=True, exist_ok=True)
                shutil.copy2(share / name, aus / "installed" / triplet / "share" / share.name / name)
    # pytesseract ruft tesseract mit Einstellungsdateien auf (etwa "tsv"); sie gehören neben die Sprachdaten
    einstellungen = [p.parent for p in installiert.rglob("tsv") if p.parent.name == "configs"]
    if not einstellungen:
        raise SystemExit("Keine Einstellungsdateien (configs/tsv) im Bau gefunden")
    shutil.copytree(einstellungen[0].parent, aus / "tessdata", dirs_exist_ok=True)


def sprachdaten(aus: Path) -> None:
    s = vorgabe()["sprachdaten"]
    stand = aus / "sprachdaten-quelle"
    hole_stand(s["repo"], s["commit"], stand, s["datei"], "LICENSE")
    summe = hashlib.sha256((stand / s["datei"]).read_bytes()).hexdigest()
    print(f"{s['datei']}: SHA-256 {summe}")
    if s.get("sha256") and summe != s["sha256"]:
        raise SystemExit("Prüfsumme der Sprachdaten passt nicht")
    (aus / "tessdata").mkdir(parents=True, exist_ok=True)
    shutil.copy2(stand / s["datei"], aus / "tessdata" / s["datei"])
    shutil.copy2(stand / "LICENSE", aus / "tessdata" / "LICENSE")
    shutil.rmtree(stand, ignore_errors=True)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("was", choices=("windows", "sprachdaten"))
    p.add_argument("--arbeit", type=Path)
    p.add_argument("--aus", type=Path, required=True)
    a = p.parse_args(argv)
    if a.was == "windows":
        a.arbeit.mkdir(parents=True, exist_ok=True)
        windows(a.arbeit.resolve(), a.aus.resolve())
    else:
        sprachdaten(a.aus.resolve())


if __name__ == "__main__":
    main()
