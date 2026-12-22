#!/usr/bin/env python3
"""Woran liegt es, wenn eine Antwort mit Vorspann anders lautet als ohne? Dieselbe Eingabe am selben Modellserver auf fünf Wegen, verglichen Token für Token mit den Wahrscheinlichkeiten der Kandidaten.

    python tools/benchmark/vorspann_gleichheit.py --frage 0 --out gleichheit.json        (Modellserver läuft wie im Produkt, der Dienst ist aus)

  kalt, kalt2      Slot leer, alles am Stück gelesen; zweimal, zeigt ob der Server sich selbst wiederholt
  ohne_datei       erst Anweisungen, Werkzeuge und „Hallo“ gelesen, dann die Frage im selben Slot: nur die Stückelung ist anders, keine Datei beteiligt
  vorspann         derselbe Zustand als Datei gespeichert, Slot geleert, geladen, dann die Frage: der Weg des Produkts
  folge            vor der Frage lief eine andere im selben Slot: der gewöhnliche Fall ohne Vorspann (Messweg NV)

Lesart: kalt = kalt2 und ohne_datei = vorspann heißt, Speichern und Laden sind verlustfrei. Weichen beide gleich stark von kalt ab wie folge, ist es die Stückelung beim Lesen (Rundung), kein falscher Zustand.
Maßstab dafür, was Rundung ausmacht: `--nur-kalt --out datei.json` je Rechenkern (VYVY_KERN) und Stapelgröße (core/live_start.json, „batch“), danach `--vergleiche a.json b.json …` gegen die erste Datei.
Geprüft wird auch, dass die Eingabe-Token gleich sind und die Datei genau deren Anfang enthält. Die Fragen sind allgemeine Bürofragen und stehen in keinem Messsatz."""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "service"), str(ROOT / "tools" / "live")]

FRAGEN = ("Formuliere eine freundliche Einladung an das Team zur Besprechung am Dienstag um 14 Uhr.", "Was ist der Unterschied zwischen Skonto und Rabatt? Antworte in drei Sätzen.",
          "Wie viel sind 12 Prozent von 340 Euro?", "Schreib Herrn Neumann eine kurze Mail, dass sich die Lieferung um zwei Tage verschiebt.")
VORHER = "Welche Unterlagen gehören in eine Personalakte? Nenne fünf."
NAME = "vorspann-gleichheit.bin"


def gemeinsam(a: list, b: list) -> int:
    return next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))


def vergleich(a: dict, b: dict) -> dict:
    """Zwei Antworten: gleiche Token bis zur ersten Abweichung, größter Unterschied der log-Wahrscheinlichkeit gemeinsamer Kandidaten (erstes Token; bis zur Abweichung), Abstand der beiden Kandidaten dort."""
    def unterschied(i: int) -> float:
        x, y = a["werte"][i], b["werte"][i]
        return max((abs(x[t] - y[t]) for t in x if t in y), default=0.0)

    def verschiebung(i: int) -> float:  # größte Änderung einer Wahrscheinlichkeit (0 bis 1): unwahrscheinliche Kandidaten zählen kaum
        x, y = a["werte"][i], b["werte"][i]
        return max((abs(math.exp(x[t]) - math.exp(y[t])) for t in x if t in y), default=0.0)

    n = gemeinsam(a["token"], b["token"])
    ab = n < min(len(a["token"]), len(b["token"]))
    abstand = abs(a["werte"][n][a["token"][n]] - a["werte"][n].get(b["token"][n], float("-inf"))) if ab else None
    return {"gleiche_token": n, "von": len(a["token"]), "erster_wert_max": round(unterschied(0), 6), "wert_max_bis_zur_abweichung": round(max(unterschied(i) for i in range(min(n + ab, len(a["werte"]), len(b["werte"])))), 6),
            "wahrscheinlichkeit_max": round(max(verschiebung(i) for i in range(min(n + ab, len(a["werte"]), len(b["werte"])))), 6),
            "abstand_an_der_abweichung": round(abstand, 6) if abstand is not None else None}


