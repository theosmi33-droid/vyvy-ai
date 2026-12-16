"""Die Prüfdaten für schwierigere Aufnahmen (Rauschen, lange Aufnahmen) sind deterministisch und behalten die Wahrheit: derselbe Satz, der Rauschabstand stimmt, die lange Aufnahme trägt die Texte in der Reihenfolge."""

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import audio_bench as A  # noqa: E402


def make_set(tmp_path, n=6):
    d = tmp_path / "src"
    d.mkdir()
    ref = {}
    for k in range(n):
        A.write_wav(d / f"c{k}.wav", 16000, [0.3 * math.sin(2 * math.pi * (200 + 40 * k) * i / 16000) for i in range(16000)])
        ref[f"c{k}.wav"] = f"satz {k}"
    (d / "reference.json").write_text(json.dumps(ref), encoding="utf-8")
    return d


def rms(x):
    return (sum(v * v for v in x) / len(x)) ** 0.5


def test_noise_reaches_the_asked_ratio_and_is_deterministic(tmp_path):
    src = make_set(tmp_path)
    A.degrade(str(src), str(tmp_path / "a"), 10.0, 1)
    A.degrade(str(src), str(tmp_path / "b"), 10.0, 1)
    clean = A.read_wav(src / "c0.wav")[1]
    noisy = A.read_wav(tmp_path / "a" / "c0.wav")[1]
    assert noisy == A.read_wav(tmp_path / "b" / "c0.wav")[1]
    noise = [a - b for a, b in zip(noisy, clean)]
    snr = 20 * math.log10(rms(clean) / rms(noise))
    assert 9.0 < snr < 11.0
    assert json.loads((tmp_path / "a" / "reference.json").read_text(encoding="utf-8")) == json.loads((src / "reference.json").read_text(encoding="utf-8"))


def test_a_long_recording_joins_the_utterances_and_their_texts_in_order(tmp_path):
    src = make_set(tmp_path)
    out = A.degrade(str(src), str(tmp_path / "l"), None, 3)
    ref = json.loads((tmp_path / "l" / "reference.json").read_text(encoding="utf-8"))
    assert out["files"] == 2 and ref["long-00.wav"] == "satz 0 satz 1 satz 2" and ref["long-01.wav"] == "satz 3 satz 4 satz 5"
    rate, x = A.read_wav(tmp_path / "l" / "long-00.wav")
    assert rate == 16000 and len(x) > 3 * 16000
