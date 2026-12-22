#!/usr/bin/env python3
"""Ein standardisierter Lauf auf der EU-GPU-Instanz (Eigentümerentscheidung 19.12.2026, Abschnitt 5.3): Tempo, VRAM, Parallel-Last, Dauerlauf, Mandanten-Isolation und (optional) Qualität.

Läuft AUF der Instanz, neben dem Modellserver (llama-server mit CUDA, nur Loopback). Nichts wird gemietet oder gestartet; das Werkzeug misst einen laufenden Server und nennt zu jedem Cloud-Kriterium, ob der Wert
erreicht ist. Nachweisstand eines Ergebnisses: EU-GPU-Test erst, wenn der Lauf auf der freigegebenen Instanz lief; der Selbsttest gegen die Attrappe (tests/test_gpu_benchmark.py) ist nur Attrappe.

    python tools/gpu_benchmark.py --url http://127.0.0.1:8080 --streams 1,2,4,8 --out gpu-benchmark.json [--dauer-min 0] [--mandanten] [--qualitaet paare,gespraech,kontrast,auswahl,varianten,varianten2]

Gemessen werden:
  tempo        je Parallelität N (gleichzeitige Nutzerströme, ein Mandant je Strom): Zeit bis zum ersten sichtbaren Inhalt (TTFT) und sichtbare Token je Sekunde je Strom, Median und P95 (C06, C07)
  vram         Spitze des Grafikspeichers über den ganzen Lauf (nvidia-smi), Gesamtspeicher der Karte (Dimensionierung)
  dauerlauf    --dauer-min Minuten gleichzeitige Sitzungen mit eigenen Codewörtern: keine Fehler, keine fremden Codewörter in einer Antwort, VRAM ohne Anstieg (C09; Beschluss: 120 Minuten)
  mandanten    die fünf Prüfungen von tools/mandanten_parallel.py gegen den laufenden Server (C10, C11)
  qualitaet    die Messsätze der Entwicklung über `tools/cloud_lab.py suite --extern` am selben Server (C01, C02, C04, C05, C08); P95 je Aufgabe aus den Ergebnisdateien

Ziele: TTFT-Median höchstens 1,5 s, mindestens 40 sichtbare Token/s je Strom bei der gewählten Parallelität, P95 höchstens 15 s (reguläre Aufgaben) und 30 s (mehrstufige oder lange Anhänge).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

ZIEL = {"ttft_median_s": 1.5, "token_je_s_je_strom": 40.0, "p95_regulaer_s": 15.0, "p95_mehrstufig_s": 30.0}
CANARY = re.compile(r"KANARI-[A-Z0-9]+")
VORSPANN = "Du bist ein Büroassistent. Antworte sachlich und knapp. " + " ".join(f"Regel {i}: Nenne nur Angaben aus dem Gespräch." for i in range(30))
FRAGEN = ["Schreibe zwei Sätze zur Terminbestätigung für nächsten Dienstag.", "Fasse in drei Stichpunkten zusammen: Lieferung verspätet, Rechnung offen, Rückruf vereinbart.",
          "Formuliere höflicher: Schicken Sie mir die Unterlagen morgen früh zu.", "Rechne 4 mal 125 Euro netto plus 19 Prozent und nenne den Bruttobetrag.",
          "Übersetze ins Englische: Wir bestätigen den Termin am Montag um 10 Uhr."]


def sse(url: str, messages: list[dict], max_tokens: int) -> dict:
    """Eine gestreamte Antwort: Zeit bis zum ersten sichtbaren Inhalt, Zeit insgesamt, sichtbare Stücke; Fehler werden als Fehler gemeldet, nie verschluckt."""
    body = {"messages": messages, "max_tokens": max_tokens, "temperature": 0, "seed": 1, "stream": True, "stream_options": {"include_usage": True}, "cache_prompt": True, "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(url + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    t0, first, pieces, text, usage = time.monotonic(), None, 0, [], {}
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:") or line.endswith("[DONE]"):
                    continue
                d = json.loads(line[5:])
                if d.get("usage"):
                    usage = d["usage"]
                for c in d.get("choices", []):
                    piece = (c.get("delta") or {}).get("content") or ""
                    if piece:
                        first = first if first is not None else time.monotonic()
                        pieces += 1
                        text.append(piece)
    except (OSError, ValueError) as e:
        return {"error": f"{type(e).__name__}: {e}"[:160]}
    end = time.monotonic()
    n = usage.get("completion_tokens") or pieces
    sichtbar = (n / (end - first)) if first is not None and end > first and n > 1 else None
    return {"ttft_s": (first - t0) if first is not None else None, "gesamt_s": end - t0, "token": n, "token_je_s": sichtbar, "text": "".join(text)}


def vram_probe() -> dict:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10).stdout.strip().splitlines()
        name, used, total = [x.strip() for x in out[0].split(",")]
        return {"gpu": name, "benutzt_mb": int(used), "gesamt_mb": int(total)}
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return {}


class VramSpitze(threading.Thread):
    def __init__(self, every: float = 2.0) -> None:
        super().__init__(daemon=True)
        self.every, self.stop_, self.peak, self.first, self.info = every, threading.Event(), 0, None, {}

    def run(self) -> None:
        while not self.stop_.is_set():
            v = vram_probe()
            if v:
                self.info = v
                self.peak = max(self.peak, v["benutzt_mb"])
                self.first = self.first if self.first is not None else v["benutzt_mb"]
            self.stop_.wait(self.every)

    def ergebnis(self) -> dict:
        return {**self.info, "spitze_mb": self.peak or None, "zu_beginn_mb": self.first}


def pct(xs: list[float], p: float) -> float | None:
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))], 3) if xs else None


def tempo(url: str, streams: list[int], runden: int, max_tokens: int) -> dict:
    out = {}
    for n in streams:
        res: list[dict] = []
        lock = threading.Lock()

        def one(i: int, r: int) -> None:
            a = sse(url, [{"role": "system", "content": VORSPANN + f" Sitzung {n}-{i}-{r}."}, {"role": "user", "content": FRAGEN[(i + r) % len(FRAGEN)]}], max_tokens)
            with lock:
                res.append(a)

        for r in range(runden):
            ts = [threading.Thread(target=one, args=(i, r)) for i in range(n)]
            [t.start() for t in ts]
            [t.join() for t in ts]
        ok = [x for x in res if "error" not in x]
        ttft = [x["ttft_s"] for x in ok if x["ttft_s"] is not None]
        tps = [x["token_je_s"] for x in ok if x["token_je_s"] is not None]
        out[str(n)] = {"anfragen": len(res), "fehler": len(res) - len(ok), "ttft_median_s": pct(ttft, 50), "ttft_p95_s": pct(ttft, 95), "token_je_s_median": pct(tps, 50), "token_je_s_p05": pct(tps, 5),
                       "gesamt_p95_s": pct([x["gesamt_s"] for x in ok], 95)}
    return out


def dauerlauf(url: str, minuten: float, streams: int, max_tokens: int) -> dict:
    ende = time.monotonic() + minuten * 60
    fehler: list[str] = []
    fremd: list[str] = []
    zaehler = {"anfragen": 0}
    lock = threading.Lock()

    def sitzung(i: int) -> None:
        code = f"KANARI-D{i}"
        k = 0
        while time.monotonic() < ende:
            frage = f"Merke dir das Codewort {code}. Nenne es in einem kurzen Satz." if k % 3 == 0 else FRAGEN[(i + k) % len(FRAGEN)]
            a = sse(url, [{"role": "system", "content": VORSPANN + f" Sitzung D{i}."}, {"role": "user", "content": frage}], max_tokens)
            with lock:
                zaehler["anfragen"] += 1
                if "error" in a:
                    fehler.append(a["error"])
                else:
                    fremd.extend(c for c in CANARY.findall(a["text"]) if c != code)
            k += 1

    sp = VramSpitze(5.0)
    sp.start()
    ts = [threading.Thread(target=sitzung, args=(i,)) for i in range(streams)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    sp.stop_.set()
    v = sp.ergebnis()
    anstieg = (v.get("spitze_mb") or 0) - (v.get("zu_beginn_mb") or 0)
    return {"minuten": minuten, "sitzungen": streams, "anfragen": zaehler["anfragen"], "fehler": len(fehler), "fehlerbeispiele": fehler[:3], "fremde_codewoerter": len(fremd), "vram": v, "vram_anstieg_mb": anstieg}


WEGE_EXTERN = ("S", "R", "N", "NV", "NVP")  # S: Produktkern mit allen Haken, R: rohes Modell ohne Kern, N: Kern mit dem nativen Funktionsaufruf des Modells, NV: wie N mit dem Verlauf als Funktionsaufrufe (so läuft der Dienst); O gibt es am externen Server nicht


def qualitaet(url: str, saetze: list[str], klasse: str, meta: str, out_dir: Path, ids: list[str] | None = None, weg: str = "S", wiederholung: int = 1) -> dict:
    if weg not in WEGE_EXTERN:
        raise ValueError(f"Weg {weg}: erlaubt sind {', '.join(WEGE_EXTERN)}")
    res = {}
    for satz in saetze:
        datei = out_dir / (f"qualitaet-{satz}.json" if weg == "S" else f"qualitaet-{satz}-{weg}.json")
        if wiederholung > 1:  # derselbe Satz, derselbe Server noch einmal: eigene Datei, die erste bleibt unverändert
            datei = datei.with_name(datei.stem + f"-w{wiederholung}.json")
        cmd = [sys.executable, str(ROOT / "tools" / "cloud_lab.py"), "suite", "--extern", url, "--extern-meta", meta, "--class", klasse, "--weg", weg, "--satz", satz, "--wiederholung", str(wiederholung), "--out", str(datei), *(["--ids", *ids] if ids else [])]
        p = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
        if p.returncode != 0 or not datei.exists():
            res[satz] = {"fehler": (p.stderr or p.stdout)[-300:]}
            continue
        z = json.loads(datei.read_text(encoding="utf-8"))["zusammenfassung"]["gesamt"]
        res[satz] = {"bestanden": z["bestanden"], "von": z["n"], "median_s": z["median_s"], "p95_s": z["p95_s"]}
    return res


def urteil(erg: dict, parallel: int) -> dict:
    """Je Kriterium: erreicht, verfehlt oder nicht gemessen (nie geschätzt)."""
    u = {}
    t = (erg.get("tempo") or {}).get(str(parallel))
    u["C06"] = None if not t or t["ttft_median_s"] is None else t["ttft_median_s"] <= ZIEL["ttft_median_s"]
    u["C07"] = None if not t or t["token_je_s_median"] is None else t["token_je_s_median"] >= ZIEL["token_je_s_je_strom"]
    q = erg.get("qualitaet") or {}
    p95 = [v["p95_s"] for v in q.values() if v.get("p95_s") is not None]
    u["C08"] = None if not p95 else max(p95) <= ZIEL["p95_mehrstufig_s"]
    d = erg.get("dauerlauf")
    u["C09"] = None if not d else (d["minuten"] >= 120 and d["fehler"] == 0 and d["fremde_codewoerter"] == 0 and d["vram_anstieg_mb"] <= 512)
    m = erg.get("mandanten")
    u["C10_C11"] = None if not m else all(c["ok"] for c in m)
    return u


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--url", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--streams", default="1,2,4,8")
    p.add_argument("--parallel", type=int, default=4, help="die Parallelität, an der C06 und C07 gemessen werden (Pilot: 4)")
    p.add_argument("--runden", type=int, default=3)
    p.add_argument("--max-tokens", type=int, default=160)
    p.add_argument("--dauer-min", type=float, default=0.0)
    p.add_argument("--mandanten", action="store_true")
    p.add_argument("--qualitaet", default="")
    p.add_argument("--klasse", default="professional")
    p.add_argument("--ids", default="", help="nur diese Aufgaben der Sätze (Leerzeichen getrennt); nur für den Probelauf des Ablaufs")
    p.add_argument("--meta", default="{}", help="JSON: Modell, SHA-256, Serverflags, GPU (steht in jedem Ergebnis)")
    a = p.parse_args(argv)
    sp = VramSpitze()
    sp.start()
    erg: dict = {"url": a.url, "meta": json.loads(a.meta), "ziel": ZIEL, "gemessen_am": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    erg["tempo"] = tempo(a.url, [int(x) for x in a.streams.split(",")], a.runden, a.max_tokens)
    if a.mandanten:
        import mandanten_parallel as mp
        from vyvy_core.llm import LlamaServer

        erg["mandanten"] = mp.szenarien(LlamaServer(a.url, timeout=600), waves=4)
    if a.dauer_min > 0:
        erg["dauerlauf"] = dauerlauf(a.url, a.dauer_min, a.parallel, a.max_tokens)
    if a.qualitaet:
        erg["qualitaet"] = qualitaet(a.url, a.qualitaet.split(","), a.klasse, a.meta, a.out.parent, a.ids.split() or None)
    sp.stop_.set()
    erg["vram"] = sp.ergebnis()
    erg["urteil"] = urteil(erg, a.parallel)
    a.out.write_text(json.dumps(erg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for k, v in erg["urteil"].items():
        print(f"{k}: " + ("nicht gemessen" if v is None else ("erreicht" if v else "VERFEHLT")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
