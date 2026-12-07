"""Crafted audio files for the safety checks of the speech recogniser path, one per separate cause (never several causes in one file).

Every case names the cause it probes: header_inflated, header_64bit_claim, too_short, empty, truncated, wrong_container, fmt_block_huge, stereo_wrap. The control case is a valid file.
Used by tests/test_vyvy_audio_guard.py (the gate must refuse every crafted case and accept the control) and by tools/audio_safety.py (what the unguarded decoder of the pinned whisper.cpp
revision does with each file under the address and undefined-behaviour sanitisers). Everything is synthetic.
"""

from __future__ import annotations

import struct


def _fmt(tag: int = 1, channels: int = 1, rate: int = 16000, bits: int = 16) -> bytes:
    align = channels * bits // 8
    return struct.pack("<HHIIHH", tag, channels, rate, rate * align, align, bits)


def riff(data_declared: int, payload: bytes, *, tag: int = 1, channels: int = 1, rate: int = 16000, bits: int = 16, fmt_size: int | None = None) -> bytes:
    fmt = _fmt(tag, channels, rate, bits)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt) if fmt_size is None else fmt_size) + fmt + b"data" + struct.pack("<I", data_declared) + payload
    return b"RIFF" + struct.pack("<I", len(body)) + body


def valid(seconds: float = 1.0, rate: int = 16000) -> bytes:
    n = int(seconds * rate)
    samples = b"".join(struct.pack("<h", int(3000 * ((i // 40) % 2 * 2 - 1))) for i in range(n))  # a square tone, not silence
    return riff(len(samples), samples, rate=rate)


def rf64_claim() -> bytes:
    """RF64 header whose ds64 block claims 2^63 + 1 frames while the file holds a few bytes (the shape reported in whisper.cpp 4229)."""
    ds64 = struct.pack("<QQQI", 16, (1 << 63) + 1, (1 << 63) + 1, 0)
    fmt = _fmt()
    body = b"WAVE" + b"ds64" + struct.pack("<I", len(ds64)) + ds64 + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", 0xFFFFFFFF) + bytes(64)
    return b"RF64" + struct.pack("<I", 0xFFFFFFFF) + body


def w64_claim() -> bytes:
    """Sony Wave64: 64-bit chunk sizes, here with an absurd data size."""
    riff_guid = bytes.fromhex("726966662E91CF11A5D628DB04C10000")
    wave_guid = bytes.fromhex("77617665F3ACD3118CD100C04F8EDB8A")
    fmt_guid = bytes.fromhex("666D7420F3ACD3118CD100C04F8EDB8A")
    data_guid = bytes.fromhex("64617461F3ACD3118CD100C04F8EDB8A")
    fmt = _fmt()
    fmt_chunk = fmt_guid + struct.pack("<Q", 24 + len(fmt)) + fmt + bytes((8 - len(fmt) % 8) % 8)
    data_chunk = data_guid + struct.pack("<Q", (1 << 63) + 1) + bytes(64)
    total = 16 + 8 + 16 + len(fmt_chunk) + len(data_chunk)
    return riff_guid + struct.pack("<Q", total) + wave_guid + fmt_chunk + data_chunk


def cases() -> list[dict]:
    """name, cause, bytes, expected gate verdict (True = accepted)."""
    v = valid()
    return [
        {"name": "control_valid", "cause": "control", "data": v, "accepted": True},
        {"name": "header_inflated", "cause": "header_inflated", "data": riff(0xFFFFFFF0, bytes(200)), "accepted": False},
        {"name": "header_inflated_float", "cause": "header_inflated", "data": riff(0x7FFFFFF0, bytes(200), tag=3, bits=32), "accepted": False},
        {"name": "stereo_wrap", "cause": "stereo_wrap", "data": riff(0xFFFFFFFE, bytes(200), channels=2), "accepted": False},
        {"name": "rf64_claim", "cause": "header_64bit_claim", "data": rf64_claim(), "accepted": False},
        {"name": "w64_claim", "cause": "header_64bit_claim", "data": w64_claim(), "accepted": False},
        {"name": "too_short_100_samples", "cause": "too_short", "data": riff(200, bytes(200)), "accepted": False},
        {"name": "too_short_4_float_samples", "cause": "too_short", "data": riff(16, bytes(16), tag=3, bits=32), "accepted": False},
        {"name": "empty_data", "cause": "empty", "data": riff(0, b""), "accepted": False},
        {"name": "truncated_header", "cause": "truncated", "data": v[:30], "accepted": False},
        {"name": "truncated_inside_data", "cause": "truncated", "data": v[: len(v) // 2], "accepted": False},
        {"name": "fmt_block_huge", "cause": "fmt_block_huge", "data": riff(200, bytes(200), fmt_size=0xFFFFFFF0), "accepted": False},
        {"name": "garbage_with_wav_name", "cause": "wrong_container", "data": bytes((i * 37 + 11) % 256 for i in range(4096)), "accepted": False},
    ]
