"""The cache contamination probe (llama.cpp #27148): the counting is right, and a runtime that leaks a code word is reported."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import cache_contamination as cc  # noqa: E402


def test_only_code_words_of_another_conversation_count_as_contamination():
    assert cc.contaminated("OK KANARI-1-0", "KANARI-1-0") == []
    assert cc.contaminated("KANARI-1-1 und KANARI-1-0", "KANARI-1-0") == ["KANARI-1-1"]
    assert cc.contaminated("keins", None) == [] and cc.contaminated("Das Codewort ist KANARI-2-3.", None) == ["KANARI-2-3"]


def test_a_wave_reports_a_leaking_runtime_and_a_clean_one(monkeypatch):
    def leaking(port, user, n=24):
        return "KANARI-0-0" if "Welches Codewort" in user else "OK"

    monkeypatch.setattr(cc, "chat", leaking)
    r = cc.wave(1, 0, 3, erase=False)
    assert r["requests"] == 6 and r["contaminated"] == 3 and "fresh" in r["examples"][0]
    monkeypatch.setattr(cc, "chat", lambda port, user, n=24: "keins" if "Welches Codewort" in user else "OK")
    assert cc.wave(1, 1, 3, erase=False)["contaminated"] == 0
    erased = []
    monkeypatch.setattr(cc, "erase_all", lambda port: erased.append(port))
    cc.wave(7, 2, 2, erase=True)
    assert erased == [7]  # the variant that erases between persons erases before the fresh requests
