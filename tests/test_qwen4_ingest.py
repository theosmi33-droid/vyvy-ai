"""tools/qwen4_ingest.py on a small synthetic shard in the Qwen4 layout (fused experts); numpy only."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import qwen4_ingest as q  # noqa: E402


def bf16(a: np.ndarray) -> bytes:
    return (a.astype(np.float32).view(np.uint32) >> 16).astype(np.uint16).tobytes()


def make_shard(path: Path, experts=8, hidden=4, inter=3, seed=0):
    r = np.random.default_rng(seed)
    gu = r.normal(size=(experts, 2 * inter, hidden)) * (4.0 ** np.arange(experts))[:, None, None]  # expert i has norm growing with i
    dn = r.normal(size=(experts, hidden, inter)) * (4.0 ** np.arange(experts))[:, None, None]
    t = {
        "model.language_model.layers.0.mlp.experts.gate_up_proj": ("BF16", list(gu.shape), bf16(gu)),
        "model.language_model.layers.0.mlp.experts.down_proj": ("BF16", list(dn.shape), bf16(dn)),
        "model.language_model.layers.0.mlp.gate.weight": ("BF16", [experts, hidden], bf16(r.normal(size=(experts, hidden)))),
        "model.language_model.layers.0.ple.key_proj.weight": ("BF16", [2, 2], bf16(np.ones((2, 2)))),
        "model.language_model.layers.0.ple.ple_embedding.ngram_embedding.shard_0.weight": ("BF16", [2, 2], bf16(np.ones((2, 2)))),
        "model.visual.blocks.0.attn.weight": ("BF16", [2, 2], bf16(np.ones((2, 2)))),
        "mtp.layers.0.weight": ("BF16", [2, 2], bf16(np.ones((2, 2)))),
        "lm_head.weight": ("BF16", [5, hidden], bf16(r.normal(size=(5, hidden)))),
    }
    q.write_safetensors(path, t)
    return gu, dn


def test_classify():
    assert q.classify("model.visual.blocks.0.attn.weight") == "drop"
    assert q.classify("mtp.layers.0.weight") == "drop"
    assert q.classify("model.language_model.layers.3.ple.ple_embedding.ngram_embedding.shard_9.weight") == "drop"
    assert q.classify("model.language_model.layers.3.mlp.experts.down_proj") == "expert"
    assert q.classify("model.language_model.layers.3.mlp.gate.weight") == "backbone"
    assert q.classify("model.language_model.layers.3.mlp.shared_expert.down_proj.weight") == "backbone"
    assert q.classify("lm_head.weight") == "backbone"


def test_shard_is_split_and_experts_sliced_byte_exact(tmp_path):
    gu, dn = make_shard(tmp_path / "s.safetensors")
    out = tmp_path / "out"
    out.mkdir()
    res = q.process_shard(tmp_path / "s.safetensors", out, "s", keep=3)
    assert res["kept_experts"] == {"0": [5, 6, 7]}  # the largest norms
    assert sorted(res["backbone"]) == ["lm_head.weight", "model.language_model.layers.0.mlp.gate.weight"]
    assert res["dropped_bytes"] == 4 * 8  # visual, mtp, ple and n-gram: four tensors of four bf16 values each
    h, base = q.read_header(out / "s.experts.safetensors")
    meta = h["model.language_model.layers.0.mlp.experts.gate_up_proj"]
    assert meta["shape"] == [3, gu.shape[1], gu.shape[2]]
    raw = np.frombuffer(q.read_raw(out / "s.experts.safetensors", base, meta), dtype=np.uint16).reshape(meta["shape"])
    assert raw.tobytes() == bf16(gu[[5, 6, 7]])  # the bytes of the original experts, unchanged


def test_stats_cosine_and_norms(tmp_path):
    make_shard(tmp_path / "s.safetensors")
    out = tmp_path / "out"
    out.mkdir()
    q.process_shard(tmp_path / "s.safetensors", out, "s", keep=2)
    z = np.load(out / "s.stats.npz")
    cos = z["L0.gate_up_proj.cos"].astype(np.float32)
    assert cos.shape == (8, 8) and np.allclose(np.diag(cos), 1, atol=1e-2) and np.allclose(cos, cos.T, atol=1e-2)
    assert np.all(np.diff(z["L0.down_proj.norms"]) > 0)  # norm grows with the expert number by construction


def test_written_file_is_valid_safetensors(tmp_path):
    q.write_safetensors(tmp_path / "x.safetensors", {"a": ("F32", [2], np.array([1, 2], np.float32).tobytes())})
    h, base = q.read_header(tmp_path / "x.safetensors")
    assert h["a"]["shape"] == [2] and base % 8 == 0
    assert np.frombuffer(q.read_raw(tmp_path / "x.safetensors", base, h["a"]), np.float32).tolist() == [1.0, 2.0]
    json.dumps(h)


def test_two_expert_tensors_in_neighbouring_shards_are_selected_together(tmp_path):
    gu, dn = make_shard(tmp_path / "full.safetensors")
    a, b = {}, {}
    h, base = q.read_header(tmp_path / "full.safetensors")
    for k, m in h.items():
        raw = bytes(q.read_raw(tmp_path / "full.safetensors", base, m))
        (a if k.endswith("gate_up_proj") else b)[k] = (m["dtype"], m["shape"], raw)
    q.write_safetensors(tmp_path / "s1.safetensors", a)
    q.write_safetensors(tmp_path / "s2.safetensors", b)
    alone = q.process_shard(tmp_path / "s1.safetensors", tmp_path, "alone", keep=3)
    assert alone["kept_experts"] == {} and alone["incomplete_layers"] == ["0"]  # one tensor alone cannot decide: nothing kept, and it says so
    both = q.process_shards([tmp_path / "s1.safetensors", tmp_path / "s2.safetensors"], tmp_path, "both", keep=3, write_backbone=False)
    assert both["kept_experts"] == {"0": [5, 6, 7]} and both["incomplete_layers"] == [] and both["backbone_bytes"] == 0
