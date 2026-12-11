#!/usr/bin/env python3
"""Native speculative decoding of LiteRT-LM on German office generation tasks, measured so that a claim of "faster" can be defended: several repetitions, the order of the modes rotated (no mode always first), the
text of every run hashed (greedy decoding must give the SAME text with and without speculation: a different text is a finding, not a speed-up), time to the first chunk apart from the decode rate, and the length of
the prompt apart from the length of the answer. Product interface (litert_lm Python API), 4 threads by default, greedy sampling, thinking off. Nothing is switched on in the product by this run.

Modes: off, on, adaptive (the three values of SpeculativeDecodingMode). `on` throws an error on a model without a drafter; this model has one (measured by the capability probe).

    python tools/benchmark/spec_equiv.py --model m.litertlm --threads 4 --reps 5 --out spec.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import sys
import time
from pathlib import Path

DOC = ("Protokoll der Teamsitzung vom 02.12.2026. Anwesend: Frau Berger (Leitung), Herr Aigner (Einkauf), Frau Keller (Vertrieb), Herr Moser (Lager). Punkt 1: Der Liefertermin für die Hubwagen verschiebt sich auf den 18.12.2026, "
       "weil der Lieferant Sonnleitner eine Teillieferung angekündigt hat; Herr Aigner prüft, ob der Kunde Müller GmbH eine Teillieferung akzeptiert, und meldet sich bis Freitag. Punkt 2: Das Angebot für die Nordwind AG "
       "(Wartung dreier Kühlanlagen, Festpreis 4.380,00 Euro netto, Reaktionszeit 24 Stunden) wird von Frau Keller bis zum 11.12.2026 überarbeitet; die Haftung soll auf 100.000 Euro begrenzt werden. Punkt 3: "
       "Das Lager meldet einen Bestand von 46 Stück des Geräts X-7 und 12 Stück des Typs B-45; Herr Moser bestellt nach, wenn der Bestand von X-7 unter 20 Stück fällt. Punkt 4: Die Jahresplanung 2027 wird auf die Sitzung am "
       "16.12.2026 verschoben, weil die Zahlen des Steuerbüros noch fehlen. Punkt 5: Frau Berger erinnert daran, dass die Urlaubsanträge für das erste Quartal bis zum 15.12.2026 abzugeben sind. ") * 2
TASKS = {
    "mail_draft": "Schreibe einen höflichen Antwortentwurf (Anrede, Text, Gruß, etwa 100 Wörter) auf diese E-Mail: Sehr geehrte Frau Muster, wir bestätigen Ihren Auftrag über 12 Hubwagen zum Preis von 4.380,00 Euro. Lieferung am 18.12.2026. Bitte bestätigen Sie den Termin und nennen Sie uns einen Ansprechpartner für die Anlieferung.",
    "summary_short": "Fasse in höchstens fünf Sätzen zusammen: Die Firma Alpenblick GmbH bittet um ein Angebot für die Wartung von drei Kühlanlagen im Jahr 2027. Gewünscht sind vier Besuche pro Jahr, ein Festpreis und eine Reaktionszeit von höchstens 24 Stunden bei Ausfall. Die Anlagen stehen in Linz, Wels und Steyr.",
    "summary_long": "Fasse das folgende Protokoll in einer kurzen Liste der Beschlüsse mit Verantwortlichen und Fristen zusammen:\n\n" + DOC,
    "rewrite": "Schreibe diesen Satz freundlicher und kürzer um: Ihre Rechnung ist seit drei Wochen überfällig und wir erwarten die sofortige Zahlung des gesamten Betrages, andernfalls leiten wir weitere Schritte ein.",
    "extraction": "Nenne als Liste: Datum, Betrag, Firma aus diesem Text: Am 03.02.2027 überwies die Kowalski Logistik 1.250,50 Euro an die Isar Software.",
    "explain": "Erkläre einer neuen Mitarbeiterin in etwa 120 Wörtern, wie man in einer Tabelle die Summe einer Spalte bildet und worauf man bei Beträgen mit Komma als Dezimaltrenner achten muss.",
    "list": "Nenne zehn Aufgaben, die in einem kleinen Handwerksbetrieb jede Woche im Büro anfallen, jeweils mit einem kurzen Satz zur Erledigung.",
}
MODES = ("off", "on", "adaptive")


def attempt_order(rep: int) -> list[str]:
    """The three modes in a rotated order: repetition 0 off,on,adaptive; 1 on,adaptive,off; 2 adaptive,off,on; and again. No mode is always the first one (after a restart the first engine may have a colder page cache)."""
    k = rep % len(MODES)
    return list(MODES[k:] + MODES[:k])


def summarise(rows: list[dict]) -> dict:
    """Per task: tokens per second per mode (median, min, max), the speed-up of the median against `off`, whether the text was identical in every run of every mode, and the time to the first chunk."""
    out: dict = {}
    for task in sorted({r["task"] for r in rows}):
        t = [r for r in rows if r["task"] == task]
        modes = {}
        for m in MODES:
            rs = [r for r in t if r["mode"] == m]
            if not rs:
                continue
            v = [r["tps"] for r in rs]
            modes[m] = {"n": len(v), "tps_median": round(statistics.median(v), 1), "tps_min": min(v), "tps_max": max(v), "first_s_median": round(statistics.median(r["first_s"] for r in rs), 3), "tokens": sorted({r["tokens"] for r in rs})}
        hashes = {m: sorted({r["sha"] for r in t if r["mode"] == m}) for m in modes}
        same = len({h for hs in hashes.values() for h in hs}) == 1
        base = modes.get("off", {}).get("tps_median")
        out[task] = {"modes": modes, "same_text_in_all_runs": same, "distinct_texts": len({h for hs in hashes.values() for h in hs}), "speedup_median": {m: round(modes[m]["tps_median"] / base, 2) for m in modes if base and m != "off"}}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--tasks", default=",".join(TASKS))
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    import litert_lm as L

    os.makedirs("/tmp/litert-cache", exist_ok=True)
    modes = {"off": L.SpeculativeDecodingMode.OFF, "on": L.SpeculativeDecodingMode.ON, "adaptive": L.SpeculativeDecodingMode.ADAPTIVE}
    rows: list[dict] = []
    errors: list[str] = []
    for rep in range(a.reps):
        for mode in attempt_order(rep):
            eng = L.Engine(a.model, backend=L.Backend.CPU(thread_count=a.threads), cache_dir="/tmp/litert-cache", speculative_decoding_config=L.SpeculativeDecodingConfig(mode=modes[mode])).__enter__()
            try:
                for name in a.tasks.split(","):
                    try:
                        conv = eng.create_conversation(thinking_config=L.ThinkingConfig(enable_thinking=False), sampler_config=L.SamplerConfig(temperature=0.0, seed=1)).__enter__()
                        t0, first, text = time.time(), None, ""
                        stream = getattr(conv, "send_message_stream", None) or conv.send_message_async
                        for chunk in stream(TASKS[name]):
                            first = first if first is not None else time.time() - t0
                            text += chunk if isinstance(chunk, str) else "".join(p.get("text", "") for p in chunk["content"] if isinstance(p, dict))
                        total = time.time() - t0
                        conv.__exit__(None, None, None)
                        n = len(eng.tokenize(text))
                        rows.append({"task": name, "mode": mode, "rep": rep, "tokens": n, "prompt_tokens": len(eng.tokenize(TASKS[name])), "first_s": round(first or 0, 3), "seconds": round(total, 3),
                                     "tps": round((n - 1) / max(total - (first or 0), 1e-6), 1), "sha": hashlib.sha256(text.encode("utf-8")).hexdigest()[:16], "head": text[:60]})
                    except Exception as e:  # noqa: BLE001 - one failed call is a result, never the end of the run
                        errors.append(f"{name}/{mode}/{rep}: {type(e).__name__}: {e}"[:200])
            finally:
                eng.__exit__(None, None, None)
    res = {"threads": a.threads, "reps": a.reps, "summary": summarise(rows), "errors": errors, "rows": rows}
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for task, s in res["summary"].items():
        print(task, {m: s["modes"][m]["tps_median"] for m in s["modes"]}, "gleicher Text:", s["same_text_in_all_runs"], "Beschleunigung:", s["speedup_median"])
    return 0 if rows else 1


if __name__ == "__main__":
    sys.exit(main())
