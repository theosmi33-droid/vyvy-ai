#!/usr/bin/env python3
"""Auswertung der Messläufe A0, D0 und A1 nach den zehn Aufgabenklassen, mit Wiederholungen (Median, Minimum–Maximum), Stabilität und Laufzeitzerlegung.

    python tools/auswertung_klassen.py --lauf A0:1=a0p.json --lauf A0:1=a0g.json --lauf D0:1=d0p.json --lauf A1:1=a1dp.json --lauf A1:2=… --out auswertung.json [--md bericht.md] [--vorher alt.json]

Bedingungen: A0 = unveränderter Produktweg (Stand vor den Änderungen), D0 = dieselben Aufgaben mit richtiger Absicht, Quelle und Rechenergebnis vorgegeben (diagnostischer Eingriff, nie das Produkt, nie eine
erreichbare Obergrenze), A1 = Produktweg nach den Änderungen. Mehrere Dateien derselben Bedingung und Wiederholung werden nach `satz:id` zusammengeführt (A0 der Gespräche kam in drei Läufen).

Je Klasse getrennt: aktuelle Produktleistung (A1, Median und Bereich über die Wiederholungen), Software-Hebel (Aufgaben, die A0 verfehlt und D0 besteht) und harte Modellgrenze (auch unter D0 verfehlt).
D0 gibt es nur für die Aufgaben mit Vorgabe (tools/diagnose_d0.py); wo D0 fehlt, steht „D0 nicht definiert“, nie eine Schätzung. Qualitäts- und Logiknachweis auf einem Cloud-Läufer, kein Nachweis auf der Zielhardware
und kein Windows-Nachweis.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics as st
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
import aufgabenklassen as AK  # noqa: E402
import diagnose_auswertung as DA  # noqa: E402
import diagnose_d0 as DD  # noqa: E402

BEDINGUNGEN = ("A0", "D0", "A1")
SPEICHER_GRENZE_MB = 4000


def laden(pfad: Path) -> tuple[str, dict[str, dict], dict]:
    doc = json.loads(Path(pfad).read_text(encoding="utf-8"))
    satz = doc.get("satz", "alt")
    return satz, {f"{satz}:{r['id']}": r for r in doc.get("ergebnisse", [])}, doc


def sammeln(angaben: list[str]) -> tuple[dict[str, dict[int, dict[str, dict]]], dict[str, dict[int, list[dict]]]]:
    """`BEDINGUNG:WIEDERHOLUNG=pfad` → {bedingung: {wiederholung: {satz:id: Ergebnis}}} und die Köpfe (meta, peak_mb) der Dateien."""
    lauf: dict[str, dict[int, dict[str, dict]]] = {b: {} for b in BEDINGUNGEN}
    koepfe: dict[str, dict[int, list[dict]]] = {b: {} for b in BEDINGUNGEN}
    for a in angaben:
        links, pfad = a.split("=", 1)
        bed, _, wdh = links.partition(":")
        if bed not in BEDINGUNGEN:
            raise SystemExit(f"Unbekannte Bedingung {bed!r}")
        _, erg, doc = laden(Path(pfad))
        n = int((doc.get("meta") or {}).get("wiederholung") or 1) if wdh == "auto" else int(wdh or 1)  # „auto“: die Nummer steht in der Ergebnisdatei (meta.wiederholung)
        doppelt = set(lauf[bed].get(n, {})) & set(erg)
        if doppelt:
            raise SystemExit(f"{bed}:{n}: doppelte Aufgaben {sorted(doppelt)[:3]} in {pfad}")
        lauf[bed].setdefault(n, {}).update(erg)
        koepfe[bed].setdefault(n, []).append({"meta": doc.get("meta", {}), "peak_mb": doc.get("peak_mb"), "pfad": pfad})
    return lauf, koepfe


def median_bereich(werte: list[float]) -> dict | None:
    if not werte:
        return None
    return {"median": round(st.median(werte), 1), "min": round(min(werte), 1), "max": round(max(werte), 1), "n": len(werte)}


def ok(r: dict | None) -> bool:
    return bool(r and r.get("bestanden"))


def stabilitaet(ergebnisse: list[bool]) -> str:
    if not ergebnisse:
        return "nicht gemessen"
    if all(ergebnisse):
        return "stabil bestanden"
    if not any(ergebnisse):
        return "stabil gescheitert"
    return "instabil"


_SOFTWARE_STUFEN = {"Antwortprüfung (Ablehnung)", "Rückfall oder Ablehnung", "Prüfproblem", "Zeit"}


def ursache(r: dict) -> str:
    """Wo ein unter D0 gescheiterter Fall bricht: „Prüfer oder Rückfall“ (die Software lehnt eine Antwort ab oder zeigt den Originaltext), „Werkzeug“, „Antwortinhalt“ (das Modell schreibt Falsches trotz richtiger Vorgaben)."""
    if any("Rückfall" in str(g) or "Ablehnung" in str(g) for g in (r.get("gruende") or [])) or r.get("klasse") == "unnoetige_ablehnung":
        return "Prüfer oder Rückfall"
    stufe = DA.erste_stufe(r)
    return "Prüfer oder Rückfall" if stufe in _SOFTWARE_STUFEN else "Werkzeug" if stufe == "Werkzeugargumente" else "Antwortinhalt"


def quote(k: int, n: int) -> float:
    return round(100 * k / n, 1) if n else 0.0


def perzentil(werte: list[float], p: float) -> float | None:
    if not werte:
        return None
    w = sorted(werte)
    return round(w[min(len(w) - 1, max(0, math.ceil(p * len(w)) - 1))], 1)


def paare_aus_saetzen() -> dict[str, str]:
    import lab_suite

    return {f"paare:{t['id']}": t["paar"] for t in lab_suite.aufgaben_satz("paare") if t.get("paar")}


def auswerten(lauf: dict[str, dict[int, dict[str, dict]]], koepfe: dict | None = None, klassen: dict[str, str] | None = None, paare: dict[str, str] | None = None) -> dict:
    klassen = klassen if klassen is not None else AK.tabelle()
    paare = paare if paare is not None else paare_aus_saetzen()
    a0 = lauf["A0"].get(1, {})
    mit_vorgabe = set(DD.vorgaben())
    d0 = {i: r for i, r in lauf["D0"].get(1, {}).items() if i.split(":", 1)[1] in mit_vorgabe}  # D0 ist nur dort definiert, wo eine Vorgabe besteht; ohne sie wäre der Lauf identisch mit A0
    a1 = lauf["A1"]
    wdh = sorted(a1)
    a1_ids = set().union(*[set(a1[n]) for n in wdh]) if wdh else set()
    # Aufgaben, die in JEDER A1-Wiederholung gemessen sind: nur sie zählen für Median und Bereich, sonst verschöbe eine fehlende Aufgabe den Wert
    a1_alle = {i for i in a1_ids if all(i in a1[n] for n in wdh)}
    out: dict = {"wiederholungen_a1": len(wdh), "aufgaben_a1": len(a1_alle), "aufgaben_a0": len(a0), "aufgaben_d0": len(d0), "klassen": {}, "stabilitaet": {}, "aufgaben": {}}

    for i in sorted(a1_alle | set(a0) | set(d0)):
        out["aufgaben"][i] = {"klasse": klassen.get(i), "a0": ok(a0[i]) if i in a0 else None, "d0": ok(d0[i]) if i in d0 else None,
                              "a1": [ok(a1[n][i]) for n in wdh if i in a1[n]], "stabilitaet_a1": stabilitaet([ok(a1[n][i]) for n in wdh if i in a1[n]])}

    for kl in AK.ALLE:
        ids = sorted(i for i, k in klassen.items() if k == kl)
        gem_a1 = [i for i in ids if i in a1_alle]
        gem_a0 = [i for i in ids if i in a0]
        gem_d0 = [i for i in ids if i in d0]
        gemeinsam = [i for i in ids if i in a0 and i in a1_alle]  # A0 gegen A1 nur auf Aufgaben, die in beiden gemessen sind
        je_wdh = [quote(sum(ok(a1[n][i]) for i in gem_a1), len(gem_a1)) for n in wdh] if gem_a1 else []
        a0_gem = [i for i in gemeinsam]
        gew = [i for i in gemeinsam if not ok(a0[i]) and sum(ok(a1[n][i]) for n in wdh) * 2 > len(wdh)]  # gewonnen: A0 verfehlt, A1 in der Mehrheit der Läufe bestanden
        ver = [i for i in gemeinsam if ok(a0[i]) and sum(ok(a1[n][i]) for n in wdh) * 2 < len(wdh)]  # verloren: A0 bestanden, A1 in der Mehrheit verfehlt
        hebel = [i for i in ids if i in a0 and i in d0 and not ok(a0[i]) and ok(d0[i])]
        grenze = [i for i in ids if i in d0 and not ok(d0[i])]
        grenze_je = {i: ursache(d0[i]) for i in grenze}
        ohne_d0 = [i for i in ids if i not in d0]
        out["klassen"][kl] = {
            "aufgaben": len(ids),
            "a0": {"bestanden": sum(ok(a0[i]) for i in gem_a0), "n": len(gem_a0), "prozent": quote(sum(ok(a0[i]) for i in gem_a0), len(gem_a0))} if gem_a0 else None,
            "d0": {"bestanden": sum(ok(d0[i]) for i in gem_d0), "n": len(gem_d0), "prozent": quote(sum(ok(d0[i]) for i in gem_d0), len(gem_d0)), "a0_auf_denselben": sum(ok(a0[i]) for i in gem_d0 if i in a0)} if gem_d0 else None,
            "a1": {"je_wiederholung_prozent": je_wdh, **(median_bereich(je_wdh) or {}), "n_aufgaben": len(gem_a1)} if gem_a1 else None,
            "a1_gegen_a0": {"gemeinsame_aufgaben": len(a0_gem), "gewonnen": gew, "verloren": ver},
            "software_hebel": hebel,
            "auch_unter_d0_gescheitert": grenze_je,
            "harte_modellgrenze": [i for i, u in grenze_je.items() if u == "Antwortinhalt"],
            "pruefer_oder_rueckfall_unter_d0": [i for i, u in grenze_je.items() if u == "Prüfer oder Rückfall"],
            "d0_nicht_definiert": len(ohne_d0),
            "stabilitaet_a1": {s: sum(1 for i in gem_a1 if out["aufgaben"][i]["stabilitaet_a1"] == s) for s in ("stabil bestanden", "instabil", "stabil gescheitert")},
        }

    insg = {s: sum(1 for i in a1_alle if out["aufgaben"][i]["stabilitaet_a1"] == s) for s in ("stabil bestanden", "instabil", "stabil gescheitert")}
    out["stabilitaet"] = {"summe": insg, "instabil": sorted(i for i in a1_alle if out["aufgaben"][i]["stabilitaet_a1"] == "instabil"),
                          "hinweis": "Mit nur zwei Wiederholungen ist „instabil“ vorläufig; ab drei Wiederholungen trägt der Median."}

    gruppen: dict[str, list[str]] = {}
    for i, g in paare.items():
        gruppen.setdefault(g, []).append(i)
    ganz = lambda lauf_, ids_: all(i in lauf_ and ok(lauf_[i]) for i in ids_)  # noqa: E731
    paar_a1 = [sum(ganz(a1[n], v) for v in gruppen.values() if all(i in a1[n] for i in v)) for n in wdh]
    out["paare"] = {"gesamt": len(gruppen), "a0": sum(ganz(a0, v) for v in gruppen.values()) if a0 else None, "d0": sum(ganz(d0, v) for v in gruppen.values()) if d0 else None,
                    "a1_je_wiederholung": paar_a1, "a1": median_bereich([float(x) for x in paar_a1]),
                    "je_paar_a1": {g: [bool(ganz(a1[n], v)) for n in wdh] for g, v in sorted(gruppen.items()) if all(i in a1[n] for n in wdh for i in v)}}

    # Laufzeitzerlegung über alle A1-Aufgaben aller Wiederholungen (Cloud-Läufer, keine Zielhardware)
    alle = [r for n in wdh for r in a1[n].values()]
    zeiten = [(r.get("kern") or {}).get("zeiten") or {} for r in alle]
    ges = [float(r["sekunden"]) for r in alle if r.get("sekunden") is not None]

    def med(feld: str, quelle=zeiten) -> float | None:
        w = [float(z[feld]) for z in quelle if z.get(feld) is not None]
        return round(st.median(w), 2) if w else None

    peaks = [h["peak_mb"] for n in wdh for h in (koepfe or {}).get("A1", {}).get(n, []) if h.get("peak_mb")]
    speicher = [float(r["speicher_mb"]) for r in alle if r.get("speicher_mb")]
    ttft = [float(r["ttft_s"]) for r in alle if r.get("ttft_s") is not None]
    toks = [(r["tokens"], (r.get("kern") or {}).get("zeiten", {}).get("modell_s")) for r in alle if r.get("tokens") and ((r.get("kern") or {}).get("zeiten") or {}).get("modell_s")]
    out["laufzeit"] = {
        "aufgaben": len(alle),
        "gesamt_s": {"p50": perzentil(ges, 0.5), "p95": perzentil(ges, 0.95)},
        "modell_s_median": med("modell_s"), "werkzeug_s_median": med("werkzeug_s"), "pruefung_s_median": med("pruefung_s"),
        "modellaufrufe_summe": sum(int(z.get("modellaufrufe") or 0) for z in zeiten), "korrekturschleifen_summe": sum(int(z.get("korrekturen") or 0) for z in zeiten),
        "aufgaben_mit_korrektur": sum(1 for z in zeiten if z.get("korrekturen")),
        "lade_s_median": round(st.median([float(r["lade_s"]) for r in alle if r.get("lade_s") is not None]), 1) if any(r.get("lade_s") is not None for r in alle) else None,
        "tokens_summe": sum(int(r.get("tokens") or 0) for r in alle),
        "ausgabe_token_je_s_inkl_kontext": round(st.median([t / m for t, m in toks]), 1) if toks else None,
        "ttft_s": median_bereich(ttft) if ttft else "in dieser Suite nicht gemessen (kein Strom)", "ttft_aufgaben": len(ttft),
        "spitzenspeicher_mb": (max(peaks + speicher) if (peaks or speicher) else "in diesen Dateien nicht gemessen"),
        "speichergrenze_mb": SPEICHER_GRENZE_MB,
        "geltung": "Cloud-Läufer (Qualitäts- und Logiknachweis); weder Zielhardware (i5-8500) noch Windows, die Token-je-Sekunde-Zahl enthält die Kontextverarbeitung und ist KEIN Nachweis für die 30-Token-Grenze",
    }
    return out


def vergleich_vorher(neu: dict, alt: dict) -> dict:
    """Nettofortschritt seit dem letzten Bericht: Aufgaben, deren Mehrheitsurteil in A1 sich geändert hat."""
    def mehrheit(x: dict) -> bool | None:
        a = x.get("a1") or []
        return None if not a else sum(a) * 2 > len(a)

    gew = [i for i, x in neu["aufgaben"].items() if i in alt.get("aufgaben", {}) and mehrheit(alt["aufgaben"][i]) is False and mehrheit(x) is True]
    ver = [i for i, x in neu["aufgaben"].items() if i in alt.get("aufgaben", {}) and mehrheit(alt["aufgaben"][i]) is True and mehrheit(x) is False]
    return {"gewonnen": sorted(gew), "verloren": sorted(ver)}


def markdown(erg: dict) -> str:
    z = ["| Klasse | Aufgaben im Satz | A0 | D0 | A1 Median (Min–Max) | Software-Hebel (A0 ✗ → D0 ✓) | Auch unter D0 gescheitert: Modellinhalt | Auch unter D0 gescheitert: Prüfer/Rückfall |", "|---|---|---|---|---|---|---|---|"]
    for kl, k in erg["klassen"].items():
        if not k["aufgaben"] and kl == AK.SCHUTZ:
            continue
        a0 = f"{k['a0']['bestanden']}/{k['a0']['n']}" if k["a0"] else "–"
        d0 = f"{k['d0']['bestanden']}/{k['d0']['n']} (A0 dort {k['d0']['a0_auf_denselben']})" if k["d0"] else "D0 nicht definiert"
        a1 = f"{k['a1']['median']} % ({k['a1']['min']}–{k['a1']['max']}), n={k['a1']['n_aufgaben']}" if k["a1"] else "nicht gemessen"
        hebel = ", ".join(i.split(":", 1)[1] for i in k["software_hebel"]) or "–"
        grenze = ", ".join(i.split(":", 1)[1] for i in k["harte_modellgrenze"]) or "–"
        pruef = ", ".join(i.split(":", 1)[1] for i in k["pruefer_oder_rueckfall_unter_d0"]) or "–"
        z.append(f"| {kl} | {k['aufgaben']} | {a0} | {d0} | {a1} | {hebel} | {grenze} | {pruef} |")
    p = erg["paare"]
    z += ["", f"Vollständige Paare (beide Aufgaben bestanden) von {p['gesamt']}: A0 {p['a0']}, D0 {p['d0']}, A1 {p['a1']['median'] if p['a1'] else '–'} (Min–Max {p['a1']['min'] if p['a1'] else '–'}–{p['a1']['max'] if p['a1'] else '–'}, {erg['wiederholungen_a1']} Wiederholungen)."]
    s = erg["stabilitaet"]["summe"]
    z += ["", f"Stabilität A1 über {erg['wiederholungen_a1']} Wiederholungen: {s['stabil bestanden']} stabil bestanden, {s['instabil']} instabil, {s['stabil gescheitert']} stabil gescheitert. Instabil: {', '.join(erg['stabilitaet']['instabil']) or '–'}."]
    lz = erg["laufzeit"]
    z += ["", f"Laufzeit A1 ({lz['aufgaben']} Aufgabenläufe): gesamt P50 {lz['gesamt_s']['p50']} s, P95 {lz['gesamt_s']['p95']} s; Modell {lz['modell_s_median']} s, Werkzeug {lz['werkzeug_s_median']} s, Prüfung {lz['pruefung_s_median']} s (Mediane je Aufgabe); "
          f"{lz['modellaufrufe_summe']} Modellaufrufe, davon {lz['korrekturschleifen_summe']} Korrekturschleifen; Spitzenspeicher {lz['spitzenspeicher_mb']} (Grenze {lz['speichergrenze_mb']} MB); TTFT {lz['ttft_s']} (nur {lz['ttft_aufgaben']} von {lz['aufgaben']} Aufgaben mit Messwert). {lz['geltung']}."]
    return "\n".join(z)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lauf", action="append", required=True, help="BEDINGUNG:WIEDERHOLUNG=Pfad (A0, D0, A1)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--md", type=Path)
    ap.add_argument("--vorher", type=Path, help="frühere Auswertung für den Nettofortschritt")
    a = ap.parse_args(argv)
    lauf, koepfe = sammeln(a.lauf)
    erg = auswerten(lauf, koepfe)
    if a.vorher:
        erg["seit_vorher"] = vergleich_vorher(erg, json.loads(a.vorher.read_text(encoding="utf-8")))
    a.out.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
    md = markdown(erg)
    if a.md:
        a.md.write_text(md + "\n", encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
