#!/usr/bin/env python3
"""Fine-tune a small base model (LFM2.5-350M) on the router data (tools/router_train/generate.py): instruction, catalog and request in, the compact line out. Supervised, loss on the answer only. Runs on a free
GPU (Kaggle T4, fp16) or on a CPU for a smoke test. The data is generated here from fixed seeds, so the run needs no upload; the base model is a pinned Hugging Face revision; the result is a merged Hugging Face
checkpoint plus `run.json` (commits, revisions, data hashes, losses). Nothing of the acceptance suites is used (generate.py excludes every request of them).

    python tools/router_train/train.py --base LiquidAI/LFM2.5-350M --revision <40 hex> --out out --train-n 12000 --epochs 3
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.router_train import generate  # noqa: E402


def build_datasets(train_n: int, val_n: int, seed: int, external: str | None = None) -> tuple[list[dict], list[dict], dict]:
    """Records {"prompt": [system, user], "completion": [assistant]} for train and validation and the hashes of the data files."""
    ex = generate.acceptance_utterances()
    out, hashes = {}, {}
    for split, n in (("train", train_n), ("val", val_n)):
        rows = generate.generate(split, n, seed, ex)
        if external and split == "train":  # an external mix (research/data, with license and source per row) is added to the TRAIN rows only; validation stays generated and independent
            rows = rows + generate.external_samples(external, seed, ex)
        blob = "\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True) for r in rows)
        hashes[split] = {"samples": len(rows), "sha256": hashlib.sha256(blob.encode("utf-8")).hexdigest()}
        out[split] = [{"prompt": generate.messages(r)[:2], "completion": generate.messages(r)[2:]} for r in rows]
    return out["train"], out["val"], hashes


def optimizer_class_of(opt) -> str | None:
    """Class name of the optimizer that ran. Accelerate wraps it (`AcceleratedOptimizer`, measured in the cloud preflight 48820139019: the wrapper's name says nothing), so the wrapped one is named."""
    if opt is None:
        return None
    inner = getattr(opt, "optimizer", None)
    return type(inner if inner is not None else opt).__name__


def warmup_kwargs(config_fields: set[str], ratio: float = 0.05) -> dict:
    """The warm-up of the learning rate as a RATIO of the steps. Older Transformers versions call it `warmup_ratio`; Transformers 5 (TRL 1.x) removed it and takes a float below 1 in `warmup_steps` as the ratio
    (found by the cloud preflight 48789648086: `SFTConfig.__init__() got an unexpected keyword argument 'warmup_ratio'`)."""
    return {"warmup_ratio": ratio} if "warmup_ratio" in config_fields else {"warmup_steps": ratio}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="LiquidAI/LFM2.5-350M")
    ap.add_argument("--revision", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--train-n", type=int, default=12000)
    ap.add_argument("--val-n", type=int, default=800)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--epochs", type=float, default=3.0)
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--max-length", type=int, default=640)
    ap.add_argument("--optim", default="adamw_torch", choices=["adamw_torch", "adafactor"], help="adafactor keeps no second moment per weight: the memory of a 0.6B model fits a 16 GB GPU")
    ap.add_argument("--precision", default="fp16", choices=["fp16", "fp32"], help="fp16 = mixed precision on the GPU (T4 has no bf16); fp32 = no autocast, for models whose activations overflow in fp16 (Granite: NaN from the first steps, TR-002 12.12.2026)")
    ap.add_argument("--external", help="jsonl of an external training mix (research/data/…), added to the train rows")
    ap.add_argument("--dry-run", action="store_true", help="only build the data and print its size (no model, no GPU)")
    a = ap.parse_args(argv)
    train, val, hashes = build_datasets(a.train_n, a.val_n, a.seed, a.external)
    print(json.dumps({"data": hashes}, ensure_ascii=False), flush=True)
    if a.dry_run:
        return 0
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")  # several GPUs in one process make the Trainer use nn.DataParallel, which SFTTrainer of TRL 1.x refuses
    import torch  # noqa: E402
    from datasets import Dataset  # noqa: E402
    from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402
    from trl import SFTConfig, SFTTrainer  # noqa: E402

    a.out.mkdir(parents=True, exist_ok=True)
    tok = AutoTokenizer.from_pretrained(a.base, revision=a.revision)
    model = AutoModelForCausalLM.from_pretrained(a.base, revision=a.revision, torch_dtype=torch.float32)
    gpu = torch.cuda.is_available()
    cfg = SFTConfig(output_dir=str(a.out / "ckpt"), num_train_epochs=a.epochs, learning_rate=a.lr, per_device_train_batch_size=a.batch // 2 if gpu else 2, gradient_accumulation_steps=2 if gpu else 8, lr_scheduler_type="cosine", optim=a.optim,
                    **warmup_kwargs({f.name for f in dataclasses.fields(SFTConfig)}), logging_steps=20, eval_strategy="epoch", save_strategy="no", fp16=gpu and a.precision == "fp16", bf16=False, max_length=a.max_length, report_to=[], seed=a.seed, completion_only_loss=True, packing=False)
    t0 = time.time()
    trainer = SFTTrainer(model=model, args=cfg, train_dataset=Dataset.from_list(train), eval_dataset=Dataset.from_list(val), processing_class=tok)
    trainer.train()
    final = {k: v for k, v in trainer.evaluate().items() if k.startswith("eval_")}
    optimizer_class = optimizer_class_of(getattr(trainer, "optimizer", None))  # the optimizer that REALLY ran, not the name that was asked for
    trainer.model.save_pretrained(a.out / "router", safe_serialization=True)
    tok.save_pretrained(a.out / "router")
    log = [e for e in trainer.state.log_history if "loss" in e or "eval_loss" in e]
    (a.out / "run.json").write_text(json.dumps({"base": a.base, "revision": a.revision, "seed": a.seed, "epochs": a.epochs, "lr": a.lr, "gpu": torch.cuda.get_device_name(0) if gpu else None, "data": hashes,
                                                "train_seconds": round(time.time() - t0), "optimizer_asked": a.optim, "optimizer_class": optimizer_class, "final_eval": final, "log": log}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"final_eval": final, "optimizer_asked": a.optim, "optimizer_class": optimizer_class, "seconds": round(time.time() - t0)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
