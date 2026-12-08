"""Gate in front of the speech recogniser: an audio file from a mail, a share or an upload is untrusted input and is checked before any decoder sees it.

Reason (upstream whisper.cpp issue 4229, open on 03.12.2026, reported against master and v1.9.6): the shared audio reader takes the number of frames from the file header, doubles it
unchecked for stereo and writes into a buffer of that size; a header that claims an absurd length makes the buffer too small. Whether our build is affected is not shown yet; the
gate removes the whole class: only a plain RIFF/WAVE file (PCM or IEEE float, one or two channels, 8 to 32 bit, 8 to 48 kHz) whose declared data length is consistent with the real
file size and within a duration limit is passed on. Everything else (other containers, 64-bit chunk formats, truncated or inflated headers) is refused with a reason; converting other
formats is a separate adapter that has to normalise to such a file first, in its own process with a memory limit.

The check reads the header only. It decodes nothing and allocates nothing from file-supplied sizes.
"""

from __future__ import annotations

from dataclasses import dataclass

MAX_SECONDS = 4 * 3600
MIN_SECONDS = 0.1  # whisper.cpp issue 3923 (open, fix PR 3925 not merged): fewer than 201 samples read past the buffer
MAX_BYTES = 2_000_000_000
PCM, FLOAT = 1, 3


@dataclass(frozen=True)
class AudioVerdict:
    ok: bool
    reason: str = ""
    seconds: float = 0.0
    sample_rate: int = 0
    channels: int = 0


def _refuse(reason: str) -> AudioVerdict:
    return AudioVerdict(False, reason)


def check_wav(data: bytes, *, max_seconds: int = MAX_SECONDS, max_bytes: int = MAX_BYTES) -> AudioVerdict:
    n = len(data)
    if n > max_bytes:
        return _refuse(f"Datei zu groß ({n} Bytes, erlaubt {max_bytes})")
    if n < 44:
        return _refuse("Datei zu kurz für einen WAV-Kopf")
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return _refuse("kein einfaches RIFF/WAVE (RF64, W64 und andere Behälter werden nicht angenommen)")
    pos, fmt, data_off, data_len = 12, None, None, None
    while pos + 8 <= n:
        cid, size = data[pos:pos + 4], int.from_bytes(data[pos + 4:pos + 8], "little")
        body = pos + 8
        if cid == b"fmt ":
            if size < 16 or body + 16 > n:
                return _refuse("fmt-Block unvollständig")
            fmt = (int.from_bytes(data[body:body + 2], "little"), int.from_bytes(data[body + 2:body + 4], "little"), int.from_bytes(data[body + 4:body + 8], "little"),
                   int.from_bytes(data[body + 12:body + 14], "little"), int.from_bytes(data[body + 14:body + 16], "little"))
        elif cid == b"data":
            data_off, data_len = body, size
            break
        pos = body + size + (size & 1)
        if size > n:
            return _refuse("Blocklänge im Kopf größer als die Datei")
    if fmt is None:
        return _refuse("fmt-Block fehlt oder steht nach den Daten")
    if data_off is None or data_len is None:
        return _refuse("data-Block fehlt")
    tag, channels, rate, block_align, bits = fmt
    if tag == 0xFFFE:
        return _refuse("WAVE_FORMAT_EXTENSIBLE wird nicht angenommen; vorher in einfaches PCM umwandeln")
    if tag not in (PCM, FLOAT):
        return _refuse(f"Kodierung {tag} nicht erlaubt (nur PCM und Gleitkomma)")
    if channels not in (1, 2):
        return _refuse(f"{channels} Kanäle nicht erlaubt (1 oder 2)")
    if not 8000 <= rate <= 48000:
        return _refuse(f"Abtastrate {rate} außerhalb 8000 bis 48000")
    if bits not in (8, 16, 24, 32) or (tag == FLOAT and bits != 32):
        return _refuse(f"Bittiefe {bits} nicht erlaubt")
    if block_align != channels * bits // 8:
        return _refuse("Blockgröße passt nicht zu Kanälen und Bittiefe")
    available = n - data_off
    if data_len > available:
        return _refuse(f"data-Länge im Kopf ({data_len}) größer als die vorhandenen Daten ({available})")
    seconds = data_len / (rate * block_align)
    if seconds > max_seconds:
        return _refuse(f"Dauer {seconds:.0f} s über der Grenze von {max_seconds} s")
    if seconds <= 0:
        return _refuse("keine Audiodaten")
    if seconds < MIN_SECONDS:
        return _refuse(f"Aufnahme zu kurz ({seconds * 1000:.0f} ms, mindestens {MIN_SECONDS * 1000:.0f} ms)")
    return AudioVerdict(True, "", seconds, rate, channels)


