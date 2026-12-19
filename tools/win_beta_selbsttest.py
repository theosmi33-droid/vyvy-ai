#!/usr/bin/env python3
"""Selbsttest des Windows-Pakets auf dem Arbeitsablauf-Runner (nie auf dem Rechner der Person).

Läuft mit der EINGEBETTETEN Python-Umgebung des Pakets. Zwei Betriebsarten:
  Standard     kleine offizielle Modelldatei; Größe und SHA-256 stehen in einer KOPIE des Betriebsprofils (der Produktcode kennt keine Ausnahme). Geprüft wird der Startweg, nicht die Antwortgüte.
  --echtmodell das eingefrorene Edge-Modell mit dem unveränderten Betriebsprofil (Größe und SHA-256 des Profils gelten); dann ist auch die fachliche Antwort Pflicht.

Der Befund trennt die Stufen: server_gestartet, modell_geladen, modellaufruf (aus dem Protokoll des Servers), antwort_technisch (direkte Anfrage, nichtleerer Text), antwort_fachlich (Antwort des Produkts mit
der erwarteten Zahl). Ein Fehlschlag einer Stufe wird nie durch eine andere verdeckt; der Rückgabecode ist 0 nur, wenn alle verlangten Stufen wahr sind und der Serverprozess danach beendet ist.

    python win_beta_selbsttest.py --bundle Vyvy-Beta --model modell.gguf --data ordner --out befund.json [--echtmodell]
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
import urllib.request
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--echtmodell", action="store_true")
    ap.add_argument("--messung", action="store_true", help="statt des Selbsttests das Messskript des Pakets (Tempo, Speicher) mit einer Wiederholung laufen lassen; belegt, dass es unter Windows läuft, nicht die Zahlen der Zielhardware")
    a = ap.parse_args()
    from vyvy_core import windows_start as ws

    modell = Path(a.model)
    profil = copy.deepcopy(ws.load_profile(ws.profil_id()))
    if not a.echtmodell:
        profil["model"]["bytes"] = modell.stat().st_size
        h = hashlib.sha256()
        with modell.open("rb") as f:
            for block in iter(lambda: f.read(1 << 22), b""):
                h.update(block)
        profil["model"]["sha256"] = h.hexdigest()
    server = ws.server_pruefen(Path(a.bundle))
    ws.offline_waechter()
    try:
        urllib.request.urlopen("https://github.com", timeout=5)  # noqa: S310
        fremd = "VERBINDUNG ERLAUBT"
    except OSError as e:
        fremd = f"gesperrt: {e}"[:160]
    if a.messung:
        from vyvy_core import windows_messung as wm

        b = wm.messen(profil, server, modell, Path(a.data), wiederholungen=1, warte_s=900, schreibe=lambda z: print(z, flush=True))
        b["lesbar"] = wm.lesbar(b) if b.get("ok") else b.get("meldung")
        Path(a.out).write_text(json.dumps(b, ensure_ascii=False, indent=1), encoding="utf-8")
        print(b["lesbar"])
        return 0 if b.get("ok") and b.get("server_beendet") else 1
    befund = ws.pruefen(profil, server, modell, Path(a.data), warte_s=900, schreibe=lambda z: print(z, flush=True))
    befund.update(fremde_verbindung=fremd, python=sys.version.split()[0], betriebsart="echtmodell" if a.echtmodell else "testmodell", banner_ok="ENTWICKLUNGSVERSION" in ws.BANNER)
    Path(a.out).write_text(json.dumps(befund, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(befund, ensure_ascii=False, indent=1))
    verlangt = befund["ok"] and fremd.startswith("gesperrt") and (befund["fachlich_ok"] if a.echtmodell else True)
    return 0 if verlangt else 1


if __name__ == "__main__":
    sys.exit(main())
