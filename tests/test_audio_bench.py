import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import audio_bench as ab  # noqa: E402


def test_normalise_keeps_umlauts_and_drops_punctuation():
    assert ab.normalise("Die Türklingel, WLAN-fähig!") == ["die", "türklingel", "wlan", "fähig"]


def test_word_errors():
    assert ab.word_errors("a b c".split(), "a b c".split()) == 0
    assert ab.word_errors("a b c".split(), "a c".split()) == 1
    assert ab.word_errors("a b".split(), "x y z".split()) == 3
    assert ab.word_errors([], "x".split()) == 1


def _wav(path, fmt_tag, bits, seconds_, rate=16000):
    n = int(rate * seconds_) * bits // 8
    fmt = (fmt_tag).to_bytes(2, "little") + (1).to_bytes(2, "little") + rate.to_bytes(4, "little") + (rate * bits // 8).to_bytes(4, "little") + (bits // 8).to_bytes(2, "little") + bits.to_bytes(2, "little")
    body = b"WAVE" + b"fmt " + len(fmt).to_bytes(4, "little") + fmt + b"data" + n.to_bytes(4, "little") + bytes(n)
    path.write_bytes(b"RIFF" + len(body).to_bytes(4, "little") + body)


def test_seconds_reads_pcm_and_float_wav(tmp_path):
    _wav(tmp_path / "a.wav", 1, 16, 2.0)
    _wav(tmp_path / "b.wav", 3, 32, 1.5)
    assert abs(ab.seconds(tmp_path / "a.wav") - 2.0) < 1e-6
    assert abs(ab.seconds(tmp_path / "b.wav") - 1.5) < 1e-6
