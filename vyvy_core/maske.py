"""Zusatz-Maske für feste Muster: Anschrift, Telefon, IBAN/Konto, Geburtsdatum und Kennnummern (Steuer- und Versicherungsnummern) werden vor dem Index durch Platzhalter ersetzt.
Sie ist eine Zugabe in freigegebenen Ordnern und KEINE Sperre für Lohn- oder Gesundheitsangaben: Namen, Beträge und alles andere bleiben stehen. Erkennung, kein Beweis.

    python -m vyvy_core.maske     Arbeitsprozess: erste Zeile der Standardeingabe {"art", "ordner", "modell", "threads"}, dann je Dokument {"zeilen": [...]};
                                  Antwort je Zeile JSON: {"bereit": true}, je Dokument {"zeilen": [...], "ersetzt": Zahl}

Zwei Schichten: ein 8-Bit-Modell (GLiNER, Apache-2.0; gebaut mit tools/live/maske_bauen.py, Quellen in core/maske_modell.json) und Prüfziffern für IBAN (DE, AT, CH, LI), deutsche Steuer-ID und
Rentenversicherungsnummer, österreichische Sozialversicherungsnummer und Schweizer AHV-Nummer. Das Modell läuft in einem eigenen Prozess, der nach dem Einlesen endet: Sein Speicher ist dann frei.
Die Laufzeit (onnxruntime, tokenizers, numpy) wird nur dort geladen; sie darf in einer eigenen Python-Umgebung liegen."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

PLATZHALTER = {"adresse": "[ADRESSE]", "telefon": "[TELEFON]", "konto": "[KONTO]", "datum": "[GEBURTSDATUM]", "kennnummer": "[KENNNUMMER]"}
# Dem Modell werden alle Klassen genannt, mit denen es gemessen wurde; ersetzt werden nur die festen Muster in PLATZHALTER.
KLASSEN = {"person": "person", "address": "adresse", "email": "email", "phone number": "telefon", "iban": "konto", "date of birth": "datum", "salary": "betrag",
           "medical condition": "gesundheit", "social security number": "kennnummer", "tax identification number": "kennnummer"}
SCHWELLE = 0.3
MAX_WORTE = 120  # je Block, den das Modell auf einmal sieht
MANIFEST = "maske.json"  # im Modellordner: {"dateien": {Name: SHA-256}}
MODELLDATEI = "onnx/q8.onnx"
DATEIEN = (MODELLDATEI, "tokenizer.json", "gliner_config.json")
WORTE = re.compile(r"\w+(?:[-_]\w+)*|\S")  # die Worttrennung, mit der das Modell gelernt hat


class MaskenFehler(RuntimeError):
    """Ein Dokument ließ sich nicht maskieren: Es wird nicht eingelesen."""


class MaskenStartFehler(MaskenFehler):
    """Die Maske lässt sich nicht starten: Nichts wird eingelesen."""


# ---------------------------------------------------------------- Prüfziffern
IBAN_LAENGE = {"DE": 22, "AT": 20, "CH": 21, "LI": 21}
_IBAN_ANFANG = re.compile(r"(?<![A-Za-z0-9])(?:DE|AT|CH|LI)(?=\d\d)")
_AHV = re.compile(r"(?<![\d.])756[. ]?\d{4}[. ]?\d{4}[. ]?\d{2}(?![\d])")
_SVNR_AT = re.compile(r"(?<![\d])[1-9]\d{3} ?\d{6}(?![\d])")
_STEUER_DE = re.compile(r"(?<![\d])[1-9]\d ?\d{3} ?\d{3} ?\d{3}(?![\d])")
_RV_DE = re.compile(r"(?<![\dA-Za-z])\d{2} ?\d{6} ?[A-Z] ?\d{2} ?\d(?![\d])")


def _ziffern(s: str) -> list[int]:
    return [int(c) for c in s if c.isdigit()]


def iban_gilt(s: str) -> bool:
    s = s.replace(" ", "")
    return len(s) == IBAN_LAENGE.get(s[:2]) and s.isascii() and s.isalnum() and int("".join(str(int(c, 36)) for c in s[4:] + s[:4])) % 97 == 1


def ahv_pruefziffer(zwoelf: list[int]) -> int:
    return -sum(d * (3 if i % 2 else 1) for i, d in enumerate(zwoelf)) % 10


def svnr_at_pruefziffer(zehn: list[int]) -> int:
    """Gewichte über alle zehn Stellen, die Prüfziffer (vierte Stelle) selbst zählt nicht; 10 heißt: Diese Nummer gibt es nicht."""
    return sum(d * g for d, g in zip(zehn, (3, 7, 9, 0, 5, 8, 4, 2, 1, 6))) % 11


def steuer_id_pruefziffer(zehn: list[int]) -> int:
    """ISO 7064, MOD 11,10."""
    p = 10
    for d in zehn:
        p = ((d + p) % 10 or 10) * 2 % 11
    return (11 - p) % 10


def rv_de_pruefziffer(bereich_geburt: str, buchstabe: str, serie: str) -> int:
    z = _ziffern(bereich_geburt + f"{ord(buchstabe) - 64:02d}" + serie)
    return sum(sum(divmod(d * g, 10)) for d, g in zip(z, (2, 1, 2, 5, 7, 1, 2, 1, 2, 1, 2, 1))) % 10


def _iban(zeile: str):
    for m in _IBAN_ANFANG.finditer(zeile):
        laenge, i, s = IBAN_LAENGE[m[0]], m.start(), ""
        while i < len(zeile) and len(s) < laenge:
            if zeile[i].isalnum():
                s += zeile[i]
            elif zeile[i] != " " or zeile[i - 1] == " ":
                break
            i += 1
        if len(s) == laenge and not (i < len(zeile) and zeile[i].isalnum()) and iban_gilt(s):
            yield m.start(), i, "konto"


def kennungen(zeile: str) -> list[tuple[int, int, str]]:
    """(Anfang, Ende, Art) je Kennung, deren Prüfziffer stimmt; Art „konto“ (IBAN) oder „kennnummer“."""
    aus = list(_iban(zeile))
    for m in _AHV.finditer(zeile):
        z = _ziffern(m[0])
        if ahv_pruefziffer(z[:12]) == z[12]:
            aus.append((m.start(), m.end(), "kennnummer"))
    for m in _SVNR_AT.finditer(zeile):
        z = _ziffern(m[0])
        if 1 <= z[4] * 10 + z[5] <= 31 and 1 <= z[6] * 10 + z[7] <= 15 and svnr_at_pruefziffer(z) == z[3]:
            aus.append((m.start(), m.end(), "kennnummer"))
    for m in _STEUER_DE.finditer(zeile):
        z = _ziffern(m[0])
        if steuer_id_pruefziffer(z[:10]) == z[10]:
            aus.append((m.start(), m.end(), "kennnummer"))
    for m in _RV_DE.finditer(zeile):
        s = m[0].replace(" ", "")
        if 1 <= int(s[2:4]) <= 99 and rv_de_pruefziffer(s[:8], s[8], s[9:11]) == int(s[11]):
            aus.append((m.start(), m.end(), "kennnummer"))
    return sorted(set(aus))


# ---------------------------------------------------------------- Text in Blöcken und zurück auf Zeilen
def bloecke(zeilen: list[str], max_worte: int = MAX_WORTE) -> list[tuple[str, list[tuple[int, int, int]]]]:
    """Ganze Zeilen bis `max_worte` je Block; eine längere Zeile wird an Wortgrenzen geteilt. Je Block: Text und (Anfang im Text, Zeile, Anfang in der Zeile)."""
    stuecke = []
    for nr, z in enumerate(zeilen):
        worte = list(WORTE.finditer(z))
        for i in range(0, len(worte), max_worte):
            teil = worte[i:i + max_worte]
            stuecke.append((nr, teil[0].start(), z[teil[0].start():teil[-1].end()], len(teil)))
    aus, text, lage, n = [], "", [], 0
    for nr, ab, stueck, zahl in stuecke:
        if text and n + zahl > max_worte:
            aus.append((text, lage))
            text, lage, n = "", [], 0
        if text:
            text += "\n"
        lage.append((len(text), nr, ab))
        text += stueck
        n += zahl
    if text:
        aus.append((text, lage))
    return aus


def auf_zeilen(spannen: list[tuple[int, int, str]], text: str, lage: list[tuple[int, int, int]]) -> list[tuple[int, int, int, str]]:
    """Spannen im Blocktext → (Zeile, Anfang, Ende, Art). Angeschnittene Wörter werden ganz genommen."""
    aus = []
    grenzen = [x[0] for x in lage[1:]] + [len(text) + 1]
    for a, e, art in spannen:
        while a < e and text[a].isspace():
            a += 1
        while e > a and text[e - 1].isspace():
            e -= 1
        if a >= e:
            continue
        while a > 0 and text[a - 1].isalnum() and text[a].isalnum():
            a -= 1
        while e < len(text) and text[e].isalnum() and text[e - 1].isalnum():
            e += 1
        for (anfang, zeile, ab), naechste in zip(lage, grenzen):
            von, bis = max(a, anfang), min(e, naechste - 1)
            if von < bis:
                aus.append((zeile, von - anfang + ab, bis - anfang + ab, art))
    return aus


def ersetze(zeilen: list[str], spannen: list[tuple[int, int, int, str]]) -> tuple[list[str], int]:
    """Die Zeilen mit Platzhaltern und die Zahl der Ersetzungen. Überlappende Spannen werden eine; ihre Art ist die der ersten."""
    je: dict[int, list] = {}
    for z, a, e, art in sorted(spannen, key=lambda s: (s[0], s[1], -s[2])):
        lst = je.setdefault(z, [])
        if lst and a <= lst[-1][1]:
            lst[-1][1] = max(lst[-1][1], e)
        else:
            lst.append([a, e, art])
    aus = list(zeilen)
    for z, lst in je.items():
        for a, e, art in reversed(lst):
            aus[z] = aus[z][:a] + PLATZHALTER[art] + aus[z][e:]
    return aus, sum(map(len, je.values()))


def maskiere_zeilen(finde, zeilen: list[str]) -> tuple[list[str], int]:
    """Prüfziffern und Modell (`finde`: Text → Spannen) zusammen auf die Zeilen eines Dokuments."""
    spannen = [(nr, a, e, art) for nr, z in enumerate(zeilen) for a, e, art in kennungen(z)]
    if finde is not None:
        for text, lage in bloecke(zeilen):
            spannen += auf_zeilen([(a, e, art) for a, e, art in finde(text) if art in PLATZHALTER], text, lage)
    return ersetze(zeilen, spannen)


def name_maskieren(name: str) -> str:
    """Ein Dateiname, in dem eine Kennung mit Prüfziffer steht, ohne sie. Das Modell läuft dafür nicht."""
    for a, e, art in reversed(kennungen(name)):
        name = name[:a] + PLATZHALTER[art] + name[e:]
    return name


# ---------------------------------------------------------------- Modell (nur im Arbeitsprozess)
class Gliner:
    """Eingabe: die Klassen als Wörter, dann der Text; Ausgabe: je Wortfolge bis `max_width` Wörter und Klasse eine Wahrscheinlichkeit."""

    def __init__(self, ordner: Path, modell: str, threads: int) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        cfg = json.loads((ordner / "gliner_config.json").read_text(encoding="utf-8"))
        self.ent, self.sep, self.breite = cfg.get("ent_token", "<<ENT>>"), cfg.get("sep_token", "<<SEP>>"), int(cfg.get("max_width", 12))
        self.klassen = list(KLASSEN)
        self.tok = Tokenizer.from_file(str(ordner / "tokenizer.json"))
        self.tok.no_truncation()
        self.tok.no_padding()
        o = ort.SessionOptions()
        o.intra_op_num_threads = threads
        o.inter_op_num_threads = 1
        o.enable_cpu_mem_arena = False  # weniger Spitze, die Sitzung lebt ohnehin nur kurz
        o.log_severity_level = 3
        self.sitzung = ort.InferenceSession(str(ordner / modell), o, providers=["CPUExecutionProvider"])
        self.eingaben = {i.name for i in self.sitzung.get_inputs()}

    def finde(self, text: str) -> list[tuple[int, int, str]]:
        import numpy as np

        worte = list(WORTE.finditer(text))
        if not worte:
            return []
        vorspann = [x for k in self.klassen for x in (self.ent, k)] + [self.sep]
        enc = self.tok.encode(vorspann + [m[0] for m in worte], is_pretokenized=True)
        maske, davor = [], None
        for w in enc.word_ids:
            maske.append(w - len(vorspann) + 1 if w is not None and w != davor and w >= len(vorspann) else 0)
            davor = w
        n, k = len(worte), self.breite
        spannen = [(i, i + j) for i in range(n) for j in range(k)]
        alle = {"input_ids": np.array([enc.ids], dtype=np.int64), "attention_mask": np.array([enc.attention_mask], dtype=np.int64), "words_mask": np.array([maske], dtype=np.int64),
                "text_lengths": np.array([[n]], dtype=np.int64), "span_idx": np.array([[s if s[1] < n else (0, 0) for s in spannen]], dtype=np.int64), "span_mask": np.array([[e < n for _, e in spannen]], dtype=bool)}
        logits = self.sitzung.run(None, {x: v for x, v in alle.items() if x in self.eingaben})[0]
        p = 1.0 / (1.0 + np.exp(-logits.reshape(n, k, len(self.klassen))))
        kandidaten = sorted(((float(p[i, j, c]), int(i), int(i + j), int(c)) for i, j, c in zip(*np.nonzero(p > SCHWELLE)) if i + j < n), key=lambda x: (-x[0], x[1], x[2]))
        belegt: set[int] = set()
        aus = []
        for _, i, e, c in kandidaten:  # die sicherste zuerst, ohne Überlappung
            if belegt.isdisjoint(range(i, e + 1)):
                belegt.update(range(i, e + 1))
                aus.append((worte[i].start(), worte[e].end(), KLASSEN[self.klassen[c]]))
        return sorted(aus)


class Attrappe:
    """Nur für die Tests des Arbeitsprozesses: hält jedes Wort „Geheimstraße“ für eine Anschrift; bei „Absturz“ endet der Prozess."""

    def __init__(self, ordner: Path, modell: str, threads: int) -> None:
        pass

    def finde(self, text: str) -> list[tuple[int, int, str]]:
        if "Absturz" in text:
            os._exit(9)
        return [(m.start(), m.end(), "adresse") for m in WORTE.finditer(text) if m[0] == "Geheimstraße"]


BAUARTEN = {"gliner": Gliner, "attrappe": Attrappe}


def arbeite(eingabe, ausgabe) -> int:
    def melde(x: dict) -> None:
        ausgabe.write(json.dumps(x) + "\n")
        ausgabe.flush()

    a = json.loads(eingabe.readline())
    m = BAUARTEN[a["art"]](Path(a["ordner"]), a.get("modell") or MODELLDATEI, a.get("threads") or os.cpu_count() or 2)
    melde({"bereit": True})
    for zeile in eingabe:
        zeilen, zahl = maskiere_zeilen(m.finde, json.loads(zeile)["zeilen"])
        melde({"zeilen": zeilen, "ersetzt": zahl})
    return 0


# ---------------------------------------------------------------- Aufruf aus dem Einlesen
def _summe(pfad: Path) -> str:
    h = hashlib.sha256()
    with pfad.open("rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


_GEPRUEFT: dict[tuple, str] = {}


@dataclass(frozen=True)
class Maske:
    """Wie der Arbeitsprozess gestartet wird: `python` mit onnxruntime, tokenizers und numpy, `ordner` mit dem gebauten Modell."""

    ordner: str
    python: str = sys.executable
    art: str = "gliner"
    threads: int = 0
    start_frist_s: float = 60.0
    frist_s: float = 120.0

    def pruefe(self) -> None:
        """Alle Dateien sind da und haben die Prüfsumme aus dem Manifest des Baus."""
        if self.art == "attrappe":
            return
        ordner = Path(self.ordner)
        try:
            summen = json.loads((ordner / MANIFEST).read_text(encoding="utf-8"))["dateien"]
            for name in DATEIEN:
                pfad = ordner / name
                stand = (str(pfad), pfad.stat().st_size, pfad.stat().st_mtime_ns)
                if stand not in _GEPRUEFT:
                    _GEPRUEFT[stand] = _summe(pfad)
                if _GEPRUEFT[stand] != summen[name]:
                    raise MaskenStartFehler("Das Modell der Zusatz-Maske hat nicht die Prüfsumme seines Baus und wird nicht benutzt.")
        except (OSError, ValueError, KeyError, TypeError):
            raise MaskenStartFehler("Das Modell der Zusatz-Maske fehlt oder ist unvollständig.") from None

    def kennung(self) -> str:
        """Ändert sich mit dem Modell oder diesem Code: Dann wird der Index neu gebaut."""
        h = hashlib.sha256(Path(__file__).read_bytes())
        h.update(self.art.encode())
        with contextlib.suppress(OSError):
            h.update((Path(self.ordner) / MANIFEST).read_bytes())
        return h.hexdigest()[:16]


class Arbeiter:
    """Hält den Arbeitsprozess für die Dauer eines Einlesens; er startet beim ersten Dokument (oder mit `beginne` vorab) und nach einem Fehler neu."""

    def __init__(self, maske: Maske) -> None:
        self.maske = maske
        self.p: subprocess.Popen | None = None
        self._bereit = False
        self._zeilen: queue.Queue = queue.Queue()

    def beginne(self) -> None:
        """Startet den Prozess, ohne auf ihn zu warten: Er lädt sein Modell, während anderes anläuft."""
        if self.p is not None:
            return
        self.maske.pruefe()
        wurzel = str(Path(__file__).resolve().parents[1])
        umgebung = {**os.environ, "PYTHONPATH": wurzel}
        try:
            p = subprocess.Popen([self.maske.python, "-m", "vyvy_core.maske"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=umgebung, cwd=wurzel)
        except OSError:
            raise MaskenStartFehler("Die Zusatz-Maske lässt sich nicht starten.") from None
        self.p, self._zeilen, self._bereit = p, queue.Queue(), False

        def lies(strom=p.stdout, ziel=self._zeilen) -> None:
            for zeile in strom:
                ziel.put(zeile)
            ziel.put(None)

        threading.Thread(target=lies, daemon=True).start()
        try:
            self._sende({"art": self.maske.art, "ordner": self.maske.ordner, "modell": MODELLDATEI, "threads": self.maske.threads})
        except MaskenFehler:
            self.ende()
            raise MaskenStartFehler("Die Zusatz-Maske lässt sich nicht starten.") from None

    def _starte(self) -> None:
        self.beginne()
        if self._bereit:
            return
        try:
            if not self._antwort(self.maske.start_frist_s).get("bereit"):
                raise MaskenFehler("unerwartete Antwort")
        except MaskenFehler:
            self.ende()
            raise MaskenStartFehler("Die Zusatz-Maske lässt sich nicht starten.") from None
        self._bereit = True

    def _sende(self, x: dict) -> None:
        try:
            self.p.stdin.write((json.dumps(x) + "\n").encode())
            self.p.stdin.flush()
        except (OSError, ValueError):
            raise MaskenFehler("Die Zusatz-Maske antwortet nicht.") from None

    def _antwort(self, frist: float) -> dict:
        try:
            zeile = self._zeilen.get(timeout=frist)
            if zeile is None:
                raise MaskenFehler("Die Zusatz-Maske ist abgebrochen.")
            return json.loads(zeile)
        except (queue.Empty, ValueError):
            raise MaskenFehler("Die Zusatz-Maske antwortet nicht.") from None

    def maskiere(self, zeilen: list[str]) -> list[str]:
        if not zeilen:
            return []
        self._starte()
        try:
            self._sende({"zeilen": zeilen})
            aus = self._antwort(self.maske.frist_s).get("zeilen")
            if not isinstance(aus, list) or len(aus) != len(zeilen) or not all(isinstance(z, str) for z in aus):
                raise MaskenFehler("Die Zusatz-Maske hat nicht alle Zeilen zurückgegeben.")
        except MaskenFehler:
            self.ende()
            raise
        return aus

    def ende(self) -> None:
        """Beendet den Prozess; danach ist sein Speicher frei."""
        p, self.p = self.p, None
        if p is None:
            return
        with contextlib.suppress(OSError, ValueError):
            p.stdin.close()
        p.kill()  # er hält nichts, was zu sichern wäre
        with contextlib.suppress(subprocess.TimeoutExpired):
            p.wait(10)


def main() -> int:
    with contextlib.suppress(AttributeError, OSError):
        os.nice(10)
    return arbeite(sys.stdin, sys.stdout)


if __name__ == "__main__":
    sys.exit(main())
