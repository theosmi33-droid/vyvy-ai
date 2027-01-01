"""Prüft den Ordnerdialog unter Windows am gebauten Paket: öffnen, mit „Abbrechen“ schließen, mit „OK“ einen Ordner mit Umlauten übernehmen.

    paket\\python\\python.exe -B -X utf8 tools\\ordnerdialog_probe.py

Die Knöpfe drückt das Programm selbst (Fensternachricht an den Dialog). Es zeigt, dass der Dialog sich öffnet und der Pfad richtig zurückkommt, nicht, dass er für eine Person gut bedienbar ist."""
from __future__ import annotations

import ctypes
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

WM_COMMAND, IDOK, IDCANCEL = 0x0111, 1, 2


def dialogfenster(eltern: set[int]) -> int:
    """Das Dialogfenster (Klasse #32770) eines dieser Prozesse, oder 0."""
    from ctypes import wintypes

    u = ctypes.WinDLL("user32")
    gefunden = [0]

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def je(fenster, _):
        pid, klasse = wintypes.DWORD(), ctypes.create_unicode_buffer(64)
        u.GetWindowThreadProcessId(fenster, ctypes.byref(pid))
        u.GetClassNameW(fenster, klasse, 64)
        if pid.value in eltern and klasse.value == "#32770" and u.IsWindowVisible(fenster):
            gefunden[0] = fenster
            return False
        return True

    u.EnumWindows(je, 0)
    return gefunden[0]


def probe(knopf: int, vorwahl: str, frist_s: float = 90.0) -> str:
    from vyvy_core import ordnerwahl
    from vyvy_core import paketmessung as PM

    ergebnis: list = []

    def oeffne():
        try:
            ergebnis.append(ordnerwahl.waehle(ordnerwahl.befehl(), frist_s=frist_s, vorwahl=vorwahl))
        except Exception as e:  # noqa: BLE001 - jedes Ende zählt
            ergebnis.append(e)

    faden = threading.Thread(target=oeffne, daemon=True)
    faden.start()
    ende = time.monotonic() + frist_s
    while time.monotonic() < ende and faden.is_alive():
        if fenster := dialogfenster(PM.baum(os.getpid()) - {os.getpid()}):
            time.sleep(2)  # der Baum ist dann aufgebaut und die Vorwahl gesetzt
            ctypes.WinDLL("user32").PostMessageW(ctypes.c_void_p(fenster), WM_COMMAND, ctypes.c_size_t(knopf), ctypes.c_size_t(0))
            break
        time.sleep(0.5)
    faden.join(frist_s + 10)
    if not ergebnis or isinstance(ergebnis[0], Exception):
        raise SystemExit(f"Ordnerdialog: FEHLT – {ergebnis[0] if ergebnis else 'keine Rückgabe'!r}")
    return ergebnis[0]


def main() -> int:
    with tempfile.TemporaryDirectory() as t:
        ordner = Path(t).resolve() / "Büro Müller & Söhne"
        ordner.mkdir()
        if (weg := probe(IDCANCEL, str(ordner))) != "":
            raise SystemExit(f"Ordnerdialog: FEHLT – „Abbrechen“ lieferte {weg!r}")
        print("ok   Dialog geöffnet, „Abbrechen“ liefert nichts")
        gewaehlt = probe(IDOK, str(ordner))
        if not gewaehlt or os.path.normcase(os.path.realpath(gewaehlt)) != os.path.normcase(os.path.realpath(ordner)):
            raise SystemExit(f"Ordnerdialog: FEHLT – „OK“ lieferte {gewaehlt!r} statt {str(ordner)!r}")
        print("ok   „OK“ liefert den Ordner mit Umlauten unverändert")
    return 0


if __name__ == "__main__":
    for strom in (sys.stdout, sys.stderr):
        if hasattr(strom, "reconfigure"):
            strom.reconfigure(errors="replace", line_buffering=True)
    sys.exit(main())
