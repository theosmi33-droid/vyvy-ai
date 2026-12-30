"""Die Suche in einem verknüpften Ordner, hinter dem Vertrag aus vyvy_core/rag.py. Nur für den Fall, dass die einbindende Anwendung keinen eigenen Index hat (`waehle_adapter`).

Volltext und Vektoren je Mandant in einer SQLite-Datei (vyvy_core/ordner_index.py), gleich gewichtet gemischt (Reciprocal Rank Fusion). Treffer sind Stellen mit Datei, Seite und Zeile; keine Antwort.
Gelesen wird in zwei Stufen: zuerst die bestplatzierten Stellen (rund 2.000 Zeichen), die übrigen nur, wenn das Modell dort nichts findet. Zusammen ist es dasselbe Fenster wie in einem Durchgang.
Eine Frage beendet zuerst den Arbeitsprozess, der gerade einliest (nach der laufenden Datei); erst danach startet er wieder. Während das Sprachmodell antwortet, belegt das Einlesen damit keinen Speicher.

Im Dienst nur mit --ordner (vyvy_core/dienst.py).

    ordner = OrdnerRag(ablage, einbetter, mandant="m1", rollen=frozenset({"buero"}))
    ordner.verknuepfe(pfad); ordner.indexiere_start()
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

from . import mikro_fundstelle as MF
from . import ordner_index as I
from . import personensperre as PS
from .auth import Identity
from .fundstelle import _ort
from .llm import Abgebrochen
from .mikro_lesen import Unterlagen
from .rag import Passage, RagAdapter

KEIN_TREFFER = "In den durchsuchten Dateien nicht gefunden."
NOCH_NICHT = "noch nicht eingelesen"
WIRD_EINGELESEN = "Der Ordner wird noch eingelesen. Bitte gleich noch einmal fragen."
NICHT_VERKNUEPFT = "Für diese Anmeldung ist kein Ordner verknüpft."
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

    def wartet(self) -> int:
        return sum(grund == NOCH_NICHT for _, grund in self.nicht)

    def satz(self) -> str:
        warten = f" Davon wird noch eingelesen: {self.wartet()}." if self.wartet() else ""
        teil = f" Nur teilweise durchsucht: {len(self.teilweise)} (gesperrte Tabellen oder unlesbare Teile)." if self.teilweise else ""
        if not self.nicht:
            return f"Alle {self.dateien} Dateien des Ordners wurden durchsucht.{teil}"
        return f"Nicht durchsucht: {len(self.nicht)} von {self.dateien} Dateien des Ordners.{warten}{teil}"


def fenster(bisher: int, zeichen: int, sekunden: float, status: str) -> int:
    """Wie viele Zeichen die nächste Ordnerfrage mitgibt: so viele, wie dieser Rechner zuletzt in `ZIEL_S` geschafft hat."""
    if status == "zeit":
        return FENSTER_MIN
    if status not in ("ok", "keine") or sekunden <= 0:
        return bisher
    return max(FENSTER_MIN, min(FENSTER_MAX, int(zeichen * ZIEL_S / sekunden)))


class OrdnerRag:
    """Ein Ordner je Mandant. Ohne `verknuepfe` wird nichts gelesen und nichts angelegt."""

    def __init__(self, ablage: str | Path, einbetter: I.Einbetter, *, mandant: str, rollen: frozenset[str] = frozenset(), halt_frist_s: float = 60.0) -> None:
        self.einbetter, self.mandant, self.rollen, self.halt_frist_s = einbetter, mandant, frozenset(rollen), halt_frist_s
        name = hashlib.sha256(mandant.encode()).hexdigest()[:24]
        self.db = Path(ablage).resolve() / f"{name}.db"
        self._halt = self.db.with_name(self.db.name + ".halt")
        self.ordner: Path | None = None
        self.fehler = ""
        self._sperre = threading.RLock()
        self._antworten = 0
        self._gewollt = False
        self._ende = False
        self._arbeiter: subprocess.Popen | None = None
        self.fenster = FENSTER_MAX

    # ------------------------------------------------------------ Verknüpfung
    def verknuepfe(self, ordner: str | Path) -> None:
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
            if self.db.is_file() and self._verknuepft_mit() != str(pfad):  # derselbe Ordner nach einem Neustart behält seinen Index
                I.loesche(self.db)
            c = I.oeffne(self.db, I.marke(self.einbetter))
            try:
                with c:
                    c.execute("INSERT OR REPLACE INTO meta VALUES ('ordner', ?)", (str(pfad),))
            finally:
                c.close()
            self.ordner = pfad

    def _verknuepft_mit(self) -> str:
        c = I.oeffne(self.db, I.marke(self.einbetter))
        try:
            zeile = c.execute("SELECT wert FROM meta WHERE schluessel = 'ordner'").fetchone()
            return zeile[0] if zeile else ""
        finally:
            c.close()

    def halte(self) -> None:
        """Ende des Programms: Arbeitsprozess beenden, der Index bleibt für den nächsten Start."""
        with self._sperre:
            self._gewollt, self._ende = False, True
            self._haelt_an()

    def trenne(self) -> None:
        """Ordner abgewählt: Arbeitsprozess beenden und den Index löschen. Nach einem Neustart der Anwendung löscht auch `trenne` ohne vorheriges `verknuepfe`."""
        with self._sperre:
            self._gewollt = False
            self._haelt_an()
            I.loesche(self.db)
            self.ordner = None

    # ------------------------------------------------------------ Einlesen
    def indexiere_start(self) -> None:
        """Neue und geänderte Dateien im Hintergrund einlesen. Läuft gerade eine Antwort, beginnt das Einlesen danach."""
        with self._sperre:
            if self.ordner is None:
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
            if self.ordner is None or self._ende:
                return False
            self._beendet()
            if not (self.liest_ein() or self._gewollt or self._veraltet()):
                return False
            self.indexiere_start()
            return True
        finally:
            self._sperre.release()

    def _veraltet(self) -> bool:
        da, _ = I.ordnerstand(self.ordner)
        c = I.oeffne(self.db, I.marke(self.einbetter))
        try:
            bekannt = {n: (b, m) for n, b, m in c.execute("SELECT name, bytes, mtime FROM datei")}
            return bekannt != da or any(n not in da for n, in c.execute("SELECT name FROM versuch UNION SELECT name FROM gesehen"))  # auch der Name einer gelöschten Datei verschwindet
        finally:
            c.close()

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
        self.db.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        p = subprocess.Popen([sys.executable, "-m", "vyvy_core.ordner_index"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=umgebung,
                             start_new_session=True)  # eigene Prozessgruppe: beim Abbruch gehen Texterkennung und Modell mit
        assert p.stdin is not None
        p.stdin.write(I.auftrag(self.ordner, self.db, self.einbetter, self._halt).encode())
        p.stdin.close()
        self._arbeiter = p

    def _beendet(self) -> None:
        """Ergebnis eines beendeten Arbeitsprozesses übernehmen."""
        p = self._arbeiter
        if p is None or p.poll() is None:
            return
        self._arbeiter = None
        if p.returncode == 0:
            self._gewollt = False
        elif p.returncode != I.ANGEHALTEN and p.returncode >= 0:  # abgebrochen (negativ) wird später fortgesetzt, ein Fehler nicht
            self._gewollt = False
            self.fehler = "Das Modell für die Ordnersuche steht nicht bereit." if p.returncode == I.OHNE_MODELL else "Das Einlesen ist fehlgeschlagen."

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
                    p.kill()
                p.wait()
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
        if not self.darf(who) or not query.strip():
            return []
        with self.antwortet():
            if not self.db.is_file():
                return []
            da, _ = I.ordnerstand(self.ordner)
            c = I.oeffne(self.db, I.marke(self.einbetter))
            try:
                aktuell = {n for n, b, m in c.execute("SELECT name, bytes, mtime FROM datei") if da.get(n) == (b, m)}  # Gelöschtes und Geändertes wird nie gezeigt
                ids, werte = [], []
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
                volltext = [i for (i,) in c.execute("SELECT rowid FROM t WHERE t MATCH ? ORDER BY bm25(t), rowid", (anfrage,)) if i in gueltig] if anfrage else []
                return [self._passage(c, i, punkte) for i, punkte in _mische(volltext, vektor)[:k]]
            finally:
                c.close()

    def _passage(self, c: sqlite3.Connection, i: int, punkte: float) -> Passage:
        datei, inhalt, zeilen = c.execute("SELECT datei, inhalt, zeilen FROM abschnitt WHERE id = ?", (i,)).fetchone()
        if any(PS.dateiname_verraet(teil) for teil in datei.split("/")):  # der Name allein sagt schon etwas über eine Person: er geht nicht an das Modell
            datei = f"Datei {c.execute('SELECT rowid FROM datei WHERE name = ?', (datei,)).fetchone()[0]} (Name nicht gezeigt)"
        zeilen = [{"datei": datei, "ort": z["ort"], "text": z["text"]} for z in json.loads(zeilen)]
        return Passage(doc_id=datei, source_ref=f"{datei}, {_ort(zeilen[0])}", text=inhalt, score=punkte, tenant=self.mandant, allowed_roles=self.rollen, meta={"abschnitt": i, "zeilen": zeilen, "name": c.execute("SELECT datei FROM abschnitt WHERE id = ?", (i,)).fetchone()[0]})  # "name" bleibt im Programm: unter ihm stehen die Hinweise

    # ------------------------------------------------------------ Was nicht durchsucht wird
    def _hinweise(self) -> dict[str, tuple[tuple[int, int], int, int, list[str]]]:
        if not self.db.is_file():
            return {}
        c = I.oeffne(self.db, I.marke(self.einbetter))
        try:
            return {n: ((b, m), z, g, json.loads(h)) for n, b, m, z, g, h in c.execute("SELECT name, bytes, mtime, zeilen, gesperrt, hinweise FROM datei")}
        finally:
            c.close()

    def stand(self, who: Identity) -> Stand:
        if not self.darf(who):
            return Stand()
        da, ausgelassen = I.ordnerstand(self.ordner)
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
    with ordner.antwortet():
        melde({"art": "suchen"})
        passagen = passende(ordner.search(who, frage, k=STELLEN), frage, davor, heute, ordner.fenster)
        if abbruch is not None and abbruch.is_set():
            raise Abgebrochen("abgebrochen")
        if passagen:
            melde({"art": "vorschau", "stellen": vorschau(passagen, frage)})
        stand = ordner.stand(who)
        bekannt = ordner._hinweise()
        teile = stufen(passagen, stufe1) if stufe1 else [passagen]
        beginn, zeichen, gelesen = time.monotonic(), 0, []
        for n, teil in enumerate(teile, 1):
            u = Unterlagen(zeilen=_zeilen(teil))
            gelesen += [p.meta["name"] for p in teil]
            u.hinweise = [stand.satz(), *[h for d in dict.fromkeys(gelesen) for h in bekannt[d][3] if "Texterkennung gelesen" in h]]
            if u.zeilen:
                melde({"art": "lesen", "stufe": n, "stufen": len(teile)})
                zeichen += sum(len(m["content"]) for m in MF.nachrichten(u.zeilen, frage, davor, heute))
            erg = MF.antworte(modell, u, frage, davor, heute, max(1.0, frist - (time.monotonic() - beginn)), abbruch, lambda g, t: melde({"art": "fortschritt", "gelesen": g, "gesamt": t}))
            if erg.status != "keine":
                break
        if zeichen:
            ordner.fenster = fenster(ordner.fenster, zeichen, time.monotonic() - beginn, erg.status)
    if erg.status in ("keine", "nichts_lesbar"):
        kopf = WIRD_EINGELESEN if stand.wartet() and not gelesen and not ordner.fehler else KEIN_TREFFER  # wo noch nichts gelesen ist, wurde auch nichts „nicht gefunden“
        return MF.Ergebnis("keine", "\n\n".join([kopf, "Zu beachten:\n" + "\n".join(f"- {h}" for h in u.hinweise)]), [])
    return erg
