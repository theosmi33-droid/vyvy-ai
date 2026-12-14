"""Intake gate for further free models: a bounded, independent reading of the file and a check of origin, licence and hash. Hostile or damaged files are refused before any runtime reads them."""

import hashlib
import struct

from vyvy_core import model_intake as M

REC = {"license": "apache-2.0", "repo": "x/y", "revision": "a" * 40, "gated": False}


def _s(x: str) -> bytes:
    b = x.encode()
    return struct.pack("<Q", len(b)) + b


def gguf(tensors=1, arch="gemma4", offset=0, n_kv_claim=None, tensor_claim=None, data=b"\0" * 64, dims=(4,)):
    kv = _s("general.architecture") + struct.pack("<I", 8) + _s(arch)
    head = b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", tensor_claim if tensor_claim is not None else tensors) + struct.pack("<Q", n_kv_claim if n_kv_claim is not None else 1) + kv
    info = b""
    for k in range(tensors):
        info += _s(f"t{k}") + struct.pack("<I", len(dims)) + b"".join(struct.pack("<Q", d) for d in dims) + struct.pack("<I", 0) + struct.pack("<Q", offset)
    pre = head + info
    pad = (-len(pre)) % 32
    return pre + b"\0" * pad + data


def _file(tmp_path, blob):
    p = tmp_path / "m.gguf"
    p.write_bytes(blob)
    return p, hashlib.sha256(blob).hexdigest()


def test_a_well_formed_file_of_a_known_architecture_with_a_record_is_admitted(tmp_path):
    p, h = _file(tmp_path, gguf())
    v = M.admit(p, REC, h)
    assert v.admitted, v.reasons
    assert v.facts["architecture"] == "gemma4"


def test_a_wrong_hash_a_foreign_licence_a_missing_record_and_a_gated_model_are_refused(tmp_path):
    p, h = _file(tmp_path, gguf())
    assert not M.admit(p, REC, "0" * 64).admitted
    assert any("Lizenz" in r for r in M.admit(p, {**REC, "license": "cc-by-nc-4.0"}, h).reasons)
    assert M.admit(p, None, h).reasons == ["keine Herkunftsakte (research/provenance)"]
    assert any("gated" in r for r in M.admit(p, {**REC, "gated": True}, h).reasons)
    assert any("Revision" in r for r in M.admit(p, {**REC, "revision": "main"}, h).reasons)


def test_invented_counts_lengths_and_offsets_are_refused_without_allocating_them(tmp_path):
    for blob in (gguf(tensor_claim=2**62), gguf(n_kv_claim=2**40), gguf(offset=10**12), gguf(offset=7), gguf(dims=(0,)), gguf(dims=(2**40, 2**40)), gguf(arch="unbekannt"), b"GGUF" + b"\xff" * 20, b"NOPE" + b"\0" * 40):
        p, h = _file(tmp_path, blob)
        v = M.admit(p, REC, h)
        assert not v.admitted, v.facts


def test_a_string_longer_than_the_file_is_refused(tmp_path):
    blob = b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", 0) + struct.pack("<Q", 1) + struct.pack("<Q", 2**40) + b"abc"
    p, h = _file(tmp_path, blob)
    assert not M.admit(p, REC, h).admitted
