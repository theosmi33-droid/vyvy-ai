"""Die Suche in einem verknüpften Ordner, hinter dem Vertrag aus vyvy_core/rag.py. Nur für den Fall, dass die einbindende Anwendung keinen eigenen Index hat (`waehle_adapter`).

Volltext und Vektoren je Mandant in einer SQLite-Datei (vyvy_core/ordner_index.py), gleich gewichtet gemischt (Reciprocal Rank Fusion). Treffer sind Stellen mit Datei, Seite und Zeile; keine Antwort.
Gelesen wird in zwei Stufen: zuerst die bestplatzierten Stellen (rund 2.000 Zeichen), die übrigen nur, wenn das Modell dort nichts findet. Zusammen ist es dasselbe Fenster wie in einem Durchgang.
Eine Frage beendet zuerst den Arbeitsprozess, der gerade einliest (nach der laufenden Datei); erst danach startet er wieder. Während das Sprachmodell antwortet, belegt das Einlesen damit keinen Speicher.

Gesperrt ist alles, was nicht ausdrücklich freigegeben wurde. `verknuepfe` nennt nur den Ordner, in dem freigegeben werden darf; gelesen, gezählt und gesucht wird erst, was `gib_frei` freigibt (einzelne
Arbeitsordner darin oder „.“ für alles). Personal-, Lohn- und Gesundheitsordner gehören nicht dazu; das sagt die Oberfläche vor der Freigabe. `widerrufe` nimmt eine Freigabe zurück und das Gelesene aus dem Index.
Die Freigaben stehen neben dem Index und überdauern einen Neustart; lassen sie sich nicht lesen oder gehören sie zu einem anderen Ordner, ist nichts freigegeben.
Wahlweise ersetzt eine Zusatz-Maske für feste Muster (vyvy_core/maske.py) Anschrift, Telefon, IBAN, Geburtsdatum und Kennnummern vor dem Index. Sie ist keine Sperre für Lohn- oder Gesundheitsangaben.

Im Dienst nur mit --ordner (vyvy_core/dienst.py).

    ordner = OrdnerRag(ablage, einbetter, mandant="m1", rollen=frozenset({"buero"}))
    ordner.verknuepfe(pfad); ordner.gib_frei("Rechnungen"); ordner.indexiere_start()
    antworte(ordner, modell, wer, "Wie lange ist die Kündigungsfrist?", "2026-12-28")
"""

from __future__ import annotations

import array
import contextlib
import hashlib
import json
import math
import os
import re
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import maske as M
from . import mikro_fundstelle as MF
from . import ordner_index as I
from . import personensperre as PS
from . import win_job
from .auth import Identity
from .betriebssystem import nur_ich, privater_ordner
from .fundstelle import _ort
from .llm import Abgebrochen
from .mikro_lesen import Unterlagen
from .rag import Passage, RagAdapter

KEIN_TREFFER = "In den durchsuchten Dateien nicht gefunden."
NOCH_NICHT = "noch nicht eingelesen"
WIRD_EINGELESEN = "Der Ordner wird noch eingelesen. Bitte gleich noch einmal fragen."
NICHT_VERKNUEPFT = "Für diese Anmeldung ist kein Ordner verknüpft."
NICHTS_FREIGEGEBEN = "Noch ist kein Ordner freigegeben. Es wird nichts gelesen."
FREIGABE_GEAENDERT = "Die Freigabe wurde während der Suche geändert. Bitte noch einmal fragen."
MASKE_FEHLT = "Die Zusatz-Maske ist eingeschaltet, lässt sich aber nicht starten. Es wird nichts eingelesen."
ORDNER_MAX, ORDNER_TIEFE = 200, 2  # so viele Unterordner werden zur Freigabe angeboten
RRF_K = 60
STELLEN = 40  # so viele Abschnitte holt `antworte`; ans Modell gehen die ersten, die in sein Fenster passen
FENSTER_MAX = 6_000  # Zeichen der ganzen Anfrage: 6.000 und 7.000 finden gleich viele nötige Zeilen (133 von 160, Lauf 52443967621)
FENSTER_MIN = 3_000  # auf sehr langsamen Rechnern: lieber weniger Stellen (121 bis 123 von 160) als gar keine Antwort
ZIEL_S = 80  # so lange soll eine Auswahl dauern, mit Reserve zur Frist
STUFE_1 = 2_400  # Zeichen der Stellen, die zuerst allein gelesen werden: bis zu zwei ganze Abschnitte
VORSCHAU_STELLEN, VORSCHAU_ZEILEN = 3, 2
ABGLEICH_S = 120  # so oft sieht der Dienst nach; bis 300 s (Kriterium 2.2) bleiben damit 180 s zum Einlesen
_TEILWEISE = ("nicht gelesen", "nicht durchsucht", "ungelesen", "nicht gezeigt")
_STOPP = frozenset("""der die das den dem des ein eine einen einem einer eines und oder aber auch als am an auf aus bei beim bin bis da dass denn dies diese dieser dieses doch dort du durch er es für
gibt hat habe haben hier ich ihr ihre im in ins ist kann können man mein meine mit muss müssen nach nicht noch nun nur ob ohne sein seine sich sie sind so soll sollen über um uns unser unter vom von
vor wann war was weil welche welchem welchen welcher welches wem wen wer werden wie wieviel wird wir wo wohin wurde zu zum zur viel viele hoch lange oft gilt""".split())
_punkt = getattr(math, "sumprod", None) or (lambda a, b: sum(x * y for x, y in zip(a, b)))


