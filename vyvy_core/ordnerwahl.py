"""Der Ordnerdialog des Betriebssystems. Er öffnet sich auf dem Rechner, auf dem der Dienst läuft, und füllt nur das Feld der Seite; verknüpft wird erst, was die Person bestätigt."""

from __future__ import annotations

import os
import subprocess
import sys

# „Stop“: Sperrt eine Richtlinie Add-Type, endet das Skript mit Fehler und die Seite bietet das Eintragen an, statt wie ein Abbruch auszusehen. Die Ausgabe geht als UTF-8-Bytes, ohne Konsoleneinstellung.
_SKRIPT = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$oben = New-Object System.Windows.Forms.Form -Property @{TopMost=$true; ShowInTaskbar=$false}
$d = New-Object System.Windows.Forms.FolderBrowserDialog
$d.Description = 'Ordner für Vyvy wählen. Keine Personal-, Lohn- oder Gesundheitsordner.'
$d.ShowNewFolderButton = $false
if ($env:VYVY_DIALOG_ORDNER) { $d.SelectedPath = $env:VYVY_DIALOG_ORDNER }
if ($d.ShowDialog($oben) -eq [System.Windows.Forms.DialogResult]::OK) {
  $b = [System.Text.Encoding]::UTF8.GetBytes($d.SelectedPath)
  [Console]::OpenStandardOutput().Write($b, 0, $b.Length)
}
"""


def befehl(system: str = sys.platform) -> list[str] | None:
    """None, wo es keinen Dialog gibt: Dort trägt die Person den Pfad ein."""
    if system != "win32":
        return None
    # voller Pfad: kein „powershell.exe“ aus dem Arbeitsordner
    return [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe"), "-NoProfile", "-STA", "-Command", _SKRIPT]


def waehle(aufruf: list[str], frist_s: float = 300.0, vorwahl: str = "") -> str:
    """Der gewählte Pfad, leer beim Abbrechen. `vorwahl` ist beim Öffnen markiert. Nach `frist_s` wird der Dialog beendet (subprocess.TimeoutExpired)."""
    r = subprocess.run(aufruf, capture_output=True, timeout=frist_s, check=True, env={**os.environ, "VYVY_DIALOG_ORDNER": vorwahl})
    return r.stdout.decode("utf-8", "replace").strip()
