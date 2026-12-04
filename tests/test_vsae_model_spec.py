"""Vyvy Model Specification: build and verify on hand-made safetensors files (no torch); every broken rule has its test."""

import json
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vsae.model import spec as ms  # noqa: E402

REV = "7ae557604adf67be50417f59c2c2f167def9a775"
BASE_CFG = {"hidden_size": 8, "intermediate_size": 16, "num_hidden_layers": 4, "num_attention_heads": 2, "num_key_value_heads": 1,
            "vocab_size": 50, "max_position_embeddings": 128, "model_type": "qwen2"}


def write_safetensors(path: Path, tensors: dict[str, tuple[str, list[int]]]) -> None:
    header, offset = {}, 0
    for name, (dtype, shape) in tensors.items():
        n = 4
        for d in shape:
            n *= d
        header[name] = {"dtype": dtype, "shape": shape, "data_offsets": [offset, offset + n]}
        offset += n
    raw = json.dumps(header).encode()
    path.write_bytes(struct.pack("<Q", len(raw)) + raw + b"\0" * offset)


def make_artifact(tmp: Path, kind: str = "delta", experts: int = 4, rank: int = 2) -> Path:
    cfg = {"format": "vyvy-micromoe-1", "layers": [0, 2], "experts": experts, "topk": 2, "kind": kind, "rank": rank, "total_layers": 4}
    (tmp / ms.CONFIG_FILE).write_text(json.dumps(cfg), encoding="utf-8")
    write_safetensors(tmp / ms.WEIGHTS_FILE, ms.expected_tensors(cfg, 8, 16))
    return tmp


def build(tmp: Path, **kw):
    args = {"base_config": BASE_CFG, "base_repo": "Qwen/Qwen2.5-0.5B-Instruct", "base_revision": REV, "base_license": "Apache-2.0",
            "license_id": "Apache-2.0", "version": "0.1.0"}
    args.update(kw)
    return ms.build(tmp, **args)


@pytest.mark.parametrize("kind", ["delta", "full"])
def test_build_then_verify(tmp_path, kind):
    make_artifact(tmp_path, kind)
    spec = build(tmp_path)
    (tmp_path / ms.SPEC_FILE).write_text(json.dumps(spec), encoding="utf-8")
    report = ms.verify(tmp_path)
    assert report["ok"] and report["expert_kind"] == kind and report["top_k"] == 2
    assert spec["architecture"]["delta_rank"] == (2 if kind == "delta" else None)
    assert spec["quantization"] is None and spec["tokenizer"]["revision"] == REV


def test_a_floating_revision_or_missing_licence_is_refused(tmp_path):
    make_artifact(tmp_path)
    with pytest.raises(ms.SpecError, match="commit hash"):
        build(tmp_path, base_revision="main")
    with pytest.raises(ms.SpecError, match="licence"):
        build(tmp_path, license_id="")


def test_pickle_files_are_never_accepted(tmp_path):
    make_artifact(tmp_path)
    (tmp_path / "adapter.bin").write_bytes(b"\x80\x04")
    with pytest.raises(ms.SpecError, match="safetensors only"):
        build(tmp_path)


def written(tmp_path):
    make_artifact(tmp_path)
    (tmp_path / ms.SPEC_FILE).write_text(json.dumps(build(tmp_path)), encoding="utf-8")
    return tmp_path


def test_changed_weights_fail_the_checksum(tmp_path):
    written(tmp_path)
    f = tmp_path / ms.WEIGHTS_FILE
    data = bytearray(f.read_bytes())
    data[-1] ^= 1
    f.write_bytes(bytes(data))
    with pytest.raises(ms.SpecError, match="checksum"):
        ms.verify(tmp_path)


def test_an_edited_specification_is_detected(tmp_path):
    written(tmp_path)
    p = tmp_path / ms.SPEC_FILE
    doc = json.loads(p.read_text())
    doc["architecture"]["top_k"] = 1
    p.write_text(json.dumps(doc))
    with pytest.raises(ms.SpecError, match="changed after"):
        ms.verify(tmp_path)


def test_a_wrong_tensor_shape_is_found_even_with_a_matching_specification(tmp_path):
    make_artifact(tmp_path)
    cfg = json.loads((tmp_path / ms.CONFIG_FILE).read_text())
    wrong = ms.expected_tensors(cfg, 8, 16)
    wrong["model.layers.0.mlp.a"] = ("F32", [4, 16, 3])  # rank 3 where the configuration says 2
    write_safetensors(tmp_path / ms.WEIGHTS_FILE, wrong)
    (tmp_path / ms.SPEC_FILE).write_text(json.dumps(build(tmp_path)), encoding="utf-8")
    with pytest.raises(ms.SpecError, match="imply"):
        ms.verify(tmp_path)


def test_a_truncated_or_forged_header_is_refused(tmp_path):
    (tmp_path / "x.safetensors").write_bytes(b"\x01\x02")
    with pytest.raises(ms.SpecError, match="too short"):
        ms.read_safetensors_header(tmp_path / "x.safetensors")
    (tmp_path / "y.safetensors").write_bytes(struct.pack("<Q", 10**12) + b"{}")
    with pytest.raises(ms.SpecError, match="implausible"):
        ms.read_safetensors_header(tmp_path / "y.safetensors")


def test_the_command_line_reports_a_refusal(tmp_path, capsys):
    make_artifact(tmp_path)
    assert ms.main(["verify", "--dir", str(tmp_path)]) == 1
    assert "REFUSED" in capsys.readouterr().err
