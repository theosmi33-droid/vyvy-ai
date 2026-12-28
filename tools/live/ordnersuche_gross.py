"""Ordnersuche auf echter Größe: ein Test-Ordner aus Dateien, gelesen mit den Sperren des Produkts, als Index auf der Platte. Modelle nur im Prüflauf auf GitHub.

    python tools/live/ordnersuche_gross.py groesse --out aus/groesse.json       Erstaufbau, Nachindexieren, Größe, Speicher, Treffer, Suchdauer, Sperren
    python tools/live/ordnersuche_gross.py synonyme --out aus/synonyme.json     Ursachen der Synonym-Lücke auf dem frischen Satz
    python tools/live/ordnersuche_gross.py begleiter --art suche --ordner D --db F --out aus/begleiter.json     läuft neben dem 8-GB-Stresstest, bis SIGTERM

Vor dem ersten Lauf festgelegt:
  Fragen: research/acceptance/pruefstand/ordnersuche_synonym.json, für diese Messung neu geschrieben. Die Unterlagen nach Dateinamen geordnet, jede zweite gehört zu „entwicklung“, die übrigen zu „messung“.
  Gewählt wird an „entwicklung“ im großen Ordner: am wenigsten umschriebene Fragen verfehlt bei 7.000 Zeichen, dann bei 3.000, dann alle Fragen. Als Ergebnis zählt die gewählte Variante auf „messung“.
  Vergleichsgrundlage ist der bisherige Stand: 600-Zeichen-Abschnitte, ohne Vorsatz, beide Ranglisten gleich gewichtet (Reciprocal Rank Fusion).
Nach dem ersten Lauf (52365084072) festgelegt, vor der Gegenprüfung: Die gewählte Variante (Absatz+Kopf, ohne Vorsatz, abwechselnd) gilt nur, wenn sie auch an den langen Unterlagen (ordnersuche_lang.json, schon
verbraucht, also nur Warnsignal) im großen Ordner bei 7.000 Zeichen weniger Fragen verfehlt als der bisherige Stand.
Die Index-Klasse ist Messwerkzeug, kein Produktcode.
"""

from __future__ import annotations

import argparse
import array
import io
import json
import math
import os
import random
import re
import resource
import signal
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

import mikro_fundstelle as W  # noqa: E402
import mikro_stress_belege as G  # noqa: E402
import ordnersuche_ablenkung as A  # noqa: E402
import ordnersuche_hybrid as H  # noqa: E402
import ordnersuche_ursachen as U  # noqa: E402
import ordnersuche_vorab as V  # noqa: E402

from vyvy_core import mikro_lesen as L  # noqa: E402

SATZ = ROOT / "research" / "acceptance" / "pruefstand" / "ordnersuche_synonym.json"
ZEICHEN_ABLENKUNG, SAMEN = 1_500_000, 7
ANTEIL_WORD, ANTEIL_SCAN = 0.2, 0.04
SPERRARTEN = ("gitter", "eng", "zwei_zeilen", "scan_gitter", "word_tabelle", "word_tabulator", "excel", "erechnung", "liste_betrag", "liste_befund", "formular_gehalt", "word_liste_betrag", "doppelpunkt_zwei")
GRUNDLAGE = ("600", "ohne Vorsatz", "gleich gewichtet")
_punkt = getattr(math, "sumprod", None) or (lambda a, b: sum(x * y for x, y in zip(a, b)))


