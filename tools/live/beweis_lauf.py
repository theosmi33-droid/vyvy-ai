#!/usr/bin/env python3
"""Schritt 1.2 am echten Modell: Zu jedem Vorgang schreibt das Modell die Formeln (vyvy_core/beweis.py). Gespeichert wird seine rohe Antwort; geprüft und gezählt wird danach ohne Modell, so oft man will.

    python tools/live/beweis_lauf.py lauf --satz tests/daten/alltagsprobe.json --teil 1/8 --out aus/beweis.json [--nur fehler] [--url http://127.0.0.1:8080]
    python tools/live/beweis_lauf.py bericht --satz tests/daten/alltagsprobe.json aus/*.json [--zeige 5]

Ein Satz ist eine Liste von {name, belege: [[Datei, Form, …]], fehler, muss}. Der Bericht zählt Erstläufe; ein Satz, an dem entwickelt wurde, zählt nicht als Beweis."""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT)]

from vyvy_core import beweis as B  # noqa: E402
from vyvy_core.llm import LlamaServer  # noqa: E402


def frage(llm, belege: list[list[str]]) -> dict:
    blatt, t0 = B.nummeriere([(b[0], b[1]) for b in belege]), time.time()
    out = llm.complete(B.nachrichten(blatt), grammar=B.GRAMMATIK, max_tokens=700, timeout=900)
    return {"roh": out.text, "sekunden": round(time.time() - t0, 1), "token_ein": out.prompt_tokens, "token_aus": out.completion_tokens, "ende": out.finish_reason}


def blicke(llm, belege: list[list[str]], roh: str) -> list[dict]:
    """Der zweite Aufruf je gebrochener Rechnung, mit Zeit und Begründung."""
    blatt, aus = B.nummeriere([(b[0], b[1]) for b in belege]), []
    for g in B.kandidaten(blatt, regeln(roh)):
        t0 = time.time()
        out = llm.complete(B.blick_nachrichten(blatt, roh, g), grammar=B.BLICK_GRAMMATIK, max_tokens=120, timeout=900)
        aus.append({"spalte": g.regel.spalte, "zeile": g.zeile, "behauptung": B._behauptung(blatt, g), "roh": out.text, "sekunden": round(time.time() - t0, 1), "token_ein": out.prompt_tokens, "token_aus": out.completion_tokens})
    return aus


def urteile(r: dict) -> dict:
    return {(x["spalte"], x["zeile"]): m[1] for x in r.get("blicke") or [] if (m := re.search(r'"urteil":"(\w+)"', x.get("roh") or ""))}


