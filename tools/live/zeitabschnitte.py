#!/usr/bin/env python3
"""Wo bleibt die Zeit einer Antwort, und wie lange dauert sie auf kleiner Hardware? Misst den unveränderten Dienst von außen; die Zeiten je Modellaufruf stehen im Protokoll des Modellservers.

    python tools/live/zeitabschnitte.py drosseln --geraet mini-n150 --einheit vyvy-geraet.scope --out aus/geraet.json    Rechenzeit der laufenden Gruppe senken, bis das Schreibtempo zur Geräteklasse passt
    python tools/live/zeitabschnitte.py lauf --satz research/acceptance/dateifragen/belege-60.json --teil 1/6 --out aus/zeiten.json
    python tools/live/zeitabschnitte.py bericht aus/*/zeiten.json

Nachgestellt ist nur das Schreibtempo: Es hängt an der Speicherbandbreite, die sich auf einer fremden Maschine nicht einstellen lässt, wohl aber die Rechenzeit. Das Lesetempo sinkt dabei im selben Verhältnis mit;
beim echten Gerät kann es anders liegen. Nachweisstand: virtuelle Maschine, auf eine Geräteklasse gedrosselt, kein Messwert dieses Geräts."""

from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "live")]
import dateifragen as DF  # noqa: E402
import live  # noqa: E402
import smoke  # noqa: E402

#: Schreibtempo des 9B Q6_K (7,46 GB je Token) in Token je Sekunde, GERECHNET, nicht gemessen: nutzbare Speicherbandbreite durch Dateigröße
GERAETE = {
    "buero-gebraucht": {"tok_s": 4.3, "was": "gebrauchter Büro-PC, 16 GB DDR4-2666 im Zweikanal (Klasse i5-8500): drei Viertel von 42,7 GB/s"},
    "mini-n150": {"tok_s": 2.7, "was": "Kleinst-PC mit Intel N150 und 16 GB: aus fremdem Messwert, Llama 3.1 8B Q4 mit 4,2 Token/s"},
}
_ZEIT = r"^(?:(\d+)\.)?(\d+)\.(\d+)\.(\d{3})\.(\d{3}) \w slot +"
_START = re.compile(_ZEIT + r"launch_slot_: id +\d+ \| task (\d+) \|")
_ENDE = re.compile(_ZEIT + r"release: id +\d+ \| task (\d+) \|")
_WERT = re.compile(r"print_timing: id +\d+ \| task (\d+) \| +(prompt eval|eval) time = +([\d.]+) ms / +(\d+) tokens")


def _s(m: re.Match) -> float:
    std, minute, sek, ms, us = (int(x or 0) for x in m.groups()[:5])
    return std * 3600 + minute * 60 + sek + ms / 1000 + us / 1e6


def aufrufe(protokoll: str) -> list[dict]:
    """Die Modellaufrufe, die in diesem Stück beginnen und enden. Ein abgebrochener Aufruf hat keine Zeitzeilen, seine Dauer zählt trotzdem."""
    offen, fertig = {}, []
    for zeile in protokoll.splitlines():
        if m := _START.match(zeile):
            offen[m[6]] = {"von": _s(m), "gelesen": 0, "lesen_s": 0.0, "geschrieben": 0, "schreiben_s": 0.0}
        elif (m := _WERT.search(zeile)) and m[1] in offen:
            n, z = ("gelesen", "lesen_s") if m[2] == "prompt eval" else ("geschrieben", "schreiben_s")
            offen[m[1]].update({n: int(m[4]), z: float(m[3]) / 1000})
        elif (m := _ENDE.match(zeile)) and m[6] in offen:
            a = offen.pop(m[6])
            fertig.append({**{k: round(v, 2) for k, v in a.items() if k != "von"}, "dauer_s": round(_s(m) - a["von"], 2)})
    return fertig


def zerlege(sekunden: float, a: list[dict]) -> dict:
    """Lesen, Schreiben der letzten Fassung, Schreiben davor (Zwischenschritte und frühere Fassungen), Rest (Programm, Warten, abgebrochene Aufrufe)."""
    lesen, letzte, davor = sum(x["lesen_s"] for x in a), a[-1]["schreiben_s"] if a else 0.0, sum(x["schreiben_s"] for x in a[:-1])
    return {"lesen_s": round(lesen, 1), "schreiben_letzte_s": round(letzte, 1), "schreiben_davor_s": round(davor, 1), "rest_s": round(max(0.0, sekunden - lesen - letzte - davor), 1), "aufrufe": len(a),
            "gelesen": sum(x["gelesen"] for x in a), "geschrieben": sum(x["geschrieben"] for x in a)}


def lauf(url: str, faelle: list[dict], protokoll: Path) -> list[dict]:
    aus = []
    for fall in faelle:
        s, t = smoke.rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"], time.monotonic()
        for d in fall["dateien"]:
            DF._hoch(url, s, d["name"], DF.baue(d))
        karte = time.monotonic() - t
        if fall["dateien"]:
            DF.warte_auf_belege(url)
        hintergrund = time.monotonic() - t - karte
        for i, f in enumerate(fall["fragen"], 1):
            ab, t = protokoll.stat().st_size, time.monotonic()
            code, doc = smoke.frage(url, s, f["text"], auswahl=f.get("auswahl", ""), abfrage_s=0.5)
            dauer = round(time.monotonic() - t, 1)
            time.sleep(1.0)  # der Modellserver schreibt sein Protokoll in einem eigenen Thread
            with protokoll.open("rb") as p:
                p.seek(ab)
                a = aufrufe(p.read().decode("utf-8", "replace"))
            aus.append({"id": f"{fall['id']}-{i}", "art": f["art"], "arten": sorted({d["art"] for d in fall["dateien"]}), "http": code, "status": str(doc.get("status", "")), "sekunden": dauer, "erstes_s": doc.get("erstes_s"),
                        "zeichen": len(doc.get("text", "")), **zerlege(dauer, a), **({"karte_s": round(karte, 1), "hintergrund_s": round(hintergrund, 1)} if i == 1 and fall["dateien"] else {}), "je_aufruf": a})
            print(json.dumps({k: aus[-1][k] for k in ("id", "sekunden", "lesen_s", "schreiben_letzte_s", "schreiben_davor_s", "rest_s", "aufrufe", "http")}), flush=True)
        smoke.rufe(url, "/v1/sitzung", "DELETE", sitzung=s)
    return aus


