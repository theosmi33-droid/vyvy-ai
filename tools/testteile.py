#!/usr/bin/env python3
"""Teilt die öffentlichen Tests (tests.yml) auf Aufträge auf, die gleichzeitig auf getrennten Maschinen laufen.

    python tools/testteile.py 2 5                          die Testdateien von Teil 2 von 5, eine je Zeile
    python tools/testteile.py lizenz                       die Testdateien des eigenen Auftrags für Lizenzen und Stückliste
    python tools/testteile.py messen TEILE/*/junit.xml     Sekunden je Testdatei als JSON, der neue Inhalt von tests/testdauer.json

Die Dateien bleiben in der Reihenfolge der ganzen Suite; geschnitten wird dort, wo die gemessene Dauer (tests/testdauer.json) ungefähr gleich große Stücke ergibt. So laufen in jedem Teil dieselben Dateien
hintereinander wie im ungeteilten Lauf. Eine Datei ohne Messwert zählt nach der Zahl ihrer Testfunktionen und landet ohne Zutun in genau einem Teil; veraltete Messwerte machen einen Teil langsamer, nie unvollständig.

Neu messen, wenn die Teile auseinanderlaufen: gh run download LAUF -p 'tests-teil-*' -D ORDNER, danach „messen“ mit den Dateien darin.
Stand 22.12.2026: geschätzt aus den Zeitstempeln der drei Läufe 51045092250, 51048929646 und 51051758705 (eine Zeile je 72 Tests); drei langsame Dateien einzeln gemessen.
"""

from __future__ import annotations

import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
DAUER = TESTS / "testdauer.json"
LIZENZ = ("test_lizenzfilter.py", "test_sbom.py")
JE_FUNKTION_S = 0.15


def sekunden() -> dict[str, float]:
    return json.loads(DAUER.read_text(encoding="utf-8")) if DAUER.is_file() else {}


def gewicht(datei: Path, dauer: dict[str, float]) -> float:
    if datei.name in dauer:
        return max(0.01, dauer[datei.name])
    return JE_FUNKTION_S * max(1, len(re.findall(r"(?m)^\s*(?:async )?def test_", datei.read_text(encoding="utf-8"))))


def _pfad(datei: Path) -> str:
    return datei.relative_to(ROOT).as_posix() if datei.is_relative_to(ROOT) else str(datei)


def teil(nr: int, anzahl: int, ordner: Path = TESTS, dauer: dict[str, float] | None = None) -> list[str]:
    dauer = sekunden() if dauer is None else dauer
    dateien = sorted(p for p in {*ordner.rglob("test_*.py"), *ordner.rglob("*_test.py")} if p.name not in LIZENZ)
    gewichte = [gewicht(p, dauer) for p in dateien]
    gesamt, bis, treffer = sum(gewichte), 0.0, []
    for p, g in zip(dateien, gewichte):
        if min(anzahl, 1 + int(anzahl * (bis + g / 2) / gesamt)) == nr:
            treffer.append(_pfad(p))
        bis += g
    return treffer


def lizenz() -> list[str]:
    return [_pfad(TESTS / name) for name in LIZENZ]


def messen(ergebnisse: list[str]) -> dict[str, float]:
    summe: dict[str, float] = {}
    for ergebnis in ergebnisse:
        for fall in ET.parse(ergebnis).getroot().iter("testcase"):
            if (m := re.search(r"(?:^|\.)(test_\w+|\w+_test)(?:\.|$)", fall.get("classname") or fall.get("name", ""))):
                summe[m[1] + ".py"] = summe.get(m[1] + ".py", 0.0) + float(fall.get("time", 0))
    return {name: round(s, 2) for name, s in sorted(summe.items())}


def main(argv: list[str]) -> int:
    if len(argv) > 1 and argv[0] == "messen":
        print(json.dumps(messen(argv[1:]), indent=0))
        return 0
    if argv == ["lizenz"]:
        dateien = lizenz()
    elif len(argv) == 2 and all(a.isdigit() for a in argv) and 1 <= int(argv[0]) <= int(argv[1]):
        dateien = teil(int(argv[0]), int(argv[1]))
    else:
        raise SystemExit("Aufruf: testteile.py TEIL ANZAHL | lizenz | messen junit.xml …")
    if not dateien:  # ohne Dateien startete pytest die ganze Suite
        raise SystemExit("Teil ohne Testdateien")
    print("\n".join(dateien))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
