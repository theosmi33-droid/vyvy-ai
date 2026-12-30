"""Der Index eines verknüpften Ordners (Volltext in Wortstücken und Vektoren in einer SQLite-Datei) und der Arbeitsprozess, der ihn füllt. Die Suche darauf: vyvy_core/ordner_rag.py.

    python -m vyvy_core.ordner_index      Auftrag als JSON auf der Standardeingabe; endet mit 0 (fertig), 3 (angehalten) oder 4 (Modell steht nicht bereit)

Gelesen wird nur über vyvy_core/mikro_lesen.py: Gesperrte Tabellen- und Personenzeilen kommen nie in den Index. Das Einlesen läuft in einem eigenen Prozess, damit sein Speicher samt Texterkennung und
Embedding-Modell vollständig frei wird, sobald er endet. Gelöschtes wird in der Datei überschrieben, nicht nur freigegeben."""

from __future__ import annotations

import array
import contextlib
import hashlib
import json
import math
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

from .betriebssystem import nur_ich, privater_ordner

VERSION = 1  # Aufbau der Abschnitte; eine andere Zahl baut den Index neu
ABSCHNITT_MAX = 1_200
KOPF_MAX = 200
VERSUCHE_MAX = 3  # so oft darf eine Datei den Arbeitsprozess mitreißen, dann gilt sie als nicht durchsucht
NACHSEHEN_S = 60  # so oft sieht auch ein langer Lauf neu in den Ordner
ANGEHALTEN = 3  # Endekennungen des Arbeitsprozesses
OHNE_MODELL = 4
KONFIGURATION = Path(__file__).resolve().parents[1] / "core" / "ordner_einbetter.json"
_DIREKT = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # nie über einen Proxy: Die Texte bleiben auf diesem Rechner


class OrdnerFehler(RuntimeError):
    pass


# ---------------------------------------------------------------- Embedding-Modell, nur für die Dauer eines Auftrags
@dataclass(frozen=True)
class Einbetter:
    """Wie das Embedding-Modell gestartet wird. `befehl` ist der Aufruf von llama-server ohne Modell und Anschluss; die Datei muss die festgelegte Prüfsumme haben."""

    befehl: tuple[str, ...]
    modell: str
    sha256: str
    argumente: tuple[str, ...] = ("--embedding", "--pooling", "cls", "-c", "2048", "-b", "1024", "-ub", "1024", "--cache-ram", "0", "--no-repack")
    threads: int = 0
    arbeitsordner: str | None = None
    start_frist_s: float = 60.0

    @classmethod
    def festgelegt(cls, befehl: list[str] | tuple[str, ...], modell: str | Path, **mehr) -> "Einbetter":
        """Mit der Prüfsumme aus core/ordner_einbetter.json."""
        summe = json.loads(KONFIGURATION.read_text(encoding="utf-8"))["sha256"]
        return cls(befehl=tuple(befehl), modell=str(modell), sha256=summe, **mehr)

    def pruefe(self) -> None:
        pfad = Path(self.modell)
        if not pfad.is_file():
            raise OrdnerFehler("Das Modell für die Ordnersuche fehlt.")
        stand = (str(pfad), pfad.stat().st_size, pfad.stat().st_mtime_ns)
        if stand not in _GEPRUEFT:
            h = hashlib.sha256()
            with pfad.open("rb") as f:
                for block in iter(lambda: f.read(1 << 22), b""):
                    h.update(block)
            _GEPRUEFT[stand] = h.hexdigest()
        if _GEPRUEFT[stand] != self.sha256:
            raise OrdnerFehler("Das Modell für die Ordnersuche hat nicht die festgelegte Prüfsumme und wird nicht benutzt.")

    @contextlib.contextmanager
    def server(self):
        """Startet llama-server auf 127.0.0.1, liefert „Text → Einheitsvektor“ und beendet den Prozess in jedem Fall."""
        self.pruefe()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            anschluss = s.getsockname()[1]
        threads = self.threads or max(1, (os.cpu_count() or 2) // 2)
        argv = [*self.befehl, "-m", str(Path(self.modell).resolve()), "-np", "1", "-t", str(threads), "--host", "127.0.0.1", "--port", str(anschluss), *self.argumente]
        p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=self.arbeitsordner)
        try:
            ende = time.monotonic() + self.start_frist_s
            while True:
                if p.poll() is not None or time.monotonic() > ende:
                    raise OrdnerFehler("Das Modell für die Ordnersuche startet nicht.")
                try:
                    with _DIREKT.open(f"http://127.0.0.1:{anschluss}/health", timeout=3) as r:
                        if r.status == 200:
                            break
                except OSError:
                    pass
                time.sleep(0.05)

            def ein(text: str) -> list[float]:
                anfrage = urllib.request.Request(f"http://127.0.0.1:{anschluss}/v1/embeddings", data=json.dumps({"input": text}).encode(), headers={"Content-Type": "application/json"})
                with _DIREKT.open(anfrage, timeout=120) as r:
                    v = json.load(r)["data"][0]["embedding"]
                n = math.sqrt(sum(x * x for x in v)) or 1.0
                return [x / n for x in v]

            yield ein
        finally:
            p.terminate()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()


