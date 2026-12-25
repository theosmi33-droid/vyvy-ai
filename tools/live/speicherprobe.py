#!/usr/bin/env python3
"""Was kostet der Modellserver an Arbeitsspeicher und Tempo, mit und ohne Umpacken der Gewichte? Zwei Starts nacheinander auf derselben Maschine (Eigentümer 25.12.2026).

    python tools/live/speicherprobe.py --out aus/speicher.json     im Prüflauf auf GitHub, nach „live.py einrichten“

Je Start drei gleiche Anfragen (rund 1.500 Token Eingabe, 200 Token Antwort, ohne Zwischenspeicher) an den Server, wie ihn der Start des Produkts baut; danach die Spitze (VmHWM) und die Aufteilung des Speichers.
Keine Bewertung der Antworten."""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT / "tools" / "live")]
import live  # noqa: E402

ABSATZ = "Die Verwaltung prüft die eingegangenen Rechnungen, vergleicht die Beträge mit den Bestellungen und legt fest, welche Frist für die Zahlung gilt. "
FRAGE = ABSATZ * 45 + "Fasse in fünf Sätzen zusammen, was hier zu tun ist."


def speicher(pid: int) -> dict:
    text = Path(f"/proc/{pid}/status").read_text(encoding="utf-8")
    return {k: int(m[1]) for k in ("VmHWM", "VmRSS", "RssAnon", "RssFile", "VmSwap") if (m := re.search(rf"^{k}:\s+(\d+) kB", text, re.M))}


def anfrage(url: str) -> dict:
    body = json.dumps({"messages": [{"role": "user", "content": FRAGE}], "max_tokens": 200, "temperature": 0, "seed": 1, "cache_prompt": False, "chat_template_kwargs": {"enable_thinking": False}}).encode()
    with urllib.request.urlopen(urllib.request.Request(url + "/v1/chat/completions", data=body, headers={"Content-Type": "application/json"}), timeout=900) as r:
        return json.loads(r.read())["timings"]


def messe(umpacken: str) -> dict:
    os.environ["VYVY_REPACK"] = umpacken
    t0 = time.monotonic()
    subprocess.run([sys.executable, str(ROOT / "tools" / "live" / "live.py"), "start"], check=True, env=os.environ, stdout=subprocess.DEVNULL)
    pid = int((live.HOME / "modell.pid").read_text())
    try:
        os.kill(int((live.HOME / "dienst.pid").read_text()), signal.SIGTERM)  # nur der Modellserver: Der Dienst rechnete sonst nebenher vor
        start_s = round(time.monotonic() - t0, 1)
        nach_dem_laden = speicher(pid)
        zeiten = [anfrage(f"http://127.0.0.1:{live.CFG['ports']['modell']}") for _ in range(3)]
        befehl = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        return {"umpacken": "aus" if b"--no-repack" in befehl else "an", "start_s": start_s, "nach_dem_laden_kb": nach_dem_laden, "nach_drei_anfragen_kb": speicher(pid),
                "lesen_token_je_s": round(statistics.median(t["prompt_n"] / t["prompt_ms"] * 1000 for t in zeiten), 1), "schreiben_token_je_s": round(statistics.median(t["predicted_n"] / t["predicted_ms"] * 1000 for t in zeiten), 1),
                "gelesen_token": zeiten[0]["prompt_n"]}
    finally:
        subprocess.run([sys.executable, str(ROOT / "tools" / "live" / "live.py"), "stop"], check=False, stdout=subprocess.DEVNULL)
        time.sleep(5)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    erg = {"modell": live.modell_cfg()["datei"], "rechner": next((z.split(":", 1)[1].strip() for z in Path("/proc/cpuinfo").read_text().splitlines() if z.startswith("model name")), ""),
           "messungen": [messe(u) for u in ("auto", "aus")]}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(erg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(erg, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
