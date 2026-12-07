import io
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import audio_safety as sf  # noqa: E402


def test_classify_separates_sanitizer_crash_rejection_and_ok():
    assert sf.classify(1, "==1==ERROR: AddressSanitizer: heap-buffer-overflow") == "sanitizer_report"
    assert sf.classify(0, "x.cpp:5:3: runtime error: signed integer overflow") == "sanitizer_report"
    assert sf.classify(-11, "") == "crash_signal" and sf.classify(139, "") == "crash_signal"
    assert sf.classify(2, "failed to read audio") == "clean_rejection"
    assert sf.classify(0, "") == "ok"


def test_srt_segments_and_tolerance():
    srt = "1\n00:00:20,300 --> 00:00:31,000\nhello\n\n2\n00:01:02.500 --> 00:01:03.000\nbye\n"
    assert sf.segments(srt) == [(20.3, 31.0), (62.5, 63.0)]
    assert sf.close([(1.0, 2.0)], [(1.03, 2.05)]) and not sf.close([(1.0, 2.0)], [(1.5, 2.0)]) and not sf.close([(1.0, 2.0)], [])


def test_silence_is_prepended_in_the_same_format():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(bytes(3200))
    out = sf.silence_then(buf.getvalue(), 2.0)
    with wave.open(io.BytesIO(out)) as w:
        assert w.getframerate() == 16000 and w.getnframes() == 1600 + 32000


def test_multipart_carries_fields_and_file():
    body, ctype = sf.multipart({"vad": "true"}, "a.wav", b"RIFFdata")
    assert b'name="vad"' in body and b"RIFFdata" in body and ctype.startswith("multipart/form-data; boundary=")