_GEPRUEFT: dict[tuple, str] = {}


# ---------------------------------------------------------------- Abschnitte
def ueberschrift(zeile: str) -> bool:
    return zeile.startswith("§") or (len(zeile) < 70 and not zeile.rstrip().endswith((".", "!", "?", ":", ";", ",")))


def _stuecke(zeilen: list[dict]):
    """Eine Zeile, die allein länger ist als ein Abschnitt, wird an Satz- oder Wortgrenzen geteilt; der Ort bleibt."""
    for z in zeilen:
        rest = z["text"]
        while len(rest) > ABSCHNITT_MAX:
            kopf = rest[:ABSCHNITT_MAX]
            schnitt = max(kopf.rfind(". ") + 1, 0) or kopf.rfind(" ")
            schnitt = schnitt if schnitt > ABSCHNITT_MAX // 3 else ABSCHNITT_MAX
            yield {"ort": z["ort"], "text": rest[:schnitt].strip()}
            rest = rest[schnitt:].strip()
        if rest:
            yield {"ort": z["ort"], "text": rest}


def abschnitte(zeilen: list[dict]) -> list[dict]:
    """Abschnitte einer Datei bis 1.200 Zeichen, die an Zwischenüberschriften enden. Titel und Überschrift stehen in `kopf` und gehen nur in den Vektor."""
    aus: list[dict] = []
    titel = zeilen[0]["text"] if zeilen else ""
    kopf = ""
    for z in _stuecke(zeilen):
        text, neu = z["text"], ueberschrift(z["text"])
        if aus and not neu and len(aus[-1]["inhalt"]) + len(text) < ABSCHNITT_MAX:
            aus[-1]["inhalt"] += "\n" + text
            aus[-1]["zeilen"].append(z)
            continue
        if neu:
            kopf = text
        davor = " · ".join(dict.fromkeys(x for x in (titel, kopf) if x and x != text))
        aus.append({"zeilen": [z], "inhalt": text, "kopf": davor[:KOPF_MAX]})
    return aus


def namenswoerter(datei: str) -> str:
    return re.sub(r"[_./\\]+", " ", datei.rsplit(".", 1)[0])


# ---------------------------------------------------------------- Ordner und Index
def ordnerstand(ordner: Path) -> tuple[dict[str, tuple[int, int]], list[tuple[str, str]]]:
    """Die Dateien des Ordners mit Größe und Änderungszeit, und was nicht gelesen wird. Versteckte Dateien und Sperrdateien von Office zählen nicht mit."""
    dateien: dict[str, tuple[int, int]] = {}
    ausgelassen: list[tuple[str, str]] = []
    for wurzel, unter, namen in os.walk(ordner):  # folgt keinen Verknüpfungen
        unter[:] = sorted(u for u in unter if not u.startswith("."))
        for n in sorted([*namen, *(u for u in unter if os.path.islink(os.path.join(wurzel, u)))]):
            if n.startswith((".", "~$")):
                continue
            pfad = Path(wurzel) / n
            name = pfad.relative_to(ordner).as_posix()
            if pfad.is_symlink():
                ausgelassen.append((name, "Verknüpfung, wird nicht verfolgt"))
                continue
            try:
                s = pfad.stat()
            except OSError:
                ausgelassen.append((name, "nicht lesbar"))
                continue
            dateien[name] = (s.st_size, s.st_mtime_ns)
    return dateien, ausgelassen


