from vyvy_core.audio_guard import check_wav


def wav(tag=1, channels=1, rate=16000, bits=16, frames=1600, declared=None, riff=b"RIFF", extra_fmt=b""):
    align = channels * bits // 8
    body = frames * align
    fmt = tag.to_bytes(2, "little") + channels.to_bytes(2, "little") + rate.to_bytes(4, "little") + (rate * align).to_bytes(4, "little") + align.to_bytes(2, "little") + bits.to_bytes(2, "little") + extra_fmt
    data_size = body if declared is None else declared
    payload = b"WAVE" + b"fmt " + len(fmt).to_bytes(4, "little") + fmt + b"data" + data_size.to_bytes(4, "little") + bytes(body)
    return riff + len(payload).to_bytes(4, "little") + payload


def test_plain_pcm_and_float_pass():
    v = check_wav(wav())
    assert v.ok and abs(v.seconds - 0.1) < 1e-9 and v.channels == 1
    assert check_wav(wav(tag=3, bits=32, channels=2)).ok


def test_header_longer_than_data_is_refused():
    v = check_wav(wav(frames=100, declared=4_000_000_000))
    assert not v.ok and "größer als die vorhandenen Daten" in v.reason


def test_other_containers_and_encodings_are_refused():
    assert not check_wav(wav(riff=b"RF64")).ok
    assert not check_wav(b"RIFX" + bytes(60)).ok
    assert not check_wav(wav(tag=0xFFFE)).ok
    assert not check_wav(wav(tag=85)).ok  # mp3 in wav
    assert not check_wav(b"fLaC" + bytes(100)).ok


def test_odd_parameters_are_refused():
    assert not check_wav(wav(channels=6)).ok
    assert not check_wav(wav(rate=192000)).ok
    assert not check_wav(wav(bits=12)).ok
    assert not check_wav(wav(tag=3, bits=16)).ok


def test_duration_and_size_limits():
    assert not check_wav(wav(frames=16000 * 10), max_seconds=5).ok
    assert not check_wav(wav(), max_bytes=100).ok
    assert not check_wav(b"RIFF").ok


def test_block_length_beyond_file_stops_the_walk():
    data = bytearray(wav())
    data[16:20] = (0xFFFFFFF0).to_bytes(4, "little")  # fmt block claims a huge size
    assert not check_wav(bytes(data)).ok


def test_input_pipeline_refuses_inflated_wav_before_any_decoder():
    from vyvy_core import inputs

    ex = inputs.extract(wav(frames=100, declared=4_000_000_000), "notiz.wav")
    assert ex.status == "dangerous" and "Audiodatei abgelehnt" in ex.reason
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import audio_cases

    assert inputs.extract(audio_cases.valid(1.0), "notiz.wav").status == "adapter_missing"


def test_every_crafted_case_is_refused_for_its_own_reason_and_the_control_passes():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import audio_cases

    seen_causes = set()
    for c in audio_cases.cases():
        v = check_wav(c["data"])
        assert v.ok == c["accepted"], (c["name"], v.reason)
        if not c["accepted"]:
            assert v.reason, c["name"]
            seen_causes.add(c["cause"])
    assert {"header_inflated", "header_64bit_claim", "too_short", "empty", "truncated", "wrong_container", "fmt_block_huge", "stereo_wrap"} <= seen_causes


def test_too_short_recordings_are_refused_with_the_length_in_the_reason():
    v = check_wav(wav(frames=100))
    assert not v.ok and "zu kurz" in v.reason
    assert check_wav(wav(frames=1600)).ok


def test_digital_silence_is_not_passed_to_the_recogniser_but_a_tone_is():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import audio_cases
    from vyvy_core.audio_guard import sounds_like_something

    silent = wav(frames=16000)  # zeros
    ok, why = sounds_like_something(silent, check_wav(silent))
    assert not ok and "kein Signal" in why
    tone = audio_cases.valid(1.0)
    assert sounds_like_something(tone, check_wav(tone)) == (True, "")
    assert not sounds_like_something(b"junk", check_wav(b"junk"))[0]


def test_input_pipeline_names_silence_as_its_own_reason():
    from vyvy_core import inputs

    ex = inputs.extract(wav(frames=16000), "leer.wav")
    assert ex.status == "unsupported" and "ohne Sprachsignal" in ex.reason
