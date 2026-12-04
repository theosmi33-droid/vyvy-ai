"""Read the metadata of a GGUF file without llama.cpp: architecture, size, context length, quantisation.

Why: whether a runtime can load a model depends first on the architecture name in the file (general.architecture). Reading it
needs no inference library, so a failed load can be reported as "architecture X is not supported by runtime Y" instead of a
destructor trace, and the compatibility table of the research lane can be written from the files alone.

GGUF v2/v3, little endian. Arrays are skipped (tokenizer tables); nothing is executed or loaded into memory beyond the header.
"""

from __future__ import annotations

import struct
from pathlib import Path

_FIXED = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
_SIZE = {k: struct.calcsize("<" + v) for k, v in _FIXED.items()}
STRING, ARRAY = 8, 9
MAX_KV = 100_000
MAX_STRING = 1 << 24

WANTED_SUFFIXES = ("context_length", "block_count", "embedding_length", "expert_count", "expert_used_count", "attention.head_count")


class GGUFError(ValueError):
    pass


def _take(f, n: int) -> bytes:
    b = f.read(n)
    if len(b) != n:
        raise GGUFError("file ends inside the header")
    return b


def _string(f) -> str:
    (n,) = struct.unpack("<Q", _take(f, 8))
    if n > MAX_STRING:
        raise GGUFError("string length is not plausible")
    return _take(f, n).decode("utf-8", "replace")


def _skip_value(f, vtype: int) -> None:
    if vtype in _SIZE:
        f.seek(_SIZE[vtype], 1)
    elif vtype == STRING:
        (n,) = struct.unpack("<Q", _take(f, 8))
        f.seek(n, 1)
    elif vtype == ARRAY:
        (et,) = struct.unpack("<I", _take(f, 4))
        (n,) = struct.unpack("<Q", _take(f, 8))
        if et in _SIZE:
            f.seek(_SIZE[et] * n, 1)
        else:
            for _ in range(n):
                _skip_value(f, et)
    else:
        raise GGUFError(f"unknown value type {vtype}")


def _value(f, vtype: int):
    if vtype in _FIXED:
        return struct.unpack("<" + _FIXED[vtype], _take(f, _SIZE[vtype]))[0]
    if vtype == STRING:
        return _string(f)
    _skip_value(f, vtype)
    return None


def read(path: Path) -> dict:
    """{"version", "tensors", "architecture", "name", "file_type", "size_bytes", "kv": {wanted keys}} or raises GGUFError."""
    with Path(path).open("rb") as f:
        if _take(f, 4) != b"GGUF":
            raise GGUFError("not a GGUF file (magic missing)")
        (version,) = struct.unpack("<I", _take(f, 4))
        if version not in (2, 3):
            raise GGUFError(f"GGUF version {version} is not read here")
        tensors, kvs = struct.unpack("<QQ", _take(f, 16))
        if kvs > MAX_KV:
            raise GGUFError("number of metadata entries is not plausible")
        found: dict = {}
        for _ in range(kvs):
            key = _string(f)
            (vtype,) = struct.unpack("<I", _take(f, 4))
            if key in ("general.architecture", "general.name", "general.file_type", "general.quantization_version") or key.endswith(WANTED_SUFFIXES):
                found[key] = _value(f, vtype)
            else:
                _skip_value(f, vtype)
    arch = found.get("general.architecture")
    if not isinstance(arch, str) or not arch:
        raise GGUFError("general.architecture is missing")
    return {"version": version, "tensors": tensors, "architecture": arch, "name": found.get("general.name"),
            "file_type": found.get("general.file_type"), "size_bytes": Path(path).stat().st_size,
            "kv": {k: v for k, v in found.items() if k.startswith(arch + ".")}}
