"""Baut „Vyvy-Setup.exe“ aus dem fertigen Paketordner: eigene Quelle (tools/installer/Setup.cs), der C#-Compiler von Windows, sonst nichts.

    python tools/installer_windows.py --paket paket --aus Vyvy-Setup.exe

Nutzlast ist das Paket als ZIP (feste Reihenfolge und Zeiten), dazu „Deinstallieren.exe“ und ein Merkmal, an dem die Deinstallation ihren Ordner erkennt. Keine Gewichte.
Ohne Signatur warnt Windows (SmartScreen) beim ersten Start. Eine Testfassung, keine Freigabe."""
from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

QUELLE = Path(__file__).resolve().parent / "installer" / "Setup.cs"
MERKMAL = "vyvy-installation.txt"
MAX_PFAD = 180  # relativ im Paket: darunter bleibt mit Benutzerordner Luft bis zur alten Windows-Grenze von 260 Zeichen
VERWEISE = ("System.dll", "System.Core.dll", "System.Drawing.dll", "System.Windows.Forms.dll", "System.IO.Compression.dll")
ANWEISUNG = """<?xml version="1.0" encoding="utf-8"?>
<assembly manifestVersion="1.0" xmlns="urn:schemas-microsoft-com:asm.v1">
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3"><security><requestedPrivileges><requestedExecutionLevel level="asInvoker" uiAccess="false"/></requestedPrivileges></security></trustInfo>
  <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1"><application><supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"/></application></compatibility>
  <application xmlns="urn:schemas-microsoft-com:asm.v3"><windowsSettings>
    <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true</dpiAware>
    <longPathAware xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">true</longPathAware>
  </windowsSettings></application>
</assembly>
"""


def compiler() -> Path:
    """Der C#-Compiler, den jedes Windows mit .NET Framework 4 mitbringt."""
    pfad = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
    if not pfad.is_file():
        raise SystemExit(f"Der C#-Compiler von Windows fehlt: {pfad}")
    return pfad


def dateien(paket: Path) -> list[Path]:
    return sorted((p for p in paket.rglob("*") if p.is_file() and "__pycache__" not in p.parts), key=lambda p: p.relative_to(paket).as_posix())


def nutzlast(paket: Path, ziel: Path, entferner: Path, version: str) -> int:
    """Das ZIP, das im Setup steckt. Liefert die Zahl der Einträge."""
    eintraege = [(p.relative_to(paket).as_posix(), p.read_bytes) for p in dateien(paket)]
    eintraege += [("Deinstallieren.exe", entferner.read_bytes), (MERKMAL, lambda: version.encode("utf-8"))]
    if lang := [n for n, _ in eintraege if len(n) > MAX_PFAD]:
        raise SystemExit(f"{len(lang)} Pfade im Paket sind länger als {MAX_PFAD} Zeichen, zum Beispiel {lang[0]}")
    with zipfile.ZipFile(ziel, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, lies in eintraege:
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, lies())
    return len(eintraege)


def befehl(csc: Path, aus: Path, anweisung: Path, nutz: Path | None = None) -> list[str]:
    b = [str(csc), "/nologo", "/target:winexe", "/platform:anycpu", "/optimize+", "/codepage:65001", "/warnaserror+", f"/out:{aus}", f"/win32manifest:{anweisung}", *(f"/r:{v}" for v in VERWEISE)]
    if nutz is not None:
        b.append(f"/resource:{nutz},vyvy.paket")
    return [*b, str(QUELLE)]


def baue(paket: Path, aus: Path) -> None:
    if not (paket / "MANIFEST.json").is_file():
        raise SystemExit(f"Kein Paketordner: {paket}")
    version = "Testfassung " + hashlib.sha256((paket / "MANIFEST.json").read_bytes()).hexdigest()[:16]
    with tempfile.TemporaryDirectory() as zwischen:
        z = Path(zwischen)
        anweisung, entferner, nutz = z / "app.manifest", z / "Deinstallieren.exe", z / "paket.zip"
        anweisung.write_text(ANWEISUNG, encoding="utf-8")
        subprocess.run(befehl(compiler(), entferner, anweisung), check=True)
        n = nutzlast(paket, nutz, entferner, version)
        aus.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(befehl(compiler(), aus, anweisung, nutz), check=True)
    print(f"{aus.name}: {aus.stat().st_size / 1e6:.1f} MB, {n} Dateien, {version}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Vyvy-Setup.exe bauen")
    ap.add_argument("--paket", type=Path, required=True)
    ap.add_argument("--aus", type=Path, required=True)
    a = ap.parse_args(argv)
    baue(a.paket.resolve(), a.aus.resolve())


if __name__ == "__main__":
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(encoding="utf-8", errors="replace")
    main()
