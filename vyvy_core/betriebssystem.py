"""Was sich zwischen Linux, macOS und Windows unterscheidet: läuft ein Prozess noch, und wie bleibt eine Datei nur für die eigene Person lesbar."""

from __future__ import annotations

import functools
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

ADMINISTRATOREN = "S-1-5-32-544"  # Windows legt Dateien eines Prozesses mit erhöhten Rechten unter dieser Gruppe an


def lebt(pid: int) -> bool:
    """Läuft der Prozess noch? Unter Windows taugt os.kill(pid, 0) nicht: 0 ist dort das Signal für Strg+C."""
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True
    import ctypes
    from ctypes import wintypes

    kern32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kern32.OpenProcess.restype = wintypes.HANDLE
    kern32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kern32.CloseHandle.argtypes = [wintypes.HANDLE]
    griff = kern32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not griff:
        return False
    try:
        ende = wintypes.DWORD()
        return bool(kern32.GetExitCodeProcess(griff, ctypes.byref(ende))) and ende.value == 259  # STILL_ACTIVE
    finally:
        kern32.CloseHandle(griff)


def prozesse_des_programms(pfad: str) -> list[int]:
    """Windows: die Nummern der laufenden Prozesse, deren Programmdatei genau `pfad` ist. Prozesse, die sich nicht befragen lassen (fremdes Konto), zählen nicht."""
    import ctypes
    from ctypes import wintypes

    kern32, psapi = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("psapi", use_last_error=True)
    kern32.OpenProcess.restype = wintypes.HANDLE
    kern32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kern32.CloseHandle.argtypes = [wintypes.HANDLE]
    nummern, benutzt = (wintypes.DWORD * 16384)(), wintypes.DWORD()
    if not psapi.EnumProcesses(nummern, ctypes.sizeof(nummern), ctypes.byref(benutzt)):
        return []
    treffer = []
    for pid in nummern[: benutzt.value // ctypes.sizeof(wintypes.DWORD)]:
        griff = kern32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not griff:
            continue
        name, laenge = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
        try:
            if kern32.QueryFullProcessImageNameW(griff, 0, name, ctypes.byref(laenge)) and os.path.normcase(name.value) == os.path.normcase(pfad):
                treffer.append(pid)
        finally:
            kern32.CloseHandle(griff)
    return treffer


def _ereignisse():
    """Windows: kernel32 mit den Signaturen für benannte Ereignisse."""
    import ctypes
    from ctypes import wintypes

    kern32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kern32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    kern32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    kern32.CreateEventW.restype = kern32.OpenEventW.restype = wintypes.HANDLE
    kern32.SetEvent.argtypes = kern32.CloseHandle.argtypes = [wintypes.HANDLE]
    kern32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    return kern32


def auf_stopp_warten(name: str, ende) -> None:
    """Windows kennt kein SIGTERM von außen: os.kill beendet sofort, ohne Aufräumen. Stattdessen legt der Prozess ein benanntes Ereignis an; setzt es jemand (bitte_beenden), läuft `ende`. Anderswo geschieht hier nichts."""
    if sys.platform != "win32":
        return
    kern32 = _ereignisse()
    griff = kern32.CreateEventW(None, True, False, f"Local\\vyvy-stopp-{name}")  # Local\\: nur diese Windows-Sitzung
    if not griff:
        return

    def warte() -> None:
        if kern32.WaitForSingleObject(griff, 0xFFFFFFFF) == 0:
            ende()

    threading.Thread(target=warte, name="stopp", daemon=True).start()


def bitte_beenden(pid: int, name: str = "") -> None:
    """Bittet einen Prozess, sich zu beenden und aufzuräumen: SIGTERM, unter Windows das Ereignis aus auf_stopp_warten. Gibt es keines, wird der Prozess beendet."""
    if sys.platform == "win32" and name:
        kern32 = _ereignisse()
        griff = kern32.OpenEventW(0x0002, False, f"Local\\vyvy-stopp-{name}")  # EVENT_MODIFY_STATE
        if griff:
            kern32.SetEvent(griff)
            kern32.CloseHandle(griff)
            return
    os.kill(pid, signal.SIGTERM)


@functools.lru_cache(maxsize=1)
def _ich() -> tuple[str, str]:
    """Windows: Name und Kennung (SID) des eigenen Kontos."""
    name, sid = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, check=True, encoding="oem").stdout.strip().split('","')
    return name.strip('"'), sid.strip('"')


def rechteliste(pfad: Path) -> list[str]:
    """Windows: die Konten und Gruppen mit einem Eintrag in der Rechteliste (ACL) von `pfad`."""
    zeilen = subprocess.run(["icacls", str(pfad)], capture_output=True, check=True, encoding="oem").stdout.splitlines()
    namen = []
    for zeile in zeilen:
        if not zeile.strip():
            break
        rest = zeile[len(str(pfad)):] if zeile.startswith(str(pfad)) else zeile
        if ":(" in rest:
            namen.append(rest.split(":(")[0].strip())
    return namen


def nur_ich(pfad: Path) -> None:
    """Zugriff nur für die eigene Person. Linux und macOS: Rechte 600, bei Ordnern 700. Windows: die Rechteliste enthält nur noch das eigene Konto. Scheitert das, ist es ein OSError."""
    ordner = Path(pfad).is_dir()
    if sys.platform != "win32":
        os.chmod(pfad, 0o700 if ordner else 0o600)
        return
    try:
        name, sid = _ich()
        da = rechteliste(pfad)
        if da and all(x.casefold() == name.casefold() for x in da):
            return  # schon privat; ausdrückliche Verbote bleiben erhalten
        for schritt in (["/reset"], ["/inheritance:r", "/grant:r", f"*{sid}:{'(OI)(CI)' if ordner else ''}F"]):
            subprocess.run(["icacls", str(pfad), *schritt], capture_output=True, check=True)
    except subprocess.SubprocessError as fehler:
        raise PermissionError(f"Die Zugriffsrechte für {pfad} ließen sich nicht auf das eigene Konto beschränken.") from fehler


def privater_ordner(pfad: Path) -> None:
    """Legt den Ordner an, falls er fehlt, und schützt einen neu angelegten."""
    neu = not Path(pfad).exists()
    Path(pfad).mkdir(mode=0o700, parents=True, exist_ok=True)
    if neu and sys.platform == "win32":
        nur_ich(pfad)


def gehoert_mir(pfad: Path) -> bool:
    """Gehört `pfad` der eigenen Person? Wer Eigentümer ist, kann die Rechte jederzeit wieder öffnen."""
    if sys.platform != "win32":
        return Path(pfad).stat().st_uid == os.geteuid()
    import ctypes
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kern32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32.GetNamedSecurityInfoW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    kern32.LocalFree.argtypes = [ctypes.c_void_p]
    sid, beschreibung, text = ctypes.c_void_p(), ctypes.c_void_p(), wintypes.LPWSTR()
    if advapi32.GetNamedSecurityInfoW(str(pfad), 1, 1, ctypes.byref(sid), None, None, None, ctypes.byref(beschreibung)) != 0:  # SE_FILE_OBJECT, OWNER_SECURITY_INFORMATION
        return False
    try:
        if not advapi32.ConvertSidToStringSidW(sid, ctypes.byref(text)):
            return False
        eigner = text.value
        kern32.LocalFree(text)
    finally:
        kern32.LocalFree(beschreibung)
    return eigner == _ich()[1] or (eigner == ADMINISTRATOREN and bool(ctypes.WinDLL("shell32").IsUserAnAdmin()))
