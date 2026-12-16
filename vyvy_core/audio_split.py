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


def split_wav(wav: bytes, max_seconds: float = 25.0) -> list[bytes]:
    """The pieces of a canonical WAV (PCM16) as WAV files; a short recording comes back as it is."""
    with wave.open(io.BytesIO(wav), "rb") as w:
        rate, width, channels, frames = w.getframerate(), w.getsampwidth(), w.getnchannels(), w.readframes(w.getnframes())
    if width != 2 or channels != 1:
        return [wav]
    a = array.array("h")
    a.frombytes(frames)
    ranges = pause_cuts([x / 32768.0 for x in a], rate, max_seconds)
    if len(ranges) == 1:
        return [wav]
    out = []
    for s, e in ranges:
        b = io.BytesIO()
        with wave.open(b, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(a[s:e].tobytes())
        out.append(b.getvalue())
    return out
