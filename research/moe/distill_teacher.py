#!/usr/bin/env python3
"""Score training sentences with a larger teacher model for decision-level distillation (EXP-012, stage 1, needs a GPU).

The teacher is the unchanged base model (no adapter) with the benchmark's prompt; for each selected sentence it stores the
score of every intent (summed log-probability after '{"intent": '). The sentences are a stratified, reproducible sample of the
training split (never the validation split, never a holdout). The report counts where the teacher's decision differs from the
label: a teacher error or a wrong label, the figure cannot tell which, and it is not called an error rate.

    python research/moe/distill_teacher.py --base Qwen/Qwen2.5-7B-Instruct --per-intent 40 --out out
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "runner"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "training"))
sys.path.insert(0, str(Path(__file__).resolve().parent))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", default="Qwen/Qwen2.5-7B-Instruct")
    p.add_argument("--per-intent", type=int, default=40)
    p.add_argument("--eval-share", type=float, default=0.1, help="the student's validation share; those sentences are never scored")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--train", type=Path, nargs="*")
    p.add_argument("--out", type=Path, default=Path("out"))
    p.add_argument("--stop-after", type=float, default=0, help="minutes; the scores so far are written and the run ends")
    a = p.parse_args(argv)
    stop_at = time.monotonic() + a.stop_after * 60 if a.stop_after > 0 else None

    import torch
    import bench
    import check_holdout_leak
    import distill
    import relabel_v2
    import train_lora as tl
    import upcycle_moe
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    paths = a.train or sorted((ROOT / "data" / "train").glob("*.jsonl"))
    if not paths:
        raise SystemExit("No training data (data/train/*.jsonl).")
    if check_holdout_leak.main(["--train", *map(str, paths)]) != 0:
        raise SystemExit("Holdout lock failed; not scoring.")
    intents = bench.grammar_intents(bench.DEFAULT_GRAMMAR.read_text(encoding="utf-8"))
    rows = tl.load_rows(paths, intents)
    train_rows, _ = tl.split_rows(rows, a.eval_share)
    chosen = distill.select_rows(train_rows, a.per_intent, a.seed)
    system = bench.PROMPTS[bench.prompt_for(a.base)]
    revision = upcycle_moe.pinned_revision(a.base)
    print(f"Teacher: {a.base}@{revision[:7]} · {len(chosen)} sentences of {len(train_rows)}", flush=True)
    tok = AutoTokenizer.from_pretrained(a.base, revision=revision)
    if "7b" in a.base.lower():
        model = AutoModelForCausalLM.from_pretrained(a.base, revision=revision, device_map={"": 0}, dtype=torch.float16,
                                                     quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                                                            bnb_4bit_compute_dtype=torch.float16, bnb_4bit_use_double_quant=True))
    else:
        model = AutoModelForCausalLM.from_pretrained(a.base, revision=revision, device_map={"": 0}, dtype=torch.float16)
    model.eval()
    device = next(model.parameters()).device
    items, stopped = [], False
    with torch.no_grad():
        for n, r in enumerate(chosen, 1):
            cb = distill.build_candidates(tok, system, r["text"], intents)
            scores = distill.candidate_scores(model, cb, device).cpu().tolist()
            items.append({"key": distill.sentence_key(r["text"]), "label": json.loads(r["answer"])["intent"], "scores": [round(s, 4) for s in scores]})
            if n % 50 == 0:
                print(f"{n}/{len(chosen)}", flush=True)
            if stop_at is not None and time.monotonic() >= stop_at:
                stopped = True
                break
    doc = {"teacher": a.base, "teacher_revision": revision, "prompt": bench.prompt_for(a.base), "intents": list(intents), "seed": a.seed,
           "per_intent": a.per_intent, "eval_share": a.eval_share, "stopped_at_time": stopped,
           "training_git_commit": os.environ.get("VYVY_COMMIT"),
           "train_files": {x.name: hashlib.sha256(x.read_bytes()).hexdigest() for x in [*paths, *([relabel_v2.OUT] if relabel_v2.OUT.exists() else [])]},
           "agreement": distill.agreement_report(items, intents), "items": items}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "teacher_scores.json").write_text(json.dumps(doc) + "\n", encoding="utf-8")
    print(json.dumps({"teacher": a.base, "n": len(items), "agreement": doc["agreement"]["agreement"]}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
