#!/usr/bin/env python3
"""Echte Büro-Dateien durch den Büro-Weg schicken und zählen, was gelesen wird und woran es scheitert (Stufe B: nicht mehr nur selbst gebaute Testdateien).

    python tools/echtdateien_pruefen.py <Ordner mit eigenen Dateien>            nur Zahlen und Klassen, kein Inhalt
    python tools/echtdateien_pruefen.py <Ordner> --namen                         zusätzlich die Dateinamen in der Ausgabe (lokal)
    python tools/echtdateien_pruefen.py <Ordner> --text 200                      zusätzlich die ersten 200 Zeichen jedes Ergebnisses (lokal, nur für eigene Dateien)

Läuft nur auf diesem Rechner: kein Modell, kein Netz, keine Ablage. Jede Datei wird in einen Wegwerfordner kopiert und dort gelesen; die Quelle bleibt unverändert, der Wegwerfordner verschwindet am Ende.
Die Ausgabe nennt je Datei Art und Ergebnisklasse und zählt, welche Excel-Funktionen das Programm nicht rechnet; Inhalte (Texte, Beträge, Namen) stehen nur mit den Schaltern oben darin.
Nachweisstand: ein Werkzeug zum Messen; was damit an echten Dateien gemessen wird, steht erst nach dem Lauf des Menschen fest."""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vyvy_core import buerodatei as B  # noqa: E402
from vyvy_core import bueroweg as BW  # noqa: E402

ART = {".docx": "docx_lesen", ".xlsx": "xlsx_lesen", ".pdf": "pdf_lesen", ".xml": "erechnung_lesen"}
GERECHNET = {"SUM", "ROUND", "AVERAGE", "MIN", "MAX", "COUNT"}
KLASSEN = (("verschlüsselt", "verschlüsselt"), ("ebInterface", "ältere ebInterface-Fassung"), ("keine lesbare E-Rechnung", "keine lesbare E-Rechnung"), ("beschädigt", "beschädigt oder falsches Format"),
           ("größer", "zu groß"), ("Zirkelbezug", "Zirkelbezug"), ("kein Zahlenwert", "Text in einer Rechenzelle"), ("Funktion oder Name", "Excel-Funktion nicht gerechnet"), ("Blatt", "Blatt fehlt"),
           ("Seiten", "zu viele Seiten"))


def klasse(meldung: str) -> str:
    return next((k for teil, k in KLASSEN if teil in meldung), "andere Meldung")


def funktionen(pfad: Path) -> Counter:
    """Namen der Funktionen in den Formeln einer Mappe (nur die Namen, nie die Formel selbst)."""
    z: Counter = Counter()
    for zellen in B.lies_xlsx(pfad).values():
        for wert in zellen.values():
            if isinstance(wert, str) and wert.startswith("="):
                z.update(n.upper() for n in re.findall(r"([A-Za-z][A-Za-z0-9.]*)\(", wert))
    return z


def pruefe_datei(quelle: Path, arbeit: Path, nr: int) -> dict:
    endung = quelle.suffix.lower()
    name = f"d{nr}{endung}"
    ziel = arbeit / name
    shutil.copyfile(quelle, ziel)
    erg: dict = {"art": endung[1:], "klasse": "gelesen", "hinweise": 0, "text": "", "formeln": Counter(), "rechnet": ""}
    if ziel.stat().st_size > BW.MAX_BYTES:
        erg["klasse"] = "zu groß (über 10 MB)"
        return erg
    try:
        e = BW.fuehre_aus_dict({"aktion": ART[endung], "datei": name}, arbeit)
        erg["text"] = e.text
        erg["hinweise"] = e.text.count("Hinweis zur Prüfung")
        if endung == ".pdf" and not re.search(r"\w", re.sub(r"\[Seite \d+\]", "", e.text.split("\nHinweis zur Prüfung")[0])):  # the notes of the program are no text of the file
            erg["klasse"] = "ohne Text (vermutlich Scan)"
        elif endung == ".pdf" and "per OCR gelesen" in e.text:
            erg["klasse"] = "per OCR gelesen (Prüfung empfohlen)"
        elif erg["hinweise"]:
            erg["klasse"] = "gelesen mit Hinweis"
        if endung == ".xlsx":
            erg["formeln"] = funktionen(ziel)
            try:
                BW.fuehre_aus_dict({"aktion": "xlsx_berechnen", "datei": name}, arbeit)
                erg["rechnet"] = "gerechnet"
            except (ValueError, LookupError) as ex:
                erg["rechnet"] = "nicht gerechnet: " + klasse(str(ex))
    except (ValueError, LookupError) as ex:
        erg["klasse"] = "nicht gelesen: " + klasse(str(ex))
    return erg


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("ordner", type=Path)
    ap.add_argument("--namen", action="store_true", help="Dateinamen in der Ausgabe nennen")
    ap.add_argument("--text", type=int, default=0, help="die ersten N Zeichen des Ergebnisses je Datei zeigen")
    ap.add_argument("--max", type=int, default=200, help="höchstens so viele Dateien")
    a = ap.parse_args(argv)
    if not a.ordner.is_dir():
        print(f"Kein Ordner: {a.ordner}", file=sys.stderr)
        return 2
    dateien = sorted(p for p in a.ordner.rglob("*") if p.is_file() and p.suffix.lower() in ART and not p.name.startswith("~$"))[: a.max]
    if not dateien:
        print("Keine .docx, .xlsx, .pdf oder .xml gefunden.", file=sys.stderr)
        return 2
    zeilen, klassen, rechnen, fehlend = [], Counter(), Counter(), Counter()
    with tempfile.TemporaryDirectory(prefix="vyvy_echt_") as tmp:
        arbeit = Path(tmp)
        for nr, p in enumerate(dateien, 1):
            r = pruefe_datei(p, arbeit, nr)
            klassen[(r["art"], r["klasse"])] += 1
            if r["rechnet"]:
                rechnen[r["rechnet"]] += 1
            fehlend.update({f: n for f, n in r["formeln"].items() if f not in GERECHNET})
            zeilen.append(f"{nr:3d}  {r['art']:5s} {r['klasse']}" + (f"  [{r['rechnet']}]" if r["rechnet"] else "") + (f"  {p.name}" if a.namen else "") + (f"\n       {r['text'][: a.text]!r}" if a.text else ""))
    print("\n".join(zeilen), "\n")
    print(f"{len(dateien)} Dateien geprüft")
    for (art, k), n in sorted(klassen.items()):
        print(f"  {art:5s} {n:3d}  {k}")
    if rechnen:
        print("Excel-Formeln:", "; ".join(f"{k} {n}" for k, n in rechnen.items()))
    if fehlend:
        print("Funktionen in den Formeln, die das Programm nicht rechnet (Anzahl der Stellen):", ", ".join(f"{f}×{n}" for f, n in fehlend.most_common(15)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
