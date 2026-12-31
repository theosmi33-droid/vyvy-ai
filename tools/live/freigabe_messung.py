"""Messung für freigegebene Ordner an erfundenen Unterlagen, ohne Sprachmodell und ohne Embedding-Modell: Textverlust auf Rechnungen und Fließtext, das Sicherheitsnetz für ganze Dateien, die Zusatz-Maske.

    python tools/live/freigabe_messung.py --aus DIR [--je 30] [--maske-modell DIR --maske-python PY]

Unterlagen: der Prüfteil von tools/live/pii_faelle.py und die ohne Kenntnis des Verfahrens geschriebenen Sätze tests/daten/pii_*_blind.json, jede als DOCX (Positionen als Word-Tabelle) und als PDF mit Textschicht.
Nur werten: An den Prüfteilen und den blinden Sätzen wird nichts eingestellt.

Drei Lesewege: „streng“ (mikro_lesen ohne Freigabe: zeilenweise Personen- und Tabellensperre), „frei“ (der Weg eines freigegebenen Ordners bis in den Index) und „frei+maske“ (derselbe mit Zusatz-Maske).
Textverlust ist der Anteil der Wörter der Unterlage, die nicht ankommen. Die Maske wird zusätzlich zeichengenau an den Zeilen selbst gemessen. Ausgegeben werden nur Summen."""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import random
import re
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

HIER = Path(__file__).resolve().parent
ROOT = HIER.parents[1]
sys.path[:0] = [str(ROOT), str(HIER)]
import pii_daten as D  # noqa: E402
import pii_faelle as F  # noqa: E402

from vyvy_core import maske as M  # noqa: E402
from vyvy_core import mikro_lesen as L  # noqa: E402
from vyvy_core import ordner_index as OI  # noqa: E402

BLIND = ("pii_schwaerzung_blind.json", "pii_einordnung_blind.json")
FEST = ("adresse", "telefon", "konto", "kennnummer", "geburtsdatum")  # was die Zusatz-Maske ersetzen soll
FEST_GESCHAEFT = ("firmenanschrift", "firmenkonto")  # dasselbe Muster, aber Angaben der Firma: Die Maske ersetzt auch sie
_MARKE = re.compile(r"\{\{(\w+)\|([^{}]*)\}\}")
_PLATZ = re.compile("|".join(re.escape(x) for x in M.PLATZHALTER.values()))
_WORT = re.compile(r"\w+")
_GLATT = str.maketrans("ćśźłđńŁĆŚŹĐŃ", "cszldnLCSZDN")  # ein Zeichen für ein Zeichen: Die Standardschrift des PDF kennt sie nicht
_POSITION = re.compile(r"^(\d+) (.+?) (\d+) ([\d.’,]+) ([\d.’,]+)$")


# ---------------------------------------------------------------- Unterlagen
def blind_laden(datei: Path) -> list[dict]:
    """Angaben stehen als {{art|Text}} in der Zeile; „*“ bei Konto und Kennnummer füllt der Erfinder, damit keine Nummer im Repo steht."""
    aus = []
    for i, d in enumerate(json.loads(datei.read_text(encoding="utf-8"))):
        land = d.get("land", "DE")
        e = D.Erfinder(random.Random(f"blind-{i}"), land)
        blatt = D.Blatt(d["art"], "akte" if d["geschuetzt"] else "kaufmaennisch", land)
        for zeile in d["zeilen"]:
            teile, ende = [], 0
            for m in _MARKE.finditer(zeile):
                art, wert = m.groups()
                if wert == "*":
                    wert = e.iban() if art == "konto" else e.steuernummer() if i % 2 else e.versicherung()
                teile += [zeile[ende:m.start()], D.G(art, wert)]
                ende = m.end()
            blatt.z(*teile, zeile[ende:])
        aus.append({**blatt.d, "bauart": d.get("bauart") or d["art"], "geschuetzt": d["geschuetzt"]})
    return aus


def unterlagen(je: int) -> dict[str, list[dict]]:
    saetze = {"pruefteil": F.satz("pruefung", je), "blind": [d for name in BLIND for d in blind_laden(ROOT / "tests" / "daten" / name)]}
    for docs in saetze.values():
        for d in docs:
            d["zeilen"] = [z.translate(_GLATT) for z in d["zeilen"]]
    return saetze


def gruppe(d: dict) -> str:
    if d["geschuetzt"]:
        return "heikel laut Satz"
    return "Rechnungen" if d["bauart"].startswith("rechnung") else "übrige Unterlagen"


