"""Der vorgerechnete Vorspann: Anweisungen und Werkzeugliste sind bei jeder Frage gleich, das Modell liest sie aber in jeder neuen Sitzung von vorn. Gemessen am 22.12.2026 (9B Q6_K, 4 Threads, ohne GPU): 2.537 Token
und rund 175 von 212 Sekunden einer Dateifrage. Hier wird dieser Anfang einmal gerechnet, vom Modellserver als Slot-Datei abgelegt (Ordner von --slot-save-path, im Arbeitsspeicher) und jedem Slot mitgegeben,
bevor seine erste Frage läuft.

Isolation, in dieser Reihenfolge gesichert:
  - Eine Datei entsteht nur aus einem Aufruf, den dieses Modul selbst baut: der Systemtext des Programms, seine Werkzeugliste und das Wort „Hallo“. Der Slot wird unmittelbar davor geleert, oder er gehört dem Dienst
    selbst und enthielt nie etwas anderes als Vorspanne.
  - Der Systemtext muss wortgleich der neutrale sein (`neutral`, ohne Angaben zur Person), jedes Werkzeug muss aus dem Verzeichnis des Programms stammen. Sonst gibt es keinen Schlüssel und keinen Vorspann.
  - Geladen wird in den eigenen Slot der Sitzung, der dabei vollständig ersetzt wird. Gelingt das nicht, wird er geleert und neu gerechnet.
Das Tagesdatum steht im Systemtext: an einem neuen Tag passen die alten Dateien nicht mehr und werden gelöscht.

Mit einem Ordner auf der Platte (`platte`, Rechte 0700) überstehen die Dateien einen Neustart. Kopiert wird nur, was oben als Vorspann entstand; Zustände von Sitzungen schreibt niemand in eine Datei.
  - Gültig ist eine Kopie nur mit ihrem Beleg (.json, wird zuletzt geschrieben): Hash von Systemtext (mit Datum) und Werkzeugen, SHA-256 des Modells, Stand des Modellservers, Kontext je Slot, KV-Typ, Größe und
    SHA-256 der Datei. Weicht etwas ab, wird neu gerechnet.
  - Im Slot-Ordner steht danach statt der Datei ein Link auf die geprüfte Kopie, das spart den Arbeitsspeicher. llama-server (Stand core/live_start.json) prüft beim Laden nur den Namen und öffnet mit fopen, folgt
    also dem Link; beim Speichern täte er dasselbe. Deshalb enden Links auf .platte und Speicherziele immer auf .bin: kein Speichern trifft je einen Link.
  - Für die kommenden Tage (`kommende_tage`) entsteht der Vorspann im Voraus und liegt nur auf der Platte.
"""

from __future__ import annotations

import datetime as dt
import errno
import hashlib
import json
import os
import re
import shutil
import sys
import threading
from pathlib import Path
from typing import Callable

from .betriebssystem import gehoert_mir, nur_ich

NEUTRALE_FRAGE = {"role": "user", "content": "Hallo"}
MAX_DATEIEN = 8  # je Tag; eine Datei hat beim 9B rund 250 MB (gemessen 22.12.2026: 1.551 Token, drei Zwischenstände zu 50 MB)
MAX_IM_SPEICHER = 4  # so viele davon ohne Kopie auf der Platte: gut 1 GB; mit Kopie liegt im Slot-Ordner nur ein Link
_RECHNEN, _ZEIT = ("rechne", "prozent"), ("datum", "zeit")
#: Was der Dienst in Ruhe vorrechnet, das Häufigste zuerst: (mit Dateien im Gespräch, Werkzeuge). Die Listen bestimmt der Kern je Frage (kern.werkzeuge_fuer); auf den Entwicklungssätzen decken sie mit und ohne
#: Dateien je 95 % der Fragen ab (Test), die ersten vier drei Viertel
HAEUFIG = tuple((mit, (*w, "daten", *(("buerodatei",) if mit else ()))) for w in ((), (*_RECHNEN, *_ZEIT), _ZEIT, _RECHNEN) for mit in (False, True))
STAND = ("modell", "server", "kontext", "kv")  # was außer dem Text übereinstimmen muss, damit ein gespeicherter Zustand gilt
RESERVE = 1024**3  # so viel bleibt auf der Platte frei: auf ihr liegen oft auch Protokolle und die Dateien der Gespräche
_KOPIE = re.compile(r"(vorspann-([0-9a-f]{16})-[0-9a-f]{16})-([0-9a-f]{16})\.(?:bin|json)(\.teil)?")


