"""Ersatzprogramme und Zugriffsrechte der Tests auf jedem Betriebssystem.

Ein Ersatzprogramm ist überall Python-Code in einer ausführbaren Datei: unter Linux und macOS mit Shebang, unter Windows mit dem Starter von distlib davor, mit dem pip seine Konsolenbefehle anlegt. Windows führt
eine solche Datei auch ohne Endung aus, wenn sie mit ganzem Pfad genannt wird; endet der Starter, endet auch sein Python. Im Code ist `__file__` auf beiden Wegen die Datei selbst.
"""

import io
import os
import shutil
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
        z.writestr("__main__.py", "import sys\n__file__ = sys.argv[0]\n" + code)
    starter = (Path(distlib.__file__).parent / "t64.exe").read_bytes()
    pfad.write_bytes(starter + f'#!"{sys.executable}"\r\n'.encode() + inhalt.getvalue())
    return pfad


def bash() -> str:
    """Die bash aus dem Suchpfad. Ohne den ganzen Pfad nähme Windows zuerst die aus System32 (das Linux-Untersystem)."""
    return shutil.which("bash") or "bash"


def lueckendatei(pfad: Path, bytes_: int) -> None:
    """Eine Datei dieser Größe ohne Inhalt und ohne Platzbedarf; unter Windows muss sie dafür als Lückendatei gekennzeichnet sein."""
    pfad.write_bytes(b"")
    if sys.platform == "win32":
        subprocess.run(["fsutil", "sparse", "setflag", str(pfad)], capture_output=True, check=True)
    with pfad.open("r+b") as f:  # ein Byte am Ende: truncate füllte unter Windows die ganze Länge mit Nullen und damit die Platte
        f.seek(bytes_ - 1)
        f.write(b"\0")


def nur_eigene_person(pfad: Path) -> bool:
    """Linux und macOS: Rechte 600, bei Ordnern 700. Windows: in der Rechteliste steht nur das eigene Konto (Dateirechte im POSIX-Sinn gibt es dort nicht)."""
    if sys.platform != "win32":
        return pfad.stat().st_mode & 0o777 == (0o700 if pfad.is_dir() else 0o600)
    from vyvy_core.betriebssystem import rechteliste

    konten = rechteliste(pfad)
    return len(konten) == 1 and konten[0].casefold().endswith("\\" + os.environ["USERNAME"].casefold())


def _verbot(pfad: Path, rechte: str, an: bool) -> None:
    from vyvy_core.betriebssystem import nur_ich

    konto = os.environ["USERNAME"]
    if an:
        nur_ich(pfad)  # sonst setzt das Produkt die geerbte Rechteliste zurück und damit auch das Verbot
    befehl = ["/deny", f"{konto}:{rechte}"] if an else ["/remove:d", konto]
    subprocess.run(["icacls", str(pfad), *befehl], capture_output=True, check=True)


def schreibschutz(ordner: Path, an: bool) -> None:
    """Macht den Ordner für die eigene Person unbeschreibbar und wieder beschreibbar: chmod, unter Windows ein Verbot in der Rechteliste (chmod wirkt dort nicht auf Ordner)."""
    if sys.platform != "win32":
        ordner.chmod(0o500 if an else 0o700)
    else:
        _verbot(ordner, "(OI)(CI)(WD,AD,DC)", an)


def lesesperre(datei: Path, an: bool) -> None:
    """Macht die Datei für die eigene Person unlesbar und wieder lesbar."""
    if sys.platform != "win32":
        datei.chmod(0 if an else 0o600)
    else:
        _verbot(datei, "(RD)", an)
