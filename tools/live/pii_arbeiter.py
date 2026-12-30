"""Schwärzung von Angaben zu Personen mit einem lokalen Modell (Prototyp, nicht im Produkt eingebaut). Das Modell läuft in einem eigenen Prozess, der danach endet: Sein Speicher ist dann frei.

    python tools/live/pii_arbeiter.py      Auftrag als JSON auf der Standardeingabe: {"art", "ordner", "modell", "dokumente": [[Zeile, ...], ...], "threads"}
    Antwort je Zeile JSON: {"bereit_s"}, je Dokument {"dokument", "spannen": [[zeile, start, ende, art, wert]], "s"}, zuletzt {"ende", "vmhwm_kb"}.

Drei Bauarten von Modellen: `token` (Klasse je Token, openai/privacy-filter), `gliner` (Klasse je Wortfolge, Klassen als Wörter vorgegeben), `spacy` (klassische Namenserkennung).
Die Laufzeiten (onnxruntime, tokenizers, numpy, spacy) werden erst hier geladen."""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

PLATZHALTER = {"person": "[PERSON]", "adresse": "[ADRESSE]", "email": "[E-MAIL]", "telefon": "[TELEFON]", "konto": "[KONTO]", "datum": "[DATUM]", "betrag": "[BETRAG]",
               "gesundheit": "[GESUNDHEIT]", "kennnummer": "[KENNNUMMER]", "geheimnis": "[GEHEIM]"}
TOKEN_KLASSEN = {"private_person": "person", "private_address": "adresse", "private_email": "email", "private_phone": "telefon", "private_date": "datum", "account_number": "konto",
                 "secret": "geheimnis"}  # private_url bleibt stehen
GLINER_KLASSEN = {"person": "person", "address": "adresse", "email": "email", "phone number": "telefon", "iban": "konto", "date of birth": "datum", "salary": "betrag",
                  "medical condition": "gesundheit", "social security number": "kennnummer", "tax identification number": "kennnummer"}
SCHWELLE_MIN = 0.2  # so tief wird gesammelt; gewertet wird mit höheren Schwellen
WORTE = re.compile(r"\w+(?:[-_]\w+)*|\S")  # die Worttrennung, mit der die GLiNER-Modelle gelernt haben
_ANREDEN = frozenset("Herr Herrn Frau Dr Prof Mag Ing Familie".split())


# ---------------------------------------------------------------- Text in Blöcken und zurück auf Zeilen
def bloecke(zeilen: list[str], max_worte: int) -> list[tuple[str, list[tuple[int, int, int]]]]:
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


def auf_zeilen(spannen: list[tuple[int, int, str, float]], text: str, lage: list[tuple[int, int, int]]) -> list[list]:
    """Spannen im Blocktext → [Zeile, Anfang, Ende, Art, Wert]. Angeschnittene Wörter werden ganz genommen."""
    aus = []
    grenzen = [x[0] for x in lage[1:]] + [len(text) + 1]
    for a, e, art, wert in spannen:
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
                aus.append([zeile, von - anfang + ab, bis - anfang + ab, art, wert])
    return aus


def wiederholungen(zeilen: list[str], spannen: list[list]) -> list[list]:
    """Ein einmal erkannter Name wird im ganzen Dokument geschwärzt, auch mit angehängtem „s“."""
    worte = {w for z, a, e, art, _ in spannen if art == "person" for w in WORTE.findall(zeilen[z][a:e]) if len(w) >= 3 and w[0].isupper() and w not in _ANREDEN}
    neu = []
    for nr, z in enumerate(zeilen):
        for m in WORTE.finditer(z):
            if m[0] in worte or (m[0].endswith("s") and m[0][:-1] in worte):
                neu.append([nr, m.start(), m.end(), "person", 1.0])
    return neu


def schwaerze(zeilen: list[str], spannen: list[list]) -> list[str]:
    """Die Zeilen mit Platzhaltern. Überlappende Spannen werden eine; ihre Art ist die der ersten."""
    je: dict[int, list] = {}
    for z, a, e, art, _ in sorted(spannen, key=lambda s: (s[0], s[1], -s[2])):
        lst = je.setdefault(z, [])
        if lst and a <= lst[-1][1]:
            lst[-1][1] = max(lst[-1][1], e)
        else:
            lst.append([a, e, art])
    aus = list(zeilen)
    for z, lst in je.items():
        for a, e, art in reversed(lst):
            aus[z] = aus[z][:a] + PLATZHALTER[art] + aus[z][e:]
    return aus


# ---------------------------------------------------------------- Modelle
def _sitzung(datei: Path, threads: int):
    import onnxruntime as ort

    o = ort.SessionOptions()
    o.intra_op_num_threads = threads
    o.inter_op_num_threads = 1
    o.enable_cpu_mem_arena = False  # weniger Spitze, die Sitzung lebt ohnehin nur kurz
    o.log_severity_level = 3
    return ort.InferenceSession(str(datei), o, providers=["CPUExecutionProvider"])


def _tokenizer(ordner: Path):
    from tokenizers import Tokenizer

    t = Tokenizer.from_file(str(ordner / "tokenizer.json"))
    t.no_truncation()
    t.no_padding()
    return t