def sounds_like_something(data: bytes, verdict: AudioVerdict, *, floor: float = 0.004, max_samples: int = 200_000) -> tuple[bool, str]:
    """Second, separate question after the header check: is there any signal at all? Measured on the pinned whisper.cpp (audio-safety run, 07.12.2026): without VAD the recogniser
    returns a text segment for 20 s of digital silence. Reading is bounded (evenly spaced samples), so this stays cheap for long files."""
    import array

    if not verdict.ok:
        return False, verdict.reason
    pos, body = 12, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], int.from_bytes(data[pos + 4:pos + 8], "little")
        if cid == b"fmt ":
            tag, bits = int.from_bytes(data[pos + 8:pos + 10], "little"), int.from_bytes(data[pos + 22:pos + 24], "little")
        elif cid == b"data":
            body = data[pos + 8:pos + 8 + size]
            break
        pos += 8 + size + (size & 1)
    if body is None:
        return False, "keine Audiodaten"
    if bits == 16 and tag == PCM:
        a, scale = array.array("h"), 32768.0
    elif bits == 32 and tag == FLOAT:
        a, scale = array.array("f"), 1.0
    elif bits == 32 and tag == PCM:
        a, scale = array.array("i"), 2147483648.0
    elif bits == 8:
        peak8 = max((abs(b - 128) for b in body[:: max(1, len(body) // max_samples)]), default=0) / 128.0
        return (True, "") if peak8 >= floor else (False, f"kein Signal (Spitzenpegel {peak8:.5f})")
    else:
        return True, ""  # 24 bit: not inspected, passed on
    a.frombytes(body[: len(body) - len(body) % a.itemsize])
    step = max(1, len(a) // max_samples)
    peak = max((abs(a[i]) for i in range(0, len(a), step)), default=0) / scale
    return (True, "") if peak >= floor else (False, f"kein Signal (Spitzenpegel {peak:.5f} unter {floor}): Stille wird nicht erkannt, sonst entsteht Text ohne Sprache")


def cut_repetition_loop(text: str, *, min_repeats: int = 4, max_ngram: int = 8) -> tuple[str, bool]:
    """A recogniser that feeds its own output back can fall into a loop ("Vielen Dank. Vielen Dank. Vielen Dank. …", a phrase that repeats again and again). Whatever stands before the loop is kept, the loop is cut
    after its first occurrence, and the caller is told (True): a transcript with a loop is not delivered as if it were complete. Detection: the same word sequence of 1 to `max_ngram` words repeats at least
    `min_repeats` times directly after itself."""
    words = text.split()
    n = len(words)
    for size in range(1, max_ngram + 1):
        i = 0
        while i + size * min_repeats <= n:
            unit = [w.strip(".,;:!?").lower() for w in words[i:i + size]]
            reps = 1
            while i + size * (reps + 1) <= n and [w.strip(".,;:!?").lower() for w in words[i + size * reps:i + size * (reps + 1)]] == unit:
                reps += 1
            if reps >= min_repeats:
                return " ".join(words[:i + size]), True
            i += 1
    return text, False
