"""vsae.runtime: the GGUF header is read without an inference library; the probe reports instead of crashing."""

import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vsae.runtime import Backend, compat, gguf_info  # noqa: E402


def s(text: str) -> bytes:
    b = text.encode()
    return struct.pack("<Q", len(b)) + b


def kv_str(key: str, val: str) -> bytes:
    return s(key) + struct.pack("<I", 8) + s(val)


def kv_u32(key: str, val: int) -> bytes:
    return s(key) + struct.pack("<II", 4, val)


def kv_str_array(key: str, vals: list[str]) -> bytes:
    return s(key) + struct.pack("<IIQ", 9, 8, len(vals)) + b"".join(s(v) for v in vals)


def kv_f32_array(key: str, vals: list[float]) -> bytes:
    return s(key) + struct.pack("<IIQ", 9, 6, len(vals)) + struct.pack(f"<{len(vals)}f", *vals)


def make(path: Path, arch: str = "mistral3", version: int = 3) -> Path:
    body = (kv_str_array("tokenizer.ggml.tokens", ["a", "bb", "ccc"]) + kv_str("general.architecture", arch) + kv_f32_array("tokenizer.scores", [0.5, 1.5])
            + kv_str("general.name", "Tiny") + kv_u32(f"{arch}.context_length", 4096) + kv_u32("general.file_type", 15))
    path.write_bytes(b"GGUF" + struct.pack("<IQQ", version, 0, 6) + body)
    return path


def test_architecture_is_read_even_behind_arrays(tmp_path):
    info = gguf_info.read(make(tmp_path / "m.gguf"))
    assert info["architecture"] == "mistral3" and info["name"] == "Tiny" and info["file_type"] == 15
    assert info["kv"]["mistral3.context_length"] == 4096 and info["version"] == 3


@pytest.mark.parametrize("raw", [b"", b"GGU", b"XXXX" + b"\0" * 40, b"GGUF" + struct.pack("<IQQ", 1, 0, 0), b"GGUF" + struct.pack("<IQQ", 3, 0, 5)])
def test_broken_files_raise_gguf_error_not_something_else(tmp_path, raw):
    p = tmp_path / "x.gguf"
    p.write_bytes(raw)
    with pytest.raises(gguf_info.GGUFError):
        gguf_info.read(p)


def test_a_file_without_architecture_is_refused(tmp_path):
    p = tmp_path / "n.gguf"
    p.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 0, 1) + kv_str("general.name", "x"))
    with pytest.raises(gguf_info.GGUFError):
        gguf_info.read(p)


def test_probe_names_the_architecture_when_the_load_fails(tmp_path):
    out = compat.probe(make(tmp_path / "m.gguf", "futurearch"))
    assert out["architecture"] == "futurearch" and out["loads"] is False and out["reason"]
    assert compat.probe(tmp_path / "missing.gguf")["loads"] is False


def test_backend_protocol_is_checkable():
    class Fake:
        name = "fake"

        def info(self): return {}
        def load(self, path, *, n_ctx, threads): pass
        def generate(self, prompt, *, max_tokens, grammar=None, temperature=0.0): return ""
        def score_choices(self, prompt, choices): return [0.0 for _ in choices]
        def close(self): pass

    assert isinstance(Fake(), Backend) and not isinstance(object(), Backend)
