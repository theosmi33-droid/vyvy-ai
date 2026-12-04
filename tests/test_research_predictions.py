import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import research_predictions as rp  # noqa: E402


def run(label, right, n=20, sha="x"):
    return {"label": label, "data_sha256": sha, "items": [{"id": str(i), "expected": "a", "got": "a" if i in right else "b"} for i in range(n)]}


def test_exact_mcnemar_known_values():
    assert rp.mcnemar_exact(0, 0) == 1.0
    assert rp.mcnemar_exact(5, 5) == 1.0
    assert rp.mcnemar_exact(0, 8) == pytest.approx(2 / 256)
    assert rp.mcnemar_exact(3, 9) == pytest.approx(2 * sum(__import__("math").comb(12, i) for i in range(4)) / 4096)


def test_pairing_counts_and_difference():
    a = run("a", set(range(0, 12)))
    b = run("b", set(range(4, 20)))
    out = rp.compare(a, b)
    assert (out["both_right"], out["only_a_right"], out["only_b_right"], out["both_wrong"]) == (8, 4, 8, 0)
    assert out["difference_b_minus_a"] == pytest.approx(0.2)
    assert out["accuracy_a"] == 0.6 and out["accuracy_b"] == 0.8
    lo, hi = out["ci95"]
    assert lo < 0.2 < hi


def test_different_question_sets_are_refused():
    with pytest.raises(ValueError, match="different question sets"):
        rp.compare(run("a", {1}, sha="1"), run("b", {1}, sha="2"))
    with pytest.raises(ValueError, match="different questions"):
        rp.compare(run("a", {1}, n=5), run("b", {1}, n=6))


def test_extract_keeps_only_id_expected_got():
    doc = rp.extract({"items": [{"id": "1", "expected": "a", "got": "b", "ms": 5, "probs": [1]}]}, "m", "9", "abc")
    assert doc["items"] == [{"id": "1", "expected": "a", "got": "b"}] and doc["data_sha256"] == "abc"
