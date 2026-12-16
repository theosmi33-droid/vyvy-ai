"""Tempo-Messung am laufenden Modellserver des Labors: wo die Zeit einer Antwort bleibt.

Misst am selben Server, mit demselben Prompt und Temperatur 0: freie Erzeugung, Erzeugung mit der JSON-Grammatik des Kerns, kalte und warme Prompt-Verarbeitung der
Kernanweisung; dazu Rechner (Kerne, CPU-Befehlssätze, Speicher, Last) und Serverkonfiguration (/props). Liest nur, ändert nichts. Aufruf im Codespace:
    python3 tools/lab_tempo.py [--url http://127.0.0.1:8090] [--runden 3]
Experimentelle Entwicklungsumgebung, nicht der Releaseumfang (A11).
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vyvy_core import kern as K  # noqa: E402


def rechner() -> dict:
    out = {"system": platform.platform(), "kerne": os.cpu_count()}
    try:
        info = Path("/proc/cpuinfo").read_text()
        flags = next((ln.split(":", 1)[1].split() for ln in info.splitlines() if ln.startswith("flags")), [])
        out["cpu"] = next((ln.split(":", 1)[1].strip() for ln in info.splitlines() if ln.startswith("model name")), "")
        out["befehlssaetze"] = sorted(f for f in flags if f in ("avx", "avx2", "fma", "f16c", "avx512f", "avx512bw", "avx512vl", "avx512_vnni", "avx_vnni", "amx_tile", "sse4_2"))
        mem = {ln.split(":")[0]: int(ln.split()[1]) // 1024 for ln in Path("/proc/meminfo").read_text().splitlines() if ln.split(":")[0] in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree")}
        out["speicher_mb"] = mem
        out["last_1_5_15"] = Path("/proc/loadavg").read_text().split()[:3]
    except OSError:
        out["hinweis"] = "kein /proc (nicht Linux)"
    return out


def frage(url: str, body: dict) -> dict:
    req = urllib.request.Request(url + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:  # noqa: S310 - the local model server only
        d = json.loads(r.read())
    t = d.get("timings") or {}
    return {"inhalt": ((d.get("choices") or [{}])[0].get("message") or {}).get("content", "")[:400],"prompt_n": t.get("prompt_n"), "prompt_ms": round(t.get("prompt_ms") or 0), "token": t.get("predicted_n"), "erzeugung_ms": round(t.get("predicted_ms") or 0),
            "token_je_s": round(t.get("predicted_per_second") or 0, 1), "prompt_token_je_s": round(t.get("prompt_per_second") or 0, 1)}


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--url", default="http://127.0.0.1:8090")
    a.add_argument("--runden", type=int, default=3)
    x = a.parse_args()
    rep: dict = {"rechner": rechner()}
    try:
        with urllib.request.urlopen(x.url + "/props", timeout=10) as r:  # noqa: S310
            p = json.loads(r.read())
        rep["server"] = {"slots": p.get("total_slots"), "kontext": (p.get("default_generation_settings") or {}).get("n_ctx"), "modell": Path(str(p.get("model_path", ""))).name,
                         "chat_vorlage": bool(p.get("chat_template"))}
    except (OSError, ValueError) as e:
        rep["server"] = {"fehler": str(e)[:120]}
    ws = K.registry(False, False, False)
    system = K.prompt(ws, "2026-12-16", False)
    frage_text = "Wie hoch ist die Zugspitze? Antworte in einem Satz."
    schema = K.schema(ws, True)
    basis = {"temperature": 0, "seed": 1, "max_tokens": 48, "chat_template_kwargs": {"enable_thinking": False}}
    faelle = {
        "frei (ohne Grammatik)": {**basis, "messages": [{"role": "user", "content": frage_text}], "cache_prompt": True},
        "JSON-Grammatik des Kerns": {**basis, "messages": [{"role": "user", "content": frage_text}], "cache_prompt": True,
                                     "response_format": {"type": "json_schema", "json_schema": {"name": "schritt", "schema": schema}}},
        "Kernschritt wie im Lauf": {**basis, "max_tokens": 200, "messages": [{"role": "system", "content": system}, {"role": "user", "content": frage_text}], "cache_prompt": True,
                                    "response_format": {"type": "json_schema", "json_schema": {"name": "schritt", "schema": K.schema(ws)}}},
        "Kernanweisung kalt": {**basis, "max_tokens": 8, "messages": [{"role": "system", "content": system}, {"role": "user", "content": frage_text}], "cache_prompt": False},
        "Kernanweisung warm": {**basis, "max_tokens": 8, "messages": [{"role": "system", "content": system}, {"role": "user", "content": frage_text}], "cache_prompt": True},
    }
    rep["kernanweisung_zeichen"] = len(system)
    rep["messung"] = {}
    for name, body in faelle.items():
        runden = [frage(x.url, body) for _ in range(x.runden)]
        rep["messung"][name] = {"einzeln": runden, "token_je_s_median": statistics.median(r["token_je_s"] for r in runden),
                                "prompt_ms_median": statistics.median(r["prompt_ms"] for r in runden)}
        print(f"{name:28} Ausgabe {runden[-1]['token']} Token: {runden[-1]['inhalt'][:160]!r}", flush=True)
        print(f"{name:28} Erzeugung {rep['messung'][name]['token_je_s_median']:6.1f} Token/s   Prompt {rep['messung'][name]['prompt_ms_median']:6.0f} ms ({runden[-1]['prompt_n']} Token)", flush=True)
    print(json.dumps(rep, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
