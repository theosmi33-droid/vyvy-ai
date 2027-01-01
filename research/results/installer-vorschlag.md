# Installationspaket für Windows (Eigenbau, 01.01.2027)

Entscheidung des Eigentümers: kein NSIS, Inno Setup oder WiX. `Vyvy-Setup.exe` entsteht aus `tools/installer/Setup.cs` mit dem C#-Compiler, den Windows mitbringt (`tools/installer_windows.py`). Keine Fremdlizenz, kein fremder Installer-Stub.

| Was | Wo |
|---|---|
| Programm | `%LOCALAPPDATA%\Vyvy\App` (bei einem Update ganz ersetzt) |
| Daten: Modelle, Gespräche, Protokolle, verknüpfter Ordner | `%LOCALAPPDATA%\Vyvy\Daten` |
| Startmenü | „Vyvy“, „Vyvy messen“, „Vyvy deinstallieren“ |
| „Installierte Apps“ | `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Vyvy` |

Keine Administratorrechte. Läuft Vyvy noch, wird nichts angefasst. Deinstallieren behält die Daten, außer die Person wählt das Löschen. Eigene Unterlagen werden nie angefasst. Still: `/S`, mit Datenlöschung `/S /DATEN-LOESCHEN`.

## Offen
- **Signatur:** Ohne Signatur warnt Windows (SmartScreen) beim ersten Start. Das Setup ist ein gewöhnliches Programm mit eingebetteter Nutzlast und lässt sich später signieren.
- **Fenster:** Beim Betrieb bleibt ein schwarzes Fenster offen.
- **Größe:** Entpackt liegen weiterhin tausende Dateien im Programmordner; die Person bekommt eine Datei.
- Geprüft wird auf dem Cloud-Windows (`tools/installer_probe.py` in `paket-windows.yml`), nicht auf Windows 10/11 eines Büros.
