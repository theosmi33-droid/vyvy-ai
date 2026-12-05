"""Speculative decoding measurement: speeds come from tokens and wall time, the first token is not part of the decode speed, and a differing answer is counted as different."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research"))

import spec_decode as sd  # noqa: E402


def rows(*spec):
    return [{"text": t, "tokens": n, "ttft": f, "seconds": s} for t, n, f, s in spec]


def test_overall_and_decode_speed_are_separate_and_the_first_token_is_excluded_from_decode():
    r = sd.summarise(rows(("a", 11, 1.0, 3.0), ("b", 11, 1.0, 3.0)), None)
    assert r["overall_tokens_per_s"] == 3.67 and r["decode_tokens_per_s"] == 5.0 and r["ttft_ms_median"] == 1000.0 and "identical_to_plain" not in r


def test_a_different_answer_is_counted_as_different_and_the_share_is_reported():
    ref = ["x", "y", "z", "w"]
    r = sd.summarise(rows(("x", 5, 0.5, 1.0), ("y", 5, 0.5, 1.0), ("zz", 5, 0.5, 1.0), ("w", 5, 0.5, 1.0)), ref)
    assert r["identical_to_plain"] == 3 and r["identical_share"] == 0.75


def test_the_configurations_start_with_plain_so_every_other_one_has_a_reference():
    assert sd.CONFIGS[0] == ("plain", None) and all(d and d[0] >= 2 and d[1] >= 2 for _, d in sd.CONFIGS[1:])


def test_an_empty_run_does_not_divide_by_zero():
    r = sd.summarise([], None)
    assert r["tokens"] == 0 and r["overall_tokens_per_s"] is None and r["decode_tokens_per_s"] is None


def test_percentiles_are_nearest_rank_and_the_largest_values_when_there_are_few_questions():
    assert sd.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 50) == 5 and sd.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == 10 and sd.percentile([4.0], 99) == 4.0 and sd.percentile([], 50) is None
    r = sd.summarise(rows(("a", 5, 0.5, 1.0), ("b", 5, 0.5, 3.0)), None)
    assert r["answer_seconds_p50"] == 1.0 and r["answer_seconds_p95"] == 3.0 and r["answer_seconds_p99"] == 3.0 and r["ttft_ms_p95"] == 500.0