def _wortstuecke(frage: str) -> list[str]:
    """Lange Wörter als ihre Stücke zu fünf Zeichen: So findet „Kündigungsfrist“ auch „Frist zur Kündigung“."""
    worte = [w for w in re.findall(r"[^\W_]+", frage.casefold()) if len(w) >= 3 and w not in _STOPP]
    return list(dict.fromkeys(w[i:i + 5] for w in worte for i in range(max(1, len(w) - 4))))


def _volltext(frage: str) -> str:
    return " OR ".join(f'"{s}"' for s in _wortstuecke(frage))


def _mische(*raenge: list[int]) -> list[tuple[int, float]]:
    punkte: dict[int, float] = {}
    for rang in raenge:
        for platz, i in enumerate(rang, 1):
            punkte[i] = punkte.get(i, 0.0) + 1.0 / (RRF_K + platz)
    return sorted(punkte.items(), key=lambda x: (-x[1], x[0]))


@dataclass
class Stand:
    """Was von dem Ordner durchsucht wird."""

    dateien: int = 0
    nicht: list[tuple[str, str]] = field(default_factory=list)  # (Datei, Grund)
    teilweise: list[tuple[str, str]] = field(default_factory=list)
    freigegeben: bool = True

    def wartet(self) -> int:
        return sum(grund == NOCH_NICHT for _, grund in self.nicht)

    def satz(self) -> str:
        if not self.freigegeben:
            return NICHTS_FREIGEGEBEN
        warten = f" Davon wird noch eingelesen: {self.wartet()}." if self.wartet() else ""
        teil = f" Nur teilweise durchsucht: {len(self.teilweise)} (unlesbare oder verborgene Teile)." if self.teilweise else ""
        if not self.nicht:
            alle = "Die eine Datei der freigegebenen Ordner wurde" if self.dateien == 1 else f"Alle {self.dateien} Dateien der freigegebenen Ordner wurden"
            return f"{alle} durchsucht.{teil}"
        return f"Nicht durchsucht: {len(self.nicht)} von {self.dateien} Dateien der freigegebenen Ordner.{warten}{teil}"


def fenster(bisher: int, zeichen: int, sekunden: float, status: str) -> int:
    """Wie viele Zeichen die nächste Ordnerfrage mitgibt: so viele, wie dieser Rechner zuletzt in `ZIEL_S` geschafft hat."""
    if status == "zeit":
        return FENSTER_MIN
    if status not in ("ok", "keine") or sekunden <= 0:
        return bisher
    return max(FENSTER_MIN, min(FENSTER_MAX, int(zeichen * ZIEL_S / sekunden)))


