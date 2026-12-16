"""Long recordings are cut at pauses before they reach the speech recogniser.

Measured 16.12.2026 (audio bench, 60 German clips joined to 10 recordings of about 76 s): the word error rate rose from 9.8 % (small q8_0) and 5.6 % (medium q5_0) on single utterances to 31.7 % and 36.7 %;
the output skipped sentences and jumped ahead. Turning off the carried-over text context (`-mc 0`) and the temperature fallback changed nothing (31.5 %). The recogniser gets one stretch of speech at a time instead:
the recording is cut at the quietest pauses so that no piece is longer than `max_seconds`; a recording without any pause is cut at the limit. Only energy is used (no model, no extra component).
"""

from __future__ import annotations

import array
import io
import wave


def pause_cuts(samples: list[float], rate: int, max_seconds: float = 25.0, min_pause: float = 0.25) -> list[tuple[int, int]]:
    """Index ranges (start, end) of the pieces. A pause is a run of frames (20 ms) whose energy lies far below the recording's average; the piece ends in the middle of the last pause that still fits."""
    n = len(samples)
    if n <= (max_seconds + 5.0) * rate:
        return [(0, n)]
    frame = max(1, rate // 50)
    energy = [(sum(v * v for v in samples[i:i + frame]) / frame) ** 0.5 for i in range(0, n - frame + 1, frame)]
    mean = sum(energy) / max(len(energy), 1)
    quiet = [e < 0.15 * mean for e in energy]
    pauses, i = [], 0
    while i < len(quiet):
        if quiet[i]:
            j = i
            while j < len(quiet) and quiet[j]:
                j += 1
            if (j - i) * frame >= min_pause * rate:
                pauses.append((i + j) // 2 * frame)  # the middle of the pause
            i = j
        else:
            i += 1
    limit = int(max_seconds * rate)
    out, start = [], 0
    while n - start > limit + int(5.0 * rate):
        fit = [c for c in pauses if start + int(3.0 * rate) < c <= start + limit]  # no piece shorter than three seconds
        cut = fit[-1] if fit else start + limit
        out.append((start, cut))
        start = cut
    out.append((start, n))
    return out


def _read(wav: bytes) -> tuple[int, list[float]] | None:
    """Rate and mono samples of a WAV file in PCM16 or IEEE float32 (the canonical form of the pipeline keeps the format of a clean input); None for anything else."""
    if wav[:4] != b"RIFF" or wav[8:12] != b"WAVE":
        return None
    pos, tag, ch, rate, bits = 12, 0, 0, 0, 0
    while pos + 8 <= len(wav):
        cid, size = wav[pos:pos + 4], int.from_bytes(wav[pos + 4:pos + 8], "little")
        body = pos + 8
        if cid == b"fmt ":
            tag, ch, rate, bits = (int.from_bytes(wav[body:body + 2], "little"), int.from_bytes(wav[body + 2:body + 4], "little"), int.from_bytes(wav[body + 4:body + 8], "little"), int.from_bytes(wav[body + 14:body + 16], "little"))
        elif cid == b"data":
            raw = wav[body:body + min(size, len(wav) - body)]
            if ch != 1:
                return None
            if tag == 3 and bits == 32:
                a = array.array("f")
                a.frombytes(raw[: len(raw) // 4 * 4])
                return rate, list(a)
            if tag == 1 and bits == 16:
                b = array.array("h")
                b.frombytes(raw[: len(raw) // 2 * 2])
                return rate, [x / 32768.0 for x in b]
            return None
        pos = body + size + (size & 1)
    return None


def split_wav(wav: bytes, max_seconds: float = 25.0) -> list[bytes]:
    """The pieces of a mono WAV (PCM16 or float32) as PCM16 WAV files; a short recording, a stereo file or another format comes back as it is (the recogniser then reads the whole input)."""
    got = _read(wav)
    if got is None:
        return [wav]
    rate, x = got
    ranges = pause_cuts(x, rate, max_seconds)
    if len(ranges) == 1:
        return [wav]
    out = []
    for s, e in ranges:
        b = io.BytesIO()
        with wave.open(b, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(array.array("h", (max(-32768, min(32767, int(v * 32767))) for v in x[s:e])).tobytes())
        out.append(b.getvalue())
    return out
