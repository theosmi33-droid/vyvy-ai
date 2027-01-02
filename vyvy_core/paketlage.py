"""Für „Einstellungen“ auf der Seite des Windows-Pakets: Speicherverbrauch und ein Bericht zum Weitergeben, ohne dass jemand Ordner suchen muss.

Der Bericht enthält Angaben zum Rechner, den letzten Messbericht („Vyvy messen“, nur erfundene Unterlagen) und die Startprotokolle. Er enthält keine Fragen, keine Antworten, keine Dateinamen und keine Pfade: Zeilen, die einen Ordner nennen, fallen weg, und der Name des Benutzers wird ersetzt."""
from __future__ import annotations

import datetime as dt
import getpass
import os
import platform
import re
from pathlib import Path

from . import paketmessung as PM

_PFAD = re.compile(r"[A-Za-z]:\\|/(?:Users|home)/|\\\\")  # Laufwerk, Benutzerordner, Netzfreigabe
PROTOKOLL_ZEILEN = 150


def lage(wurzel: int) -> dict:
    """Arbeitsspeicher aller Vyvy-Programme (Start, Modellserver, Dienst) und des Rechners, in MiB."""
    belegt = sum(PM.speicher(p)[0] for p in PM.baum(wurzel))
    gesamt, frei = PM.rechner_speicher()
    return {"vyvy_mib": belegt // PM.MIB, "rechner_mib": gesamt // PM.MIB, "frei_mib": frei // PM.MIB}


def ohne_angaben_zur_person(text: str, name: str | None = None) -> str:
    try:
        name = getpass.getuser() if name is None else name
    except (OSError, KeyError):
        name = ""
    zeilen = [z for z in text.splitlines() if not _PFAD.search(z)]
    aus = "\n".join(zeilen)
    return re.sub(re.escape(name), "Benutzer", aus, flags=re.I) if len(name) > 2 else aus


def bericht(basis: Path, wurzel: int) -> str:
    try:
        prozessor = PM.prozessor()
    except OSError:
        prozessor = platform.machine()
    s = lage(wurzel)
    teile = [f"Vyvy-Bericht vom {dt.datetime.now():%d.%m.%Y %H:%M}", f"Paket: {PM.paketkennung()}", f"System: {platform.system()} {platform.release()} ({platform.version()})", f"Prozessor: {prozessor}, {os.cpu_count()} Kerne",
             f"Arbeitsspeicher: {s['rechner_mib']} MiB, davon frei {s['frei_mib']} MiB; Vyvy belegt gerade {s['vyvy_mib']} MiB",
             "Keine Fragen, Antworten, Dateinamen oder Ordnerpfade."]
    messungen = sorted((basis / "messung").glob("messung_*.txt"), key=lambda p: p.stat().st_mtime)
    if messungen:
        teile += ["", "=== Letzte Messung („Vyvy messen“, erfundene Unterlagen) ===", messungen[-1].read_text(encoding="utf-8-sig", errors="replace")]
    else:
        teile += ["", "Noch nicht gemessen. Messen: Vyvy beenden, dann im Startmenü „Vyvy messen“."]
    for name in ("start.log", "dienst.log"):
        datei = basis / "protokolle" / name
        if datei.is_file():
            zeilen = datei.read_text(encoding="utf-8", errors="replace").splitlines()[-PROTOKOLL_ZEILEN:]
            teile += ["", f"=== Protokoll {name} (letzte Zeilen) ===", ohne_angaben_zur_person("\n".join(zeilen))]
    return "\n".join(teile) + "\n"
