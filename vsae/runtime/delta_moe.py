"""Native delta-MoE layer (path B of research/ROADMAP.md): one shared MLP and a low-rank pair per expert, quantised separately. numpy only, no torch.

A delta MicroMoE layer computes, per token x with h = silu(x Wg^T) * (x Wu^T):

    out = h Wd^T + sum over the top-k experts e of  gate_e * ((h A_e) B_e)

so the work is one shared MLP plus k products of rank r, and the stored weights are the shared matrices plus the factors A_e (inter x r) and B_e (r x hidden). The
materialised GGUF (path A) writes every expert as a full matrix; this layout keeps the experts as factors, which is where the file size stays small.

This module is the specification the native runtime is built against: an exact float32 forward (compared with the PyTorch module research/moe/micromoe.py in the cloud
self-test, `micromoe-smoke-native`), symmetric block int8 quantisation for the shared matrices and for the factors on their own scales, and the byte count of both layouts.
It is a reference for correctness and size, not a fast kernel: nothing here is a speed claim.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

BLOCK = 32


@dataclass
class DeltaLayer:
    gate: np.ndarray    # [inter, hidden]  shared
    up: np.ndarray      # [inter, hidden]  shared
    down: np.ndarray    # [hidden, inter]  shared
    router: np.ndarray  # [experts, hidden]
    a: np.ndarray       # [experts, inter, rank]
    b: np.ndarray       # [experts, rank, hidden]

    @property
    def experts(self) -> int:
        return self.router.shape[0]


def silu(x: np.ndarray) -> np.ndarray:
    return x / (1.0 + np.exp(-x))


def route(layer: DeltaLayer, x: np.ndarray, topk: int) -> tuple[np.ndarray, np.ndarray]:
    """(indices [n, topk], gates [n, topk]): softmax over the experts, the top-k probabilities renormalised."""
    logits = x.astype(np.float32) @ layer.router.T
    logits = logits - logits.max(axis=-1, keepdims=True)
    probs = np.exp(logits)
    probs /= probs.sum(axis=-1, keepdims=True)
    idx = np.argsort(-probs, axis=-1, kind="stable")[:, :topk]
    top = np.take_along_axis(probs, idx, axis=-1)
    return idx, top / top.sum(axis=-1, keepdims=True)


def forward(layer: DeltaLayer, x: np.ndarray, topk: int) -> np.ndarray:
    """x [n, hidden] -> [n, hidden]; an expert that no token chose does no work."""
    x = x.astype(np.float32)
    h = silu(x @ layer.gate.T) * (x @ layer.up.T)
    out = h @ layer.down.T
    idx, gates = route(layer, x, topk)
    for e in range(layer.experts):
        rows, slot = np.nonzero(idx == e)
        if rows.size:
            out[rows] += gates[rows, slot][:, None] * ((h[rows] @ layer.a[e]) @ layer.b[e])
    return out


def quantize(w: np.ndarray, block: int = BLOCK) -> tuple[np.ndarray, np.ndarray]:
    """Symmetric int8, one float16 scale per block of `block` values along the last axis (the last axis is padded with zeros to a multiple of the block)."""
    flat = w.astype(np.float32).reshape(-1, w.shape[-1])
    pad = (-flat.shape[1]) % block
    if pad:
        flat = np.pad(flat, ((0, 0), (0, pad)))
    blocks = flat.reshape(flat.shape[0], -1, block)
    scale = np.abs(blocks).max(axis=-1) / 127.0
    scale16 = scale.astype(np.float16)
    safe = np.where(scale16 == 0, 1.0, scale16.astype(np.float32))
    q = np.clip(np.rint(blocks / safe[..., None]), -127, 127).astype(np.int8)
    return q, scale16


def dequantize(q: np.ndarray, scale: np.ndarray, shape: tuple[int, ...]) -> np.ndarray:
    full = (q.astype(np.float32) * scale.astype(np.float32)[..., None]).reshape(q.shape[0], -1)
    return full[:, :shape[-1]].reshape(shape)


def quantized(layer: DeltaLayer, *, shared: bool = True, factors: bool = True) -> DeltaLayer:
    """The layer as the quantised file would give it back: shared matrices and/or factors through int8 and back. The router stays float32 (it is tiny)."""
    def rt(w):
        q, s = quantize(w)
        return dequantize(q, s, w.shape)

    return DeltaLayer(gate=rt(layer.gate) if shared else layer.gate, up=rt(layer.up) if shared else layer.up, down=rt(layer.down) if shared else layer.down,
                      router=layer.router, a=rt(layer.a) if factors else layer.a, b=rt(layer.b) if factors else layer.b)


def sizes(layer: DeltaLayer, *, shared_bits: float = 8.5, factor_bits: float = 8.5, materialised_bits: float = 8.5) -> dict:
    """Bytes of one layer in three layouts. 8.5 bits = int8 plus one float16 scale per 32 values. `materialised` writes every expert as full gate, up and down matrices
    (path A at the same bit width); `delta` is the shared matrices plus the factors (path B); `dense` is the one shared MLP without experts."""
    inter, hidden = layer.gate.shape
    rank, e = layer.a.shape[2], layer.experts
    shared = 3 * inter * hidden
    factors = e * rank * (inter + hidden)
    router = e * hidden * 4
    return {"dense_bytes": int(shared * shared_bits / 8), "materialised_bytes": int(e * shared * materialised_bits / 8 + router),
            "delta_bytes": int(shared * shared_bits / 8 + factors * factor_bits / 8 + router), "experts": e, "rank": rank,
            "delta_over_materialised": round((shared * shared_bits / 8 + factors * factor_bits / 8 + router) / (e * shared * materialised_bits / 8 + router), 4)}


def from_torch(mlp) -> DeltaLayer:
    """A DeltaLayer from a research/moe/micromoe.py MoEMLP of kind delta (for the parity check in the cloud self-test)."""
    d = mlp.dense
    return DeltaLayer(gate=d.gate_proj.weight.detach().float().numpy(), up=d.up_proj.weight.detach().float().numpy(), down=d.down_proj.weight.detach().float().numpy(),
                      router=mlp.router.weight.detach().float().numpy(), a=mlp.a.detach().float().numpy(), b=mlp.b.detach().float().numpy())