def lauf(a) -> int:
    llm = LlamaServer(a.url)
    i, n = (int(x) for x in a.teil.split("/"))
    faelle = [f for f in json.loads(Path(a.satz).read_text(encoding="utf-8")) if a.nur != "fehler" or f.get("fehler")][i - 1::n]
    aus = []
    for f in faelle:
        try:
            r = frage(llm, f["belege"])
            if a.blick:
                r["blicke"] = blicke(llm, f["belege"], r["roh"])
        except Exception as e:  # noqa: BLE001  ein Vorgang, der scheitert, kostet nicht den Lauf
            r = {"roh": "", "fehler_lauf": f"{type(e).__name__}: {e}"[:200]}
        aus.append({"satz": Path(a.satz).stem, "name": f["name"], **r})
        print(f["name"], r.get("sekunden"), r.get("token_aus"), r.get("fehler_lauf", ""), flush=True)
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(aus, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def regeln(roh: str) -> list[str]:
    try:
        r = json.loads(roh).get("regeln")
        return [x for x in r if isinstance(x, str)]
    except (ValueError, AttributeError, TypeError):  # abgeschnitten: was ganz dasteht, zählt
        return re.findall(r'"([A-Z]\d{1,3}(?:\.\.[A-Z]\d{1,3})? = [^"]+)"', roh or "")


def werte(satz: list[dict], roh: dict[str, dict]) -> list[tuple[str, dict, B.Ergebnis, list[str]]]:
    aus = []
    for f in satz:
        if f["name"] not in roh:
            continue
        r = regeln(roh[f["name"]].get("roh", ""))
        blatt = B.nummeriere([(b[0], b[1]) for b in f["belege"]])
        e = B.pruefe_mit_blick(blatt, r, urteile(roh[f["name"]])) if "blicke" in roh[f["name"]] else B.pruefe(blatt, r)
        abw, auf = [x for x in e.befunde if not x.stimmt], [x for x in e.befunde if x.auffaellig]
        gut = [x for x in e.befunde if x.stimmt and not x.auffaellig]
        if f.get("fehler"):
            text = " ".join(x.text for x in [*abw, *auf])
            if (abw or auf) and f.get("muss") and not any(m in text or (z := re.sub(r"\D", "", m)) and z in re.sub(r"(?<=\d)[.,'’](?=\d)", "", text) for m in f["muss"]):
                aus.append(("Fehler: anderes gemeldet", f, e, r))
                continue
            art = "Fehler gemeldet" if abw else "Fehler: fällt auf" if auf else "Fehler: UNSICHER" if e.status == "UNSICHER" else "FEHLER BESTÄTIGT" if gut else "Fehler: stumm"
        else:
            art = "FEHLALARM" if abw else "richtig: fällt auf" if auf else "richtig: UNSICHER" if e.status == "UNSICHER" else "richtig: bestätigt"
        aus.append((art, f, e, r))
    return aus


def bericht(a) -> int:
    satz = json.loads(Path(a.satz).read_text(encoding="utf-8"))
    roh = {r["name"]: r for p in a.dateien for r in json.loads(Path(p).read_text(encoding="utf-8")) if r["satz"] == Path(a.satz).stem}
    erg = werte(satz, roh)
    for k, v in sorted(Counter(x[0] for x in erg).items()):
        print(f"{v:>4} {k}")
    zeit = sorted(r["sekunden"] for r in roh.values() if "sekunden" in r)
    if zeit:
        zweite = sorted(sum(x["sekunden"] for x in r["blicke"]) for r in roh.values() if r.get("blicke"))
        if zweite:
            print(f"zweiter Blick: {len(zweite)} Vorgänge, zusammen je Vorgang Median {zweite[len(zweite) // 2]:.0f} s, längste {zweite[-1]:.0f} s; Urteile {dict(Counter(u for r in roh.values() for u in urteile(r).values()))}")
        print(f"Zeit: Median {zeit[len(zeit) // 2]:.0f} s, längste {zeit[-1]:.0f} s; Token aus: Median {sorted(r.get('token_aus') or 0 for r in roh.values())[len(roh) // 2]}")
    for art, f, e, r in [x for x in erg if a.art and a.art in x[0]][: a.zeige]:
        print(f"\n--- {art} | {f['name']} | {f.get('fehler')} | muss {f.get('muss')}\n{B.nummeriere([(b[0], b[1]) for b in f['belege']]).text}\nREGELN {r}\n{e.status} {e.grund}\n" + "\n".join(x.text for x in e.befunde))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    u = ap.add_subparsers(dest="was", required=True)
    p = u.add_parser("lauf")
    p.add_argument("--satz", required=True)
    p.add_argument("--teil", default="1/1")
    p.add_argument("--out", required=True)
    p.add_argument("--nur", default="")
    p.add_argument("--url", default="http://127.0.0.1:8080")
    p.add_argument("--blick", action="store_true", help="jede Rechnung, die nicht aufgeht, in einem zweiten Aufruf beurteilen lassen")
    p = u.add_parser("bericht")
    p.add_argument("--satz", required=True)
    p.add_argument("dateien", nargs="+")
    p.add_argument("--art", default="")
    p.add_argument("--zeige", type=int, default=5)
    a = ap.parse_args(argv)
    return lauf(a) if a.was == "lauf" else bericht(a)


if __name__ == "__main__":
    sys.exit(main())
