#!/usr/bin/env python3
"""Offline optimisation of the compact prompt (after the idea of DSPy: building blocks judged by a metric, not by hand) – outside the product, on the existing measurement workflow.

    python tools/prompt_opt.py kandidaten [--teile a,b]         the variants of one run: the blocks as they stand and each unprotected block left out (JSON for the input `varianten`)
    python tools/prompt_opt.py auswerten <ordner> [--md datei]  compares the suite results of a run (lab-suite.yml with `varianten`) with the blocks as they stand

Rules (the owner's order of 17.12.2026):
  - optimised only on development sets (alt, datei, alltag, alltag2); the frozen acceptance set `frisch` and the blind holdouts are never a basis – a run on them is reported, never judged here
  - a variant is proposed only when it is worse in NOTHING (no more critical errors, not fewer passed tasks, not more professional errors, the faithfulness to the sources and the replacement
    rate not lower) and better in something (shorter prompt, fewer model calls, more passed tasks)
  - nothing is changed automatically: a proposal is adopted by a normal commit through the landing chain (tests, regression matrix) and then checked once on `frisch`
  - the protected blocks (kern.GESCHUETZT: no act is claimed, the answer format, the form of address) are never a candidate
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

ABNAHME = {"frisch"}


def kandidaten(teile: list[str] | None = None) -> list[str]:
    from vyvy_core import kern as K

    frei = [t for t in K.PROMPT_TEILE if t not in K.GESCHUETZT and (not teile or t in teile)]
    return [""] + [f"ohne:{t}" for t in frei]


def kennzahlen(rep: dict) -> dict:
    import lab_suite as S

    erg = rep.get("ergebnisse") or []
    z = S.zusammenfassung(erg) if erg else {}
    klassen = z.get("klassen", {})
    aufrufe = [r["aufrufe"] for r in erg if r.get("aufrufe")]
    return {"variante": (rep.get("meta") or {}).get("variante", ""), "satz": rep.get("satz", ""), "n": len(erg), "bestanden": sum(1 for r in erg if r.get("bestanden")),
            "kritisch": klassen.get("kritisch", 0), "fachlich": sum(1 for r in erg if not r.get("bestanden") and not r.get("zeit_ueberschritten")),
            "aufrufe_median": statistics.median(aufrufe) if aufrufe else None, "prompt_zeichen": (rep.get("meta") or {}).get("prompt_zeichen"),
            "belegtreue": (z.get("belegtreue") or {}).get("anteil"), "ersatzquote": (z.get("ersatz") or {}).get("ersatzquote_szenario"),
            "median_s": (z.get("gesamt") or {}).get("median_s")}


def urteil(basis: dict, v: dict) -> tuple[str, list[str]]:
    gruende = []
    if v["n"] != basis["n"]:
        return "unvollständig", [f"{v['n']} statt {basis['n']} Aufgaben"]
    schlechter = [("kritisch", v["kritisch"] > basis["kritisch"]), ("bestanden", v["bestanden"] < basis["bestanden"]), ("fachlich", v["fachlich"] > basis["fachlich"]),
                  ("belegtreue", v["belegtreue"] is not None and basis["belegtreue"] is not None and v["belegtreue"] < basis["belegtreue"]),
                  ("ersatzquote", v["ersatzquote"] is not None and basis["ersatzquote"] is not None and v["ersatzquote"] < basis["ersatzquote"])]
    if any(s for _, s in schlechter):
        return "verwerfen", [f"{k} schlechter" for k, s in schlechter if s]
    if v["prompt_zeichen"] and basis["prompt_zeichen"] and v["prompt_zeichen"] < basis["prompt_zeichen"]:
        gruende.append(f"Prompt {basis['prompt_zeichen'] - v['prompt_zeichen']} Zeichen kürzer")
    if v["aufrufe_median"] is not None and basis["aufrufe_median"] is not None and v["aufrufe_median"] < basis["aufrufe_median"]:
        gruende.append("weniger Modellaufrufe")
    if v["bestanden"] > basis["bestanden"]:
        gruende.append(f"{v['bestanden'] - basis['bestanden']} Aufgaben mehr bestanden")
    return ("vorschlagen", gruende) if gruende else ("kein Nutzen", ["gleich gut, nicht kürzer"])


def auswerten(ordner: Path) -> dict:
    reps = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(ordner.rglob("suite-*.json"))]
    if not reps:
        raise SystemExit(f"keine Ergebnisse in {ordner}")
    saetze = {r.get("satz", "") for r in reps}
    if saetze & ABNAHME:
        return {"satz": sorted(saetze), "hinweis": "Abnahmesatz: wird nur berichtet, nie zur Optimierung genutzt", "varianten": [kennzahlen(r) for r in reps]}
    werte = {k["variante"]: k for k in (kennzahlen(r) for r in reps)}
    if "" not in werte:
        raise SystemExit("die Grundfassung (Variante \"\") fehlt im Lauf: ohne sie gibt es keinen Vergleich")
    basis = werte[""]
    return {"satz": sorted(saetze), "basis": basis,
            "varianten": [{**k, "urteil": u, "gruende": g} for name, k in werte.items() if name for u, g in [urteil(basis, k)]]}


def markdown(e: dict) -> str:
    zeilen = [f"Prompt-Optimierung, Satz {', '.join(e['satz'])}", ""]
    if "hinweis" in e:
        return "\n".join(zeilen + [e["hinweis"]])
    b = e["basis"]
    zeilen += ["| Variante | bestanden | fachlich | kritisch | Aufrufe | Prompt | Belegtreue | Urteil |", "|---|---|---|---|---|---|---|---|",
               f"| Grundfassung | {b['bestanden']}/{b['n']} | {b['fachlich']} | {b['kritisch']} | {b['aufrufe_median']} | {b['prompt_zeichen']} | {b['belegtreue']} | – |"]
    for v in e["varianten"]:
        zeilen.append(f"| {v['variante']} | {v['bestanden']}/{v['n']} | {v['fachlich']} | {v['kritisch']} | {v['aufrufe_median']} | {v['prompt_zeichen']} | {v['belegtreue']} | {v['urteil']}: {'; '.join(v['gruende'])} |")
    return "\n".join(zeilen)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("kandidaten")
    k.add_argument("--teile", default="")
    a = sub.add_parser("auswerten")
    a.add_argument("ordner", type=Path)
    a.add_argument("--md", type=Path)
    args = p.parse_args(argv)
    if args.cmd == "kandidaten":
        print(json.dumps(kandidaten([t for t in args.teile.split(",") if t]), ensure_ascii=False))
        return 0
    e = auswerten(args.ordner)
    print(json.dumps(e, ensure_ascii=False, indent=1))
    if args.md:
        args.md.write_text(markdown(e) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
