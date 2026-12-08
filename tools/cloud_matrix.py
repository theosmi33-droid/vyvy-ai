#!/usr/bin/env python3
"""Cloud comparison matrix (Cloud-Hardwareprofile) from collected real-model runs: per hardware class, suite and CPU of the runner VM what was MEASURED. Rows of different CPUs are never merged or compared
(the CPU is part of the key); a run from before the environment record has the CPU `unbekannt` and stays apart. Nothing here is a statement about customer hardware.

Columns: cases passed, critical errors, generation tokens/s (server-measured), prefill tokens/s, end-to-end tokens/s, mean time to first token, median and P95 seconds per task, model calls per turn, cache hit
rate (mean over families), largest server memory (MB) of any family, the Edge (4 GB) or Professional (8 GB) budget, and the speed target. Cold against warm context: the first turn of a run is cold, later ones
warm; `serve_and_run.py --telemetry-out` holds the load time. Combined memory under full load (documents, OCR, audio, vision) is `tools/memory_load.py`, not this table.

    python tools/cloud_matrix.py <directory of collected result files> [--out research/reports/CLOUD_MATRIX.md]
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

CLASSES = {"Q6_K": ("Professional", 8000, 30, 80), "Q4_K_M": ("Edge", 4000, 30, 50)}  # class, memory budget MB, minimum and average target of generation tokens per second


def klass(file: str) -> tuple:
    return next((v for k, v in CLASSES.items() if k in file), ("unbekannt", None, None, None))


def row(doc: dict) -> dict:
    run, s = doc.get("run", {}), doc.get("summary", doc)
    cls, budget, tmin, tavg = klass(run.get("file", ""))
    env = run.get("environment") or {}
    tel = (s.get("telemetry") or {})
    fams = (tel.get("per_family") or {}).values()
    sp = s.get("speed") or {}
    tsp = tel.get("speed") or {}
    calls = [f["model_calls_per_turn"] for f in fams]
    cache = [f["cache_hit_rate"] for f in fams if f.get("cache_hit_rate") is not None]
    rss = max([f["rss_mb_max"] for f in fams if f.get("rss_mb_max")] or [0]) or None
    return {"class": cls, "suite": run.get("suite", "?"), "cpu": env.get("cpu_model") or "unbekannt (vor dem Umgebungsprotokoll)", "simd": env.get("simd"), "cases": f"{s.get('ok')}/{s.get('cases')}", "critical": sum((s.get("critical") or {}).values()),
            "gen_tps": sp.get("generation_tokens_per_second") or tsp.get("generation_tps"), "prefill_tps": sp.get("prefill_tokens_per_second") or tsp.get("prefill_tps"), "e2e_tps": tsp.get("end_to_end_tps"),
            "ttft_s": sp.get("ttft_seconds_mean"), "p50_s": s.get("model_seconds_p50"), "p95_s": s.get("model_seconds_p95"), "calls_per_turn": round(statistics.mean(calls), 2) if calls else None,
            "cache": round(statistics.mean(cache), 3) if cache else None, "rss_mb": rss, "budget_mb": budget, "fits_budget": (rss <= budget) if rss and budget else None, "target_min_tps": tmin, "target_avg_tps": tavg,
            "meets_min_tps": (sp.get("generation_tokens_per_second") or 0) >= tmin if tmin and (sp.get("generation_tokens_per_second") or tsp.get("generation_tps")) else None, "run": run.get("run_id"), "independent_cases": (s.get("independence") or {}).get("independent")}


def build(docs: list[dict]) -> list[dict]:
    rows = [row(d) for d in docs]
    return sorted(rows, key=lambda r: (r["cpu"], r["class"], r["suite"], str(r["run"])))


def markdown(rows: list[dict]) -> str:
    out = ["# Cloud-Vergleichsmatrix (Cloud-Hardwareprofile)", "", "Gemessen auf den kostenlosen Läufer-VMs, je CPU getrennt (nie gemischt), **keine Aussage über Kundenhardware**. Entwicklungsdaten, keine unabhängige Abnahme.", "",
           "| CPU | Klasse | Suite | Fälle | kritisch | Erzeugung t/s | Prefill t/s | Ende-zu-Ende t/s | erstes Token s | Median s | P95 s | Aufrufe/Zug | Cache | Speicher MB | Budget | ≥ Mindest-t/s | Lauf |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    f = lambda v: "-" if v is None else v  # noqa: E731
    for r in rows:
        out.append(f"| {r['cpu'][:34]} | {r['class']} | {r['suite']} | {r['cases']} | {r['critical']} | {f(r['gen_tps'])} | {f(r['prefill_tps'])} | {f(r['e2e_tps'])} | {f(r['ttft_s'])} | {f(r['p50_s'])} | {f(r['p95_s'])} | {f(r['calls_per_turn'])} | {f(r['cache'])} | "
                   f"{f(r['rss_mb'])} | {f(r['budget_mb'])} {'(passt)' if r['fits_budget'] else '(überschritten)' if r['fits_budget'] is False else ''} | {f(r['meets_min_tps'])} | {r['run']} |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("dir", type=Path)
    p.add_argument("--out", type=Path, default=None)
    a = p.parse_args(argv)
    docs = []
    for f in sorted(a.dir.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(d, dict) and "summary" in d and "run" in d and (d["summary"].get("speed") or {}).get("turns"):
            docs.append(d)
    text = markdown(build(docs))
    if a.out:
        a.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
