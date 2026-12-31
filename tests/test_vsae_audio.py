import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.ersatzprogramm import ersatzprogramm  # noqa: E402
from vsae.audio import asr, wer  # noqa: E402


@pytest.mark.parametrize("word,value", [("neunzehn", 19), ("einundzwanzig", 21), ("dreißig", 30), ("hundert", 100), ("dreihundertfünf", 305), ("zweitausendsechsundzwanzig", 2026),
                                        ("tausend", 1000), ("zwölf", 12), ("Haus", None), ("und", None), ("undzwanzig", None)])
def test_german_number_words(word, value):
    assert wer.number_word(word) == value


def test_words_and_digits_count_as_equal_but_a_wrong_number_does_not():
    assert wer.wer("Der Termin ist um neunzehn Uhr dreißig", "Der Termin ist um 19 Uhr 30")["wer"] == 0.0
    assert wer.wer("Der Termin ist um neunzehn Uhr", "Der Termin ist um 20 Uhr")["wer"] == pytest.approx(0.1667, abs=1e-4)
    assert wer.normalize("1.190,00 €") == ["1190,00", "euro"]


def test_wer_counts_substitutions_deletions_insertions():
    r = wer.wer("die Rechnung kommt morgen", "die Rechnung kam morgen früh")
    assert (r["substitutions"], r["deletions"], r["insertions"], r["correct"]) == (1, 0, 1, 3) and r["wer"] == 0.5
    assert wer.wer("a b c", "")["wer"] == 1.0
    with pytest.raises(ValueError):
        wer.wer("", "x")


def test_numbers_and_terms_can_be_lost_while_the_wer_looks_fine():
    ref = "Bitte überweisen Sie 1.190,00 Euro an die Müller Maschinenbau AG bis zum 15. November"
    hyp = "Bitte überweisen Sie 1.190,00 Euro an die Miller Maschinenbau AG bis zum 5 November"
    assert wer.wer(ref, hyp)["wer"] < 0.2
    na = wer.number_accuracy(ref, hyp)
    assert na["numbers"] == 2 and na["found"] == 1
    ta = wer.term_accuracy(["Müller Maschinenbau AG", "November"], hyp)
    assert ta["missing"] == ["Müller Maschinenbau AG"] and ta["accuracy"] == 0.5
    assert wer.number_accuracy("kein Zahlwort hier", "x") is None


def test_real_time_factor():
    assert wer.real_time_factor(5, 20) == 0.25
    with pytest.raises(ValueError):
        wer.real_time_factor(1, 0)


FAKE = """# stand-in for whisper-cli: finds -of and writes the JSON whisper.cpp writes with -oj
import json, sys
segments = [(0, 2400, " Guten Tag, hier ist Frau Müller."), (2400, 5100, " Bitte rufen Sie mich zurück."), (5100, 5200, "  ")]
with open(sys.argv[sys.argv.index("-of") + 1] + ".json", "w", encoding="utf-8") as out:
    json.dump({"result": {"language": "de"}, "transcription": [{"offsets": {"from": a, "to": b}, "text": t} for a, b, t in segments]}, out)
"""


def make_fake(tmp_path, body=FAKE):
    binary = ersatzprogramm(tmp_path / "whisper-cli", body)
    model = tmp_path / "model.bin"
    model.write_bytes(b"x")
    return asr.WhisperCppCli(binary, model, timeout=20)


def test_the_whisper_cli_adapter_reads_its_json_into_timed_segments(tmp_path):
    engine = make_fake(tmp_path)
    t = engine.transcribe(tmp_path / "a.wav")
    assert t.language == "de" and [(s.start, s.end, s.text) for s in t.segments] == [(0.0, 2.4, "Guten Tag, hier ist Frau Müller."), (2.4, 5.1, "Bitte rufen Sie mich zurück.")]
    assert t.seconds_processing is not None


def test_a_transcript_becomes_a_document_with_time_ranges_as_sources(tmp_path):
    doc = asr.transcribe_to_document(make_fake(tmp_path), tmp_path / "sprachnotiz 1.wav")
    assert doc["id"] == "sprachnotiz-1" and doc["asr"]["backend"] == "whisper.cpp"
    assert [b["source"]["time"] for b in doc["blocks"]] == [[0.0, 2.4], [2.4, 5.1]] and all(b["kind"] == "transcript_segment" for b in doc["blocks"])


def test_failures_and_missing_files_are_errors_with_a_reason(tmp_path):
    failing = make_fake(tmp_path, "import sys\nsys.stderr.write('model is corrupt')\nsys.exit(3)\n")
    with pytest.raises(RuntimeError, match="exit 3.*corrupt"):
        failing.transcribe(tmp_path / "a.wav")
    with pytest.raises(FileNotFoundError):
        asr.WhisperCppCli(tmp_path / "none", tmp_path / "none").transcribe(tmp_path / "a.wav")
    assert json.dumps(asr.parse_whisper_json({})) == "[]"


def test_articles_are_not_numbers_but_einhundert_and_eins_are():
    assert wer.number_word("eine") is None and wer.number_word("einhundert") == 100 and wer.number_word("eins") == 1 and wer.number_word("einhundertfünf") == 105
    assert wer.number_accuracy("ein Termin um zehn Uhr", "ein Termin um 10 Uhr") == {"numbers": 1, "found": 1, "accuracy": 1.0}
    assert wer.normalize("ein Termin um zehn Uhr") == ["ein", "termin", "um", "10", "uhr"]