# ---------------------------------------------------------------- Test-Ordner
def pdf(zeilen: list[str]) -> bytes:
    """Ein gesetztes PDF mit Umbruch: Was über den Rand liefe, wäre für den Leser unsichtbar."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    gesetzt = [t for z in zeilen for t in (textwrap.wrap(z, 90) or [""])]
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4, invariant=1)
    for start in range(0, len(gesetzt), 32):
        c.setFont("Helvetica", 10)
        for i, z in enumerate(gesetzt[start:start + 32]):
            c.drawString(60, 800 - 23 * i, z)
        c.showPage()
    c.save()
    return b.getvalue()


def scan(zeilen: list[str]) -> bytes:
    """Dieselbe Seite als Bild ohne Textschicht, wie vom Einzugsscanner."""
    import pypdfium2 as pdfium

    d = pdfium.PdfDocument(pdf(zeilen))
    seiten = [d[i].render(scale=200 / 72, grayscale=True).to_pil().convert("L") for i in range(len(d))]
    d.close()
    b = io.BytesIO()
    seiten[0].save(b, "PDF", resolution=200.0, save_all=True, append_images=seiten[1:])
    return b.getvalue()


def docx_datei(zeilen: list[str]) -> bytes:
    import docx

    d = docx.Document()
    for z in zeilen:
        d.add_paragraph(z)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def loeschmarke(n: int) -> str:
    return f"Das interne Kennwort dieser Ablage lautet Quarzfink{n:03d}Zobel."


def baue_ordner(ziel: Path, satz: dict, zeichen: int = ZEICHEN_ABLENKUNG, scans: float = ANTEIL_SCAN, sperr_je_art: int = 3) -> dict:
    """Unterlagen mit Fragen, viel ähnliche Ablenkung und Dateien, die nicht in den Index dürfen. Gibt zurück, was darin liegt."""
    ziel.mkdir(parents=True, exist_ok=True)
    r = random.Random(SAMEN)
    for d in satz["dokumente"]:
        (ziel / d["datei"]).write_bytes(docx_datei(d["zeilen"]) if d["datei"].endswith(".docx") else pdf(d["zeilen"]))
    marken, arten = [], {"pdf": 0, "docx": 0, "scan": 0}
    for n, d in enumerate(A.erzeuge(zeichen, SAMEN) if zeichen else []):
        wurf, zeilen = r.random(), d["zeilen"]
        art = "scan" if wurf < scans else "docx" if wurf < scans + ANTEIL_WORD else "pdf"
        name = d["datei"].removesuffix(".pdf") + (".docx" if art == "docx" else ".pdf")
        if art != "scan" and len(marken) < 10 and n % 7 == 0:
            zeilen = [*zeilen, loeschmarke(len(marken))]
            marken.append(name)
        (ziel / name).write_bytes({"pdf": pdf, "docx": docx_datei, "scan": scan}[art](zeilen))
        arten[art] += 1
    geheim = {}
    for art in SPERRARTEN:
        for k in range(sperr_je_art):
            f = G.tabellenfall(art, 100 + k, True)
            name = f"ablage_{f['name']}"
            (ziel / name).write_bytes(f["inhalt"])
            geheim[name] = f["geheim"]
    namen = sorted(p.name for p in ziel.iterdir())
    return {"dateien": len(namen), "bytes": sum((ziel / n).stat().st_size for n in namen), "ablenkung": arten, "marken": marken, "geheim": geheim}


# ---------------------------------------------------------------- Index auf der Platte
def einbetten(text: str) -> list[float]:
    return H._einheit(H._post("/v1/embeddings", {"input": text})["data"][0]["embedding"])


class Index:
    """Volltext in Wortstücken und Vektoren in einer SQLite-Datei. Gelöschtes wird überschrieben, nicht nur freigegeben."""

    def __init__(self, pfad: Path) -> None:
        self.c = sqlite3.connect(pfad, timeout=60)
        self.c.execute("PRAGMA secure_delete = ON")
        self.c.executescript("""
            CREATE TABLE IF NOT EXISTS datei(name TEXT PRIMARY KEY, bytes INTEGER, mtime INTEGER);
            CREATE TABLE IF NOT EXISTS abschnitt(id INTEGER PRIMARY KEY, datei TEXT, text TEXT, v BLOB);
            CREATE INDEX IF NOT EXISTS je_datei ON abschnitt(datei);
            CREATE VIRTUAL TABLE IF NOT EXISTS t USING fts5(text, tokenize='trigram');""")
        if sqlite3.sqlite_version_info >= (3, 42):
            self.c.execute("INSERT INTO t(t, rank) VALUES ('secure-delete', 1)")
        self.c.commit()

    def entferne(self, name: str) -> None:
        self.c.execute("DELETE FROM t WHERE rowid IN (SELECT id FROM abschnitt WHERE datei = ?)", (name,))
        self.c.execute("DELETE FROM abschnitt WHERE datei = ?", (name,))
        self.c.execute("DELETE FROM datei WHERE name = ?", (name,))

    def aktualisiere(self, ordner: Path, ein, gelesen: dict | None = None) -> dict:
        """Nur neue und geänderte Dateien werden gelesen. `gelesen` sammelt die erlaubten Zeilen je Datei (für die Messung)."""
        alt = {n: (b, m) for n, b, m in self.c.execute("SELECT name, bytes, mtime FROM datei")}
        da = {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(ordner.iterdir()) if p.is_file()}
        s = {"neu": 0, "geaendert": 0, "entfernt": 0, "texterkennung": 0, "lesen_s": 0.0, "texterkennung_s": 0.0, "einbetten_s": 0.0, "abschnitte_neu": 0, "gesperrte_zeilen": 0, "ohne_zeilen": 0}
        start = time.perf_counter()
        for name in alt.keys() - da.keys():
            self.entferne(name)
            s["entfernt"] += 1
        self.c.commit()
        for name, stand in da.items():
            if alt.get(name) == stand:
                continue
            s["geaendert" if name in alt else "neu"] += 1
            self.entferne(name)
            t = time.perf_counter()
            u = L.lies([ordner / name])
            dauer = time.perf_counter() - t
            s["lesen_s"] += dauer
            if any("Texterkennung gelesen" in h for h in u.hinweise):
                s["texterkennung"] += 1
                s["texterkennung_s"] += dauer
            s["gesperrte_zeilen"] += u.gesperrt
            zeilen = [z["text"] for z in u.zeilen]
            s["ohne_zeilen"] += not zeilen
            if gelesen is not None:
                gelesen[name] = zeilen
            t = time.perf_counter()
            for a in U.teile_aus([{"datei": name, "zeilen": zeilen}], 600, False) if zeilen else []:
                i = self.c.execute("INSERT INTO abschnitt(datei, text, v) VALUES (?, ?, ?)", (name, a["text"], array.array("f", ein(a["inhalt"])).tobytes())).lastrowid
                self.c.execute("INSERT INTO t(rowid, text) VALUES (?, ?)", (i, a["text"]))
                s["abschnitte_neu"] += 1
            s["einbetten_s"] += time.perf_counter() - t
            self.c.execute("INSERT INTO datei VALUES (?, ?, ?)", (name, *stand))
            self.c.commit()
        s["gesamt_s"] = time.perf_counter() - start
        return {k: round(v, 1) if isinstance(v, float) else v for k, v in s.items()}


class Suche:
    def __init__(self, pfad: Path) -> None:
        self.c = sqlite3.connect(pfad)
        self.teile, self.ids, self.vektoren = {}, [], []
        for i, datei, text, blob in self.c.execute("SELECT id, datei, text, v FROM abschnitt ORDER BY id"):
            v = array.array("f")
            v.frombytes(blob)
            self.ids.append(i)
            self.vektoren.append(v)
            self.teile[i] = {"datei": datei, "text": text, "inhalt": text.split("\n", 1)[-1]}  # ohne die Dateinamen-Zeile, sonst zerreißt sie einen umbrochenen Satz

    def rang(self, frage: str, qv) -> list[int]:
        q = array.array("f", qv)
        punkte = [_punkt(q, v) for v in self.vektoren]
        vektor = [self.ids[k] for k in sorted(range(len(self.ids)), key=lambda k: (-punkte[k], k))]
        return H.zusammen(H.rang_volltext(self.c, V.anfrage(frage, "teilstueck")), vektor)


def gefunden(rang: list[int], teile, frage: dict, grenze: int) -> bool:
    """Alle nötigen Zeilen unter den bestplatzierten Abschnitten; die der richtigen Datei in ihrer Reihenfolge gelesen, damit ein umbrochener Satz zählt."""
    gewaehlt, laenge = [], 0
    for i in rang:
        if laenge + len(teile[i]["text"]) > grenze:
            break
        gewaehlt.append(i)
        laenge += len(teile[i]["text"])
    da = V._glatt(" ".join(teile[i]["inhalt"] for i in sorted(gewaehlt) if teile[i]["datei"] == frage["datei"]))
    return all(V._glatt(t) in da for t in frage["noetig"])


def lade_satz(pfad: Path = SATZ) -> dict:
    d = json.loads(pfad.read_text(encoding="utf-8"))
    haelfte = {x: ("entwicklung" if i % 2 == 0 else "messung") for i, x in enumerate(sorted(x["datei"] for x in d["dokumente"]))}
    d["fragen"] = [{**f, "haelfte": haelfte[f["datei"]]} for f in d["fragen"]]
    return d


def gruppen(fragen: list[dict]) -> dict[str, list[dict]]:
    return {f"{h} {g}": [f for f in fragen if (h == "alle" or f["haelfte"] == h) and (g == "Fragen" or f["art"] == g)]
            for h in ("alle", "entwicklung", "messung") for g in ("Fragen", "umschrieben", "direkt")}


def zaehle(treffer: dict[str, bool], fragen: list[dict]) -> list[int]:
    return [sum(not treffer[f["id"]] for f in fragen), len(fragen)]


# ---------------------------------------------------------------- Teilprozesse, damit der Speicher je Schritt allein gemessen wird
def speicher_eigen() -> dict:
    return {"spitze_mib": U.eigene_spitze_mib(), "kindprozess_spitze_mib": round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / (1024**2 if sys.platform == "darwin" else 1024))}


def teil_index(ordner: Path, db: Path, out: Path, zeilen: Path | None) -> None:
    gelesen: dict = {}
    s = Index(db).aktualisiere(ordner, einbetten, gelesen)
    if zeilen:
        zeilen.write_text(json.dumps(gelesen, ensure_ascii=False), encoding="utf-8")
    out.write_text(json.dumps({**s, **speicher_eigen()}), encoding="utf-8")


def teil_suche(db: Path, fragen: Path, out: Path) -> None:
    fs = json.loads(fragen.read_text(encoding="utf-8"))
    start = time.perf_counter()
    s = Suche(db)
    laden, zeiten, treffer = time.perf_counter() - start, [], {}
    for f in fs:
        start = time.perf_counter()
        rang = s.rang(f["frage"], einbetten(f["frage"]))
        zeiten.append(time.perf_counter() - start)
        treffer[f["id"]] = {"7000": gefunden(rang, s.teile, f, 7000), "3000": gefunden(rang, s.teile, f, 3000), "dateien": list(dict.fromkeys(s.teile[i]["datei"] for i in rang[:10]))}
    zeiten.sort()
    out.write_text(json.dumps({"laden_s": round(laden, 2), "suche_median_s": round(statistics.median(zeiten), 3), "suche_p95_s": round(zeiten[int(0.95 * (len(zeiten) - 1))], 3),
                               "abschnitte": len(s.ids), "treffer": treffer, **speicher_eigen()}), encoding="utf-8")


def teil(befehl: list, ziel: Path) -> dict:
    subprocess.run([sys.executable, __file__, *map(str, befehl), "--out", str(ziel)], check=True)
    return json.loads(ziel.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- Größe
def veraendere(ordner: Path, inhalt: dict, satz: dict) -> dict:
    """10 Dateien gelöscht (mit Löschmarke), 10 geändert, 10 neue."""
    weg = inhalt["marken"][:10]
    for n in weg:
        (ordner / n).unlink()
    fest = {d["datei"] for d in satz["dokumente"]} | set(weg) | set(inhalt["geheim"])
    anders = sorted(p.name for p in ordner.glob("*.docx") if p.name not in fest)[:10]
    for k, n in enumerate(anders):
        (ordner / n).write_bytes(docx_datei([f"Nachtrag zur Akte {k}", f"Der neue Ansprechcode für diesen Vorgang ist Bernsteinluchs{k:03d}Falter."]))
    for k, d in enumerate(A.erzeuge(30_000, SAMEN + 1)[:10]):
        (ordner / f"neu_{k:02d}.pdf").write_bytes(pdf([*d["zeilen"], f"Die Eingangsnummer lautet Turmalinotter{k:03d}Weide."]))
    return {"geloescht": len(weg), "geaendert": len(anders), "neu": 10}


def groesse(out: Path, satz_pfad: Path, zeichen: int, scans: float, sperr_je_art: int, server) -> dict:
    satz = lade_satz(satz_pfad)
    aus: dict = {}
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        ordner, db = t / "ordner", t / "index.sqlite"
        start = time.perf_counter()
        inhalt = baue_ordner(ordner, satz, zeichen, scans, sperr_je_art)
        aus["ordner"] = {**{k: inhalt[k] for k in ("dateien", "bytes", "ablenkung")}, "erzeugen_s": round(time.perf_counter() - start, 1), "gesperrte_dateien": len(inhalt["geheim"])}
        aus["erstaufbau"] = teil(["index", "--ordner", ordner, "--db", db, "--zeilen", t / "zeilen.json"], t / "erst.json")
        gelesen = json.loads((t / "zeilen.json").read_text(encoding="utf-8"))
        aus["ordner"]["zeichen_gelesen"] = sum(len(z) for zs in gelesen.values() for z in zs)
        aus["index_mib"] = round(db.stat().st_size / 1024**2, 1)
        fragen = satz["fragen"]
        verloren = [f["id"] for f in fragen if not all(V._glatt(x) in V._glatt(" ".join(gelesen.get(f["datei"], []))) for x in f["noetig"])]
        aus["beim_lesen_weggefallen"] = verloren
        fragen = [f for f in fragen if f["id"] not in verloren]
        (t / "fragen.json").write_text(json.dumps(fragen, ensure_ascii=False), encoding="utf-8")
        suche = teil(["suche", "--db", db, "--fragen", t / "fragen.json"], t / "suche.json")
        treffer = suche.pop("treffer")
        aus["suche"] = suche
        aus["treffer"] = {name: [zaehle({i: x[g] for i, x in treffer.items()}, fs) for g in ("7000", "3000")] for name, fs in gruppen(fragen).items()}

        c = sqlite3.connect(db)
        lecks = {n: len(G.lecks([{"text": x} for (x,) in c.execute("SELECT text FROM abschnitt WHERE datei = ?", (n,))], g)) for n, g in inhalt["geheim"].items()}
        aus["sperre"] = {"gesperrte_dateien": len(lecks), "abschnitte_aus_diesen_dateien": sum(c.execute("SELECT count(*) FROM abschnitt WHERE datei = ?", (n,)).fetchone()[0] for n in lecks),
                         "abschnitte_mit_geschuetzter_angabe": sum(lecks.values()), "betroffene_dateien": sorted(n for n, k in lecks.items() if k)}
        c.close()

        aus["ohne_aenderung"] = teil(["index", "--ordner", ordner, "--db", db], t / "leer.json")
        aus["aenderungen"] = veraendere(ordner, inhalt, satz)
        aus["nachindexieren"] = teil(["index", "--ordner", ordner, "--db", db], t / "nach.json")
        roh = db.read_bytes()
        s = Suche(db)
        da = lambda wort: sum(wort in x["text"] for x in s.teile.values())  # noqa: E731
        aus["pruefung"] = {"geloeschte_marken_in_abschnitten": sum(da(f"Quarzfink{n:03d}Zobel") for n in range(len(inhalt["marken"][:10]))),
                           "geloeschte_marken_in_der_indexdatei": sum(f"Quarzfink{n:03d}Zobel".encode() in roh or f"quarzfink{n:03d}zobel".encode() in roh for n in range(len(inhalt["marken"][:10]))),
                           "geaenderte_gefunden": sum(bool(da(f"Bernsteinluchs{k:03d}Falter")) for k in range(10)), "neue_gefunden": sum(bool(da(f"Turmalinotter{k:03d}Weide")) for k in range(10))}
        aus["index_mib_danach"] = round(db.stat().st_size / 1024**2, 1)
    aus["modellserver_mib"] = server.speicher() if server else {}
    out.write_text(json.dumps(aus, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return aus


def bericht_groesse(a: dict) -> str:
    z = ["ERGEBNIS", "", "| Messgröße | Wert |", "|---|---|"]
    z += [f"| {k} | {json.dumps(a[k], ensure_ascii=False)} |" for k in ("ordner", "erstaufbau", "ohne_aenderung", "aenderungen", "nachindexieren", "index_mib", "index_mib_danach", "suche", "modellserver_mib", "sperre", "pruefung")]
    z += [f"| beim Lesen oder Sperren weggefallene Fragen | {len(a['beim_lesen_weggefallen'])} |", "", "| Fragen (verfehlt) | 7.000 Zeichen | 3.000 Zeichen |", "|---|---|---|"]
    z += [f"| {n} | {W._quote(*w[0])} | {W._quote(*w[1])} |" for n, w in a["treffer"].items()]
    return "\n".join(z)


# ---------------------------------------------------------------- Synonyme
def absaetze(dokumente: list[dict], groesse_max: int = 1200) -> list[dict]:
    """Abschnitte, die an Zwischenüberschriften enden; Titel und Überschrift gehen nur in den Vektor."""
    aus: list[dict] = []
    for d in sorted(dokumente, key=lambda x: x["datei"]):
        kopf = ""
        for z in d["zeilen"]:
            neu = U.ueberschrift(z)
            if aus and aus[-1]["datei"] == d["datei"] and not neu and len(aus[-1]["inhalt"]) + len(z) < groesse_max:
                aus[-1]["inhalt"] += "\n" + z
            else:
                if neu:
                    kopf = z
                davor = " · ".join(dict.fromkeys(x for x in (d["zeilen"][0], kopf) if x and x != z))
                aus.append({"datei": d["datei"], "inhalt": z, "kopf": davor})
    for a in aus:
        a["text"] = re.sub(r"[_.]+", " ", a["datei"].rsplit(".", 1)[0]) + "\n" + a["inhalt"]
    return aus


def saetze(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?:])\s+(?=[A-ZÄÖÜ§„])", " ".join(text.split("\n"))) if s]


def aufbau(dokumente: list[dict], kontext: str) -> tuple[list[dict], list[tuple[int, str]]]:
    """(Abschnitte, die ans Sprachmodell gingen; Eingaben für das Embedding-Modell mit der Nummer ihres Abschnitts)."""
    if kontext == "Absatz+Kopf":
        teile = absaetze(dokumente)
    else:
        teile = U.teile_aus(dokumente, 600, kontext != "600")
    if kontext == "Satz+Kopf":
        return teile, [(i, U.eingabe({**a, "inhalt": s}, "")) for i, a in enumerate(teile) for s in saetze(a["inhalt"])]
    return teile, [(i, U.eingabe(a, "")) for i, a in enumerate(teile)]


KONTEXTE = ("600", "600+Kopf", "Absatz+Kopf", "Satz+Kopf")


def beste(vektoren: list, nummern: list[int], q) -> list[int]:
    """Je Abschnitt zählt sein bester Vektor."""
    punkte: dict[int, float] = {}
    for i, v in zip(nummern, vektoren):
        x = _punkt(q, v)
        if x > punkte.get(i, -2.0):
            punkte[i] = x
    return sorted(punkte, key=lambda i: (-punkte[i], i))


def synonyme(out: Path, satz_pfad: Path, zeichen: int, scans: float, sperr_je_art: int, ein) -> dict:
    satz = lade_satz(satz_pfad)
    with tempfile.TemporaryDirectory() as t:
        ordner = Path(t) / "ordner"
        baue_ordner(ordner, satz, zeichen, scans, sperr_je_art)
        dokumente = []
        for p in sorted(ordner.iterdir()):
            if zeilen := [z["text"] for z in L.lies([p]).zeilen]:
                dokumente.append({"datei": p.name, "zeilen": zeilen})
    gelesen = {d["datei"]: V._glatt(" ".join(d["zeilen"])) for d in dokumente}
    fragen = [f for f in satz["fragen"] if all(V._glatt(x) in gelesen.get(f["datei"], "") for x in f["noetig"])]
    eigene = {d["datei"] for d in satz["dokumente"]}
    ordner_wahl = {"klein": [d for d in dokumente if d["datei"] in eigene], "gross": dokumente}
    aus: dict = {"gewertet": len(fragen), "weggefallen": len(satz["fragen"]) - len(fragen), "ordner": {}}
    qv: dict = {}
    for titel, docs in ordner_wahl.items():
        erg: dict = {"dokumente": len(docs), "zeichen": sum(len(z) for d in docs for z in d["zeilen"]), "varianten": {}, "aufbau": {}, "faelle": []}
        for kontext in KONTEXTE:
            teile, eingaben = aufbau(docs, kontext)
            c = V.index(teile, "trigram")
            for vorsatz, (vq, vp) in U.VORSAETZE.items():
                start = time.perf_counter()
                vektoren = [array.array("f", ein(vp + x)) for _, x in eingaben]
                erg["aufbau"][f"{kontext} | {vorsatz}"] = {"abschnitte": len(teile), "vektoren": len(vektoren), "einbetten_s": round(time.perf_counter() - start, 1)}
                nummern = [i for i, _ in eingaben]
                treffer: dict = {}
                for f in fragen:
                    if (vq, f["id"]) not in qv:
                        qv[vq, f["id"]] = array.array("f", ein(vq + f["frage"]))
                    wort = H.rang_volltext(c, V.anfrage(f["frage"], "teilstueck"))
                    vektor = beste(vektoren, nummern, qv[vq, f["id"]])
                    wege = {"nur Wortstücke": wort, "nur Vektor": vektor, **U.mischen(wort, vektor)}
                    for regel, rang in wege.items():
                        treffer.setdefault(regel, {})[f["id"]] = (gefunden(rang, teile, f, 7000), gefunden(rang, teile, f, 3000))
                    if (kontext, vorsatz) == GRUNDLAGE[:2] and not treffer[GRUNDLAGE[2]][f["id"]][0]:
                        ziel = {i for i, a in enumerate(teile) if a["datei"] == f["datei"] and any(V._glatt(x) in V._glatt(a["inhalt"]) or V._glatt(a["inhalt"]) in V._glatt(x) for x in f["noetig"])}
                        platz = lambda rang: next((n for n, i in enumerate(rang, 1) if i in ziel), None)  # noqa: E731
                        erg["faelle"].append({"id": f["id"], "art": f["art"], "frage": f["frage"], "noetig": f["noetig"][0], "wort": platz(wort), "vektor": platz(vektor), "gemischt": platz(wege[GRUNDLAGE[2]])})
                for regel, tr in treffer.items():
                    erg["varianten"][f"{kontext} | {vorsatz} | {regel}"] = {n: [zaehle({i: x[g] for i, x in tr.items()}, fs) for g in (0, 1)] for n, fs in gruppen(fragen).items()}
                print(f"fertig: {titel}, {kontext}, {vorsatz}", flush=True)
        aus["ordner"][titel] = erg
        out.write_text(json.dumps(aus, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    v = aus["ordner"]["gross"]["varianten"]
    aus["gewaehlt"] = min(v, key=lambda n: (v[n]["entwicklung umschrieben"][0][0], v[n]["entwicklung umschrieben"][1][0], v[n]["entwicklung Fragen"][0][0]))
    out.write_text(json.dumps(aus, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return aus


def bericht_synonyme(a: dict) -> str:
    basis, wahl = " | ".join(GRUNDLAGE), a["gewaehlt"]
    spalten = [(h, g, i) for h in ("messung", "entwicklung", "alle") for g in ("umschrieben", "direkt") for i in (0, 1)]
    kopf = ["| Variante (verfehlt) | " + " | ".join(f"{h} {g} {('7.000', '3.000')[i]}" for h, g, i in spalten) + " |", "|---" * (len(spalten) + 1) + "|"]

    def zeile(name: str, w: dict) -> str:
        return f"| {name.replace(' | ', ', ')} | " + " | ".join(W._quote(*w[f"{h} {g}"][i]) for h, g, i in spalten) + " |"

    z = ["ERGEBNIS", "", f"Gewertet {a['gewertet']} Fragen, beim Lesen oder Sperren weggefallen {a['weggefallen']}. Gewählt an „entwicklung“ (großer Ordner): {wahl.replace(' | ', ', ')}", ""]
    for titel, o in a["ordner"].items():
        z += [f"**Ordner „{titel}“: {o['dokumente']} Unterlagen, {o['zeichen']} Zeichen**", "", "Bisheriger Stand, gewählte Variante und je Ursache ein Schritt:", *kopf]
        namen = [basis, wahl] + [f"600 | ohne Vorsatz | {r}" for r in ("3 feste Vektor-Plätze", "5 feste Vektor-Plätze", "nur Vektor", "nur Wortstücke")]
        namen += [f"{k} | ohne Vorsatz | gleich gewichtet" for k in KONTEXTE[1:]] + ["600 | mit query/passage | gleich gewichtet"]
        z += [zeile(n, o["varianten"][n]) for n in dict.fromkeys(namen)]
        z += ["", "Alle Varianten:", *kopf, *[zeile(n, w) for n, w in o["varianten"].items()], "", "Aufbau: " + json.dumps(o["aufbau"], ensure_ascii=False), "",
              "Vom bisherigen Stand bei 7.000 verfehlt (Platz der nötigen Stelle allein nach Wort, allein nach Vektor, gemischt):"]
        z += [f"- {f['id']} {f['art']}: {f['wort']}, {f['vektor']}, {f['gemischt']} | {f['frage']} -> {f['noetig']}" for f in o["faelle"]]
        z.append("")
    return "\n".join(z)


# ---------------------------------------------------------------- Begleiter zum 8-GB-Stresstest
def begleiter(art: str, ordner: Path, db: Path, satz_pfad: Path, out: Path, server, pause: float = 3.0, hoechstens: float = 3600.0) -> None:
    """„suche“: Index geladen, alle paar Sekunden eine Frage. „index“: liest und bettet ununterbrochen Dateien neu ein, der ungünstigste Fall."""
    fragen = lade_satz(satz_pfad)["fragen"]
    halt = []
    signal.signal(signal.SIGTERM, lambda *_: halt.append(1))
    index, s = Index(db), Suche(db)
    dateien = sorted(p for p in ordner.iterdir() if p.is_file())
    scans = [p for p in dateien if p.suffix == ".pdf" and b"/Image" in p.read_bytes()[:200_000]]
    reihe = scans + [p for p in dateien if p not in set(scans)]  # die teuren Texterkennungen zuerst
    n, spitze, ende = 0, {"begleiter": 0.0, "embedding": 0.0}, time.monotonic() + hoechstens
    pid = getattr(getattr(server, "p", None), "pid", None)

    def stand() -> None:
        if pid:
            spitze["embedding"] = max(spitze["embedding"], W._pss(pid))
            spitze["begleiter"] = max(spitze["begleiter"], sum(W._pss(p) for p in W._baum(os.getpid()) if p != pid))
        out.write_text(json.dumps({"art": art, "schritte": n, "spitze_gib": {k: round(v, 3) for k, v in spitze.items()}}) + "\n", encoding="utf-8")

    stand()
    print("bereit", flush=True)
    while not halt and time.monotonic() < ende:
        if art == "suche":
            f = fragen[n % len(fragen)]
            s.rang(f["frage"], einbetten(f["frage"]))
            time.sleep(pause)
        else:
            p = reihe[n % len(reihe)]
            u = L.lies([p])
            index.entferne(p.name)
            for a in U.teile_aus([{"datei": p.name, "zeilen": [z["text"] for z in u.zeilen]}], 600, False) if u.zeilen else []:
                i = index.c.execute("INSERT INTO abschnitt(datei, text, v) VALUES (?, ?, ?)", (p.name, a["text"], array.array("f", einbetten(a["inhalt"])).tobytes())).lastrowid
                index.c.execute("INSERT INTO t(rowid, text) VALUES (?, ?)", (i, a["text"]))
            index.c.commit()
        n += 1
        stand()


def starte_modell(protokoll: Path):
    return U.Einbetter(protokoll).server


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("befehl", choices=["groesse", "synonyme", "begleiter", "vorbereiten", "index", "suche"])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--satz", type=Path, default=SATZ)
    ap.add_argument("--zeichen", type=int, default=ZEICHEN_ABLENKUNG)
    ap.add_argument("--scans", type=float, default=ANTEIL_SCAN)
    ap.add_argument("--sperr-je-art", type=int, default=3)
    ap.add_argument("--ordner", type=Path)
    ap.add_argument("--db", type=Path)
    ap.add_argument("--zeilen", type=Path)
    ap.add_argument("--fragen", type=Path)
    ap.add_argument("--art", choices=["suche", "index"], default="suche")
    a = ap.parse_args(argv)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    if a.befehl == "index":  # Teilprozesse: der Modellserver läuft schon
        teil_index(a.ordner, a.db, a.out, a.zeilen)
        return 0
    if a.befehl == "suche":
        teil_suche(a.db, a.fragen, a.out)
        return 0
    server = starte_modell(a.out.with_suffix(".log"))
    try:
        if a.befehl == "groesse":
            print(bericht_groesse(groesse(a.out, a.satz, a.zeichen, a.scans, a.sperr_je_art, server)))
        elif a.befehl == "synonyme":
            print(bericht_synonyme(synonyme(a.out, a.satz, a.zeichen, a.scans, a.sperr_je_art, einbetten)))
        elif a.befehl == "vorbereiten":
            baue_ordner(a.ordner, lade_satz(a.satz), a.zeichen, a.scans, a.sperr_je_art)
            a.out.write_text(json.dumps(Index(a.db).aktualisiere(a.ordner, einbetten)) + "\n", encoding="utf-8")
        else:
            begleiter(a.art, a.ordner, a.db, a.satz, a.out, server)
    finally:
        server.stopp()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
