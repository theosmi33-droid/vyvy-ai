#!/usr/bin/env python3
"""Do the cache strategies of the Vyvy backend give the scores of a full recomputation? (cloud CPU task, EXP-014)

One model file, a few synthetic office questions (written for this check, not from any benchmark), eight intent names as the choices. The
reference is `reprocess` (the memory is emptied and the whole prompt evaluated again for every choice). `partial` (drop the tail), `snapshot`
(save the state after the shared prefix, restore it per choice) and `auto` are compared with it: largest absolute difference of the summed
log-probabilities, whether the best choice is the same, passes, seconds. The tolerance is set before the run: 1e-3 absolute on a summed
log-probability. What the runtime answers when asked to drop a tail (`probe_partial_removal`) is reported as it is.

    python research/cache_parity.py --model m.gguf --label NAME --out out --exp EXP-014 --run 1
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runner"))

import bench  # noqa: E402
from vsae.runtime.llama_cpp_backend import LlamaCppPythonBackend  # noqa: E402

TOLERANCE = 1e-3
QUESTIONS = ["Was steht bei mir heute an?", "Such die Mails von Frau Berger zum Mietvertrag", "Hak die Aufgabe Zählerstand ablesen ab", "Starte die Zeiterfassung fürs Projekt Hallenbau"]
CHOICES = ["appointments_today", "emails_search", "complete_task", "start_timer", "tasks_open", "create_goal", "help_lookup", "unknown"]


def prompt_for(question: str) -> str:
    return bench.PROMPTS["compact"] + f'\nQuestion: "{question}"\nAnswer: {{"intent": "'


def run_strategy(path: Path, strategy: str, threads: int, ctx: int) -> dict:
    backend = LlamaCppPythonBackend(cache=strategy)
    backend.load(str(path), n_ctx=ctx, threads=threads)
    probe = backend.probe_partial_removal()
    started = time.perf_counter()
    scores = [backend.score_choices(prompt_for(q), CHOICES) for q in QUESTIONS]
    return {"strategy": strategy, "report": backend.cache_report(), "probe_partial_removal": probe, "seconds": round(time.perf_counter() - started, 2), "scores": scores}


def compare(reference: dict, other: dict) -> dict:
    worst = max(abs(a - b) for ra, rb in zip(reference["scores"], other["scores"]) for a, b in zip(ra, rb))
    same_best = all(max(range(len(ra)), key=ra.__getitem__) == max(range(len(rb)), key=rb.__getitem__) for ra, rb in zip(reference["scores"], other["scores"]))
    return {"max_abs_diff": round(worst, 8), "same_best_choice": same_best, "within_tolerance": worst < TOLERANCE and same_best}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--exp", default="EXP-014")
    p.add_argument("--run", default="0")
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--ctx", type=int, default=2048)
    a = p.parse_args(argv)
    try:
        from importlib.metadata import version

        runtime = version("llama-cpp-python")
    except Exception:  # noqa: BLE001
        runtime = None
    runs: dict[str, dict] = {}
    for strategy in ("reprocess", "auto", "partial", "snapshot"):
        print(f"[{strategy}] start", flush=True)
        try:
            runs[strategy] = run_strategy(a.model, strategy, a.threads, a.ctx)
        except Exception as exc:  # noqa: BLE001  (a strategy that breaks is a result)
            runs[strategy] = {"strategy": strategy, "error": f"{type(exc).__name__}: {str(exc)[:300]}"}
        print(json.dumps({k: v for k, v in runs[strategy].items() if k != "scores"}), flush=True)
    ref = runs.get("reprocess", {})
    verdict = {name: (compare(ref, r) if "scores" in r and "scores" in ref else {"error": r.get("error", "no reference")}) for name, r in runs.items() if name != "reprocess"}
    doc = {"experiment": a.exp, "label": a.label, "kind": "cache strategies of the Vyvy backend against a full recomputation (cloud runner); no language measurement",
           "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "workflow_run": a.run, "decision": None, "speed": None,
           "llama_cpp_python": runtime, "model_file": a.model.name, "tolerance_abs": TOLERANCE, "questions": len(QUESTIONS), "choices": len(CHOICES),
           "strategies": {k: {kk: vv for kk, vv in v.items() if kk != "scores"} for k, v in runs.items()}, "against_reference": verdict,
           "all_within_tolerance": all(v.get("within_tolerance") for v in verdict.values())}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / f"{a.exp}_{a.label}_{a.run}.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print("ALL WITHIN TOLERANCE" if doc["all_within_tolerance"] else "DIFFERENCES FOUND (see the result file)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