def _hash(x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _weg(p: Path) -> None:
    try:
        p.unlink(missing_ok=True)
    except OSError:  # schreibgeschützter Datenträger: die Datei bleibt liegen, geladen wird sie nicht
        pass


def _grund(e: OSError) -> str:
    if e.errno == errno.ENOSPC:
        return "zu wenig freier Platz"
    return "der Ordner ist nicht beschreibbar" if e.errno in (errno.EACCES, errno.EPERM, errno.EROFS) else e.strerror or type(e).__name__


def kommende_tage(heute: dt.date) -> list[dt.date]:
    """Der nächste Kalendertag; fällt er auf ein Wochenende, zuerst der nächste Montag: dann beginnt im Büro der nächste Arbeitstag."""
    morgen = heute + dt.timedelta(days=1)
    return [heute + dt.timedelta(days=7 - heute.weekday()), morgen] if morgen.weekday() >= 5 else [morgen]


def _platte_oeffnen(platte: Path, slot_ordner: Path, stand: dict | None) -> Path | None:
    """Der geprüfte Ordner für die Kopien, oder None mit einem Satz im Protokoll: der Dienst läuft dann ohne Kopie."""
    p, s = platte.resolve(), slot_ordner.resolve()
    if p == s or s in p.parents or p in s.parents:
        grund = "er überschneidet sich mit dem Slot-Ordner des Modellservers"
    elif not isinstance(stand, dict) or not all(stand.get(k) for k in STAND):
        grund = "Angaben zu Modell, Modellserver, Kontext oder KV-Typ fehlen"
    else:
        try:
            p.mkdir(mode=0o700, parents=True, exist_ok=True)
            if gehoert_mir(p):
                if os.name == "nt" or p.stat().st_mode & 0o077:
                    nur_ich(p)
                return p
            grund = "er gehört einem anderen Benutzer"
        except OSError as e:
            grund = _grund(e)
    print(f"Vorspann ohne Kopie auf der Platte, Ordner {platte}: {grund}. Nach einem Neustart rechnet der Dienst ihn neu.", file=sys.stderr, flush=True)
    return None


class Vorspann:
    def __init__(self, server, ordner: Path, neutral: Callable[..., tuple[tuple[str, list], ...]], heute: Callable[[], dt.date] = dt.date.today, platte: Path | None = None, stand: dict | None = None) -> None:
        """`neutral(tag=None)` liefert den Systemtext eines Tages (ohne Angabe: heute) ohne Angaben zur Person und das volle Werkzeugverzeichnis, einmal ohne und einmal mit Dateien im Gespräch.
        `platte`: der Ordner für Kopien, die einen Neustart überstehen; er braucht `stand` (siehe STAND)."""
        self.server, self.ordner, self.neutral, self.heute = server, Path(ordner), neutral, heute
        self._lock = threading.RLock()  # Reihe und Dateien im Slot-Ordner; auch während eines Ladens gehalten, weil der Modellserver die Datei dabei mehrmals öffnet
        self._am_slot: dict[int, str] = {}  # welcher Vorspann in welchem Slot steht
        self._reihe: list[str] = []  # Dateinamen, der zuletzt benutzte am Ende
        self.platz = MAX_IM_SPEICHER  # so viele Dateien kommen in den Slot-Ordner; sinkt, wenn er früher voll ist
        self.platte = _platte_oeffnen(Path(platte), self.ordner, stand) if platte else None
        self.schreibt = self.platte is not None
        self._stand = {**{k: str(stand[k]) for k in STAND}, "verzeichnis": _hash([w for _, w in neutral()])} if self.platte else {}  # ein neues Werkzeugverzeichnis macht auch die Kopien ungültig, deren Systemtext gleich blieb
        self._verworfen: set[str] = set()  # Kopien, die nicht gelten und sich vielleicht nicht löschen lassen
        self.aufraeumen()  # was ein abgestürzter Dienst im Slot-Ordner zurückließ, ist ungeprüft

    # ---- Namen ----
    @staticmethod
    def name(system: str, tools: list | None) -> str:
        return f"vorspann-{_hash(system)}-{_hash(tools or [])}.bin"

    def schluessel(self, messages: list[dict], tools: list | None) -> str:
        """Der Dateiname für diesen Anfang; leer, wenn er nicht nachweislich nur vom Programm stammt."""
        if not messages or messages[0].get("role") != "system":
            return ""
        for system, werkzeuge in self.neutral():
            if messages[0].get("content") == system and all(t in werkzeuge for t in tools or []):
                return self.name(system, tools)
        return ""

    def _link(self, name: str) -> Path:
        return self.ordner / name.replace(".bin", ".platte")

    def _kopie(self, name: str) -> tuple[Path, Path]:
        """Kopie und Beleg auf der Platte."""
        p = self.platte / f"{name[:-4]}-{_hash(self._stand)}"
        return p.with_name(p.name + ".bin"), p.with_name(p.name + ".json")

    # ---- Was da ist ----
    @property
    def aus(self) -> bool:
        """Nicht eine Datei passt in den Slot-Ordner (etwa 64 MB /dev/shm in einem Container ohne eigenes tmpfs): dann bringt der Vorspann nichts und würde nur Rechenzeit kosten."""
        return self.platz == 0

    def _im_speicher(self) -> list[str]:
        return [n for n in self._reihe if not self._link(n).is_symlink()]

    def voll(self) -> bool:
        with self._lock:
            return self.aus or bool(self._zu_viele())

    def _zu_viele(self) -> set[str]:
        """Was für eine weitere Datei weichen muss (die am längsten nicht benutzten): `platz` begrenzt die Dateien im Arbeitsspeicher, zusammen mit den Links bleiben es MAX_DATEIEN (oder ein höher
        eingestelltes `platz`)."""
        ram, hoechstens = self._im_speicher(), max(self.platz, MAX_DATEIEN)
        return {*self._reihe[: max(0, len(self._reihe) - hoechstens + 1)], *ram[: max(0, len(ram) - self.platz + 1)]}

    def geleert(self, slot: int) -> None:
        with self._lock:
            self._am_slot.pop(slot, None)

    def vorhanden(self, name: str) -> bool:
        with self._lock:
            return name in self._reihe or self._von_platte(name)

    def auf_platte(self, name: str) -> bool:
        """Kopie und Beleg liegen da und die Größe passt; der Inhalt wird erst vor dem ersten Laden geprüft."""
        if self.platte is None or name in self._verworfen:
            return False
        kopie, beleg = self._kopie(name)
        try:
            return json.loads(beleg.read_text(encoding="utf-8"))["bytes"] == kopie.stat().st_size
        except (OSError, ValueError, KeyError, TypeError):
            return False

    # ---- Laden, rechnen, ablegen ----
    def bereite(self, slot: int, leer: bool, leeren: Callable[[int], bool], messages: list[dict], tools: list | None, **kw) -> bool:
        """Vor einer Anfrage in `slot`: steht der passende Vorspann noch nicht dort, wird er geladen oder gerechnet und abgelegt. `leer`: im Slot steht nichts von einer Person. False: der Slot ließ sich nicht leeren,
        die Anfrage darf keinen Zustand wiederverwenden."""
        name = self.schluessel(messages, tools)
        with self._lock:
            if not name or self._am_slot.get(slot) == name:
                return True
            if self.vorhanden(name):
                if self._lade(slot, name):
                    self._merke(slot, name)
                    return True
                self._verworfen.add(name)
                self._loesche(name)
                leer = False
            elif self.aus:
                return True
        if not leer and not leeren(slot):
            return False
        self._schaffe_platz()
        self._rechne(slot, messages[0]["content"], tools, **kw)
        if self.server.save_slot(slot, name):
            self._merke(slot, name)
        else:  # kein Platz im Arbeitsspeicher oder Speichern abgeschaltet: der Slot ist trotzdem warm, eine halbe Datei bleibt nicht liegen
            self._loesche(name)
            with self._lock:
                self.platz = len(self._im_speicher())
            if self.aus:
                print(f"Vorspann abgeschaltet: der Slot-Ordner {self.ordner} nimmt keine Datei an (Platz prüfen). Der Dienst läuft weiter, die erste Antwort je Gespräch dauert länger.", file=sys.stderr, flush=True)
        return True

    def lege_zurueck(self, slot: int, tag: dt.date, mit_dateien: int, tools: list, **kw) -> None:
        """Die Fassung eines kommenden Tages rechnen und nur auf der Platte ablegen. `slot` gehört dem Dienst selbst. Zuerst wird die heutige Fassung geladen: Das Datum steht am Ende des Vorspanns, der Modellserver
        vergleicht Token für Token und liest nur ab seinem letzten Zwischenstand davor neu."""
        system, heutige = self.neutral(tag)[mit_dateien][0], self.name(self.neutral()[mit_dateien][0], tools)
        name = self.name(system, tools)
        with self._lock:
            if self._am_slot.get(slot) != heutige and self.vorhanden(heutige):
                self._lade(slot, heutige)
        self._rechne(slot, system, tools, **kw)
        if self.server.save_slot(slot, name):
            self._schreibe(name)
        else:
            self._schreibe_nicht_mehr("der Slot-Ordner nimmt keine Datei an")
        _weg(self.ordner / name)

    def _rechne(self, slot: int, system: str, tools: list | None, **kw) -> None:
        self.geleert(slot)
        self.server.complete([{"role": "system", "content": system}, NEUTRALE_FRAGE], tools=tools or None, max_tokens=1, slot=slot, cache=True, **kw)

    def _lade(self, slot: int, name: str) -> bool:
        link = self._link(name)
        return self.server.restore_slot(slot, link.name if link.is_symlink() else name)

    def _merke(self, slot: int, name: str) -> None:
        with self._lock:
            self._am_slot[slot] = name
            self._reihe = [n for n in self._reihe if n != name] + [name]
        self._loesche_alte()

    def _schaffe_platz(self) -> None:
        with self._lock:
            for n in self._zu_viele():
                self._loesche(n)

    def _heutige(self) -> set[str]:
        return {_hash(system) for system, _ in self.neutral()}

    def _loesche_alte(self) -> None:
        heutige = self._heutige()
        with self._lock:
            for n in [n for n in self._reihe if n.split("-")[1] not in heutige]:
                self._loesche(n)

    def _loesche(self, name: str) -> None:
        with self._lock:
            self._reihe = [n for n in self._reihe if n != name]
            for p in (self.ordner / name, self._link(name), *(self._kopie(name) if self.platte else ())):
                _weg(p)

    def aufraeumen(self) -> None:
        """Beginn und Ende des Dienstes: im Slot-Ordner bleibt kein Vorspann. Die Kopien auf der Platte bleiben für den nächsten Start."""
        with self._lock:
            self._reihe = []
            for p in self.ordner.glob("vorspann-*"):
                _weg(p)

    # ---- Platte ----
    def pflege(self) -> None:
        """Regelmäßig in Ruhe, immer aus demselben Faden: alte Tage, fremde Stände und Reste löschen, die heutigen Kopien bereitlegen, neue Vorspanne kopieren und im Slot-Ordner durch einen Link ersetzen."""
        self._loesche_alte()
        if self.platte is None:
            return
        heutige = self._heutige()
        gueltig = heutige | {_hash(system) for tag in kommende_tage(self.heute()) for system, _ in self.neutral(tag)}
        try:
            dateien = list(self.platte.iterdir())
        except OSError:
            dateien = []
        for p in dateien:
            if (m := _KOPIE.fullmatch(p.name)) is None:
                continue
            if m[4] or m[2] not in gueltig or m[3] != _hash(self._stand) or not self.auf_platte(m[1] + ".bin"):
                _weg(p)
            elif m[2] in heutige:
                self.vorhanden(m[1] + ".bin")
        with self._lock:
            offen = self._im_speicher()
        for name in offen:
            if self.schreibt and (self.auf_platte(name) or self._schreibe(name)):
                with self._lock:
                    if name in self._reihe and self._verlinke(name):
                        _weg(self.ordner / name)

    def _verlinke(self, name: str) -> bool:
        link = self._link(name)
        _weg(link)
        try:
            link.symlink_to(self._kopie(name)[0])
        except OSError:
            return False
        return True

    def _von_platte(self, name: str) -> bool:
        """Die Kopie prüfen und dem Modellserver als Link hinlegen. Was nicht genau passt, wird verworfen."""
        if not self.auf_platte(name):
            return False
        kopie, beleg = self._kopie(name)
        try:
            with kopie.open("rb") as f:
                echt = hashlib.file_digest(f, "sha256").hexdigest()
            passt = json.loads(beleg.read_text(encoding="utf-8")) == {**self._bindung(name), "bytes": kopie.stat().st_size, "sha256": echt}
        except (OSError, ValueError):
            passt = False
        if not passt:
            self._verworfen.add(name)
            self._loesche(name)
            return False
        self._schaffe_platz()
        if not self._verlinke(name):
            return False
        self._reihe.append(name)
        return True

    def _bindung(self, name: str) -> dict:
        _, system, werkzeuge = name[:-4].split("-")
        return {"systemtext": system, "werkzeuge": werkzeuge, **self._stand}

    def _schreibe(self, name: str) -> bool:
        """Slot-Datei auf die Platte kopieren: erst unter fremdem Namen, dann umbenennen, der Beleg zuletzt. Ein Abbruch hinterlässt nichts, was als Kopie gilt."""
        kopie, beleg = self._kopie(name)
        teile = [p.with_name(p.name + ".teil") for p in (kopie, beleg)]

        def neu(p: Path):
            _weg(p)
            return os.fdopen(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb")

        try:
            quelle = (self.ordner / name).open("rb")
        except OSError:  # inzwischen verdrängt
            return False
        try:
            with quelle:
                if shutil.disk_usage(self.platte).free < os.fstat(quelle.fileno()).st_size + RESERVE:
                    raise OSError(errno.ENOSPC, "")
                h, n = hashlib.sha256(), 0
                with neu(teile[0]) as f:
                    while block := quelle.read(8 * 1024 * 1024):
                        h.update(block)
                        n += f.write(block)
                    f.flush()
                    os.fsync(f.fileno())
            with neu(teile[1]) as f:
                f.write(json.dumps({**self._bindung(name), "bytes": n, "sha256": h.hexdigest()}).encode())
            os.replace(teile[0], kopie)
            os.replace(teile[1], beleg)
        except OSError as e:
            for p in teile:
                _weg(p)
            self._schreibe_nicht_mehr(_grund(e))
            return False
        self._verworfen.discard(name)
        return True

    def _schreibe_nicht_mehr(self, grund: str) -> None:
        self.schreibt = False
        print(f"Vorspann ohne weitere Kopien auf der Platte, Ordner {self.platte}: {grund}. Der Dienst läuft weiter; was dort fehlt, rechnet er nach einem Neustart neu.", file=sys.stderr, flush=True)
