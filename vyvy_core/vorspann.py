"""Der vorgerechnete Vorspann: Anweisungen und Werkzeugliste sind bei jeder Frage gleich, das Modell liest sie aber in jeder neuen Sitzung von vorn. Gemessen am 22.12.2026 (9B Q6_K, 4 Threads, ohne GPU): 2.537 Token
und rund 175 von 212 Sekunden einer Dateifrage. Hier wird dieser Anfang einmal gerechnet, vom Modellserver als Slot-Datei abgelegt (Ordner von --slot-save-path, im Arbeitsspeicher) und jedem Slot mitgegeben,
bevor seine erste Frage läuft.

Isolation, in dieser Reihenfolge gesichert:
  - Eine Datei entsteht nur aus einem Aufruf, den dieses Modul selbst baut: der Systemtext des Programms, seine Werkzeugliste und das Wort „Hallo“. Der Slot wird unmittelbar davor geleert.
  - Der Systemtext muss wortgleich der neutrale sein (`neutral`, ohne Angaben zur Person), jedes Werkzeug muss aus dem Verzeichnis des Programms stammen. Sonst gibt es keinen Schlüssel und keinen Vorspann.
  - Geladen wird in den eigenen Slot der Sitzung, der dabei vollständig ersetzt wird. Gelingt das nicht, wird er geleert und neu gerechnet.
Das Tagesdatum steht im Systemtext: an einem neuen Tag passen die alten Dateien nicht mehr und werden gelöscht. Mit dem Dienst enden alle.
"""

from __future__ import annotations

import hashlib
import json
import sys
import threading
from pathlib import Path
from typing import Callable

NEUTRALE_FRAGE = {"role": "user", "content": "Hallo"}
MAX_DATEIEN = 4  # eine Datei hat beim 9B rund 250 MB (gemessen 22.12.2026: 1.551 Token, drei Zwischenstände zu 50 MB): vier sind gut 1 GB Arbeitsspeicher
#: Was der Dienst in Ruhe vorrechnet: (mit Dateien im Gespräch, Werkzeuge). Die Listen bestimmt der Kern je Frage (kern.werkzeuge_fuer); auf den Entwicklungssätzen decken die ersten zwei 65 von 89 Fragen ab
HAEUFIG = ((False, ("daten",)), (False, ("rechne", "datum", "prozent", "zeit", "daten")), (True, ("rechne", "prozent", "daten", "buerodatei")), (True, ("daten", "buerodatei")))


def _hash(x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


class Vorspann:
    def __init__(self, server, ordner: Path, neutral: Callable[[], tuple[tuple[str, list], ...]]) -> None:
        """`neutral()` liefert den heutigen Systemtext ohne Angaben zur Person und das volle Werkzeugverzeichnis, einmal ohne und einmal mit Dateien im Gespräch."""
        self.server, self.ordner, self.neutral = server, Path(ordner), neutral
        self._lock = threading.Lock()
        self._am_slot: dict[int, str] = {}  # welcher Vorspann in welchem Slot steht
        self._reihe: list[str] = []  # Dateinamen, der zuletzt benutzte am Ende
        self.platz = MAX_DATEIEN  # so viele Dateien passen; sinkt, wenn der Slot-Ordner früher voll ist

    def schluessel(self, messages: list[dict], tools: list | None) -> str:
        """Der Dateiname für diesen Anfang; leer, wenn er nicht nachweislich nur vom Programm stammt."""
        if not messages or messages[0].get("role") != "system":
            return ""
        for system, werkzeuge in self.neutral():
            if messages[0].get("content") == system and all(t in werkzeuge for t in tools or []):
                return f"vorspann-{_hash(system)}-{_hash(tools or [])}.bin"
        return ""

    @property
    def aus(self) -> bool:
        """Nicht eine Datei passt in den Slot-Ordner (etwa 64 MB /dev/shm in einem Container ohne eigenes tmpfs): dann bringt der Vorspann nichts und würde nur Rechenzeit kosten."""
        return self.platz == 0

    def voll(self) -> bool:
        with self._lock:
            return len(self._reihe) >= self.platz

    def geleert(self, slot: int) -> None:
        with self._lock:
            self._am_slot.pop(slot, None)

    def vorhanden(self, name: str) -> bool:
        with self._lock:
            return name in self._reihe

    def bereite(self, slot: int, leer: bool, leeren: Callable[[int], bool], messages: list[dict], tools: list | None, **kw) -> bool:
        """Vor einer Anfrage in `slot`: steht der passende Vorspann noch nicht dort, wird er geladen oder gerechnet und abgelegt. `leer`: im Slot steht nichts von einer Person. False: der Slot ließ sich nicht leeren,
        die Anfrage darf keinen Zustand wiederverwenden."""
        name = self.schluessel(messages, tools)
        with self._lock:
            schon, da = self._am_slot.get(slot) == name, name in self._reihe
        if not name or schon or (self.aus and not da):
            return True
        if da:
            if self.server.restore_slot(slot, name):
                self._merke(slot, name)
                return True
            self._loesche(name)
            leer = False
        if not leer and not leeren(slot):
            return False
        with self._lock:
            weichen = self._reihe[: max(0, len(self._reihe) - self.platz + 1)]
        for n in weichen:  # erst Platz schaffen, dann ablegen: die am längsten nicht benutzte geht
            self._loesche(n)
        self.server.complete([messages[0], NEUTRALE_FRAGE], tools=tools or None, max_tokens=1, slot=slot, cache=True, **kw)
        if self.server.save_slot(slot, name):
            self._merke(slot, name)
        else:  # kein Platz im Arbeitsspeicher oder Speichern abgeschaltet: der Slot ist trotzdem warm, eine halbe Datei bleibt nicht liegen
            self._loesche(name)
            with self._lock:
                self.platz = len(self._reihe)
            if self.aus:
                print(f"Vorspann abgeschaltet: der Slot-Ordner {self.ordner} nimmt keine Datei an (Platz prüfen). Der Dienst läuft weiter, die erste Antwort je Gespräch dauert länger.", file=sys.stderr, flush=True)
        return True

    def _merke(self, slot: int, name: str) -> None:
        heutige = {_hash(system) for system, _ in self.neutral()}
        with self._lock:
            self._am_slot[slot] = name
            self._reihe = [n for n in self._reihe if n != name] + [name]
            alt = [n for n in self._reihe if n.split("-")[1] not in heutige]
        for n in alt:
            self._loesche(n)

    def _loesche(self, name: str) -> None:
        with self._lock:
            self._reihe = [n for n in self._reihe if n != name]
        (self.ordner / name).unlink(missing_ok=True)

    def aufraeumen(self) -> None:
        with self._lock:
            namen = list(self._reihe)
        for n in namen:
            self._loesche(n)
