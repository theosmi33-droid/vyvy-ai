"""Ersatzprogramme und Zugriffsrechte der Tests auf jedem Betriebssystem.

Ein Ersatzprogramm ist überall Python-Code: unter Linux und macOS eine Datei mit Shebang, unter Windows eine .exe neben einer leeren Datei gleichen Namens. Die .exe ist der Starter von distlib, mit dem pip seine
Konsolenbefehle anlegt; Windows hängt „.exe“ beim Start selbst an, und endet der Starter, endet auch sein Python.
"""

import io
import os
import subprocess
import sys
import zipfile
from pathlib import Path


def ersatzprogramm(pfad: Path, code: str) -> Path:
    if sys.platform != "win32":
        pfad.write_text(f"#!{sys.executable}\n{code}", encoding="utf-8")
        pfad.chmod(0o755)
        return pfad
    from pip._vendor import distlib

    inhalt = io.BytesIO()
    with zipfile.ZipFile(inhalt, "w") as z:
        z.writestr("__main__.py", code)
    starter = (Path(distlib.__file__).parent / "t64.exe").read_bytes()
    pfad.with_name(pfad.name + ".exe").write_bytes(starter + f'#!"{sys.executable}"\r\n'.encode() + inhalt.getvalue())
    pfad.write_bytes(b"")
    return pfad


def nur_eigene_person(pfad: Path) -> bool:
    """Linux und macOS: Rechte 600, bei Ordnern 700. Windows: in der Rechteliste steht nur das eigene Konto (Dateirechte im POSIX-Sinn gibt es dort nicht)."""
    if sys.platform != "win32":
        return pfad.stat().st_mode & 0o777 == (0o700 if pfad.is_dir() else 0o600)
    from vyvy_core.betriebssystem import rechteliste

    konten = rechteliste(pfad)
    return len(konten) == 1 and konten[0].casefold().endswith("\\" + os.environ["USERNAME"].casefold())


def schreibschutz(ordner: Path, an: bool) -> None:
    """Macht den Ordner für die eigene Person unbeschreibbar und wieder beschreibbar: chmod, unter Windows ein Verbot in der Rechteliste (chmod wirkt dort nicht auf Ordner)."""
    if sys.platform != "win32":
        ordner.chmod(0o500 if an else 0o700)
        return
    from vyvy_core.betriebssystem import nur_ich

    konto = os.environ["USERNAME"]
    if an:
        nur_ich(ordner)  # sonst setzt das Produkt die geerbte Rechteliste zurück und damit auch das Verbot
    befehl = ["/deny", f"{konto}:(OI)(CI)(WD,AD,DC)"] if an else ["/remove:d", konto]
    subprocess.run(["icacls", str(ordner), *befehl], capture_output=True, check=True)
