#!/usr/bin/env python3
"""Run the progressive expert quantisation with router fine-tuning (research/moe/gemq_router.py) on a trained MicroMoE: on a GPU session (Colab or Kaggle) or a CPU.

    python research/moe/gemq_run.py --base Qwen/Qwen2.5-0.5B-Instruct --micromoe DIR --device cuda --budgets 4,3,2,1.5 --tune-minutes 6 --out out --label gemq-t301

Per stage: the bits are allocated over all experts from the model of that stage, the experts are rounded from their original weights, the accuracy on the development
questions is measured, the routers are fine-tuned for `--tune-minutes` on a sample of the training sentences, and the accuracy is measured again. Fake quantisation: quality
at a bit budget, not memory or speed. A simplified GEMQ-style procedure, not a reproduction of the paper.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
for sub in ("", "runner", "tools", "training", "research/moe"):
    sys.path.insert(0, str(ROOT / sub) if sub else str(ROOT))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", required=True)
    p.add_argument("--micromoe", type=Path, required=True)
    p.add_argument("--dev", type=Path, default=ROOT / "data" / "holdout_dev_c2.json")
    p.add_argument("--every", type=int, default=2, help="every n-th development question")
    p.add_argument("--device", default="cuda")
    p.add_argument("--budgets", default="4,3,2,1.5")
    p.add_argument("--tune-minutes", type=float, default=6.0)
    p.add_argument("--tune-sentences", type=int, default=3000)
    p.add_argument("--batch", type=int, default=4)
    p.add_argument("--accum", type=int, default=4)
    p.add_argument("--lr", type=float, default=1e-3)
    p.add_argument("--aux", type=float, default=0.01)
    p.add_argument("--loss", default="selective")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--exp", default="EXP-007")
    p.add_argument("--label", required=True)
    p.add_argument("--run", default="0")
    a = p.parse_args(argv)

    import torch

    import ablate
    import bench
    import gemq_router
    import reference_infer as ri
    import train_lora as tl
    import upcycle_moe

    device = torch.device(a.device)
    model, tok, state, cfg = ri.load_model(a.base, micromoe_dir=a.micromoe, device=a.device, verify=False)
    intents = tuple(bench.grammar_intents(bench.DEFAULT_GRAMMAR.read_text(encoding="utf-8")))
    system = bench.PROMPTS[bench.prompt_for(a.base)]
    dev = ablate.dev_rows(a.dev, a.every)
    rows = tl.load_rows(sorted((ROOT / "data" / "train").glob("*.jsonl")), intents)
    train_rows, eval_rows = tl.split_rows(rows, 0.1)
    train = [tl.encode(tok, r, system) for r in train_rows[:a.tune_sentences]]
    held = [tl.encode(tok, r, system) for r in eval_rows[:300]]
    collator = tl.collate(tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id)
    fp16 = next(model.parameters()).dtype == torch.float16
    t0 = time.monotonic()

    def measure() -> dict:
        return ablate.measure(model, tok, dev, system, intents)

    def tune() -> dict:
        return gemq_router.finetune_router(model, state, train, held, collator=collator, device=device, epochs=1, batch=a.batch, accum=a.accum, lr=a.lr, aux=a.aux, seed=a.seed,
                                           loss_mode=a.loss, stop_at=time.monotonic() + a.tune_minutes * 60, scaler_on=fp16)

    def run_pass() -> None:
        with torch.no_grad():
            for r in dev[:40]:
                ids = torch.tensor([tl.encode(tok, {"text": r["text"], "answer": r["answer"]}, system)["input_ids"]], device=device)
                state.mask = torch.ones_like(ids)
                model(input_ids=ids)
        state.mask = None

    result = gemq_router.progressive(model, state, options=["int4", "int3", "int2", "ternary", "binary"], budgets=[float(x) for x in a.budgets.split(",")], measure=measure, tune=tune,
                                     run_pass=run_pass)
    for r in result["rows"]:
        print(json.dumps({k: r.get(k) for k in ("stage", "budget_bits", "average_bits_of_experts", "accuracy", "accuracy_before_router_tuning", "accuracy_after_router_tuning")}), flush=True)
    doc = {"experiment": a.exp, "label": a.label, "kind": "progressive expert quantisation with router fine-tuning on the development set (fake quantisation, simplified GEMQ-style); not an acceptance result",
           "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "workflow_run": a.run, "decision": None, "speed": None,
           "gemq_progressive": {**result, "base": a.base, "device": a.device, "dev_questions": len(dev), "tune_minutes_per_stage": a.tune_minutes, "tune_sentences": len(train),
                                "minutes": round((time.monotonic() - t0) / 60, 1), "experts": cfg["experts"], "kind": cfg["kind"]}}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / f"{a.exp}_{a.label}_{a.run}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    del upcycle_moe
    return 0


if __name__ == "__main__":
    sys.exit(main())
