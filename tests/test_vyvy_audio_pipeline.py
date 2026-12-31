import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import audio_cases  # noqa: E402

from vyvy_core import audio_pipeline as ap  # noqa: E402

FFMPEG = shutil.which("ffmpeg")


def test_plain_16k_mono_wav_goes_through_without_a_decoder():
    r = ap.to_canonical_wav(audio_cases.valid(1.0), "a.wav")
    assert r.ok and r.steps[0].startswith("wav direct") and r.wav


def test_crafted_containers_never_reach_a_decoder_as_wav_and_unknown_formats_are_refused():
    for c in audio_cases.cases():
        if not c["accepted"]:
            r = ap.to_canonical_wav(c["data"], "x.wav", ffmpeg="/nonexistent/ffmpeg")
            assert not r.ok, c["name"]
    assert not ap.to_canonical_wav(b"%PDF-1.7 ...", "x.pdf").ok and "nicht angenommen" in ap.to_canonical_wav(b"%PDF-1.7 ...", "x.pdf").reason


def test_missing_converter_is_a_clear_refusal():
    stereo = audio_cases.riff(3200 * 2, bytes([10, 40] * 3200), channels=2)
    r = ap.to_canonical_wav(stereo, "s.wav", ffmpeg="/nonexistent/ffmpeg")
    assert not r.ok and "nicht installiert" in r.reason


def test_ffmpeg_command_blocks_network_and_metadata_and_limits_duration():
    cmd = ap.ffmpeg_command("ffmpeg", "in", "out", ap.Limits())
    assert cmd[cmd.index("-protocol_whitelist") + 1] == "file" and "-nostdin" in cmd and "-vn" in cmd and cmd[cmd.index("-map_metadata") + 1] == "-1" and "-t" in cmd


@pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not installed here")
def test_real_conversion_of_48k_stereo_float_wav_to_canonical_16k_mono(tmp_path):
    import math

    n, rate = 48000, 48000
    frames = b"".join(struct.pack("<ff", 0.3 * math.sin(i / 20), 0.3 * math.sin(i / 25)) for i in range(n))
    src = audio_cases.riff(len(frames), frames, tag=3, channels=2, rate=rate, bits=32)
    r = ap.to_canonical_wav(src, "s.wav", ffmpeg=FFMPEG)
    assert r.ok and r.steps[0] == "ffmpeg isolated"
    from vyvy_core.audio_guard import check_wav

    v = check_wav(r.wav)
    assert v.ok and v.sample_rate == 16000 and v.channels == 1 and abs(v.seconds - 1.0) < 0.05


@pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not installed here")
def test_garbage_with_an_mp3_looking_head_and_a_silent_tone_are_refused(tmp_path):
    assert not ap.to_canonical_wav(b"ID3" + bytes(2000), "x.mp3", ffmpeg=FFMPEG).ok
    silent = audio_cases.riff(96000, bytes(96000), rate=48000)
    r = ap.to_canonical_wav(silent, "s.wav", ffmpeg=FFMPEG)
    assert not r.ok and "kein Signal" in r.reason


def test_isolated_child_has_a_wall_clock_limit_and_a_clean_environment(tmp_path):
    probe = "import os; print('HOME' in os.environ, 'USERPROFILE' in os.environ, os.environ.get('LC_ALL'))"
    out = ap.run_isolated([sys.executable, "-c", probe], ap.Limits(wall_seconds=30), str(tmp_path)).stdout.decode()
    assert out.split() == ["False", "False", "C"]
    with pytest.raises(subprocess.TimeoutExpired):
        ap.run_isolated([sys.executable, "-c", "import time; time.sleep(30)"], ap.Limits(wall_seconds=1), str(tmp_path))


def test_transcribe_refuses_unchecked_input_before_starting_any_process():
    r = ap.transcribe(audio_cases.riff(0xFFFFFFF0, bytes(200)), whisper_cli="/nonexistent/whisper-cli", model="m")
    assert not r.ok and "größer als die vorhandenen Daten" in r.reason
