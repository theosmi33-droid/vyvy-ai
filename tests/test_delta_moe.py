"""Native delta-MoE reference: equal to a plain per-token loop, int8 close to float, and the delta layout is much smaller than materialised experts."""

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vsae.runtime import delta_moe as dm  # noqa: E402


def layer(seed=0, hidden=64, inter=128, experts=4, rank=8):
    g = np.random.default_rng(seed)
    return dm.DeltaLayer(gate=g.normal(size=(inter, hidden)).astype(np.float32) * 0.1, up=g.normal(size=(inter, hidden)).astype(np.float32) * 0.1,
                         down=g.normal(size=(hidden, inter)).astype(np.float32) * 0.1, router=g.normal(size=(experts, hidden)).astype(np.float32) * 0.5,
                         a=g.normal(size=(experts, inter, rank)).astype(np.float32) * 0.1, b=g.normal(size=(experts, rank, hidden)).astype(np.float32) * 0.1)


def plain_loop(L, x, topk):
    out = np.zeros_like(x)
    for t in range(x.shape[0]):
        v = x[t]
        h = (v @ L.gate.T)
        h = h / (1 + np.exp(-h)) * (v @ L.up.T)
        logits = L.router @ v
        p = np.exp(logits - logits.max())
        p /= p.sum()
        best = sorted(range(L.experts), key=lambda e: -p[e])[:topk]
        z = sum(p[e] for e in best)
        y = L.down @ h
        for e in best:
            y = y + (p[e] / z) * (L.b[e].T @ (L.a[e].T @ h))
        out[t] = y
    return out


def test_the_vectorised_forward_equals_a_plain_per_token_loop_for_every_topk():
    L, x = layer(1), np.random.default_rng(2).normal(size=(17, 64)).astype(np.float32)
    for k in (1, 2, 4):
        assert np.allclose(dm.forward(L, x, k), plain_loop(L, x, k), atol=1e-5)


def test_the_experts_matter_and_topk_changes_the_output():
    L, x = layer(3), np.random.default_rng(4).normal(size=(9, 64)).astype(np.float32)
    assert not np.allclose(dm.forward(L, x, 1), dm.forward(L, x, 2), atol=1e-4)
    no_experts = dm.DeltaLayer(L.gate, L.up, L.down, L.router, np.zeros_like(L.a), L.b)
    assert not np.allclose(dm.forward(L, x, 2), dm.forward(no_experts, x, 2), atol=1e-4)


def test_int8_blocks_round_trip_close_and_pad_a_row_that_is_not_a_multiple_of_the_block():
    w = np.random.default_rng(5).normal(size=(6, 70)).astype(np.float32)
    q, s = dm.quantize(w)
    back = dm.dequantize(q, s, w.shape)
    assert back.shape == w.shape and np.abs(back - w).max() < 0.03 * np.abs(w).max() + 1e-3
    assert dm.dequantize(*dm.quantize(np.zeros((2, 32), dtype=np.float32)), (2, 32)).max() == 0


def test_a_quantised_layer_stays_close_to_the_float_layer():
    L, x = layer(6), np.random.default_rng(7).normal(size=(12, 64)).astype(np.float32)
    ref = dm.forward(L, x, 2)
    for kw in ({"shared": True, "factors": False}, {"shared": False, "factors": True}, {"shared": True, "factors": True}):
        got = dm.forward(dm.quantized(L, **kw), x, 2)
        assert np.abs(got - ref).max() < 0.05 * np.abs(ref).max() + 1e-3, kw


def test_the_delta_layout_is_far_smaller_than_materialised_experts_at_the_pilot_shape():
    pilot = dm.DeltaLayer(gate=np.zeros((4864, 896), np.float32), up=np.zeros((4864, 896), np.float32), down=np.zeros((896, 4864), np.float32),
                          router=np.zeros((4, 896), np.float32), a=np.zeros((4, 4864, 16), np.float32), b=np.zeros((4, 16, 896), np.float32))
    s = dm.sizes(pilot)
    assert s["materialised_bytes"] > 3.9 * s["dense_bytes"] and s["delta_bytes"] < 1.2 * s["dense_bytes"] and s["delta_over_materialised"] < 0.3
