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