class Token:
    """Klasse je Token; aufeinanderfolgende Token derselben Klasse werden eine Spanne (B- und S- beginnen eine neue)."""

    max_worte = 600

    def __init__(self, ordner: Path, modell: str, threads: int) -> None:
        self.tok = _tokenizer(ordner)
        self.namen = {int(k): v for k, v in json.loads((ordner / "config.json").read_text(encoding="utf-8"))["id2label"].items()}
        self.sitzung = _sitzung(ordner / modell, threads)
        self.eingaben = {i.name for i in self.sitzung.get_inputs()}

    def finde(self, text: str) -> list[tuple[int, int, str, float]]:
        import numpy as np

        enc = self.tok.encode(text)
        alle = {"input_ids": np.array([enc.ids], dtype=np.int64), "attention_mask": np.array([enc.attention_mask], dtype=np.int64)}
        logits = self.sitzung.run(None, {k: v for k, v in alle.items() if k in self.eingaben})[0][0]
        return spannen_aus_klassen([self.namen[int(i)] for i in logits.argmax(-1)], enc.offsets)


def spannen_aus_klassen(klassen: list[str], lagen: list[tuple[int, int]]) -> list[tuple[int, int, str, float]]:
    aus: list[list] = []
    davor = None
    for k, (a, e) in zip(klassen, lagen):
        vorn, _, name = k.partition("-")
        art = TOKEN_KLASSEN.get(name)
        if art is None or a >= e:
            davor = None
            continue
        if davor == art and vorn not in ("B", "S"):
            aus[-1][1] = e
        else:
            aus.append([a, e, art, 1.0])
        davor = art
    return [tuple(x) for x in aus]


class Gliner:
    """Eingabe: die Klassen als Wörter, dann der Text; Ausgabe: je Wortfolge bis `max_width` Wörter und Klasse eine Wahrscheinlichkeit."""

    max_worte = 120

    def __init__(self, ordner: Path, modell: str, threads: int) -> None:
        cfg = json.loads((ordner / "gliner_config.json").read_text(encoding="utf-8"))
        self.ent, self.sep, self.breite = cfg.get("ent_token", "<<ENT>>"), cfg.get("sep_token", "<<SEP>>"), int(cfg.get("max_width", 12))
        self.klassen = list(GLINER_KLASSEN)
        self.tok = _tokenizer(ordner)
        self.sitzung = _sitzung(ordner / modell, threads)
        self.eingaben = {i.name for i in self.sitzung.get_inputs()}

    def finde(self, text: str) -> list[tuple[int, int, str, float]]:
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
        kandidaten = sorted(((float(p[i, j, c]), int(i), int(i + j), int(c)) for i, j, c in zip(*np.nonzero(p > SCHWELLE_MIN)) if i + j < n), key=lambda x: (-x[0], x[1], x[2]))
        belegt: set[int] = set()
        aus = []
        for wert, i, e, c in kandidaten:  # die sicherste zuerst, ohne Überlappung
            if belegt.isdisjoint(range(i, e + 1)):
                belegt.update(range(i, e + 1))
                aus.append((worte[i].start(), worte[e].end(), GLINER_KLASSEN[self.klassen[c]], wert))
        return sorted(aus)


class Spacy:
    max_worte = 600

    def __init__(self, ordner: Path, modell: str, threads: int) -> None:
        import spacy

        self.nlp = spacy.load("de_core_news_md", exclude=["tagger", "morphologizer", "parser", "lemmatizer", "attribute_ruler", "senter"])

    def finde(self, text: str) -> list[tuple[int, int, str, float]]:
        arten = {"PER": "person", "LOC": "adresse"}
        return [(x.start_char, x.end_char, arten[x.label_], 1.0) for x in self.nlp(text).ents if x.label_ in arten]


class Attrappe:
    """Nur für die Tests des Arbeitsprozesses: markiert jedes Wort „Geheim“."""

    max_worte = 50

    def __init__(self, ordner: Path, modell: str, threads: int) -> None:
        pass

    def finde(self, text: str) -> list[tuple[int, int, str, float]]:
        return [(m.start(), m.end(), "person", 1.0) for m in WORTE.finditer(text) if m[0] == "Geheim"]


BAUARTEN = {"token": Token, "gliner": Gliner, "spacy": Spacy, "attrappe": Attrappe}


def _vmhwm_kb() -> int | None:
    try:
        return next(int(z.split()[1]) for z in Path("/proc/self/status").read_text().splitlines() if z.startswith("VmHWM:"))
    except (OSError, StopIteration):
        return None


def main() -> int:
    a = json.loads(sys.stdin.read())
    t = time.monotonic()
    m = BAUARTEN[a["art"]](Path(a["ordner"]), a.get("modell", ""), a.get("threads") or os.cpu_count() or 2)

    def melde(x: dict) -> None:
        sys.stdout.write(json.dumps(x) + "\n")
        sys.stdout.flush()

    melde({"bereit_s": time.monotonic() - t})
    for i, zeilen in enumerate(a["dokumente"]):
        t = time.monotonic()
        spannen = [s for text, lage in bloecke(zeilen, m.max_worte) for s in auf_zeilen(m.finde(text), text, lage)]
        melde({"dokument": i, "spannen": spannen, "s": time.monotonic() - t})
    melde({"ende": True, "vmhwm_kb": _vmhwm_kb()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
