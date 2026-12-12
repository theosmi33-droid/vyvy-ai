"""R0: reine Hilfsfunktionen des Experiments (Etiketten, selektive Kennzahlen, Schwelle, Nullfehlergrenze); die Modelle selbst laufen in der Cloud mit scikit-learn."""

from __future__ import annotations

from tools.router_r0 import r0_experiment as R

CLASSES = ["a", "b", "none"]


def test_labels_of_target_lines_and_routes():
    assert R.label_of("mail_summary|m1") == "mail_summary" and R.label_of("decline|nicht_unterstuetzt") == "decline_nicht_unterstuetzt" and R.label_of("none") == "none"
    assert R.route_label({"tool": "decline", "reason": "ohne_vorlage"}) == "decline_ohne_vorlage" and R.route_label({"tool": "mail_draft", "mail_id": "m1"}) == "mail_draft"


def test_selective_counts_coverage_precision_and_errors_per_threshold():
    probs = [[0.99, 0.005, 0.005], [0.6, 0.3, 0.1], [0.05, 0.9, 0.05], [0.4, 0.4, 0.2]]
    gold = [{"a"}, {"b"}, {"b"}, {"a", "b"}]
    c = {x["threshold"]: x for x in R.selective(probs, gold, CLASSES, thresholds=[0.5, 0.9, 0.99])}
    assert c[0.99]["decided"] == 1 and c[0.99]["errors"] == 0 and c[0.99]["coverage"] == 0.25
    assert c[0.9]["decided"] == 2 and c[0.9]["selective_accuracy"] == 1.0
    assert c[0.5]["decided"] == 3 and c[0.5]["errors"] == 1  # the second request (0.6 for a, gold b) is an error: accepted at 0.5, not at 0.9


def test_the_threshold_needs_the_precision_and_enough_decisions_and_the_zero_error_bound_is_the_rule_of_three():
    curve = [{"threshold": 0.8, "selective_accuracy": 0.995, "decided": 10}, {"threshold": 0.9, "selective_accuracy": 0.995, "decided": 400}, {"threshold": 0.99, "selective_accuracy": 1.0, "decided": 200}]
    assert R.pick_threshold(curve) == 0.9 and R.pick_threshold(curve, min_decided=1000) is None and R.pick_threshold([{"threshold": 0.5, "selective_accuracy": None, "decided": 0}]) is None
    assert R.zero_error_bound(299, 0) == 0.01 and R.zero_error_bound(100, 1) is None and R.zero_error_bound(0, 0) is None


def test_class_thresholds_exclude_a_class_that_never_reaches_the_precision_and_the_class_conditional_decision_uses_them():
    classes = ["a", "b"]
    # class a: 30 confident and right; class b: 30 confident, half of them wrong (gold a)
    probs = [[0.99, 0.01]] * 30 + [[0.02, 0.98]] * 30
    gold = [{"a"}] * 30 + [{"b"}] * 15 + [{"a"}] * 15
    thr = R.class_thresholds(probs, gold, classes, precision=0.99, min_decided=20, grid=[0.9, 0.95])
    assert thr == {"a": 0.9}
    d = R.decide_with(probs, gold, classes, thr)
    assert d["decided"] == 30 and d["errors"] == 0 and d["coverage"] == 0.5
    assert R.confusions(probs, gold, classes, 0.9) == [{"predicted": "b", "gold": "a", "count": 15}]
