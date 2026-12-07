"""tools/qwen4_assemble.py on synthetic ingest parts: coverage, renaming, router slicing to the kept experts, byte-exact kept tensors, provenance."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import qwen4_assemble as a  # noqa: E402
import qwen4_ingest as ing  # noqa: E402
from test_qwen4_ingest import bf16, make_shard  # noqa: E402

P = "model.language_model.layers.0."


def build(tmp_path):
    work, parts = tmp_path / "w", tmp_path / "parts"
    work.mkdir()
    parts.mkdir()
    gu, dn = make_shard(work / "s.safetensors")
    res = ing.process_shard(work / "s.safetensors", parts, "model-00001-of-00001", keep=3)
    (parts / "manifest-group0.json").write_text(json.dumps({"shards": [res]}))
    index = {n: "model-00001-of-00001.safetensors" for n in ("lm_head.weight", P + "mlp.gate.weight", P + "mlp.experts.gate_up_proj", P + "mlp.experts.down_proj",
                                                              P + "ple.key_proj.weight", "model.visual.blocks.0.attn.weight", "mtp.layers.0.weight")}
    return parts, index, gu


def test_coverage_is_complete_and_detects_a_missing_tensor(tmp_path):
    parts, index, _ = build(tmp_path)
    shards, _ = a.load_manifests(parts)
    assert a.coverage(index, shards, parts)["ok"]
    index["model.language_model.layers.0.mlp.shared_expert.up_proj.weight"] = "x"
    cov = a.coverage(index, shards, parts)
    assert not cov["ok"] and cov["backbone_missing"] == ["model.language_model.layers.0.mlp.shared_expert.up_proj.weight"]


def test_checkpoint_renames_slices_router_and_keeps_expert_bytes(tmp_path):
    parts, _, gu = build(tmp_path)
    shards, kept = a.load_manifests(parts)
    cfg = {"text_config": {"num_experts": 8, "num_experts_per_tok": 8, "ple_layer_ids": [3]}}
    out = tmp_path / "out"
    rep = a.write_checkpoint(parts, out, cfg, kept, 3, 8, no_ple=True, revision="r" * 40)
    c = json.loads((out / "config.json").read_text())["text_config"]
    assert c["num_experts"] == 3 and c["num_experts_per_tok"] == 3 and c["ple_layer_ids"] == []
    idx = json.loads((out / "model.safetensors.index.json").read_text())["weight_map"]
    assert set(idx) == {"lm_head.weight", "model.layers.0.mlp.gate.weight", "model.layers.0.mlp.experts.gate_up_proj", "model.layers.0.mlp.experts.down_proj"}
    f = out / idx["model.layers.0.mlp.gate.weight"]
    h, base = ing.read_header(f)
    assert h["model.layers.0.mlp.gate.weight"]["shape"] == [3, 4]
    g = out / idx["model.layers.0.mlp.experts.gate_up_proj"]
    h2, base2 = ing.read_header(g)
    raw = bytes(ing.read_raw(g, base2, h2["model.layers.0.mlp.experts.gate_up_proj"]))
    assert raw == bf16(gu[kept["0"]])
    prov = json.loads((out / "PROVENANCE.json").read_text())
    assert prov["provenance"]["model.layers.0.mlp.gate.weight"]["source_name"] == P + "mlp.gate.weight" and rep["tensors"] == 4 and len(prov["sha256"]) >= 1


def test_router_rows_are_the_kept_experts(tmp_path):
    parts, _, _ = build(tmp_path)
    shards, kept = a.load_manifests(parts)
    full = [(n, raw) for n, _, _, raw, _, _ in a.tensors_of(parts, kept, 3, True) if n.endswith("mlp.gate.weight")][0][1]
    h, base = ing.read_header(next(parts.glob("*.backbone.safetensors")))
    src = np.frombuffer(bytes(ing.read_raw(next(parts.glob("*.backbone.safetensors")), base, h[P + "mlp.gate.weight"])), dtype=np.uint16).reshape(8, 4)
    assert full == np.ascontiguousarray(src[kept["0"]]).tobytes()


def test_identical_duplicate_tensors_from_a_repair_part_are_taken_once(tmp_path):
    parts, _, _ = build(tmp_path)
    shards, kept = a.load_manifests(parts)
    before = [n for n, *_ in a.tensors_of(parts, kept, 3, True)]
    h, base = ing.read_header(next(parts.glob("*.experts.safetensors")))
    src = next(parts.glob("*.experts.safetensors"))
    t = {k: (m["dtype"], m["shape"], bytes(ing.read_raw(src, base, m))) for k, m in h.items()}
    ing.write_safetensors(parts / "joint-x.experts.safetensors", t)
    after = [n for n, *_ in a.tensors_of(parts, kept, 3, True)]
    assert sorted(after) == sorted(before) and len(after) == len(set(after))
