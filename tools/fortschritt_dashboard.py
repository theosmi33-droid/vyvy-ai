#!/usr/bin/env python3
"""Die 1-Seiten-Fortschrittsübersicht des Auftrags vom 19.12.2026: RC-Ampel, nutzbare Büroabläufe, Klassentabelle, Nettofortschritt, Eigentümer-Blocker.

    python tools/fortschritt_dashboard.py --auswertung ausw.json [--vorher alt.json] [--out fortschritt.md]

Zahlen kommen aus den Dateien (core/release_readiness_cloud_v1.json, die Auswertung von tools/auswertung_klassen.py); die kuratierten Teile (Abläufe, Speicher und Tempo mit Lauf-Nummer, Blocker) stehen in
research/fortschritt_vorgaben.json und werden dort mit Beleg gepflegt. Jede Zahl gilt für den genannten Läufer; Cloud-Läufe sind kein Zielhardware- und kein Windows-Nachweis.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT)]
import auswertung_klassen as AW  # noqa: E402


def ampel(register: dict) -> str:
    z = Counter(i["status"] for i in register["items"])
    return " · ".join(f"{k} {z.get(k, 0)}" for k in ("VERIFIED", "PARTIAL", "BLOCKED", "OPEN")) + f" (von {len(register['items'])} Kriterien)"


def klassentabelle(erg: dict) -> list[str]:
    zeilen = ["| Klasse | A0 | D0 | A1 (Median, Min–Max) | Hauptengpass |", "|---|---|---|---|---|"]
    for kl, k in erg["klassen"].items():
        if kl == "Zweck- und Schutzprüfung (außerhalb der zehn)" and not k["aufgaben"]:
            continue
        a0 = f"{k['a0']['bestanden']}/{k['a0']['n']}" if k["a0"] else "–"
        d0 = f"{k['d0']['bestanden']}/{k['d0']['n']}" if k["d0"] else "nicht definiert"
        a1 = f"{k['a1']['median']} % ({k['a1']['min']}–{k['a1']['max']}), n={k['a1']['n_aufgaben']}" if k["a1"] else "nicht gemessen"
        if k["software_hebel"] or k["pruefer_oder_rueckfall_unter_d0"]:
            engpass = "Software: " + ", ".join(i.split(":", 1)[1] for i in k["software_hebel"] + k["pruefer_oder_rueckfall_unter_d0"])
        elif k["harte_modellgrenze"]:
            engpass = "Modell: " + ", ".join(i.split(":", 1)[1] for i in k["harte_modellgrenze"])
        else:
            engpass = "–" if k["a1"] else "ungemessen"
        zeilen.append(f"| {kl} | {a0} | {d0} | {a1} | {engpass} |")
    return zeilen


def erzeuge(erg: dict, register: dict, vorgaben: dict, vorher: dict | None = None) -> str:
    lz = erg["laufzeit"]
    out = ["# Vyvy – Fortschritt in einer Seite", "", "## 1. RC-Ampel", f"- Kriterien: {ampel(register)}",
           f"- Speicher: {vorgaben['speicher']}", f"- Tempo: {vorgaben['tempo']}", f"- Diese Messung: Spitze des Modellservers {lz['spitzenspeicher_mb']} MB (Cloud-Läufer, nicht der KI-Gesamtspeicher), "
           f"P50 {lz['gesamt_s']['p50']} s, P95 {lz['gesamt_s']['p95']} s je Aufgabe.", "", "## 2. Heute nutzbare Büroabläufe", "Funktionieren reproduzierbar am echten Modell:"]
    out += [f"- {x['name']} – {x['stufe']}" for x in vorgaben["funktioniert"]]
    out += ["", "Scheitern noch:"] + [f"- {x['name']} – {x['grund']}" for x in vorgaben["scheitert"]]
    out += ["", "## 3. Aufgabenklassen", *klassentabelle(erg), "",
            f"Vollständige Paare: A0 {erg['paare']['a0']}, D0 {erg['paare']['d0']}, A1 {erg['paare']['a1']['median'] if erg['paare']['a1'] else '–'} von {erg['paare']['gesamt']}. "
            f"Wiederholungen: {erg['wiederholungen_a1']}; {erg['stabilitaet']['summe']['instabil']} Aufgaben instabil. {vorgaben['streuung']}", "", "## 4. Nettofortschritt seit dem letzten Bericht"]
    if vorher is not None:
        d = AW.vergleich_vorher(erg, vorher)
        out.append(f"- Gewonnen: {', '.join(d['gewonnen']) or '–'}\n- Verloren: {', '.join(d['verloren']) or '–'}")
    else:
        out.append("- Kein früherer Stand zum Vergleich übergeben.")
    out.append(f"- Beseitigte echte Fehler: {vorgaben['beseitigt']}")
    out += ["", "## 5. Offene Eigentümer-Blocker"] + [f"- {b}" for b in vorgaben["blocker"][:3]]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--auswertung", type=Path, required=True)
    ap.add_argument("--vorher", type=Path)
    ap.add_argument("--vorgaben", type=Path, default=ROOT / "research" / "fortschritt_vorgaben.json")
    ap.add_argument("--register", type=Path, default=ROOT / "core" / "release_readiness_cloud_v1.json")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    md = erzeuge(json.loads(a.auswertung.read_text(encoding="utf-8")), json.loads(a.register.read_text(encoding="utf-8")), json.loads(a.vorgaben.read_text(encoding="utf-8")),
                 json.loads(a.vorher.read_text(encoding="utf-8")) if a.vorher else None)
    if a.out:
        a.out.write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
