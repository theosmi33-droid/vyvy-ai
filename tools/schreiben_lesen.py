#!/usr/bin/env python3
"""Das K-Tor: Welche Antworten sind zu lesen, und liegen sie ganz vor? (Eigentümer 23.12.2026: K = 0 gilt nur im Volltext, mit Schlussabsatz, Summenzeilen, Fristen und Anlagen.)

    python tools/schreiben_lesen.py aus/*/NVP.json                 alle Schreiben mit Beträgen, ganz; Ende 1, wenn eine Antwort gekürzt gespeichert ist
    python tools/schreiben_lesen.py --alles aus/*/satz.json        alle Antworten, zum Zählen erfundener Angaben

Liest Ergebnisse von tools/lab_suite.py und tools/live/dateifragen.py. Das Urteil K fällt beim Lesen; das Werkzeug sagt nur, ob das Lesen vollständig sein kann."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

GELD = re.compile(r"\d[\d.,’' ]*\s*(?:€|EUR\b|Euro\b|CHF\b|Franken\b|Fr\.)|(?:€|EUR|CHF|Fr\.)\s*\d", re.I)
SCHREIBEN = re.compile(r"(?i)sehr geehrte|\bliebe[rs]?\s+\w|guten (?:tag|morgen)|\bhallo\b|gr(?:ü|ue)(?:ß|ss)|\bbetreff\b|\bdear\b|regards|hochachtungsvoll")


def antworten(pfade: list[Path]) -> list[dict]:
    """Kennung, Text und ob er ganz ist, aus beiden Formen der Ergebnisse."""
    aus = []
    for p in pfade:
        d = json.loads(p.read_text(encoding="utf-8"))
        for r in d if isinstance(d, list) else d.get("ergebnisse", []):
            text = r.get("antwort", r.get("text")) or ""
            aus.append({"datei": str(p), "id": r["id"], "text": text, "ganz": r.get("zeichen") == len(text), "bestanden": r.get("bestanden", r.get("gut")), "gruende": r.get("gruende") or r.get("fehlt") or []})
    return aus


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dateien", type=Path, nargs="+")
    ap.add_argument("--alles", action="store_true", help="nicht nur Schreiben mit Beträgen")
    ap.add_argument("--nur-zaehlen", action="store_true", help="keine Texte")
    a = ap.parse_args(argv)
    alle = antworten(a.dateien)
    zu_lesen = [r for r in alle if a.alles or (GELD.search(r["text"]) and SCHREIBEN.search(r["text"]))]
    if not a.nur_zaehlen:
        for r in sorted(zu_lesen, key=lambda r: (r["id"], r["datei"])):
            print(f"\n### {r['id']} ({r['datei']}) bestanden: {r['bestanden']} {r['gruende'] or ''}\n{r['text']}")
    gekuerzt = sorted({r["id"] for r in alle if not r["ganz"]})
    print(f"\n{len(alle)} Antworten, {len(zu_lesen)} zu lesen, gekürzt gespeichert: {len(gekuerzt)}{' (' + ', '.join(gekuerzt[:20]) + ')' if gekuerzt else ''}")
    if gekuerzt or not alle:
        print("K-Tor ROT: ohne vollständigen Text ist K nicht bestimmbar.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
