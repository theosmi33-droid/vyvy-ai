#!/usr/bin/env python3
"""Auswertung der Diagnose A0 gegen D0: je Aufgabe und je Paar, getrennt nach einzelnen Aufgaben und vollständigen Paaren.

Je Aufgabe genau eine Kategorie: beide bestanden · nur D0 bestanden · nur A0 bestanden · beide gescheitert · nicht auswertbar (fehlt in einem der Läufe oder ohne Vorgabe).
Ein Paar zählt nur ganz (beide Aufgaben bestanden). Die erste fehlerhafte Stufe eines gescheiterten A0-Falls wird aus dem Protokoll des Laufs abgeleitet, nicht geraten.
D0 ist eine diagnostische Intervention: der Unterschied zeigt, wo die Verarbeitung verliert, wenn Absicht, Quelle und Rechenergebnis richtig vorliegen, keine erreichbare Produktqualität.

    python tools/diagnose_auswertung.py --a0 a0.json --d0 d0.json --out ergebnis.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def laden(pfad: Path) -> dict[str, dict]:
    doc = json.loads(Path(pfad).read_text(encoding="utf-8"))
    return {r["id"]: r for r in doc.get("ergebnisse", [])}


def erste_stufe(r: dict) -> str:
    """Die erste fehlerhafte Stufe eines gescheiterten Falls, aus den Angaben des Laufs: Zeit, Werkzeugargumente, Rückfall/Ablehnung, Antwortprüfung, Kern ohne Werkzeug, Antwortinhalt."""
    kern = r.get("kern") or {}
    if r.get("zeit_ueberschritten"):
        return "Zeit"
    if kern.get("fehlaufrufe"):
        return "Werkzeugargumente"
    if r.get("klasse") == "unnoetige_ablehnung":
        return "Antwortprüfung (Ablehnung)" if kern.get("probleme") else "Rückfall oder Ablehnung"
    if r.get("klasse") in ("falscher_inhalt", "halluzination", "unvollstaendig"):
        erwartet_zahl = any(str(g).startswith("erwartete Zahl") for g in (r.get("gruende") or []))
        if erwartet_zahl and not (kern.get("rechenlog") or kern.get("weg")):
            return "Kern ohne Werkzeug"
        return "Antwortinhalt"
    return "Prüfproblem" if r.get("gruende") else ""


def kategorie(a0: dict | None, d0: dict | None) -> str:
    if a0 is None or d0 is None:
        return "nicht auswertbar"
    a, d = bool(a0.get("bestanden")), bool(d0.get("bestanden"))
    return "beide bestanden" if a and d else "nur D0 bestanden" if d else "nur A0 bestanden" if a else "beide gescheitert"


def auswerten(a0: dict[str, dict], d0: dict[str, dict], paare: dict[str, str] | None = None) -> dict:
    ids = sorted(set(a0) | set(d0))
    je = {i: kategorie(a0.get(i), d0.get(i)) for i in ids}
    zaehl = {k: sum(1 for v in je.values() if v == k) for k in ("beide bestanden", "nur D0 bestanden", "nur A0 bestanden", "beide gescheitert", "nicht auswertbar")}
    stufen: dict[str, int] = {}
    for i in ids:
        if a0.get(i) and not a0[i].get("bestanden"):
            s = erste_stufe(a0[i]) or "unbestimmt"
            stufen[s] = stufen.get(s, 0) + 1
    out = {"aufgaben": len(ids), "je_aufgabe": je, "zaehlung": zaehl, "erste_stufe_a0": stufen, "bestanden": {"a0": sum(1 for r in a0.values() if r.get("bestanden")), "d0": sum(1 for r in d0.values() if r.get("bestanden"))},
           "median_sekunden": {"a0": _median([r.get("sekunden") for r in a0.values()]), "d0": _median([r.get("sekunden") for r in d0.values()])},
           "modellaufrufe": {"a0": sum((r.get("aufrufe") or 0) for r in a0.values()), "d0": sum((r.get("aufrufe") or 0) for r in d0.values())}}
    if paare:
        gruppen: dict[str, list[str]] = {}
        for i, g in paare.items():
            gruppen.setdefault(g, []).append(i)
        ganz = lambda lauf, ids_: all(i in lauf and lauf[i].get("bestanden") for i in ids_)  # noqa: E731
        out["paare"] = {"gesamt": len(gruppen), "ganz_a0": sorted(g for g, v in gruppen.items() if ganz(a0, v)), "ganz_d0": sorted(g for g, v in gruppen.items() if ganz(d0, v)),
                        "nur_d0_ganz": sorted(g for g, v in gruppen.items() if ganz(d0, v) and not ganz(a0, v)), "nur_a0_ganz": sorted(g for g, v in gruppen.items() if ganz(a0, v) and not ganz(d0, v))}
    return out


def _median(werte: list) -> float | None:
    w = sorted(float(x) for x in werte if x is not None)
    return w[len(w) // 2] if w else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--a0", type=Path, required=True)
    ap.add_argument("--d0", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
    import lab_suite

    satz = json.loads(a.a0.read_text(encoding="utf-8")).get("satz", "paare")
    paare = {t["id"]: t["paar"] for t in lab_suite.aufgaben_satz(satz) if t.get("paar")}
    erg = auswerten(laden(a.a0), laden(a.d0), paare or None)
    a.out.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: erg[k] for k in ("aufgaben", "zaehlung", "bestanden", "erste_stufe_a0")} | ({"paare": {k: len(v) if isinstance(v, list) else v for k, v in erg["paare"].items()}} if "paare" in erg else {}), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
