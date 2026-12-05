#!/usr/bin/env python3
"""Does the MoE structure of a trained MicroMoE earn anything? Ablations of the routing on the development set (CPU).

A busy router is not evidence of intelligence. This script takes a trained MicroMoE (the output of a Kaggle kernel, verified by tools/research_import.py) and measures
the route decision of the development set under changed routing, on the same questions, with the same weights:

  learned_topK      as trained (the reference of this table)
  learned_top1      only the best expert per token
  learned_all       every expert, weighted by the router
  random_topK       experts drawn at random per token (seeded): if this is as good as the learned router, the router has learned nothing that matters
  disable_eN        expert N removed (the router renormalises over the others): an expert nobody misses is not specialised
  dense_base        the untouched base model without any MoE (the dense reference)

Accuracy is the decision of training/train_lora.py `validation_accuracy` (summed log-probability of the intent's tokens), every `--every`-th question of the set
(deterministic). Nothing here is used to choose anything; a 3 point gap on ~80 questions is inside the noise and the result says so (Wilson interval).

    python research/moe/ablate.py --base Qwen/Qwen2.5-0.5B-Instruct --micromoe DIR --dev data/holdout_dev_c2.json --every 3 --out out --exp EXP-007 --label NAME --run 1
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
for sub in ("", "runner", "tools", "training", "research/moe"):
    sys.path.insert(0, str(ROOT / sub) if sub else str(ROOT))


def wilson(correct: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = correct / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - r) / d, (c + r) / d


def dev_rows(path: Path, every: int) -> list[dict]:
    items = json.loads(path.read_text(encoding="utf-8"))["items"]
    return [{"text": i["text"], "answer": json.dumps({"intent": i["expected_intent"]})} for i in items[::max(1, every)]]


@contextmanager
def routing(model, *, topk: int | None = None, random_seed: int | None = None, disabled: tuple[int, ...] = ()):
    """Replace the routing of every MoE layer for the duration of the block; the trained weights are not touched and the original routing comes back on exit."""
    import torch
    import torch.nn.functional as F

    import micromoe

    layers = micromoe.moe_modules(model)
    for layer in layers:
        k = topk or layer.topk
        if not 1 <= k <= layer.experts - len(disabled):
            raise ValueError(f"topk {k} is not possible with {layer.experts} experts and {len(disabled)} disabled")
        gen = torch.Generator().manual_seed(random_seed * 1000 + layer.layer) if random_seed is not None else None

        def route(flat, layer=layer, k=k, gen=gen):
            logits = layer.router(flat.float())
            if gen is not None:
                logits = torch.randn(logits.shape, generator=gen).to(logits.device)
            if disabled:
                logits = logits.clone()
                logits[:, list(disabled)] = float("-inf")
            probs = F.softmax(logits, dim=-1)
            topv, topi = probs.topk(k, dim=-1)
            return probs, topi, topv / topv.sum(-1, keepdim=True)

        layer.route = route
    try:
        yield layers
    finally:
        for layer in layers:
            layer.__dict__.pop("route", None)


def variants(experts: int, topk: int) -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = [(f"learned_top{topk}", {})]
    if topk != 1:
        out.append(("learned_top1", {"topk": 1}))
    if topk != experts:
        out.append(("learned_all", {"topk": experts}))
    out.append((f"random_top{topk}", {"random_seed": 7}))
    out += [(f"disable_e{e}", {"disabled": (e,), "topk": min(topk, experts - 1)}) for e in range(experts)]
    return out


def measure(model, tok, rows: list[dict], system: str, intents: tuple[str, ...]) -> dict:
    import train_lora as tl

    t0 = time.perf_counter()
    acc = tl.validation_accuracy(model, tok, rows, system, intents)
    correct = round(acc * len(rows))
    lo, hi = wilson(correct, len(rows))
    return {"accuracy": acc, "correct": correct, "n": len(rows), "interval_95": [round(lo, 4), round(hi, 4)], "seconds": round(time.perf_counter() - t0, 1)}


def run(base: str, micromoe_dir: Path, dev: Path, every: int, device: str = "cpu") -> dict:
    import torch

    import bench
    import reference_infer as ri

    model, tok, _state, cfg = ri.load_model(base, micromoe_dir=micromoe_dir, device=device, verify=False)  # verified by tools/research_import.py
    rows = dev_rows(dev, every)
    intents = tuple(bench.grammar_intents(bench.DEFAULT_GRAMMAR.read_text(encoding="utf-8")))
    system = bench.PROMPTS[bench.prompt_for(base)]
    results: dict[str, dict] = {}
    for name, kw in variants(cfg["experts"], cfg["topk"]):
        with routing(model, **kw):
            results[name] = {**measure(model, tok, rows, system, intents), "setting": {k: list(v) if isinstance(v, tuple) else v for k, v in kw.items()}}
        print(json.dumps({name: {k: results[name][k] for k in ("accuracy", "n", "seconds")}}), flush=True)
    del model
    dense, tok2, _, _ = ri.load_model(base, device=device)
    results["dense_base"] = {**measure(dense, tok2, rows, system, intents), "setting": {"moe": False}}
    print(json.dumps({"dense_base": {k: results["dense_base"][k] for k in ("accuracy", "n", "seconds")}}), flush=True)
    ref = results[f"learned_top{cfg['topk']}"]
    reading = []
    for name, r in results.items():
        if name == f"learned_top{cfg['topk']}":
            continue
        inside = r["interval_95"][0] <= ref["accuracy"] <= r["interval_95"][1]
        reading.append({"variant": name, "points_vs_learned": round(100 * (r["accuracy"] - ref["accuracy"]), 1), "learned_inside_its_interval": inside})
    return {"experts": cfg["experts"], "topk": cfg["topk"], "kind": cfg["kind"], "layers": cfg["layers"], "dev_questions": len(rows), "every": every,
            "torch": torch.__version__, "variants": results, "versus_learned": reading,
            "note": "a variant whose interval contains the learned value is not distinguishable from it on this many questions"}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", required=True)
    p.add_argument("--micromoe", type=Path, required=True)
    p.add_argument("--dev", type=Path, default=ROOT / "data" / "holdout_dev_c2.json")
    p.add_argument("--every", type=int, default=3)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--exp", default="EXP-007")
    p.add_argument("--label", required=True)
    p.add_argument("--run", default="0")
    p.add_argument("--task", default="")
    a = p.parse_args(argv)
    result = run(a.base, a.micromoe, a.dev, a.every)
    doc = {"experiment": a.exp, "label": a.label, "kind": "routing ablations of a trained MicroMoE on the development set (CPU runner, a subsample); not an acceptance result",
           "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "workflow_run": a.run, "task": a.task, "decision": None, "speed": None, "ablation": result}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / f"{a.exp}_{a.label}_{a.run}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
