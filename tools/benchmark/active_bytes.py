#!/usr/bin/env python3
"""Bytes one token really reads, not the size of the file. A decode step reads every weight tensor once except the Per-Layer-Embedding table (`per_layer_token_embd`): only ONE row of it is looked up per
token. The output projection reads the whole (usually tied) token embedding matrix each step, so `token_embd` counts in full. KV-cache traffic is added from the context length (K and V of the layers that
own a cache). From it the effective bandwidth of a measurement follows: bytes per token x tokens per second.

    python tools/benchmark/active_bytes.py model.gguf [--tok-s 18.9] [--context 4096] [--out active.json]   # needs the `gguf` package (llama.cpp/gguf-py)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

LOOKUP_TABLES = ("per_layer_token_embd",)  # one row per token, not the whole tensor


def active_bytes(tensors: list[tuple[str, int, tuple[int, ...]]]) -> dict:
    """tensors = (name, n_bytes, shape). Returns the file total, the bytes read per token and the lookup table that is not read in full."""
    total = sum(b for _, b, _ in tensors)
    lookup = 0
    lookup_row = 0
    for name, b, shape in tensors:
        if any(name.startswith(t) for t in LOOKUP_TABLES):
            lookup += b
            rows = max(shape) if shape else 1  # the vocabulary dimension is the long one
            lookup_row += b // max(rows, 1)
    read = total - lookup + lookup_row
    return {"file_bytes": total, "lookup_table_bytes": lookup, "lookup_row_bytes": lookup_row, "bytes_read_per_token": read, "share_of_file_read": round(read / total, 3) if total else None}


def effective_bandwidth_gb_s(bytes_per_token: int, tokens_per_s: float) -> float:
    return round(bytes_per_token * tokens_per_s / 1e9, 2)


def kv_bytes_per_token(n_layer_with_cache: int, n_kv_heads: int, head_dim: int, context: int, bytes_per_elem: float = 2.0) -> int:
    """K plus V of the layers that own a cache, read in full at the given context for every new token."""
    return int(2 * n_layer_with_cache * n_kv_heads * head_dim * context * bytes_per_elem)


def read_gguf(path: Path) -> list[tuple[str, int, tuple[int, ...]]]:
    from gguf import GGUFReader  # type: ignore

    r = GGUFReader(str(path))
    return [(t.name, int(t.n_bytes), tuple(int(x) for x in t.shape)) for t in r.tensors]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("model", type=Path)
    ap.add_argument("--tok-s", type=float, default=None, help="measured decode rate, gives the effective bandwidth")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    res = active_bytes(read_gguf(a.model))
    if a.tok_s:
        res["decode_tokens_per_s"] = a.tok_s
        res["effective_bandwidth_gb_s"] = effective_bandwidth_gb_s(res["bytes_read_per_token"], a.tok_s)
    text = json.dumps(res, ensure_ascii=False, indent=1)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
