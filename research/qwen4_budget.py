#!/usr/bin/env python3
"""Qwen4-35B-A3B: what is in the 113.6 GB, and which smaller architectures could be derived at all? Read from the safetensors HEADERS only (HTTP range requests of the first few
kilobytes of each shard): no weight is downloaded. Counts parameters per component from the real tensor shapes, then computes, by arithmetic on those numbers, the weight bytes of
derived shapes at several bit widths against the two memory budgets. It is feasibility arithmetic, not a trained or measured model: whether a pruned or distilled model keeps
its quality is an experiment (research/catalog/experiments.json VQ4-xxx), never an assumption.

    python research/qwen4_budget.py [--repo Qwen/Qwen4-35B-A3B] [--json research/reports/QWEN4_BUDGET.json]
"""

from __future__ import annotations

import argparse
import json
import math
import re
import struct
import urllib.request
from collections import Counter
from pathlib import Path

COMPONENTS = [("ngram_embedding", r"ngram_embedding"), ("ple_other", r"\.ple\."), ("vision", r"visual|vision"), ("mtp", r"\bmtp\b|\.mtp\."), ("routed_experts", r"mlp\.experts"),
              ("shared_expert", r"shared_expert"), ("router", r"mlp\.gate\b|router"), ("linear_attention", r"linear_attn"), ("full_attention", r"self_attn"),
              ("embed_tokens", r"embed_tokens"), ("lm_head", r"lm_head")]
BITS = {"bf16": 16.0, "int4": 4.25, "int3": 3.25, "int2": 2.25, "ternary": 1.585 + 0.25, "binary": 1.25}


def get(url: str, rng: str | None = None) -> bytes:
    req = urllib.request.Request(url, headers={"Range": rng} if rng else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def headers(repo: str) -> dict[str, list[int]]:
    base = f"https://huggingface.co/{repo}/resolve/main/"
    idx = json.loads(get(base + "model.safetensors.index.json"))
    shapes: dict[str, list[int]] = {}
    for shard in sorted(set(idx["weight_map"].values())):
        n = struct.unpack("<Q", get(base + shard, "bytes=0-7"))[0]
        h = json.loads(get(base + shard, f"bytes=8-{7 + n}"))
        shapes.update({k: v["shape"] for k, v in h.items() if k != "__metadata__"})
    return shapes


def classify(name: str) -> str:
    for label, pat in COMPONENTS:
        if re.search(pat, name):
            return label
    return "norms_and_rest"


def breakdown(shapes: dict[str, list[int]]) -> dict[str, int]:
    out: Counter = Counter()
    for name, shape in shapes.items():
        out[classify(name)] += math.prod(shape)
    return dict(out)


def derived(parts: dict[str, int], cfg: dict) -> list[dict]:
    """Shapes obtained by pruning, by arithmetic on the real component sizes."""
    layers, vocab = cfg["num_hidden_layers"], cfg["vocab_size"]
    options = []

    def make(name, *, layers_kept, experts_kept, vocab_kept, ngram, vision=False, mtp=False):
        lf, ef = layers_kept / layers, experts_kept / cfg["num_experts"]
        p = (parts.get("routed_experts", 0) * lf * ef + parts.get("shared_expert", 0) * lf + parts.get("router", 0) * lf * ef + parts.get("linear_attention", 0) * lf
             + parts.get("full_attention", 0) * lf + (parts.get("embed_tokens", 0) + parts.get("lm_head", 0)) * vocab_kept / vocab + parts.get("norms_and_rest", 0) * lf
             + (parts.get("ngram_embedding", 0) + parts.get("ple_other", 0)) * (1 if ngram else 0) + (parts.get("vision", 0) if vision else 0) + (parts.get("mtp", 0) if mtp else 0))
        options.append({"name": name, "layers": layers_kept, "experts": experts_kept, "vocab": vocab_kept, "ngram_embeddings": ngram, "params": int(p),
                        "weight_gb": {k: round(p * b / 8 / 1e9, 2) for k, b in BITS.items()}})

    make("Qwen4 unchanged", layers_kept=layers, experts_kept=cfg["num_experts"], vocab_kept=vocab, ngram=True, vision=True, mtp=True)
    make("without the n-gram embeddings", layers_kept=layers, experts_kept=cfg["num_experts"], vocab_kept=vocab, ngram=False, vision=True, mtp=True)
    make("text only, no n-gram, no MTP", layers_kept=layers, experts_kept=cfg["num_experts"], vocab_kept=vocab, ngram=False)
    for e in (64, 32, 16, 8):
        make(f"text only, {e} of 256 experts, 40 layers, vocabulary 48k", layers_kept=layers, experts_kept=e, vocab_kept=48_000, ngram=False)
    for e in (16, 8):
        make(f"text only, {e} experts, 20 layers, vocabulary 48k", layers_kept=20, experts_kept=e, vocab_kept=48_000, ngram=False)
    make("text only, 8 experts, 12 layers, vocabulary 32k", layers_kept=12, experts_kept=8, vocab_kept=32_000, ngram=False)
    return options


def verdicts(options: list[dict]) -> None:
    for o in options:
        o["fits"] = {"4GB class (3.4 GB weights, rest for context and runtime)": {k: v <= 3.4 for k, v in o["weight_gb"].items()},
                     "8GB class (7.0 GB weights)": {k: v <= 7.0 for k, v in o["weight_gb"].items()}}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", default="Qwen/Qwen4-35B-A3B")
    p.add_argument("--json", type=Path)
    a = p.parse_args(argv)
    cfg_all = json.loads(get(f"https://huggingface.co/{a.repo}/raw/main/config.json"))
    cfg = cfg_all.get("text_config", cfg_all)
    shapes = headers(a.repo)
    parts = breakdown(shapes)
    total = sum(parts.values())
    options = derived(parts, cfg)
    verdicts(options)
    doc = {"repo": a.repo, "tensors": len(shapes), "total_params": total, "components": {k: {"params": v, "share": round(v / total, 4), "bf16_gb": round(v * 2 / 1e9, 2)} for k, v in sorted(parts.items(), key=lambda kv: -kv[1])},
           "config": {k: cfg.get(k) for k in ("num_hidden_layers", "hidden_size", "num_experts", "num_experts_per_tok", "moe_intermediate_size", "vocab_size", "full_attention_interval", "ngram_size", "mtp_num_hidden_layers")},
           "derived_shapes": options, "note": "weight bytes of the component sizes, pruned by arithmetic; scales included in the bit widths (group 64); no quality statement"}
    print(json.dumps({k: v for k, v in doc.items() if k != "derived_shapes"}, indent=1))
    for o in options:
        print(f"{o['name']:<58} {o['params'] / 1e9:6.2f} B params   16 bit {o['weight_gb']['bf16']:6.1f} GB   4 bit {o['weight_gb']['int4']:5.1f}   2 bit {o['weight_gb']['int2']:5.1f}   ternary {o['weight_gb']['ternary']:5.2f}   binary {o['weight_gb']['binary']:5.2f} GB")
    if a.json:
        a.json.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
