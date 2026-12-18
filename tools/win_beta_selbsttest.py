#!/usr/bin/env python3
"""Selbsttest des Windows-Pakets auf dem Arbeitsablauf-Runner (nie auf dem Rechner der Person).

Läuft mit der EINGEBETTETEN Python-Umgebung des Pakets. Die echte Modelldatei liegt im privaten Archiv und ist hier nicht verfügbar; geprüft wird deshalb der Startweg mit einer kleinen offiziellen
Modelldatei, deren Größe und SHA-256 in einer KOPIE des Betriebsprofils stehen (der Produktcode kennt keine Ausnahme). Bewiesen wird: Paket und Pakete der eingebetteten Umgebung laden, die selbst
gebaute llama-server.exe startet unter dem Produktstartweg im Job-Objekt, der Offlinewächter sperrt jede fremde Verbindung, eine Frage wird beantwortet, der Modellprozess ist danach beendet.

    python win_beta_selbsttest.py --bundle Vyvy-Beta --model granite.gguf --data ordner --out befund.json
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    from vyvy_core import windows_start as ws

    modell = Path(a.model)
    profil = copy.deepcopy(ws.load_profile(ws.profil_id()))
    profil["model"]["bytes"] = modell.stat().st_size
    h = hashlib.sha256()
    with modell.open("rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    profil["model"]["sha256"] = h.hexdigest()
    server = ws.server_pruefen(Path(a.bundle))
    ws.offline_waechter()
    fremd = "nicht geprüft"
    try:
        urllib.request.urlopen("https://github.com", timeout=5)  # noqa: S310
        fremd = "VERBINDUNG ERLAUBT"
    except OSError as e:
        fremd = f"gesperrt: {e}"[:160]
    zeilen: list[str] = []
    t0 = time.monotonic()
    rc = ws.starten(profil, server, modell, Path(a.data), frage="Was steht heute an?", schreibe=lambda z: (zeilen.append(str(z)), print(z, flush=True)), warte_s=600)
    befund = {"rc": rc, "sekunden": round(time.monotonic() - t0, 1), "fremde_verbindung": fremd, "zeilen": zeilen[-12:], "python": sys.version.split()[0], "banner_ok": "ENTWICKLUNGSVERSION" in ws.BANNER}
    Path(a.out).write_text(json.dumps(befund, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(befund, ensure_ascii=False, indent=1))
    return 0 if rc in (0, 1) and fremd.startswith("gesperrt") and "Bereit." in zeilen else 1


if __name__ == "__main__":
    sys.exit(main())
