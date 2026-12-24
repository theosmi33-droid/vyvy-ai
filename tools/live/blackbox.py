#!/usr/bin/env python3
"""Ein Vorgang, ein JSON: Dateien, Frage und Land an den laufenden Dienst, die Antwort mit allen Befunden einzeln auf die Standardausgabe. Für Prüfer, die Vyvy von außen beurteilen.

    python tools/live/blackbox.py --datei rechnung.pdf --datei auftrag.xml --frage "Passt das zusammen?" --land AT > antwort.json

Je Aufruf eine eigene Sitzung, danach ist alles gelöscht. Gefragt wird erst, wenn die Dateien gelesen sind und der Beweisprüfer im Hintergrund fertig ist (höchstens --warten Sekunden).
Es kommt immer genau ein JSON, auch bei einem Fehler (dann "status": "fehler" und Exit 1). Dieses Programm schreibt nichts auf die Platte, außer erzeugte Dateien mit --ablage.
Ob eine Antwort falsch ist, sagt Vyvy hier nicht: Das stellt der Prüfer am Volltext fest. Start des Dienstes auf Kaggle: tools/kaggle/blackbox.py."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT / "tools" / "live")]
import smoke  # noqa: E402

SCHEMA = "vyvy-blackbox-1"


def leer(frage: str, land: str) -> dict:
    return {"schema": SCHEMA, "commit": "", "frage": frage, "land": land or None, "eingang": [], "status": "fehler", "volltext": "", "abgeschnitten": False, "codebefunde": [], "vergleich": [],
            "hinweise_12": {"geprueft": False, "status": None, "dateien": [], "hinweise": []}, "ungeprueft": [], "hinweise": [], "quellen": [], "rechtsquellen": [], "erzeugte_dateien": [],
            "laufzeit_s": {"gesamt": 0.0, "einlesen_und_pruefen": 0.0, "antwort": 0.0}, "fehler": None}


def hochladen(url: str, sitzung: str, p: Path) -> dict:
    roh = p.read_bytes()
    e = {"datei": p.name, "sha256": hashlib.sha256(roh).hexdigest(), "angenommen": False, "name_im_dienst": None, "hinweise": [], "fehler": None}
    req = urllib.request.Request(f"{url}/v1/hochladen", data=roh, method="POST", headers={"X-Vyvy-Sitzung": sitzung, "X-Vyvy-Dateiname": urllib.parse.quote(p.name)})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            d = json.loads(r.read())
        e.update(angenommen=True, name_im_dienst=d["name"], hinweise=d.get("hinweise") or [])
    except urllib.error.HTTPError as f:
        try:
            e["fehler"] = json.loads(f.read()).get("fehler")
        except ValueError:
            e["fehler"] = f"HTTP {f.code}"
    return e


def karte(url: str, sitzung: str, name: str, bis: float) -> dict:
    """Was das Programm ohne Modell aus der Datei liest und prüft; bei einem Scan wartet es auf die Texterkennung."""
    while True:
        code, d = smoke.rufe(url, f"/v1/karte/{urllib.parse.quote(name)}", sitzung=sitzung)
        if code != 200 or d.get("status") != "liest" or time.monotonic() > bis:
            k = (d.get("karte") or {}) if code == 200 else {}
            return {"datei": name, "art": k.get("art"), "gelesen": bool(k) and not k.get("ungelesen"), "ungelesene_seiten": k.get("ungelesen") or [], "felder": k.get("felder") or [], "pruefungen": k.get("pruefungen") or [], "lesehinweise": k.get("hinweise") or [], "befunde": []}
        time.sleep(0.3)


def frage(url: str, dateien: list[Path], text: str, land: str = "", auswahl: str = "", warten: float = 300.0, ablage: Path | None = None) -> dict:
    url, aus, t0, sitzung = url.rstrip("/"), leer(text, land), time.monotonic(), ""
    try:
        code, z = smoke.rufe(url, "/health")
        aus["commit"] = z.get("stand", "")
        if code != 200:
            raise RuntimeError("Der Dienst oder das Sprachmodell ist nicht bereit.")
        sitzung = smoke.rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"]
        aus["eingang"] = [hochladen(url, sitzung, p) for p in dateien]
        namen = [e["name_im_dienst"] for e in aus["eingang"] if e["angenommen"]]
        aus["codebefunde"] = [karte(url, sitzung, n, time.monotonic() + 120) for n in namen]
        while namen and time.monotonic() - t0 < warten and smoke.rufe(url, "/health")[1].get("belege_offen"):
            time.sleep(0.5)
        aus["laufzeit_s"]["einlesen_und_pruefen"] = round(time.monotonic() - t0, 1)
        t1 = time.monotonic()
        code, d = smoke.frage(url, sitzung, text, auswahl=auswahl, land=land, abfrage_s=0.5)
        aus["laufzeit_s"]["antwort"] = round(time.monotonic() - t1, 1)
        if code != 200:
            raise RuntimeError(d.get("fehler") or f"HTTP {code}")
        aus.update(status=d.get("status"), volltext=d.get("text", ""), abgeschnitten=bool(d.get("abgeschnitten")), **{k: d.get(k) or aus[k] for k in ("hinweise_12", "ungeprueft", "hinweise", "quellen", "rechtsquellen")})
        for b in d.get("befunde") or []:
            b, zu = {k: b[k] for k in ("text", "urteil", "thema")}, b["dateien"]
            ziel = next((c["befunde"] for c in aus["codebefunde"] if zu == [c["datei"]]), None)
            aus["vergleich"].append({"dateien": zu, **b}) if ziel is None else ziel.append(b)
        aus["erzeugte_dateien"] = [x["name"] for x in d.get("dateien") or []]
        for n in aus["erzeugte_dateien"] if ablage else []:
            ablage.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(urllib.request.Request(f"{url}/v1/datei/{urllib.parse.quote(n)}", headers={"X-Vyvy-Sitzung": sitzung}), timeout=60) as r:
                (ablage / Path(n).name).write_bytes(r.read())
    except (OSError, RuntimeError, KeyError, ValueError) as e:
        aus["status"], aus["fehler"] = "fehler", str(e) or type(e).__name__
    finally:
        if sitzung:
            try:
                smoke.rufe(url, "/v1/sitzung", "DELETE", sitzung=sitzung)
            except OSError:
                pass
        aus["laufzeit_s"]["gesamt"] = round(time.monotonic() - t0, 1)
    return aus


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--datei", type=Path, action="append", default=[], help="mehrfach möglich: .pdf .docx .xlsx .xml")
    ap.add_argument("--frage", required=True)
    ap.add_argument("--land", choices=("DE", "AT", "CH"), default="", help="ein Land in der Frage geht vor")
    ap.add_argument("--text", type=Path, help="Datei mit dem Text, den die Person mitschickt (eine Mail, ein Auszug)")
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--warten", type=float, default=300.0, help="Sekunden, die höchstens auf den Beweisprüfer gewartet wird")
    ap.add_argument("--frist", type=int, default=900, help="Sekunden für die Antwort")
    ap.add_argument("--ablage", type=Path, help="Ordner für Dateien, die Vyvy erzeugt")
    a = ap.parse_args(argv)
    smoke.FRIST_S = a.frist
    fehlt = [str(p) for p in [*a.datei, *([a.text] if a.text else [])] if not p.is_file()]
    if fehlt:
        aus = {**leer(a.frage, a.land), "fehler": f"Datei nicht gefunden: {', '.join(fehlt)}"}
    else:
        aus = frage(a.url, a.datei, a.frage, a.land, a.text.read_text(encoding="utf-8") if a.text else "", a.warten, a.ablage)
    print(json.dumps(aus, ensure_ascii=False, indent=1))
    return 1 if aus["fehler"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
