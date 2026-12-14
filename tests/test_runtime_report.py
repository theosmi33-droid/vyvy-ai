"""The neutral report: no product, model or file name, and an honest list of what works now."""

import json

from vyvy_core import runtime_report as R


def test_the_report_names_what_works_and_never_a_model():
    ok = R.report("NORMAL")
    assert ok["available"] and not ok["degraded"] and "textbearbeitung" in ok["capabilities"] and ok["error"] is None
    for state in (None, "CORE_ONLY", "PROTECTION"):
        r = R.report(state)
        assert not r["available"] and r["degraded"] and "textbearbeitung" not in r["capabilities"] and "fachfunktionen" in r["capabilities"]
        assert r["error"]["kind"] == "language_unavailable"
    text = json.dumps([R.report(s, True) for s in ("NORMAL", None, "CORE_ONLY", "PROTECTION")], ensure_ascii=False).lower()
    for word in ("gemma", "qwen", "gguf", "llama", "vyvy", "-lm", "mmap"):
        assert word not in text


def test_free_chat_is_listed_only_with_the_model_and_the_switch():
    assert "freie_unterhaltung" in R.report("NORMAL", True)["capabilities"]
    assert "freie_unterhaltung" not in R.report("NORMAL", False)["capabilities"]
    assert "freie_unterhaltung" not in R.report("CORE_ONLY", True)["capabilities"]
    assert R.report("PROTECTION")["error"]["retry"] is True and R.report("CORE_ONLY")["error"]["retry"] is False
