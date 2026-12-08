#!/usr/bin/env python3
"""Tensor structure of a GGUF file by tensor class and quantisation type: which tensors hold how many bytes at which precision (the evidence of a recipe: what is at 8 bits, what at 3).

    python tools/gguf_tensor_table.py model.gguf [--out table.json] [--md]

Classes: token_embd, output, per_layer (Per-Layer-Embeddings and their projections), attn_q/attn_k/attn_v/attn_output, ffn_gate/ffn_up/ffn_down, moe (expert tensors), norm, other. Needs the `gguf` package
(llama.cpp/gguf-py); the classification itself is a pure function (tested without it).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict

RULES = [("per_layer", r"per_layer"), ("token_embd", r"^token_embd"), ("output", r"^output(\.|_)?(weight)?$"), ("moe", r"_exps|ffn_(up|down|gate)_shexp"), ("attn_q", r"attn_q\."), ("attn_k", r"attn_k\."), ("attn_v", r"attn_v\."),
         ("attn_output", r"attn_output"), ("ffn_gate", r"ffn_gate"), ("ffn_up", r"ffn_up"), ("ffn_down", r"ffn_down"), ("norm", r"norm")]


def classify(name: str) -> str:
    for cls, rx in RULES:
        if re.search(rx, name):
            return cls
    return "other"


def table(tensors: list[tuple[str, str, int]]) -> dict:
    """tensors = (name, type name, bytes). Pure function."""
    by: dict = defaultdict(lambda: {"tensors": 0, "bytes": 0, "types": defaultdict(int)})
    total = 0
    for name, typ, nbytes in tensors:
        c = by[classify(name)]
        c["tensors"] += 1
        c["bytes"] += nbytes
        c["types"][typ] += 1
        total += nbytes
    return {"tensor_count": len(tensors), "total_bytes": total, "by_class": {k: {"tensors": v["tensors"], "bytes": v["bytes"], "share": round(v["bytes"] / total, 4) if total else 0, "types": dict(v["types"])} for k, v in sorted(by.items(), key=lambda kv: -kv[1]["bytes"])}}


def read(path: str) -> list[tuple[str, str, int]]:
    from gguf import GGUFReader

    r = GGUFReader(path)
    return [(t.name, t.tensor_type.name, int(t.n_bytes)) for t in r.tensors]


def markdown(tab: dict) -> str:
    lines = [f"{tab['tensor_count']} Tensoren, {round(tab['total_bytes'] / 1e6)} MB", "", "| Klasse | Tensoren | MB | Anteil | Typen |", "|---|---|---|---|---|"]
    for k, v in tab["by_class"].items():
        lines.append(f"| {k} | {v['tensors']} | {round(v['bytes'] / 1e6)} | {v['share']:.1%} | {', '.join(f'{t}×{n}' for t, n in v['types'].items())} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("file")
    p.add_argument("--out")
    p.add_argument("--md", action="store_true")
    a = p.parse_args(argv)
    tab = table(read(a.file))
    if a.out:
        open(a.out, "w", encoding="utf-8").write(json.dumps(tab, ensure_ascii=False, indent=1) + "\n")
    print(markdown(tab) if a.md else json.dumps(tab, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