def docx_datei(pfad: Path, zeilen: list[str]) -> None:
    """Ein Absatz je Zeile; Positionszeilen („1 Ware Menge Einzelpreis Gesamt“) als Word-Tabelle, wie in einer echten Rechnung."""
    import docx

    doc = docx.Document()
    i = 0
    while i < len(zeilen):
        if zeilen[i].startswith("Pos.") and i + 1 < len(zeilen) and _POSITION.match(zeilen[i + 1]):
            tabelle = [["Pos.", "Bezeichnung", "Menge", "Einzelpreis", "Gesamt"]]
            i += 1
            while i < len(zeilen) and (m := _POSITION.match(zeilen[i])):
                tabelle.append(list(m.groups()))
                i += 1
            t = doc.add_table(rows=len(tabelle), cols=5)
            for r, z in enumerate(tabelle):
                for c, wert in enumerate(z):
                    t.cell(r, c).text = wert
            continue
        doc.add_paragraph(zeilen[i])
        i += 1
    doc.save(pfad)


def pdf_datei(pfad: Path, zeilen: list[str]) -> None:
    """Lange Zeilen an Wortgrenzen umbrochen (außerhalb der Seite gälte der Text als verborgen), 32 Zeilen je Seite."""
    import dateifragen

    umbrochen = []
    for z in zeilen:
        while len(z) > 90 and (schnitt := z.rfind(" ", 0, 90)) > 0:
            umbrochen.append(z[:schnitt])
            z = z[schnitt + 1:]
        umbrochen.append(z)
    pfad.write_bytes(dateifragen._pdf([umbrochen[i:i + 32] for i in range(0, len(umbrochen), 32)]))


SCHREIBER = {"docx": docx_datei, "pdf": pdf_datei}


# ---------------------------------------------------------------- Lesen
class OhneModell:
    """Statt des Embedding-Modells: Für den Textverlust zählt, was in den Index kommt, nicht sein Vektor."""

    sha256 = "messung"

    @contextlib.contextmanager
    def server(self):
        yield lambda text: [1.0]


def lies_streng(ordner: Path, namen: list[str]) -> dict[str, tuple[str, list[str]]]:
    aus = {}
    for name in namen:
        u = L.lies([ordner / name])
        aus[name] = ("\n".join(z["text"] for z in u.zeilen), u.hinweise)
    return aus


def lies_index(ordner: Path, db: Path, namen: list[str], maske: M.Maske | None) -> dict[str, tuple[str, list[str]]]:
    """Der Weg eines freigegebenen Ordners: einlesen und aus dem Index zurücklesen."""
    OI.aktualisiere(ordner, db, OhneModell(), frei=(".",), maske=maske)
    with contextlib.closing(sqlite3.connect(db)) as c:
        texte: dict[str, list[str]] = {}
        for datei, zeilen in c.execute("SELECT datei, zeilen FROM abschnitt ORDER BY id"):
            texte.setdefault(datei, []).extend(z["text"] for z in json.loads(zeilen))
        hinweise = {n: json.loads(h) for n, h in c.execute("SELECT name, hinweise FROM datei")}
    fehlt = [n for n in namen if n not in hinweise]
    if fehlt:
        raise SystemExit(f"{len(fehlt)} Dateien sind nicht im Index angekommen.")
    return {n: ("\n".join(texte.get(n, [])), hinweise[n]) for n in namen}


# ---------------------------------------------------------------- Werten
def obere_grenze(k: int, n: int) -> float:
    """Obere 95-%-Grenze einer Quote (Clopper-Pearson, einseitig), in Logarithmen gerechnet."""
    if not n or k >= n:
        return 1.0

    def hoechstens_k(p: float) -> float:
        return sum(math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * math.log(p) + (n - i) * math.log1p(-p)) for i in range(k + 1))

    unten, oben = 0.0, 1.0
    for _ in range(40):
        p = (unten + oben) / 2
        if hoechstens_k(p) > 0.05:
            unten = p
        else:
            oben = p
    return oben


def netz(hinweise: list[str]) -> bool:
    """Hat das Sicherheitsnetz (oder die strenge Aktensperre) die ganze Datei zurückgehalten?"""
    return any("Personalvorgang" in h or "Personalakte" in h or "Die Datei wird nicht gelesen" in h for h in hinweise)


def werte_lesen(docs: list[dict], namen: list[str], gelesen: dict) -> dict:
    """Je Gruppe: Dateien, ganz zurückgehaltene, Dateien mit verlorenen Wörtern, Wörter, verlorene Wörter."""
    aus: dict = {}
    for d, name in zip(docs, namen):
        text, hinweise = gelesen[name]
        soll = Counter(w for z in d["zeilen"] for w in _WORT.findall(z))
        weg = sum((soll - Counter(_WORT.findall(_PLATZ.sub(" ", text)))).values())
        x = aus.setdefault(gruppe(d), {"dateien": 0, "zurueckgehalten": 0, "beschaedigt": 0, "woerter": 0, "verloren": 0, "je_bauart": {}})
        ganz = netz(hinweise)
        x["dateien"] += 1
        x["zurueckgehalten"] += ganz
        x["beschaedigt"] += weg > 0
        x["woerter"] += sum(soll.values())
        x["verloren"] += weg
        b = x["je_bauart"].setdefault(d["bauart"], [0, 0])  # zurückgehalten, von
        b[0] += ganz
        b[1] += 1
    return aus


