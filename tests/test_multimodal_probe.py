"""tools/multimodal_probe.py: the word error rate and the refusal of a server that does not know images are read as a result."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import multimodal_probe as P  # noqa: E402


def test_the_word_error_rate_counts_substitutions_insertions_and_deletions():
    assert P.wer("das ist ein test", "das ist ein test") == 0
    assert P.wer("das ist ein test", "das ist kein test") == 0.25
    assert P.wer("das ist ein test", "das ist") == 0.5
    assert P.wer("", "") == 0


def test_a_server_without_support_answers_with_an_error_dict_not_an_exception():
    r = P.chat("http://127.0.0.1:9", [{"type": "text", "text": "x"}], 8, timeout=2)
    assert r["ok"] is False and "error" in r
