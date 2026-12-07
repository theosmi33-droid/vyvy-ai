import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import pass_k as pk  # noqa: E402


def t(ok=True, answered=True, critical=False):
    return {"ok": ok, "answered": answered, "critical": critical}


def test_reliability_calculator_of_the_brief():
    assert math.isclose(0.98**10, 0.8171, abs_tol=1e-4) and math.isclose(0.95**100, 0.0059, abs_tol=1e-4)


def test_pass_hat_k_is_stricter_than_the_mean():
    res = {"a": [t(), t(), t(), t()], "b": [t(), t(False), t(), t()]}
    assert pk.pass_hat_k(res, 1) == (1.0 + 0.75) / 2
    assert pk.pass_hat_k(res, 4) == (1.0 + 0.0) / 2  # task b fails once in four: all four are not right
    assert pk.pass_hat_k(res, 5) is None  # fewer trials than k: no value instead of an invented one


def test_refusal_counts_as_failure_and_lowers_coverage():
    res = {"a": [t(answered=False), t(answered=False), t()]}
    s = pk.summary(res, [1])
    assert s["correct"] == 1 and s["coverage"] == 1 / 3 and s["failure_rate"] == 2 / 3


def test_exact_upper_bound_never_claims_zero_errors_and_matches_the_closed_form_at_zero():
    assert abs(pk.exact_upper(0, 60) - (1 - 0.05 ** (1 / 60))) < 1e-6 and round(pk.exact_upper(0, 60) * 100, 2) == 4.87
    assert pk.exact_upper(0, 10000) < pk.exact_upper(0, 100) and pk.exact_upper(0, 0) == 1.0 and pk.exact_upper(5, 5) == 1.0
    assert pk.exact_upper(2, 60) > pk.exact_upper(1, 60) > pk.exact_upper(0, 60)


def test_independent_task_bound_is_much_wider_than_the_trial_bound():
    res = {f"T{i}": [{"ok": True, "answered": True}] * 6 for i in range(10)}
    s = pk.summary(res, [1])
    assert round(s["failure_upper_95"] * 100, 2) == 4.87 and round(s["failure_upper_95_independent_tasks"] * 100, 1) == 25.9