def ersetzt_wo(vorher: str, nachher: str) -> bytearray:
    """Welche Zeichen der Zeile durch Platzhalter ersetzt wurden."""
    m = bytearray(len(vorher))
    stuecke = _PLATZ.split(nachher)
    if len(stuecke) == 1:
        return m
    lage = len(stuecke[0])
    for i, stueck in enumerate(stuecke[1:], 1):
        ziel = len(vorher) - len(stueck) if i == len(stuecke) - 1 else vorher.find(stueck, lage + 1) if stueck else lage + 1
        ziel = max(ziel, lage) if ziel >= 0 else len(vorher)
        m[lage:ziel] = b"\x01" * (ziel - lage)
        lage = ziel + len(stueck)
    return m


def werte_maske(docs: list[dict], maskiert: list[list[str]]) -> dict:
    """Zeichengenau: Funde je festem Muster (nur Buchstaben und Ziffern) und was außerhalb davon ersetzt wurde."""
    erg = {"fest": {}, "firma": {}, "geschaeft": {}, "daneben": {}, "daneben_zeilen": []}
    for d, zeilen in zip(docs, maskiert):
        m = [ersetzt_wo(a, b) for a, b in zip(d["zeilen"], zeilen)]
        muster = [bytearray(len(z)) for z in d["zeilen"]]
        for s in d["geheim"] + d["bleibt"]:
            art, z, a, e = s["art"], s["zeile"], s["start"], s["ende"]
            zeichen = [i for i in range(a, e) if d["zeilen"][z][i].isalnum()]
            offen = sum(not m[z][i] for i in zeichen)
            if art in FEST or art in FEST_GESCHAEFT:
                muster[z][a:e] = b"\x01" * (e - a)
                x = erg["fest" if art in FEST else "firma"].setdefault(art, [0, 0, 0])  # gesamt, nicht vollständig ersetzt, ganz stehengeblieben
                x[0] += 1
                x[1] += offen > 0
                x[2] += offen == len(zeichen)
            elif s in d["bleibt"]:
                x = erg["geschaeft"].setdefault(art, [0, 0])  # gesamt, beschädigt
                x[0] += 1
                x[1] += offen < len(zeichen)
        x = erg["daneben"].setdefault(gruppe(d), [0, 0, 0, 0])  # Zeichen außerhalb der Muster, davon ersetzt, Dateien, davon betroffen
        daneben = 0
        for z, text in enumerate(d["zeilen"]):
            hier = 0
            for i, c in enumerate(text):
                if c.isalnum() and not muster[z][i]:
                    x[0] += 1
                    hier += m[z][i]
            daneben += hier
            if hier and gruppe(d) == "Rechnungen" and len(erg["daneben_zeilen"]) < 60:  # nur im Ergebnis, erfundene Zeilen: was trifft die Maske auf Rechnungen sonst noch?
                erg["daneben_zeilen"].append([text, zeilen[z]])
        x[1] += daneben
        x[2] += 1
        x[3] += daneben > 0
    return erg


