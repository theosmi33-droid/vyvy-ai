#!/usr/bin/env python3
"""VRAM estimate before a training lane starts: refuse a configuration that cannot fit one T4 instead of failing after the download.

    python training/vram_check.py --base Qwen/Qwen2.5-7B-Instruct --batch 2 --kind delta --experts 4 --rank 16 --layers even --load-4bit --grad-checkpointing --out OUT

The numbers are an ESTIMATE from the model's configuration (parameter count by formula, bytes per parameter by precision, optimiser state for the trained parts,
activations per token and layer, a fixed overhead), not a measurement; the real peak is read from nvidia-smi by training/telemetry.py and written next to this file
(vram_estimate.json) so the two can be compared. Exit 0 when the estimate is under the budget, 3 when it is over (nothing is started), 2 when the configuration cannot be read.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

GB = 1024 ** 3
BUDGET_GB = 14.5          # a T4 lists about 15 GB; the CUDA context and the allocator take the rest
OVERHEAD_GB = 1.2         # CUDA context, cuBLAS workspace, fragmentation
BYTES_4BIT = 0.56         # NF4 with double quantisation: about 4.5 bits per weight
LOGIT_BYTES = 12          # bytes per (position, vocabulary entry) of the full-logits loss: 16-bit logits 2, their float32 copy 4, the float32 gradient 4, the 16-bit gradient 2 (measured 06.12.2026 on a T4: batch 8 x 997 positions x 151936 entries needed at least 12.2 GiB, the estimate without this term said 5 GB)
LOGIT_CHUNK_ROWS = 256    # the selective loss (research/moe/lean_loss.py) holds one chunk of this many labelled rows at a time
ACT_BYTES_PER_TOKEN_HIDDEN_LAYER = 80  # activations stored per token, hidden unit and layer for the backward pass. 34 (16-bit tensors only) was too low: measured 06.12.2026, T-301 on a T4 (batch 8 x 997, 0.5B, delta experts every second layer): the first step peaked near 13.9 GiB, about 78 here


def model_params(cfg: dict) -> dict:
    """Parameter counts of a Qwen2-layout decoder by formula: embeddings, attention, MLP, norms."""
    h, i, layers, heads = cfg["hidden_size"], cfg["intermediate_size"], cfg["num_hidden_layers"], cfg["num_attention_heads"]
    kv = cfg.get("num_key_value_heads", heads)
    head_dim = h // heads
    attn = h * h * 2 + 2 * h * kv * head_dim + (h + 2 * kv * head_dim)  # q, o, k, v and the q/k/v biases
    mlp = 3 * h * i
    embed = cfg["vocab_size"] * h
    return {"embedding": embed * (1 if cfg.get("tie_word_embeddings") else 2), "linear": layers * (attn + mlp), "norm": layers * 2 * h + h, "mlp_per_layer": mlp}


def moe_trainable(cfg: dict, *, kind: str, experts: int, rank: int, layers: int) -> int:
    h, i = cfg["hidden_size"], cfg["intermediate_size"]
    per = experts * 3 * h * i if kind == "full" else experts * rank * (i + h)
    return layers * (per + experts * h)


def accounting(cfg: dict, *, kind: str, experts: int, topk: int, rank: int, moe_layers: int) -> dict:
    """What the parameter counts mean, by formula (not from the stored tensors: a 4-bit tensor stores two weights per element). Trainable is not active: the dense base of a
    delta MicroMoE is computed in full for every token, so its active parameters are never below the dense base."""
    n = model_params(cfg)
    base = n["embedding"] + n["linear"] + n["norm"]
    h, i, mlp = cfg["hidden_size"], cfg["intermediate_size"], n["mlp_per_layer"]
    router = moe_layers * experts * h
    if kind == "delta":
        factor = rank * (i + h)
        stored, active, trainable = base + moe_layers * experts * factor + router, base + moe_layers * topk * factor + router, moe_layers * experts * factor + router
        arch = "A: dense base with routed low-rank experts (the dense base is computed in full for every token)"
    else:
        stored, active, trainable = base + moe_layers * (experts - 1) * mlp + router, base + moe_layers * (topk - 1) * mlp + router, moe_layers * experts * mlp + router
        arch = "B: sparse upcycling of the feed-forward layers (experts are copies of the dense MLP; attention and embeddings stay dense)"
    return {"architecture_class": arch, "dense_base_parameters": base, "stored_parameters": stored, "trainable_parameters": trainable, "active_parameters_per_token": active,
            "active_over_dense_base": round(active / base, 3), "note": "by formula from the model configuration; operator counts and bandwidth need a runtime measurement"}


def estimate(cfg: dict, *, batch: int, seq: int, kind: str, experts: int, rank: int, moe_layers: int, load_4bit: bool, grad_ckpt: bool, loss: str = "full") -> dict:
    n = model_params(cfg)
    base = n["embedding"] * 2 + n["norm"] * 2 + n["linear"] * (BYTES_4BIT if load_4bit else 2)
    trainable = moe_trainable(cfg, kind=kind, experts=experts, rank=rank, layers=moe_layers)
    state = trainable * 16  # fp32 weight 4 + gradient 4 + AdamW 8
    if kind == "full":
        state += moe_layers * n["mlp_per_layer"] * 0  # the copies are already counted in `trainable`; the dense MLPs they were copied from stay
    tokens = batch * seq
    per_layer = tokens * cfg["hidden_size"] * ACT_BYTES_PER_TOKEN_HIDDEN_LAYER
    layers = cfg["num_hidden_layers"]
    acts = per_layer * (1.0 + layers * 0.06) if grad_ckpt else per_layer * layers
    # the output head: logits of every position for the reference loss ("full"), one chunk of labelled rows for the selective loss
    logit_rows = batch * seq if loss == "full" else LOGIT_CHUNK_ROWS
    logits = logit_rows * cfg["vocab_size"] * LOGIT_BYTES
    total = base + state + acts + logits + OVERHEAD_GB * GB
    return {"weights_gb": round(base / GB, 2), "logits_gb": round(logits / GB, 2), "loss": loss, "trained_parameters": trainable, "optimiser_state_gb": round(state / GB, 2), "activations_gb": round(acts / GB, 2),
            "overhead_gb": OVERHEAD_GB, "total_gb": round(total / GB, 2), "budget_gb": BUDGET_GB, "fits": total / GB <= BUDGET_GB, "estimate_only": True,
            "total_parameters": n["embedding"] + n["linear"] + n["norm"]}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", required=True)
    p.add_argument("--batch", type=int, default=8)
    p.add_argument("--seq", type=int, default=1024, help="positions per sentence; the prompt of the product route alone is about 1000 tokens")
    p.add_argument("--loss", choices=("full", "selective"), default="full", help="the loss the trainer will use (upcycle_moe.py --loss)")
    p.add_argument("--kind", default="delta")
    p.add_argument("--experts", type=int, default=4)
    p.add_argument("--rank", type=int, default=16)
    p.add_argument("--layers", default="even")
    p.add_argument("--load-4bit", action="store_true")
    p.add_argument("--grad-checkpointing", action="store_true")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--revision", default="")
    a = p.parse_args(argv)
    try:
        from transformers import AutoConfig

        cfg = AutoConfig.from_pretrained(a.base, revision=a.revision or None).to_dict()
    except Exception as exc:  # noqa: BLE001
        print(f"configuration of {a.base} not readable: {type(exc).__name__}: {str(exc)[:200]}", file=sys.stderr)
        return 2
    total = cfg["num_hidden_layers"]
    chosen = {"all": total, "even": (total + 1) // 2, "odd": total // 2}.get(a.layers)
    if chosen is None:
        chosen = int(a.layers.split(":")[1]) if ":" in a.layers else len(a.layers.split(","))
    est = estimate(cfg, batch=a.batch, seq=a.seq, kind=a.kind, experts=a.experts, rank=a.rank, moe_layers=chosen, load_4bit=a.load_4bit, grad_ckpt=a.grad_checkpointing, loss=a.loss)
    est.update(base=a.base, batch=a.batch, seq=a.seq, load_4bit=a.load_4bit, grad_checkpointing=a.grad_checkpointing, moe_layers=chosen)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "vram_estimate.json").write_text(json.dumps(est, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(est))
    if not est["fits"]:
        print(f"estimate {est['total_gb']} GB is over the budget of {BUDGET_GB} GB: this lane does not start", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