def tempo() -> dict:
    """Lese- und Schreibtempo des laufenden Modellservers an einem festen Text."""
    inhalt = json.dumps({"prompt": "Der Betrieb liefert die Ware am Montag und stellt danach eine Rechnung aus. " * 12, "n_predict": 48, "ignore_eos": True, "cache_prompt": False, "temperature": 0}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{live.CFG['ports']['modell']}/completion", data=inhalt, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        t = json.loads(r.read())["timings"]
    return {"lesen_tok_s": round(t["prompt_per_second"], 2), "schreiben_tok_s": round(t["predicted_per_second"], 2)}


def naechste_quote(quote: float, ist: float, soll: float, voll: float) -> float:
    return max(20.0, min(voll, quote * soll / ist))


def drosseln(geraet: str, einheit: str, voll: float) -> dict:
    soll, quote = GERAETE[geraet]["tok_s"], voll
    verlauf = [{"quote": None, **tempo()}]
    while verlauf[-1]["schreiben_tok_s"] > soll * 1.05 and len(verlauf) < 7:
        quote = naechste_quote(quote, verlauf[-1]["schreiben_tok_s"], soll, voll)
        subprocess.run(["sudo", "-n", "systemctl", "set-property", "--runtime", einheit, f"CPUQuota={quote:.0f}%", "CPUQuotaPeriodSec=20ms"], check=True)
        verlauf.append({"quote": round(quote), **tempo()})
    ist = verlauf[-1]["schreiben_tok_s"]
    return {"geraet": geraet, **GERAETE[geraet], "erreicht": verlauf[-1], "passt": abs(ist - soll) <= 0.15 * soll, "verlauf": verlauf}


def bericht(name: str, erg: list[dict]) -> str:
    mit = [r for r in erg if r["aufrufe"]]
    summe = sum(r["sekunden"] for r in mit) or 1.0
    teil = lambda k: f"{100 * sum(r[k] for r in mit) / summe:.0f} %"  # noqa: E731
    med = lambda x: f"{statistics.median(x):.0f} s" if x else "–"  # noqa: E731
    return "\n".join([f"### {name}: {len(erg)} Fragen, {len(mit)} davon mit Modell",
                      f"- fertige Antwort: Median {med([r['sekunden'] for r in erg])}, mit Datei {med([r['sekunden'] for r in erg if r['arten']])}, ohne {med([r['sekunden'] for r in erg if not r['arten']])}, bis 30 s {sum(r['sekunden'] <= 30 for r in erg)}, über 60 s {sum(r['sekunden'] > 60 for r in erg)}",
                      f"- erste Zeilen: Median {med([r['erstes_s'] for r in erg if r['erstes_s'] is not None])}, bis 10 s {sum((r['erstes_s'] if r['erstes_s'] is not None else r['sekunden']) <= 10 for r in erg)} von {len(erg)}",
                      f"- Anteile: Einlesen {teil('lesen_s')}, letzte Fassung schreiben {teil('schreiben_letzte_s')}, Zwischenschritte und frühere Fassungen {teil('schreiben_davor_s')}, Rest {teil('rest_s')}",
                      f"- Karte nach dem Hochladen: Median {med([r['karte_s'] for r in erg if 'karte_s' in r])}; Belegprüfung im Hintergrund: Median {med([r['hintergrund_s'] for r in erg if 'hintergrund_s' in r])}",
                      f"- Aufrufe je Frage: Median {statistics.median(r['aufrufe'] for r in mit) if mit else 0}; HTTP-Fehler: {sum(r['http'] != 200 for r in erg)}"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    d, l, b = sub.add_parser("drosseln"), sub.add_parser("lauf"), sub.add_parser("bericht")
    d.add_argument("--geraet", choices=sorted(GERAETE), required=True)
    d.add_argument("--einheit", required=True)
    d.add_argument("--out", type=Path, required=True)
    l.add_argument("--satz", type=Path, required=True)
    l.add_argument("--teil", default="1/1", help="i/n: jeder n-te Fall, beginnend mit dem i-ten")
    l.add_argument("--url", default=f"http://127.0.0.1:{live.CFG['ports']['dienst']}")
    l.add_argument("--protokoll", type=Path, default=live.HOME / "logs" / "modell.log")
    l.add_argument("--out", type=Path, required=True)
    b.add_argument("dateien", type=Path, nargs="+")
    a = ap.parse_args(argv)
    if a.befehl == "bericht":
        print(bericht("alle Teile", [r for p in a.dateien for r in json.loads(p.read_text(encoding="utf-8"))]))
        return 0
    if a.befehl == "drosseln":
        erg = drosseln(a.geraet, a.einheit, 100.0 * live.threads())
        print(json.dumps(erg, ensure_ascii=False), flush=True)
    else:
        i, n = map(int, a.teil.split("/"))
        smoke.FRIST_S = 1200
        erg = lauf(a.url, json.loads(a.satz.read_text(encoding="utf-8"))["faelle"][i - 1 :: n], a.protokoll)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
