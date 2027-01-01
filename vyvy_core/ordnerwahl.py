"""Der Ordnerdialog des Betriebssystems. Er öffnet sich auf dem Rechner, auf dem der Dienst läuft, und füllt nur das Feld der Seite; verknüpft wird erst, was die Person bestätigt."""

from __future__ import annotations

import os
import subprocess
import sys

_SKRIPT = """
Add-Type -AssemblyName System.Windows.Forms
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$oben = New-Object System.Windows.Forms.Form -Property @{TopMost=$true; ShowInTaskbar=$false}
$d = New-Object System.Windows.Forms.FolderBrowserDialog
$d.Description = 'Ordner für Vyvy wählen. Keine Personal-, Lohn- oder Gesundheitsordner.'
$d.ShowNewFolderButton = $false
if ($d.ShowDialog($oben) -eq [System.Windows.Forms.DialogResult]::OK) { [Console]::Out.Write($d.SelectedPath) }
"""


def befehl(system: str = sys.platform) -> list[str] | None:
    """None, wo es keinen Dialog gibt: Dort trägt die Person den Pfad ein."""
    if system != "win32":
        return None
    # voller Pfad: kein „powershell.exe“ aus dem Arbeitsordner
    return [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe"), "-NoProfile", "-STA", "-Command", _SKRIPT]


def waehle(aufruf: list[str], frist_s: float = 300.0) -> str:
    """Der gewählte Pfad, leer beim Abbrechen."""
    r = subprocess.run(aufruf, capture_output=True, timeout=frist_s, check=True)
    return r.stdout.decode("utf-8", "replace").strip()