def messe(url: str, pack: str, frage: str, laenge: int, nur_kalt: bool = False) -> dict:
    import live
    import vorspann_pruefen as P

    from vyvy_core import model_pack, vorspann
    from vyvy_core.llm import LlamaServer

    server, kwargs = LlamaServer.for_pack(model_pack.load()[pack], url, timeout=1200), dict(model_pack.load()[pack].template_kwargs)
    with tempfile.TemporaryDirectory() as leer:
        system, verzeichnis = P.anfang(url, pack, True, Path(leer))()[0]
    tools = [t for t in verzeichnis if t["function"]["name"] in next(namen for mit, namen in vorspann.HAEUFIG if not mit)]

    def anfrage(text: str) -> dict:
        return {"messages": [{"role": "system", "content": system}, {"role": "user", "content": text}], **({"tools": tools} if tools else {}), "chat_template_kwargs": kwargs}

    def ids(text: str) -> list[int]:
        return P.frage_server(url, "/tokenize", {"content": P.frage_server(url, "/apply-template", anfrage(text))["prompt"], "add_special": True, "parse_special": True})["tokens"]

    def rechne(text: str, cache: bool, n: int = laenge) -> dict:
        doc = {**anfrage(text), "max_tokens": n, "temperature": 0, "seed": 1, "cache_prompt": cache, "id_slot": 0, "logprobs": True, "top_logprobs": 8}
        with urllib.request.urlopen(urllib.request.Request(url + "/v1/chat/completions", data=json.dumps(doc).encode(), headers={"Content-Type": "application/json"}), timeout=1200) as r:
            d = json.loads(r.read())
        inhalt = ((d["choices"][0].get("logprobs") or {}).get("content")) or []
        return {"token": [x["token"] for x in inhalt], "werte": [{k["token"]: k["logprob"] for k in x["top_logprobs"]} for x in inhalt], "gelesen": d["timings"].get("prompt_n"), "aus_cache": d["timings"].get("cache_n"),
                "eingabe_token": d["usage"]["prompt_tokens"]}

    hallo, wege = vorspann.NEUTRALE_FRAGE["content"], {}
    for name in ("kalt", "kalt2"):
        server.erase_slot(0)
        wege[name] = rechne(frage, False)
    if nur_kalt:
        return wege["kalt"] | {"wiederholt_gleich": wege["kalt"] == wege["kalt2"]}
    server.erase_slot(0)
    rechne(hallo, True, 1)
    assert server.save_slot(0, NAME), "Speichern des Slots misslang"
    wege["ohne_datei"] = rechne(frage, True)
    datei = live.slot_ordner() / NAME
    in_datei, eingabe, neutral = P.token(datei), ids(frage), ids(hallo)
    server.erase_slot(0)
    assert server.restore_slot(0, NAME), "Laden des Slots misslang"
    wege["vorspann"] = rechne(frage, True)
    datei.unlink()
    server.erase_slot(0)
    rechne(VORHER, True, laenge)
    wege["folge"] = rechne(frage, True)
    server.erase_slot(0)
    anfang = gemeinsam(eingabe, neutral)
    return {"frage": frage, "eingabe_token": len(eingabe), "gemeinsamer_anfang": anfang, "datei_enthaelt_genau_die_neutrale_eingabe": in_datei[:len(neutral)] == neutral and len(in_datei) - len(neutral) in (0, 1),
            "gelesen": {w: [x["gelesen"], x["aus_cache"], x["eingabe_token"]] for w, x in wege.items()}, "gegen_kalt": {w: vergleich(wege["kalt"], x) for w, x in wege.items() if w != "kalt"},
            "vorspann_gegen_ohne_datei": vergleich(wege["ohne_datei"], wege["vorspann"])}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default="http://127.0.0.1:8080")
    ap.add_argument("--pack", default="qwen3.5-9b")
    ap.add_argument("--frage", type=int, default=0, choices=range(len(FRAGEN)))
    ap.add_argument("--laenge", type=int, default=60)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--nur-kalt", action="store_true")
    ap.add_argument("--vergleiche", nargs="+", type=Path, default=[], metavar="DATEI", help="gespeicherte kalte Läufe gegen den ersten vergleichen; kein Modellserver nötig")
    a = ap.parse_args(argv)
    if a.vergleiche:
        erster, *rest = (json.loads(p.read_text(encoding="utf-8")) for p in a.vergleiche)
        doc = {f"{a.vergleiche[0].stem} gegen {p.stem}": vergleich(erster, x) for p, x in zip(a.vergleiche[1:], rest)}
    else:
        doc = messe(a.url, a.pack, FRAGEN[a.frage], a.laenge, a.nur_kalt)
    text = json.dumps(doc, ensure_ascii=False, indent=1)
    print(text)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
