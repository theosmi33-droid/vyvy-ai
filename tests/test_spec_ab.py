"""Speculative decoding A/B: Reihenfolge ABBA, Flags je Variante, Vergleich gegen die Grundlinie, Gleichheit der Antworten."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import spec_ab as sa  # noqa: E402


def test_the_order_is_abba_against_the_baseline_for_every_variant_and_repetition():
    o = sa.abba_order(["base", "ngram-mod", "mtp4"], 1)
    assert o == [("base", "A0"), ("ngram-mod", "B0"), ("ngram-mod", "B0'"), ("base", "A0'"), ("base", "A0"), ("mtp4", "B0"), ("mtp4", "B0'"), ("base", "A0'")]
    assert len(sa.abba_order(["base", "x"], 3)) == 12


def test_flags_per_variant_and_the_assistant_is_required_for_mtp():
    assert sa.flags_for("base", None) == [] and sa.flags_for("ngram-mod", None)[:2] == ["--spec-type", "ngram-mod"]
    fl = sa.flags_for("mtp4", "/x/a.gguf")
    assert fl[:2] == ["--spec-type", "draft-mtp"] and "--spec-draft-n-max" in fl and fl[fl.index("--spec-draft-model") + 1] == "/x/a.gguf"
    with pytest.raises(ValueError):
        sa.flags_for("mtp2", None)
    with pytest.raises(ValueError):
        sa.flags_for("gibt-es-nicht", None)


def _row(text, n, ms, d=0, a=0):
    return {"text": text, "predicted_n": n, "predicted_ms": ms, "prompt_n": 100, "prompt_ms": 50.0, "draft_n": d, "draft_n_accepted": a}


def test_the_comparison_reports_rate_change_acceptance_identical_answers_and_ram():
    def run(variant, role, rate_ms, d=0, a=0, rss=3800, texts=("a", "b")):
        rows = [_row(t, 100, rate_ms, d, a) for t in texts]
        return {"variant": variant, "role": role, "rows": rows, "summary": sa.summarise(rows), "peak_rss_mb": rss}

    res = [run("base", "A0", 5000), run("mtp4", "B0", 3000, d=40, a=30, rss=3990), run("mtp4", "B0'", 3000, d=40, a=30, rss=3990, texts=("a", "x")), run("base", "A0'", 5000),
           run("ngram-mod", "B0", 5200, texts=("a", "b")), run("ngram-mod", "B0'", 5200)]
    c = sa.compare(res)
    assert c["mtp4"]["decode_tokens_per_s"] == 33.33 and c["mtp4"]["baseline_tokens_per_s"] == 20.0 and c["mtp4"]["change_percent"] == 66.6
    assert c["mtp4"]["acceptance_rate"] == 0.75 and c["mtp4"]["answers_identical_to_baseline"] == 0.75 and c["mtp4"]["ram_difference_mb"] == 190
    assert c["ngram-mod"]["change_percent"] < 0 and c["ngram-mod"]["answers_identical_to_baseline"] == 1.0  # slower than the baseline: visible as a negative change, to be switched off


def test_only_model_tokens_are_counted_and_the_prompts_are_the_engines_own():
    s = sa.summarise([_row("t", 50, 2000), _row("u", 50, 2000)])
    assert s["predicted_tokens"] == 100 and s["decode_tokens_per_s"] == 25.0
    p = sa.office_prompts(4)
    assert len(p) == 4 and {k for k, _ in p} == {"summary", "draft"} and "<daten>" in p[0][1][1]["content"] and p[0][1][0]["role"] == "system"
