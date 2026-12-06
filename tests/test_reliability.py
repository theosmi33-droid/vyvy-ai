"""Reliability Lab: every question ends in one outcome, a refusal is not an error but an unjustified one costs a task, and the statistics match the known values."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research"))

import reliability as rl  # noqa: E402


def test_the_five_outcomes_cover_every_combination():
    cases = {("tasks_open", "tasks_open"): "correct", ("tasks_open", "emails_unread"): "wrong_answer", ("unknown", "unknown"): "justified_refusal",
             ("tasks_open", "unknown"): "unjustified_refusal", ("unknown", "tasks_open"): "missed_refusal"}
    for (e, g), want in cases.items():
        assert rl.outcome(e, g) == want
    assert set(cases.values()) == set(rl.OUTCOMES)


def test_the_tally_separates_wrong_answers_and_refusals_and_counts_an_invented_answer_as_an_error():
    items = [{"expected": "a", "got": "a"}] * 6 + [{"expected": "a", "got": "b"}] * 2 + [{"expected": "unknown", "got": "unknown"}] * 3 + [{"expected": "a", "got": "unknown"}] * 4 + [{"expected": "unknown", "got": "a"}]
    t = rl.tally(items)
    assert t["n"] == 16 and t["correct"] == 6 and t["wrong_answer"] == 2 and t["justified_refusal"] == 3 and t["unjustified_refusal"] == 4 and t["missed_refusal"] == 1
    assert t["answered"] == 9 and t["error_rate_among_answered"] == round(3 / 9, 4) and t["tasks_not_done"] == 4 and t["coverage"] == round(9 / 16, 4)


def test_no_errors_in_3000_tests_bounds_the_rate_at_about_one_in_a_thousand_and_never_at_zero():
    assert abs(rl.upper_bound(3000, 0) - 0.000998) < 2e-6  # 1 - 0.05^(1/3000), close to the rule of three (3/n)
    assert rl.upper_bound(3000, 0) > 0 and rl.upper_bound(10_000, 0) > 0
    assert rl.tests_needed(0.001) == 2995 and rl.tests_needed(0.01) == 299


def test_the_exact_bound_matches_known_values_and_grows_with_errors_and_shrinks_with_tests():
    assert abs(rl.upper_bound(10, 0) - 0.2589) < 1e-3 and abs(rl.upper_bound(20, 1) - 0.2161) < 1e-3
    assert rl.upper_bound(280, 3) > rl.upper_bound(280, 1) > rl.upper_bound(280, 0) and rl.upper_bound(2800, 3) < rl.upper_bound(280, 3)
    assert rl.upper_bound(0, 0) == 1.0 and rl.upper_bound(5, 5) == 1.0


def test_the_real_predictions_give_a_table_per_label():
    rows = rl.table(rl.load_predictions(ROOT / "research" / "predictions"))
    assert rows and all(r["n"] > 0 and sum(r[o] for o in rl.OUTCOMES) == r["n"] for r in rows)


def test_confidence_gives_a_risk_coverage_curve_and_a_calibration_error():
    # 10 questions: confidence 0.9 is right 4 of 5, confidence 0.6 is right 2 of 5
    items = ([{"id": f"a{i}", "expected": "x", "got": "x" if i < 4 else "y", "intent": "x" if i < 4 else "y", "confidence": 0.9} for i in range(5)]
             + [{"id": f"b{i}", "expected": "x", "got": "x" if i < 2 else "y", "intent": "x" if i < 2 else "y", "confidence": 0.6} for i in range(5)])
    curve = rl.risk_coverage(items, points=2)
    assert curve[0]["threshold"] == 0.9 and curve[0]["answered"] == 5 and curve[0]["error_rate"] == 0.2
    assert curve[-1]["coverage"] == 1.0 and curve[-1]["error_rate"] == 0.4  # 4 wrong of 10
    cal = rl.calibration(items)
    assert cal["n"] == 10 and {b["bin"] for b in cal["bins"]} == {"0.6-0.7", "0.9-1.0"}
    assert cal["ece"] == round(0.5 * abs(0.9 - 0.8) + 0.5 * abs(0.6 - 0.4), 4)


def test_predictions_without_a_stored_confidence_stay_unknown_and_are_never_invented():
    items = [{"id": "q", "expected": "x", "got": "x"}]
    assert rl.risk_coverage(items) == [] and rl.calibration(items) is None
    row = rl.table([{"label": "old", "data_sha256": "s", "run": "1", "items": items}])[0]
    assert row["ece"] is None and row["coverage_at_5pct_error"] is None


def test_the_benchmark_keeps_the_models_confidence_and_the_predictions_carry_it():
    sys.path.insert(0, str(ROOT / "tools"))
    import research_predictions as rp

    res = {"items": [{"id": "1", "expected": "x", "got": "x", "confidence": 0.8, "intent": "x"}, {"id": "2", "expected": "x", "got": "invalid"}]}
    out = rp.extract(res, "l", "r", "sha")["items"]
    assert out[0]["confidence"] == 0.8 and out[0]["intent"] == "x" and "confidence" not in out[1]