class OrdnerRag:
    """Ein Ordner je Mandant. Ohne `verknuepfe` und `gib_frei` wird nichts gelesen und kein Index angelegt."""

    def __init__(self, ablage: str | Path, einbetter: I.Einbetter, *, mandant: str, rollen: frozenset[str] = frozenset(), halt_frist_s: float = 60.0, maske: M.Maske | None = None) -> None:
        self.einbetter, self.mandant, self.rollen, self.halt_frist_s = einbetter, mandant, frozenset(rollen), halt_frist_s
        self.maske, self.maske_an = maske, False  # `maske`: wie die Zusatz-Maske gestartet würde; eingeschaltet wird sie mit `setze_maske`
        self.frei: list[str] = []
        self.stand_nr = 0  # zählt jede Änderung an Freigabe oder Maske: Eine Antwort, die dabei lief, gilt nicht
        name = hashlib.sha256(mandant.encode()).hexdigest()[:24]
        self.db = Path(ablage).resolve() / f"{name}.db"
        self._halt = self.db.with_name(self.db.name + ".halt")
        self._zustand = self.db.with_name(name + ".frei.json")
        self.ordner: Path | None = None
        self.fehler = ""
        self._bindung: win_job.Job | None = None
        self._sperre = threading.RLock()
        # Windows löscht keine offene Datei: Wer den Index liest, hält diese Sperre nur so lange, wie er offen ist; wer ihn bereinigt oder löscht, ebenso.
        self._index = threading.Lock()
        self._antworten = 0
        self._gewollt = False
        self._ende = False
        self._arbeiter: subprocess.Popen | None = None
        self.fenster = FENSTER_MAX

    # ------------------------------------------------------------ Verknüpfung
    def verknuepfe(self, ordner: str | Path) -> None:
        """Der Ordner, in dem freigegeben werden darf. Freigegeben ist danach nur, was für genau diesen Ordner schon freigegeben war."""
        pfad = Path(ordner).resolve()
        if not pfad.is_dir():
            raise I.OrdnerFehler("Der Ordner ist nicht vorhanden.")
        if self.db.is_relative_to(pfad):
            raise I.OrdnerFehler("Der Index darf nicht in dem durchsuchten Ordner liegen.")
        with self._sperre:
            if self.ordner == pfad:
                return
            self._gewollt = False
            self._haelt_an()
            gleich, self.frei, self.maske_an = self._lade(pfad)
            with self._index:
                if not gleich:
                    I.loesche(self.db)
                I.bereinige(self.db, self.frei)  # ein Index ohne Freigabe (ältere Fassung, anderer Ordner) bleibt nicht liegen
            self.ordner = pfad
            self.stand_nr += 1
            self._speichere()

    def _lade(self, pfad: Path) -> tuple[bool, list[str], bool]:
        """(gespeichert für diesen Ordner, Freigaben, Maske an). Fehlt die Datei oder ist sie nicht lesbar, ist nichts freigegeben."""
        try:
            doc = json.loads(self._zustand.read_text(encoding="utf-8"))
            ordner, frei, maske = doc["ordner"], doc["frei"], doc["maske"]
            if not (isinstance(ordner, str) and isinstance(frei, list) and all(isinstance(r, str) for r in frei) and isinstance(maske, bool)):
                raise ValueError("Aufbau")
        except FileNotFoundError:
            return False, [], False
        except (OSError, ValueError, KeyError, TypeError):
            return False, [], self.maske is not None  # unbekannt, ob die Maske an war: im Zweifel an
        if ordner != str(pfad):
            return False, [], maske
        return True, sorted(set(frei)), maske

    def _speichere(self) -> None:
        privater_ordner(self._zustand.parent)
        neu = self._zustand.with_name(self._zustand.name + ".neu")
        neu.write_text(json.dumps({"ordner": str(self.ordner), "frei": self.frei, "maske": self.maske_an}, ensure_ascii=False), encoding="utf-8")
        nur_ich(neu)  # wer diese Datei ändern kann, erweitert die Freigabe: unter Windows reicht chmod dafür nicht
        os.replace(neu, self._zustand)

    def freigaben(self) -> list[str]:
        return list(self.frei)

    def unterordner(self) -> list[str]:
        """Was zur Freigabe angeboten wird: der ganze Ordner („.“) und die Unterordner bis zur zweiten Ebene. Nur für die Person, nie für das Modell."""
        if self.ordner is None:
            return []
        aus = ["."]
        for wurzel, unter, _ in os.walk(self.ordner):  # folgt keinen Verknüpfungen
            rel = Path(wurzel).relative_to(self.ordner)
            unter[:] = sorted(u for u in unter if not u.startswith(".") and not os.path.islink(os.path.join(wurzel, u)))
            aus += [(rel / u).as_posix() for u in unter]
            if len(rel.parts) + 1 >= ORDNER_TIEFE:
                unter[:] = []
            if len(aus) >= ORDNER_MAX:
                break
        return aus[:ORDNER_MAX]

    def gib_frei(self, rel: str = ".") -> None:
        """Gibt einen Arbeitsordner (Pfad im verknüpften Ordner, „.“ für alles) zum Lesen frei. Nur auf ausdrückliche Anweisung der Person aufrufen."""
        with self._sperre:
            if self.ordner is None:
                raise I.OrdnerFehler("Es ist kein Ordner verknüpft.")
            if I.freigabeordner(self.ordner, rel) is None:
                raise I.OrdnerFehler("Diesen Ordner gibt es hier nicht.")
            if rel in self.frei:
                return
            self._aendere(sorted({*self.frei, rel}), self.maske_an)

    def widerrufe(self, rel: str | None = None) -> None:
        """Nimmt eine Freigabe zurück (ohne Angabe alle) und das daraus Gelesene aus dem Index. Eine Antwort, die gerade läuft, wird verworfen."""
        with self._sperre:
            if self.ordner is None:
                return
            self._aendere([] if rel is None else [r for r in self.frei if r != rel], self.maske_an)

    def setze_maske(self, an: bool) -> None:
        """Zusatz-Maske ein- oder ausschalten. Der Index wird verworfen und neu gelesen: Beim Einschalten darf nichts Unmaskiertes übrig bleiben."""
        with self._sperre:
            if an:
                if self.maske is None:
                    raise I.OrdnerFehler("Die Zusatz-Maske ist auf diesem Rechner nicht eingerichtet.")
                try:
                    self.maske.pruefe()
                except M.MaskenFehler as e:
                    raise I.OrdnerFehler(str(e)) from None
            if an == self.maske_an or self.ordner is None:
                return
            self._aendere(self.frei, an)

    def _aendere(self, frei: list[str], maske_an: bool) -> None:
        lief = self._gewollt or self.liest_ein()
        self._gewollt = False
        self._haelt_an()
        if maske_an != self.maske_an:
            with self._index:
                I.bereinige(self.db, [])
        self.frei, self.maske_an, self.fehler = frei, maske_an, ""
        self.stand_nr += 1
        self._speichere()
        with self._index:
            I.bereinige(self.db, frei)
        if lief and frei:
            self.indexiere_start()

    def _marke(self) -> str:
        return I.marke(self.einbetter, "ohne" if not self.maske_an else self.maske.kennung() if self.maske else "fehlt")

    def _oeffne(self) -> sqlite3.Connection:
        return I.oeffne(self.db, self._marke())

    def halte(self) -> None:
        """Ende des Programms: Arbeitsprozess beenden, der Index bleibt für den nächsten Start."""
        with self._sperre:
            self._gewollt, self._ende = False, True
            self._haelt_an()

    def trenne(self) -> None:
        """Ordner abgewählt: Arbeitsprozess beenden, Index und Freigaben löschen. Nach einem Neustart der Anwendung löscht auch `trenne` ohne vorheriges `verknuepfe`."""
        with self._sperre:
            self._gewollt = False
            self._haelt_an()
            self.stand_nr += 1
            with self._index:
                I.bereinige(self.db, [])
                I.loesche(self.db)
            self._zustand.unlink(missing_ok=True)
            self.ordner, self.frei, self.maske_an = None, [], False

    # ------------------------------------------------------------ Einlesen
    def indexiere_start(self) -> None:
        """Neue und geänderte Dateien der freigegebenen Ordner im Hintergrund einlesen. Läuft gerade eine Antwort, beginnt das Einlesen danach."""
        with self._sperre:
            if self.ordner is None or not self.frei:
                return
            if self.maske_an and self.maske is None:
                self._gewollt, self.fehler = False, MASKE_FEHLT
                return
            self._gewollt, self.fehler = True, ""
            if not self._antworten:
                self._startet()

    def abgleich(self) -> bool:
        """Für den regelmäßigen Blick in den Ordner: Einlesen starten, wenn sich Namen, Größen oder Änderungszeiten vom Index unterscheiden. True heißt: Es steht etwas an.
        Wartet nie: Hält gerade jemand die Sperre, etwa eine Frage, die den Arbeitsprozess beendet, gilt der nächste Blick."""
        if not self._sperre.acquire(blocking=False):
            return False
        try:
            if self.ordner is None or self._ende or not self.frei or self.maske_an and self.maske is None:
                return False
            self._beendet()
            if not (self.liest_ein() or self._gewollt or self._veraltet()):
                return False
            self.indexiere_start()
            return True
        finally:
            self._sperre.release()

    def _veraltet(self) -> bool:
        da, _ = I.ordnerstand(self.ordner, self.frei)
        with self._index, contextlib.closing(self._oeffne()) as c:
            bekannt = {n: (b, m) for n, b, m in c.execute("SELECT name, bytes, mtime FROM datei")}
            return bekannt != da or any(n not in da for n, in c.execute("SELECT name FROM versuch UNION SELECT name FROM gesehen"))  # auch der Name einer gelöschten Datei verschwindet

    def liest_ein(self) -> bool:
        p = self._arbeiter
        return p is not None and p.poll() is None

    def warte(self, frist_s: float | None = None) -> bool:
        """Wartet, bis das Einlesen endet. True nur, wenn alles eingelesen ist; bei einem Fehler steht er in `fehler`."""
        p = self._arbeiter
        if p is not None:
            try:
                p.wait(frist_s)
            except subprocess.TimeoutExpired:
                return False
        with self._sperre:
            self._beendet()
        return not self.fehler and not self._gewollt

    def _startet(self) -> None:
        if self.liest_ein():
            return
        self._beendet()
        if not self._gewollt:
            return
        self._halt.unlink(missing_ok=True)
        wurzel = str(Path(__file__).resolve().parents[1])
        umgebung = {**os.environ, "PYTHONPATH": os.pathsep.join(x for x in (wurzel, os.environ.get("PYTHONPATH", "")) if x)}
        privater_ordner(self.db.parent)
        p = subprocess.Popen([sys.executable, "-m", "vyvy_core.ordner_index"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=umgebung,
                             start_new_session=True)  # eigene Prozessgruppe: beim Abbruch gehen Texterkennung und Modell mit
        assert p.stdin is not None
        # Windows kennt keine Prozessgruppe, die sich am Stück beenden lässt: ein Job-Objekt nimmt Texterkennung und Modell mit, auch wenn dieses Programm selbst endet
        self._bindung = win_job.confine(p.pid, 0, ohne_grenze=True)["job"] if win_job.available() else None
        p.stdin.write(I.auftrag(self.ordner, self.db, self.einbetter, self._halt, self.frei, self.maske if self.maske_an else None).encode())
        p.stdin.close()
        self._arbeiter = p

    def _beendet(self) -> None:
        """Ergebnis eines beendeten Arbeitsprozesses übernehmen."""
        p = self._arbeiter
        if p is None or p.poll() is None:
            return
        self._arbeiter = None
        self._loese()
        if p.returncode == 0:
            self._gewollt = False
        elif p.returncode != I.ANGEHALTEN and p.returncode >= 0:  # abgebrochen (negativ) wird später fortgesetzt, ein Fehler nicht
            self._gewollt = False
            self.fehler = {I.OHNE_MODELL: "Das Modell für die Ordnersuche steht nicht bereit.", I.OHNE_MASKE: MASKE_FEHLT}.get(p.returncode, "Das Einlesen ist fehlgeschlagen.")

    def _loese(self) -> None:
        if self._bindung is not None:
            self._bindung.close()
            self._bindung = None

    def _haelt_an(self) -> None:
        """Arbeitsprozess nach der laufenden Datei beenden; nach Ablauf der Frist samt Kindprozessen abbrechen. Danach ist sein Speicher frei."""
        p = self._arbeiter
        if p is None:
            return
        if p.poll() is None:
            self._halt.touch()
            try:
                p.wait(self.halt_frist_s)
            except subprocess.TimeoutExpired:
                if hasattr(os, "killpg"):
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(p.pid, signal.SIGKILL)
                else:
                    self._loese()
                    p.kill()
                p.wait()
                self._arbeiter = None  # abgebrochen, kein Fehler: wird später fortgesetzt (unter Windows ist die Endekennung dabei positiv)
                self._loese()
        self._beendet()
        self._halt.unlink(missing_ok=True)

    @contextlib.contextmanager
    def antwortet(self):
        """Um die ganze Antwort legen: Solange ein solcher Block offen ist, läuft kein Einlesen."""
        with self._sperre:
            self._antworten += 1
            try:
                self._haelt_an()
            except BaseException:
                self._antworten -= 1
                raise
        try:
            yield
        finally:
            with self._sperre:
                self._antworten -= 1
                if not self._antworten and self._gewollt:
                    self._startet()

    # ------------------------------------------------------------ Vertrag RagAdapter
    def capabilities(self) -> dict[str, bool]:
        return {"fulltext": True, "semantic": True, "metadata_filter": False, "update": True, "delete": True, "live_data": False, "conversation_memory": False}

    def darf(self, who: Identity) -> bool:
        return self.ordner is not None and who.tenant == self.mandant and (not self.rollen or bool(self.rollen & who.roles))

    def search(self, who: Identity, query: str, *, k: int = 8, filters: dict | None = None) -> list[Passage]:
        if filters:
            raise ValueError("Die Ordnersuche kennt keine Filter.")
        if not self.darf(who) or not query.strip() or not self.frei:
            return []
        with self.antwortet():
            nr = self.stand_nr
            with self._index:
                if not self.db.is_file():
                    return []
                da, _ = I.ordnerstand(self.ordner, self.frei)  # was nicht (mehr) freigegeben ist, wird nie gezeigt, auch wenn es noch im Index stünde
                ids, werte = [], []
                with contextlib.closing(self._oeffne()) as c:
                    aktuell = {n for n, b, m in c.execute("SELECT name, bytes, mtime FROM datei") if da.get(n) == (b, m)}  # Gelöschtes und Geändertes wird nie gezeigt
                    for i, datei, blob in c.execute("SELECT id, datei, v FROM abschnitt ORDER BY id"):
                        if datei in aktuell:
                            v = array.array("f")
                            v.frombytes(blob)
                            ids.append(i)
                            werte.append(v)
            if not ids:
                return []
            with self.einbetter.server() as ein:
                q = array.array("f", ein(query))
            naehe = [_punkt(q, v) for v in werte]
            vektor = [ids[j] for j in sorted(range(len(ids)), key=lambda j: (-naehe[j], ids[j]))]
            anfrage, gueltig = _volltext(query), set(ids)
            with self._index:
                if self.stand_nr != nr or not self.db.is_file():  # Freigabe während des Einbettens geändert: nichts davon zeigen
                    return []
                with contextlib.closing(self._oeffne()) as c:
                    volltext = [i for (i,) in c.execute("SELECT rowid FROM t WHERE t MATCH ? ORDER BY bm25(t), rowid", (anfrage,)) if i in gueltig] if anfrage else []
                    return [self._passage(c, i, punkte) for i, punkte in _mische(volltext, vektor)[:k]]

    def _passage(self, c: sqlite3.Connection, i: int, punkte: float) -> Passage:
        datei, inhalt, zeilen = c.execute("SELECT datei, inhalt, zeilen FROM abschnitt WHERE id = ?", (i,)).fetchone()
        if any(PS.dateiname_verraet(teil) for teil in datei.split("/")):  # der Name allein sagt schon etwas über eine Person: er geht nicht an das Modell
            datei = f"Datei {c.execute('SELECT rowid FROM datei WHERE name = ?', (datei,)).fetchone()[0]} (Name nicht gezeigt)"
        elif self.maske_an:
            datei = M.name_maskieren(datei)
        zeilen = [{"datei": datei, "ort": z["ort"], "text": z["text"]} for z in json.loads(zeilen)]
        return Passage(doc_id=datei, source_ref=f"{datei}, {_ort(zeilen[0])}", text=inhalt, score=punkte, tenant=self.mandant, allowed_roles=self.rollen, meta={"abschnitt": i, "zeilen": zeilen, "name": c.execute("SELECT datei FROM abschnitt WHERE id = ?", (i,)).fetchone()[0]})  # "name" bleibt im Programm: unter ihm stehen die Hinweise

    # ------------------------------------------------------------ Was nicht durchsucht wird
    def _hinweise(self) -> dict[str, tuple[tuple[int, int], int, int, list[str]]]:
        with self._index:
            if not self.db.is_file() or not self.frei:
                return {}
            with contextlib.closing(self._oeffne()) as c:
                return {n: ((b, m), z, g, json.loads(h)) for n, b, m, z, g, h in c.execute("SELECT name, bytes, mtime, zeilen, gesperrt, hinweise FROM datei")}

    def stand(self, who: Identity) -> Stand:
        if not self.darf(who):
            return Stand()
        if not self.frei:
            return Stand(freigegeben=False)
        da, ausgelassen = I.ordnerstand(self.ordner, self.frei)
        bekannt = self._hinweise()
        s = Stand(dateien=len(da) + len(ausgelassen), nicht=list(ausgelassen))
        for name, stand in da.items():
            eintrag = bekannt.get(name)
            if eintrag is None or eintrag[0] != stand:
                s.nicht.append((name, NOCH_NICHT))
                continue
            _, zeilen, gesperrt, hinweise = eintrag
            fehlt = [h for h in hinweise if any(x in h for x in _TEILWEISE)]
            if not zeilen:
                s.nicht.append((name, hinweise[0] if hinweise else "kein lesbarer Text"))
            elif fehlt or gesperrt:
                s.teilweise.append((name, fehlt[0] if fehlt else "gesperrte Zeilen"))
        return s


def waehle_adapter(anwendung: RagAdapter | None, ordner: OrdnerRag) -> RagAdapter:
    """Hat die einbindende Anwendung einen eigenen Index, gilt nur dieser; die Ordnersuche liest und legt dann nichts an."""
    if anwendung is not None and any(anwendung.capabilities().get(x) for x in ("fulltext", "semantic")):
        ordner.trenne()
        return anwendung
    return ordner


def _zeilen(passagen: list[Passage]) -> list[dict]:
    """Je Datei in ihrer Reihenfolge, damit ein umbrochener Satz zusammenbleibt."""
    return [z for p in sorted(passagen, key=lambda x: (x.doc_id, x.meta["abschnitt"])) for z in p.meta["zeilen"]]


def passende(passagen: list[Passage], frage: str, davor: list[str], heute: str, grenze: int = FENSTER_MAX) -> list[Passage]:
    """Die bestplatzierten Stellen, die zusammen in das Fenster des Modells passen, in ihrer Rangfolge."""
    gewaehlt: list[Passage] = []
    for p in passagen:
        if sum(len(m["content"]) for m in MF.nachrichten(_zeilen([*gewaehlt, p]), frage, davor, heute)) > min(grenze, MF.MAX_ZEICHEN):
            continue  # eine spätere, kürzere Stelle passt vielleicht noch
        gewaehlt.append(p)
    return gewaehlt


def unterlagen(passagen: list[Passage], frage: str, davor: list[str], heute: str, grenze: int = FENSTER_MAX) -> Unterlagen:
    return Unterlagen(zeilen=_zeilen(passende(passagen, frage, davor, heute, grenze)))


def auszug(zeilen: list[dict], frage: str, passt: Callable[[list[dict]], bool], *, einbetter=None, kopfzeilen: int = 3) -> list[dict]:
    """Aus langen mitgegebenen Dateien: je Datei die ersten Zeilen, dazu die Abschnitte in der Rangfolge der Ordnersuche (Wortstücke und, wenn vorhanden, Vektoren), solange `passt`.
    Nur ganze, unveränderte Zeilen in ihrer Reihenfolge: Jede Fundstelle bleibt wörtlich."""
    ort = lambda z: (z["datei"], json.dumps(z["ort"], sort_keys=True))
    je_datei: dict[str, list[int]] = {}
    for i, z in enumerate(zeilen):
        je_datei.setdefault(z["datei"], []).append(i)
    teile: list[tuple[list[int], str]] = []  # (Zeilennummern, Text für den Vergleich)
    for datei, nummern in je_datei.items():
        for a in I.abschnitte([{"ort": zeilen[i]["ort"], "text": zeilen[i]["text"]} for i in nummern]):
            orte = {(datei, json.dumps(z["ort"], sort_keys=True)) for z in a["zeilen"]}
            teile.append(([i for i in nummern if ort(zeilen[i]) in orte], f"{a['kopf']}\n{a['inhalt']}"))
    stuecke = _wortstuecke(frage)
    treffer = [sum(s in text.casefold() for s in stuecke) for _, text in teile]
    raenge = [sorted((j for j in range(len(teile)) if treffer[j]), key=lambda j: (-treffer[j], j))]
    if einbetter is not None and teile:
        try:
            with einbetter.server() as ein:
                q = array.array("f", ein(frage))
                naehe = [_punkt(q, array.array("f", ein(text))) for _, text in teile]
            raenge.append(sorted(range(len(teile)), key=lambda j: (-naehe[j], j)))
        except (I.OrdnerFehler, OSError):
            pass  # ohne Vektoren zählt die Wortsuche allein
    folge = [j for j, _ in _mische(*raenge)]
    folge += [j for j in range(len(teile)) if j not in set(folge)]
    gewaehlt = {i for nummern in je_datei.values() for i in nummern[:kopfzeilen]}
    for j in folge:
        mehr = gewaehlt | set(teile[j][0])
        if mehr != gewaehlt and passt([zeilen[i] for i in sorted(mehr)]):
            gewaehlt = mehr
    return [zeilen[i] for i in sorted(gewaehlt)]


def stufen(passagen: list[Passage], erste_zeichen: int) -> list[list[Passage]]:
    """Die ersten Stellen der Rangfolge bis `erste_zeichen` (mindestens eine), dann alle übrigen."""
    n, menge = 0, 0
    for p in passagen:
        if n and menge + len(p.text) > erste_zeichen:
            break
        n, menge = n + 1, menge + len(p.text)
    return [passagen[:n], passagen[n:]] if passagen[n:] else [passagen]


def vorschau(passagen: list[Passage], frage: str) -> list[dict]:
    """Was die Suche allein schon weiß: aus den besten Stellen die Zeilen mit den meisten Wortanfängen der Frage. Ungeprüft, wörtlich, nur freigegebene Zeilen (nur solche stehen im Index)."""
    worte, aus = MF._staemme(frage), []
    for p in passagen[:VORSCHAU_STELLEN]:
        z = p.meta["zeilen"]
        beste = sorted(range(len(z)), key=lambda i: (-len(worte & MF._staemme(z[i]["text"])), i))[:VORSCHAU_ZEILEN]
        aus += [{"stelle": f"{z[i]['datei']}, {_ort(z[i])}", "text": z[i]["text"]} for i in sorted(beste)]
    return aus


def antworte(ordner: OrdnerRag, modell, who: Identity, frage: str, heute: str, davor: list[str] | None = None, frist: float = MF.FRIST_S, *, abbruch: threading.Event | None = None, melde=None,
             stufe1: int | None = STUFE_1) -> MF.Ergebnis:
    """Suchen und Fundstellen wählen, während nichts eingelesen wird. Jede Antwort nennt, was nicht durchsucht wurde.
    `melde` bekommt den Fortgang (suchen, vorschau, lesen, fortschritt); `abbruch` beendet mit `Abgebrochen`. `stufe1=None` liest alles in einem Durchgang."""
    davor = list(davor or [])
    melde = melde or (lambda m: None)
    if not ordner.darf(who):
        return MF.Ergebnis("keine", NICHT_VERKNUEPFT, [])
    nr = ordner.stand_nr  # ändert sich die Freigabe unterwegs, geht nichts mehr an das Modell und keine Antwort an die Person
    geaendert = MF.Ergebnis("keine", FREIGABE_GEAENDERT, [])
    if not ordner.freigaben():
        return MF.Ergebnis("keine", NICHTS_FREIGEGEBEN, [])
    with ordner.antwortet():
        melde({"art": "suchen"})
        passagen = passende(ordner.search(who, frage, k=STELLEN), frage, davor, heute, ordner.fenster)
        if ordner.stand_nr != nr:
            return geaendert
        if abbruch is not None and abbruch.is_set():
            raise Abgebrochen("abgebrochen")
        if passagen:
            melde({"art": "vorschau", "stellen": vorschau(passagen, frage)})
        stand = ordner.stand(who)
        bekannt = ordner._hinweise()
        teile = stufen(passagen, stufe1) if stufe1 else [passagen]
        beginn, zeichen, gelesen = time.perf_counter(), 0, []  # unter Windows misst monotonic nur auf 16 Millisekunden
        for n, teil in enumerate(teile, 1):
            if ordner.stand_nr != nr:
                return geaendert
            u = Unterlagen(zeilen=_zeilen(teil))
            gelesen += [p.meta["name"] for p in teil]
            u.hinweise = [stand.satz(), *[h for d in dict.fromkeys(gelesen) if d in bekannt for h in bekannt[d][3] if "Texterkennung gelesen" in h]]
            if u.zeilen:
                melde({"art": "lesen", "stufe": n, "stufen": len(teile)})
                zeichen += sum(len(m["content"]) for m in MF.nachrichten(u.zeilen, frage, davor, heute))
            erg = MF.antworte(modell, u, frage, davor, heute, max(1.0, frist - (time.perf_counter() - beginn)), abbruch, lambda g, t: melde({"art": "fortschritt", "gelesen": g, "gesamt": t}))
            if erg.status != "keine":
                break
        if ordner.stand_nr != nr:
            return geaendert
        if zeichen:
            ordner.fenster = fenster(ordner.fenster, zeichen, time.perf_counter() - beginn, erg.status)
    if erg.status in ("keine", "nichts_lesbar"):
        kopf = WIRD_EINGELESEN if stand.wartet() and not gelesen and not ordner.fehler else KEIN_TREFFER  # wo noch nichts gelesen ist, wurde auch nichts „nicht gefunden“
        return MF.Ergebnis("keine", "\n\n".join([kopf, "Zu beachten:\n" + "\n".join(f"- {h}" for h in u.hinweise)]), [], hinweise=tuple(u.hinweise))
    if not ordner.maske_an:  # ein Dateiname, der dem Modell verborgen blieb, steht der Person in den Stellen ihrer eigenen Dateien
        echt = {p.doc_id: p.meta["name"] for p in passagen}
        erg = erg._replace(stellen=tuple({**s, "datei": echt.get(s["datei"], s["datei"])} for s in erg.stellen))
    return erg
