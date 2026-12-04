"""The arithmetic facts the GGUF export relies on, checked without torch or llama.cpp; the real comparison runs in the cloud (T-311, T-312)."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_row_permutation_keeps_attention_scores_between_the_two_rope_layouts():
    np = pytest.importorskip("numpy")
    d, pos_q, pos_k, theta = 8, 5, 2, 10000.0
    rng = np.random.default_rng(0)
    q, k = rng.normal(size=d), rng.normal(size=d)
    inv = theta ** (-np.arange(d // 2) * 2.0 / d)

    def neox(x, pos):  # pairs (i, i + d/2)
        a, b = x[: d // 2], x[d // 2:]
        c, s = np.cos(pos * inv), np.sin(pos * inv)
        return np.concatenate([a * c - b * s, a * s + b * c])

    def interleaved(x, pos):  # pairs (2i, 2i + 1)
        a, b = x[0::2], x[1::2]
        c, s = np.cos(pos * inv), np.sin(pos * inv)
        out = np.empty_like(x)
        out[0::2], out[1::2] = a * c - b * s, a * s + b * c
        return out

    sys.path.insert(0, str(ROOT / "research" / "moe"))
    text = (ROOT / "research" / "moe" / "export_gguf.py").read_text(encoding="utf-8")
    assert "swapaxes(1, 2)" in text
    # the same function as export_gguf.permute (importing the module needs torch, so it is restated from the file's own definition)
    def permute(w, n_head):
        return w.reshape(n_head, 2, w.shape[0] // n_head // 2, *w.shape[1:]).swapaxes(1, 2).reshape(w.shape)

    want = float(neox(q, pos_q) @ neox(k, pos_k))
    got = float(interleaved(permute(q, 1), pos_q) @ interleaved(permute(k, 1), pos_k))
    assert got == pytest.approx(want, abs=1e-9)
    assert float(interleaved(q, pos_q) @ interleaved(k, pos_k)) != pytest.approx(want, abs=1e-6)  # without the permutation the scores differ


def test_delta_expert_materialises_into_an_ordinary_expert():
    np = pytest.importorskip("numpy")
    rng = np.random.default_rng(1)
    hidden, inter, rank = 6, 10, 3
    down = rng.normal(size=(hidden, inter))
    a, b = rng.normal(size=(inter, rank)), rng.normal(size=(rank, hidden))
    h = rng.normal(size=inter)
    delta_form = down @ h + (h @ a) @ b
    materialised = (down + (a @ b).T) @ h
    assert np.allclose(delta_form, materialised)


def test_parity_task_is_queued_for_both_runtime_tracks_and_the_worker_knows_it():
    wf = (ROOT / ".github" / "workflows" / "research-worker.yml").read_text(encoding="utf-8")
    q = {t["id"]: t for t in json.loads((ROOT / "research" / "queue.json").read_text(encoding="utf-8"))["tasks"]}
    assert "micromoe-gguf-parity" in wf and "research/moe/gguf_parity.py" in wf
    assert q["T-311-micromoe-gguf-parity-pinned"]["params"]["runtime"] == "pinned"
    assert q["T-312-micromoe-gguf-parity-next"]["params"]["runtime"] == "next"