def oeffne(db: Path, marke: str) -> sqlite3.Connection:
    """Öffnet oder legt den Index an. Passt der gespeicherte Stand (Aufbau, Modell) nicht, wird er verworfen."""
    privater_ordner(db.parent)
    neu = not db.exists()
    c = sqlite3.connect(db, timeout=60)
    c.execute("PRAGMA secure_delete = ON")
    c.execute("CREATE TABLE IF NOT EXISTS meta(schluessel TEXT PRIMARY KEY, wert TEXT)")
    alt = c.execute("SELECT wert FROM meta WHERE schluessel = 'marke'").fetchone()
    if alt and alt[0] != marke:
        c.close()
        loesche(db)
        return oeffne(db, marke)
    c.executescript("""
        CREATE TABLE IF NOT EXISTS datei(name TEXT PRIMARY KEY, bytes INTEGER, mtime INTEGER, zeilen INTEGER, gesperrt INTEGER, hinweise TEXT);
        CREATE TABLE IF NOT EXISTS abschnitt(id INTEGER PRIMARY KEY, datei TEXT, inhalt TEXT, zeilen TEXT, v BLOB);
        CREATE INDEX IF NOT EXISTS je_datei ON abschnitt(datei);
        CREATE TABLE IF NOT EXISTS versuch(name TEXT PRIMARY KEY, bytes INTEGER, mtime INTEGER, n INTEGER);
        CREATE TABLE IF NOT EXISTS gesehen(name TEXT PRIMARY KEY, bytes INTEGER, mtime INTEGER, seit REAL);
        CREATE VIRTUAL TABLE IF NOT EXISTS t USING fts5(text, tokenize='trigram');""")
    if sqlite3.sqlite_version_info >= (3, 42):
        c.execute("INSERT INTO t(t, rank) VALUES ('secure-delete', 1)")
    c.execute("INSERT OR IGNORE INTO meta VALUES ('marke', ?)", (marke,))
    c.commit()
    if neu or os.name != "nt":
        nur_ich(db)
    return c


def _leser() -> str:
    """Kennung des Dokumentlesers und seiner Sperren: Wird er strenger, darf nichts aus einem alten Index übrig bleiben."""
    h = hashlib.sha256()
    for teil in ("mikro_lesen.py", "personensperre.py", "tabellensperre.py"):
        h.update(Path(__file__).with_name(teil).read_bytes())
    return h.hexdigest()[:16]


def marke(einbetter: Einbetter) -> str:
    return f"{VERSION}:{einbetter.sha256}:{_leser()}"


def loesche(db: Path) -> None:
    for pfad in (db, db.with_name(db.name + "-journal"), db.with_name(db.name + ".halt")):
        pfad.unlink(missing_ok=True)


def _entferne(c: sqlite3.Connection, name: str) -> None:
    ids = c.execute("DELETE FROM t WHERE rowid IN (SELECT id FROM abschnitt WHERE datei = ?)", (name,)).rowcount
    c.execute("DELETE FROM abschnitt WHERE datei = ?", (name,))
    c.execute("DELETE FROM datei WHERE name = ?", (name,))
    if ids and sqlite3.sqlite_version_info < (3, 42):
        c.execute("INSERT INTO t(t) VALUES ('optimize')")  # ältere Fassungen behalten Gelöschtes sonst im Volltext


def _setze(c: sqlite3.Connection, name: str, stand: tuple[int, int], zeilen: int, gesperrt: int, hinweise: list[str], teile: list[tuple[dict, list[float]]]) -> None:
    """Eine Datei in einem Schritt ersetzen: ganz oder gar nicht."""
    with c:
        _entferne(c, name)
        for a, v in teile:
            i = c.execute("INSERT INTO abschnitt(datei, inhalt, zeilen, v) VALUES (?, ?, ?, ?)", (name, a["inhalt"], json.dumps(a["zeilen"], ensure_ascii=False), array.array("f", v).tobytes())).lastrowid
            c.execute("INSERT INTO t(rowid, text) VALUES (?, ?)", (i, namenswoerter(name) + "\n" + a["inhalt"]))
        c.execute("INSERT INTO datei VALUES (?, ?, ?, ?, ?, ?)", (name, *stand, zeilen, gesperrt, json.dumps(hinweise, ensure_ascii=False)))
        c.execute("DELETE FROM versuch WHERE name = ?", (name,))


