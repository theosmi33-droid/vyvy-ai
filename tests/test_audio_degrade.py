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


def test_a_long_recording_is_cut_at_pauses_into_pieces_below_the_limit_and_short_ones_stay_whole(tmp_path):
    """Messung 16.12.2026: lange Aufnahmen verlieren Sätze (31,7 % Wortfehler gegen 9,8 % bei Einzelsätzen); sie werden an Pausen geschnitten."""
    from vyvy_core import audio_split as S

    rate = 16000
    speech = lambda n, f: [0.3 * math.sin(2 * math.pi * f * i / rate) for i in range(n)]  # noqa: E731
    pause = [0.0] * (rate // 2)
    long = []
    for k in range(10):  # ten 8 s stretches of speech with a half second pause: 85 s
        long += speech(8 * rate, 200 + 20 * k) + pause
    cuts = S.pause_cuts(long, rate, 25.0)
    assert len(cuts) >= 3 and cuts[0][0] == 0 and cuts[-1][1] == len(long) and all((b - a) <= 25.0 * rate + 1 for a, b in cuts)
    assert all(a == b0 for (_, b0), (a, _) in zip(cuts, cuts[1:]))
    assert all(long[b] == 0.0 for _, b in cuts[:-1])  # every cut lies inside a pause
    assert S.pause_cuts(speech(20 * rate, 300), rate, 25.0) == [(0, 20 * rate)]
    assert len(S.pause_cuts(speech(80 * rate, 300), rate, 25.0)) >= 3  # no pause at all: cut at the limit
    A.write_wav(tmp_path / "long.wav", rate, long)
    pieces = S.split_wav((tmp_path / "long.wav").read_bytes())
    assert len(pieces) == len(cuts) and all(p[:4] == b"RIFF" for p in pieces)


def test_a_float_wav_like_the_fleurs_clips_is_read_and_cut_and_an_unknown_format_stays_whole():
    """Befund Probelauf 49752929838: der Schnitt brach bei Float-WAV (Format 3) mit wave.Error ab."""
    import array
    import struct

    from vyvy_core import audio_split as S

    rate = 16000
    x = []
    for k in range(10):
        x += [0.3 * math.sin(2 * math.pi * 220 * i / rate) for i in range(8 * rate)] + [0.0] * (rate // 2)
    raw = array.array("f", x).tobytes()
    wav = b"RIFF" + struct.pack("<I", 36 + len(raw)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 3, 1, rate, rate * 4, 4, 32) + b"data" + struct.pack("<I", len(raw)) + raw
    assert len(S.split_wav(wav)) >= 3 and S.split_wav(b"not a wav") == [b"not a wav"]
