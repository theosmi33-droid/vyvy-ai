#!/usr/bin/env python3
"""Wo bleibt die Zeit einer Antwort, und wie lange dauert sie auf kleiner Hardware? Misst den unveränderten Dienst von außen; die Zeiten je Modellaufruf stehen im Protokoll des Modellservers.

    python tools/live/zeitabschnitte.py lauf --satz research/acceptance/dateifragen/belege-60.json --teil 1/6 --out aus/zeiten.json
    python tools/live/zeitabschnitte.py bericht aus/*/zeiten.json                              wie gemessen
    python tools/live/zeitabschnitte.py bericht --lesen 17 --schreiben 4.3 aus/*/zeiten.json   umgerechnet auf das Tempo eines anderen Geräts (Token je Sekunde)

Die Umrechnung gilt zwischen Maschinen ohne Grafikkarte, weil dieselbe Frage dort dieselben Token liest und schreibt (Lauf 51680463447: 32 von 33 Fragen); gegen die echte Messung auf der anderen Maschine wich sie im
Median um 1 bis 2 % ab, höchstens um 7 %. Auf eine Grafikkarte lässt sich so nicht rechnen: Dort waren nur 8 von 60 Fragen gleich. Sie ist so gut wie die beiden Tempi, die man ihr gibt. Nicht enthalten: Abbrüche nach Zeit, die ein langsameres Gerät zusätzlich hätte, und das Drosseln bei Wärme."""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "live")]
import dateifragen as DF  # noqa: E402
import live  # noqa: E402
import smoke  # noqa: E402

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


def umgerechnet(r: dict, lesen: float, schreiben: float) -> dict:
    """Dieselbe Antwort bei anderem Tempo. Der Rest (Programm, Warten) bleibt; die ersten Zeilen wandern im Verhältnis der ganzen Antwort mit, sofern sie nicht sofort kamen."""
    if not r["aufrufe"]:
        return r
    letzte, davor = ((r[k] / ((r["schreiben_letzte_s"] + r["schreiben_davor_s"]) or 1.0)) * r["geschrieben"] / schreiben for k in ("schreiben_letzte_s", "schreiben_davor_s"))
    neu = r["gelesen"] / lesen + letzte + davor + r["rest_s"]
    erstes = r["erstes_s"]
    return {**r, "sekunden": neu, "lesen_s": r["gelesen"] / lesen, "schreiben_letzte_s": letzte, "schreiben_davor_s": davor, "erstes_s": erstes if erstes is None or erstes <= 1.0 else erstes * neu / r["sekunden"]}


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
    l, b = sub.add_parser("lauf"), sub.add_parser("bericht")
    l.add_argument("--satz", type=Path, required=True)
    l.add_argument("--teil", default="1/1", help="i/n: jeder n-te Fall, beginnend mit dem i-ten")
    l.add_argument("--url", default=f"http://127.0.0.1:{live.CFG['ports']['dienst']}")
    l.add_argument("--protokoll", type=Path, default=live.HOME / "logs" / "modell.log")
    l.add_argument("--out", type=Path, required=True)
    b.add_argument("--lesen", type=float, help="Token je Sekunde beim Einlesen; nur zusammen mit --schreiben")
    b.add_argument("--schreiben", type=float, help="Token je Sekunde beim Schreiben")
    b.add_argument("dateien", type=Path, nargs="+")
    a = ap.parse_args(argv)
    if a.befehl == "bericht":
        if (a.lesen is None) != (a.schreiben is None):
            ap.error("--lesen und --schreiben gehören zusammen")
        erg = [r for p in a.dateien for r in json.loads(p.read_text(encoding="utf-8"))]
        print(bericht("alle Teile", erg) if a.lesen is None else bericht(f"umgerechnet auf Lesen {a.lesen:g}, Schreiben {a.schreiben:g} Token/s", [umgerechnet(r, a.lesen, a.schreiben) for r in erg]))
        return 0
    i, n = map(int, a.teil.split("/"))
    smoke.FRIST_S = 1200
    erg = lauf(a.url, json.loads(a.satz.read_text(encoding="utf-8"))["faelle"][i - 1 :: n], a.protokoll)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