def _vektor(ein, text: str) -> list[float] | None:
    """None, wenn das Modell genau diesen Text ablehnt (zu lang); ein toter Modellserver wirft weiter."""
    for versuch in (text, text[:len(text) // 2]):
        try:
            return ein(versuch)
        except urllib.error.HTTPError:
            continue
    return None


def _sichte(c: sqlite3.Connection, ordner: Path) -> list[tuple[str, tuple[int, int]]]:
    """Gelöschtes aus dem Index nehmen und liefern, was zu lesen ist: zuerst, was zuletzt dazugekommen oder geändert worden ist. So wartet eine neue Datei nicht auf das Ende eines langen ersten Laufs."""
    dateien, _ = ordnerstand(ordner)
    alt = {n: (b, m) for n, b, m in c.execute("SELECT name, bytes, mtime FROM datei")}
    gesehen = {n: ((b, m), t) for n, b, m, t in c.execute("SELECT name, bytes, mtime, seit FROM gesehen")}
    jetzt, seit = time.time(), {}
    with c:
        for name in alt.keys() - dateien.keys():
            _entferne(c, name)
        for name in gesehen.keys() - dateien.keys():
            c.execute("DELETE FROM gesehen WHERE name = ?", (name,))
        for name, in c.execute("SELECT name FROM versuch").fetchall():
            if name not in dateien:
                c.execute("DELETE FROM versuch WHERE name = ?", (name,))
        for name, stand in dateien.items():
            if name in gesehen and gesehen[name][0] == stand:
                seit[name] = gesehen[name][1]
            else:
                seit[name] = jetzt
                c.execute("INSERT OR REPLACE INTO gesehen VALUES (?, ?, ?, ?)", (name, *stand, jetzt))
    return [(n, dateien[n]) for n in sorted((n for n in dateien if alt.get(n) != dateien[n]), key=lambda n: (-seit[n], n))]


def aktualisiere(ordner: Path, db: Path, einbetter: Einbetter, halt=lambda: False) -> bool:
    """Liest neue und geänderte Dateien und entfernt gelöschte. `halt` wird vor jeder Datei gefragt; False heißt angehalten, True fertig."""
    from . import mikro_lesen as L

    c = oeffne(db, marke(einbetter))
    try:
        offen, gesichtet = _sichte(c, ordner), time.monotonic()
        if not offen:
            return True
        if halt():
            return False
        with einbetter.server() as ein:
            while offen:
                if halt():
                    return False
                if time.monotonic() - gesichtet >= NACHSEHEN_S:
                    offen, gesichtet = _sichte(c, ordner), time.monotonic()
                    continue
                name, stand = offen.pop(0)
                if not (ordner / name).is_file():
                    continue  # inzwischen gelöscht; das nächste Nachsehen räumt auf
                v = c.execute("SELECT n FROM versuch WHERE name = ? AND bytes = ? AND mtime = ?", (name, *stand)).fetchone()
                n = (v[0] if v else 0) + 1
                if n > VERSUCHE_MAX:
                    _setze(c, name, stand, 0, 0, [f"{name}: ließ sich nicht einlesen und wurde nicht durchsucht."], [])
                    continue
                with c:
                    c.execute("INSERT OR REPLACE INTO versuch VALUES (?, ?, ?, ?)", (name, *stand, n))
                u = L.lies([ordner / name])
                zeilen = [{"ort": z["ort"], "text": z["text"]} for z in u.zeilen]
                teile, hinweise = [], u.hinweise
                for a in abschnitte(zeilen):
                    vektor = _vektor(ein, (a["kopf"] + "\n" if a["kopf"] else "") + a["inhalt"])
                    if vektor is None:
                        hinweise = [*hinweise, f"{name}: Ein Abschnitt ließ sich nicht aufnehmen und wird nicht durchsucht."]
                        continue
                    teile.append((a, vektor))
                _setze(c, name, stand, len(zeilen), u.gesperrt, hinweise, teile)
        return True
    finally:
        c.close()


# ---------------------------------------------------------------- Arbeitsprozess
def auftrag(ordner: Path, db: Path, einbetter: Einbetter, halt: Path) -> str:
    return json.dumps({"ordner": str(ordner), "db": str(db), "halt": str(halt), "einbetter": asdict(einbetter), "eltern": os.getpid()})


def main() -> int:
    a = json.loads(sys.stdin.read())
    e = a["einbetter"]
    einbetter = Einbetter(**{**e, "befehl": tuple(e["befehl"]), "argumente": tuple(e["argumente"])})
    halt, eltern = Path(a["halt"]), a["eltern"]
    with contextlib.suppress(AttributeError, OSError):
        os.nice(10)  # die Arbeit am Rechner geht vor
    try:
        fertig = aktualisiere(Path(a["ordner"]), Path(a["db"]), einbetter, lambda: halt.exists() or os.getppid() != eltern)
    except OrdnerFehler:
        return OHNE_MODELL
    return 0 if fertig else ANGEHALTEN


if __name__ == "__main__":
    sys.exit(main())
