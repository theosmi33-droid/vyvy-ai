#!/usr/bin/env python3
"""A/B-Vergleich des Vyvy-Adapters (Pilot) auf dem Standardproduktweg: dieselbe Basisdatei, derselbe Läufer, dieselben Eingaben, frische Sitzungen, abwechselnde Reihenfolge.

Vorab festgelegt (vor dem ersten Ergebnis): Hypothese – der Adapter erhöht auf Aufgaben der Zielklassen (Rechenwerkzeuge: rechne, prozent, zeit, datum benutzt, und Folgezüge eines Gesprächs mit geänderter
Bedingung) den Anteil vollständig gelöster Aufgaben um mindestens fünf Prozentpunkte, ohne kritische Regression und ohne eine bisher bestandene Aufgabe zu verlieren. Die Zielklasse wird aus dem BASISLAUF
bestimmt, nie aus dem Lauf mit dem Adapter. Gezählt werden gepaarte Aufgaben (jede Aufgabe läuft unter beiden Bedingungen); die Unsicherheit steht im Ergebnis (exakter Test auf die abweichenden Paare,
Wilson-Bereich der Anteile). Bei kleiner Stichprobe sagt das Ergebnis „nicht eindeutig“, nicht „besser“.

    python tools/adapter_ab.py compare --basis basis.json lora.json [--basis ... --lora ...] --out ergebnis.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

SCHWELLE_PP = 5.0
WERKZEUGE = {"rechne", "prozent", "zeit", "datum"}


def laden(pfad: Path) -> dict[str, dict]:
    doc = json.loads(Path(pfad).read_text(encoding="utf-8"))
    return {r["id"]: r for r in doc.get("ergebnisse", [])}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    mitte = (p + z * z / (2 * n)) / (1 + z * z / n)
    breite = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (round(100 * (mitte - breite), 1), round(100 * (mitte + breite), 1))


def mcnemar_exakt(gewonnen: int, verloren: int) -> float:
    """Zweiseitiger exakter Binomialtest auf die abweichenden Paare (Hypothese: gleich viele gewonnen wie verloren)."""
    n = gewonnen + verloren
    if n == 0:
        return 1.0
    k = min(gewonnen, verloren)
    p = sum(math.comb(n, i) for i in range(0, k + 1)) / 2**n
    return round(min(1.0, 2 * p), 4)


def zielklasse(basis: dict[str, dict], folgezuege: set[str]) -> set[str]:
    """Aufgaben der Zielklassen, nur aus dem Basislauf: ein Rechenwerkzeug wurde benutzt, oder die Aufgabe ist ein Folgezug in einem Gespräch."""
    ziel = {i for i, r in basis.items() if WERKZEUGE & set(((r.get("kern") or {}).get("weg")) or [])}
    return ziel | (folgezuege & set(basis))


def vergleich(basis: dict[str, dict], lora: dict[str, dict], folgezuege: set[str] | None = None) -> dict:
    ids = sorted(set(basis) & set(lora))
    ziel = zielklasse({i: basis[i] for i in ids}, folgezuege or set())
    bestanden = lambda r: bool(r.get("bestanden"))  # noqa: E731

    def teil(auswahl: list[str]) -> dict:
        b, l = sum(bestanden(basis[i]) for i in auswahl), sum(bestanden(lora[i]) for i in auswahl)
        gew = [i for i in auswahl if not bestanden(basis[i]) and bestanden(lora[i])]
        ver = [i for i in auswahl if bestanden(basis[i]) and not bestanden(lora[i])]
        n = len(auswahl)
        return {"n": n, "basis": b, "lora": l, "basis_bereich_prozent": wilson(b, n), "lora_bereich_prozent": wilson(l, n), "differenz_pp": round(100 * (l - b) / n, 1) if n else 0.0,
                "gewonnen": gew, "verloren": ver, "p_exakt": mcnemar_exakt(len(gew), len(ver))}

    def kritisch(laeufe: dict[str, dict]) -> int:
        return sum(1 for i in ids if str(laeufe[i].get("klasse", "")).lower().startswith("kritisch") or laeufe[i].get("kritisch"))

    def zeit(laeufe: dict[str, dict]) -> float | None:
        werte = sorted(float(laeufe[i]["sekunden"]) for i in ids if laeufe[i].get("sekunden") is not None)
        return werte[len(werte) // 2] if werte else None

    gesamt, im_ziel, ausser = teil(ids), teil([i for i in ids if i in ziel]), teil([i for i in ids if i not in ziel])
    krit_b, krit_l = kritisch(basis), kritisch(lora)
    kein_verlust = not gesamt["verloren"]
    urteil = "nicht eindeutig"
    if im_ziel["n"] and im_ziel["differenz_pp"] >= SCHWELLE_PP and krit_l <= krit_b and kein_verlust and im_ziel["p_exakt"] < 0.05:
        urteil = "Hypothese bestätigt"
    elif im_ziel["differenz_pp"] <= 0 or krit_l > krit_b:
        urteil = "Hypothese nicht bestätigt"
    return {"aufgaben": len(ids), "zielklasse": im_ziel, "ausserhalb": ausser, "gesamt": gesamt, "kritisch": {"basis": krit_b, "lora": krit_l}, "median_sekunden": {"basis": zeit(basis), "lora": zeit(lora)},
            "schwelle_pp": SCHWELLE_PP, "urteil": urteil,
            "hinweis": "Kleine Stichprobe: ein Unterschied von wenigen Aufgaben liegt innerhalb der Streuung zwischen Läufen. Ohne bestätigte Hypothese endet der Pilot ohne Produktänderung."}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["compare"])
    ap.add_argument("--basis", action="append", required=True, type=Path)
    ap.add_argument("--lora", action="append", required=True, type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    if len(a.basis) != len(a.lora):
        print("Je Satz ein Basis- und ein Adapterlauf", file=sys.stderr)
        return 2
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
    import lab_suite

    basis, lora, folge = {}, {}, set()
    for b, l in zip(a.basis, a.lora):
        satz = json.loads(b.read_text(encoding="utf-8")).get("satz", "alt")
        gesehen: set[str] = set()
        for aufgabe in lab_suite.aufgaben_satz(satz):  # a task that is not the first of its conversation is a follow-up turn
            if aufgabe.get("sitzung") and aufgabe["sitzung"] in gesehen:
                folge.add(f"{satz}:{aufgabe['id']}")
            gesehen.add(aufgabe.get("sitzung") or "")
        basis |= {f"{satz}:{i}": r for i, r in laden(b).items()}
        lora |= {f"{satz}:{i}": r for i, r in laden(l).items()}
    ergebnis = vergleich(basis, lora, folge)
    a.out.write_text(json.dumps(ergebnis, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: ergebnis[k] for k in ("aufgaben", "urteil", "kritisch")} | {"zielklasse": {k: v for k, v in ergebnis["zielklasse"].items() if k not in ("gewonnen", "verloren")}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