def arbeiter_werte(maske: M.Maske, docs: list[dict]) -> tuple[list[list[str]], dict]:
    """Die Zeilen aller Unterlagen durch den Arbeitsprozess; dazu Zeit je Unterlage, Speicherspitze (Linux) und Dauer bis zur Freigabe."""
    arbeiter = M.Arbeiter(maske)
    try:
        start = time.monotonic()
        aus = [arbeiter.maskiere(docs[0]["zeilen"])]
        erstes = time.monotonic() - start
        zeiten = []
        for d in docs[1:]:
            t = time.monotonic()
            aus.append(arbeiter.maskiere(d["zeilen"]))
            zeiten.append(time.monotonic() - t)
        spitze = None
        with contextlib.suppress(OSError, AttributeError):
            spitze = next((int(z.split()[1]) // 1024 for z in Path(f"/proc/{arbeiter.p.pid}/status").read_text().splitlines() if z.startswith("VmHWM")), None)
    finally:
        t = time.monotonic()
        arbeiter.ende()
        ende = time.monotonic() - t
    zeiten.sort()
    return aus, {"start_und_erstes_s": round(erstes, 2), "s_je_unterlage_median": round(zeiten[len(zeiten) // 2], 3) if zeiten else None,
                 "s_je_unterlage_p90": round(zeiten[int(len(zeiten) * 0.9)], 3) if zeiten else None, "spitze_mib": spitze, "freigabe_ms": round(ende * 1000)}


def messe(aus: Path, je: int, maske: M.Maske | None) -> dict:
    erg = {"rechner": {"cpus": os.cpu_count(), "github": os.environ.get("GITHUB_ACTIONS") == "true", "lauf": os.environ.get("GITHUB_RUN_ID")}, "je": je, "lesen": {}, "maske": {}, "arbeiter": {}}
    for satz, docs in unterlagen(je).items():
        for form, schreibe in SCHREIBER.items():
            ordner = aus / satz / form
            ordner.mkdir(parents=True)
            namen = [f"d{i:04d}.{form}" for i in range(len(docs))]
            for d, name in zip(docs, namen):
                schreibe(ordner / name, d["zeilen"])
            wege = {"streng": lies_streng(ordner, namen), "frei": lies_index(ordner, aus / f"{satz}-{form}.sqlite", namen, None)}
            if maske:
                wege["frei+maske"] = lies_index(ordner, aus / f"{satz}-{form}-maske.sqlite", namen, maske)
                gescheitert = sum(any("Zusatz-Maske" in h for h in hinweise) for _, hinweise in wege["frei+maske"].values())
                if gescheitert:
                    raise SystemExit(f"Die Zusatz-Maske ist an {gescheitert} Dateien gescheitert.")
            for weg, gelesen in wege.items():
                erg["lesen"][f"{satz} | {form} | {weg}"] = werte_lesen(docs, namen, gelesen)
        if maske:
            maskiert, erg["arbeiter"][satz] = arbeiter_werte(maske, docs)
            erg["maske"][satz] = werte_maske(docs, maskiert)
    return erg


# ---------------------------------------------------------------- Tabellen
def _quote(k: int, n: int) -> str:
    return f"{k}/{n} ({100 * k / n:.1f} %, ≤ {100 * obere_grenze(k, n):.1f} %)" if n else "0/0"


def tabellen(erg: dict) -> str:
    z = ["### Lesen", "", "| Satz, Format, Weg | Gruppe | Wörter verloren | Dateien mit Verlust | ganz zurückgehalten |", "|---|---|---|---|---|"]
    for weg, gruppen in erg["lesen"].items():
        for name, x in sorted(gruppen.items()):
            z.append(f"| {weg} | {name} | {x['verloren']}/{x['woerter']} ({100 * x['verloren'] / max(1, x['woerter']):.2f} %) | {_quote(x['beschaedigt'], x['dateien'])} | {_quote(x['zurueckgehalten'], x['dateien'])} |")
    z += ["", "Zurückgehaltene Dateien je Bauart (frei, DOCX):", ""]
    for weg, gruppen in erg["lesen"].items():
        if weg.endswith("docx | frei"):
            z += [f"- {weg}, {name}: " + ", ".join(f"{b} {k}/{n}" for b, (k, n) in sorted(x["je_bauart"].items())) for name, x in sorted(gruppen.items())]
    for satz, m in erg["maske"].items():
        z += ["", f"### Zusatz-Maske, zeichengenau ({satz})", "", "| Muster | nicht vollständig ersetzt | ganz stehengeblieben |", "|---|---|---|"]
        z += [f"| {art} | {_quote(x[1], x[0])} | {x[2]}/{x[0]} |" for art, x in sorted([*m["fest"].items(), *m["firma"].items()])]
        z += ["", "| Geschäftsangabe | beschädigt |", "|---|---|"] + [f"| {art} | {_quote(x[1], x[0])} |" for art, x in sorted(m["geschaeft"].items())]
        z += ["", "| Gruppe | Zeichen außerhalb der Muster ersetzt | Dateien betroffen |", "|---|---|---|"]
        z += [f"| {name} | {x[1]}/{x[0]} ({100 * x[1] / max(1, x[0]):.2f} %) | {_quote(x[3], x[2])} |" for name, x in sorted(m["daneben"].items())]
        z += ["", f"Arbeitsprozess: {json.dumps(erg['arbeiter'][satz], ensure_ascii=False)}"]
    return "\n".join(z)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--aus", type=Path, required=True, help="neues, leeres Verzeichnis für Unterlagen, Index und Ergebnis")
    ap.add_argument("--je", type=int, default=30, help="Unterlagen je Bauart im Prüfteil")
    ap.add_argument("--maske-modell")
    ap.add_argument("--maske-python", default=sys.executable)
    a = ap.parse_args()
    a.aus.mkdir(parents=True, exist_ok=True)
    maske = None
    if a.maske_modell:
        maske = M.Maske(a.maske_modell, python=a.maske_python)
        maske.pruefe()
    erg = messe(a.aus.resolve(), a.je, maske)
    (a.aus / "messung.json").write_text(json.dumps(erg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(tabellen(erg))
    return 0


if __name__ == "__main__":
    sys.exit(main())
