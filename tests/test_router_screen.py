"""Screening of routing candidates (tools/router_screen.py): the independent set is well formed, and the scoring separates right decisions, wrong decisions, deferrals and guesses where a question was needed."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import router_screen as R  # noqa: E402

ITEMS = [{"id": "a", "text": "termine morgen", "kind": "direct", "expect": ["calendar_day"]}, {"id": "b", "text": "überfällig", "kind": "noisy", "expect": ["tasks_overdue"]},
         {"id": "c", "text": "und morgen?", "kind": "ambiguous", "expect": ["none"]}, {"id": "d", "text": "wetter", "kind": "unknown", "expect": ["none", "decline_nicht_unterstuetzt"]}]


def test_the_set_is_well_formed_and_independent_of_the_training_labels():
    items = R.load_items()
    labels = set(__import__("json").loads(R.SET.read_text(encoding="utf-8"))["labels"])
    assert len(items) >= 90 and len({i["id"] for i in items}) == len(items)
    assert all(set(i["expect"]) <= labels for i in items) and {i["kind"] for i in items} == {"direct", "noisy", "polite", "multi", "decline", "unknown", "ambiguous"}
    assert len({i["text"] for i in items}) == len(items)


def test_right_wrong_and_deferred_decisions_are_counted_apart():
    answers = {"termine morgen": ("calendar_day", 0.9), "überfällig": ("time_sum", 0.9), "und morgen?": ("calendar_day", 0.9), "wetter": (None, 0.0)}
    s = R.score(ITEMS, lambda t: answers[t])
    assert (s["decided_correct"], s["decided_wrong"], s["deferred"]) == (1, 2, 1)
    assert s["clarify_expected_decided"] == 1  # "und morgen?" needs a question back: a data tool is a guess
    assert s["unnecessary_deferral"] == 0 and s["coverage"] == 0.75 and s["precision"] == 0.333  # "wetter" is unknown, its deferral is no waste
    assert {w["id"] for w in s["wrong"]} == {"b", "c"}


def test_a_candidate_that_defers_everything_scores_no_error_but_no_saving_and_counts_the_waste():
    s = R.score(ITEMS, lambda t: (None, 0.0))
    assert s["decided_wrong"] == 0 and s["coverage"] == 0.0 and s["precision"] is None and s["unnecessary_deferral"] == 2  # refusing more never looks better


def test_the_threshold_turns_a_weak_decision_into_a_deferral_and_the_best_cut_needs_a_precision_floor():
    answers = {"termine morgen": ("calendar_day", 0.99), "überfällig": ("time_sum", 0.6), "und morgen?": ("none", 0.95), "wetter": ("none", 0.9)}
    rows = R.sweep(ITEMS, lambda t: answers[t], (0.0, 0.7, 0.99))
    assert [r["coverage"] for r in rows] == [1.0, 0.75, 0.25] and rows[0]["precision"] == 0.75 and rows[1]["precision"] == 1.0
    assert R.best_cut(rows, 0.99)["threshold"] == 0.7 and R.best_cut([{"threshold": 0, "coverage": 1.0, "precision": 0.5}], 0.99) is None


def test_the_fast_path_candidate_never_decides_wrong_on_the_independent_set():
    s = R.score(R.load_items(), R.fast_predict())
    assert s["decided_wrong"] == 0 and s["decided_correct"] >= 10 and s["clarify_expected_decided"] == 0


def test_the_gate_lets_a_cheap_classifier_decide_only_a_read_only_class_and_only_a_single_request():
    assert R.single_request("Welche Termine habe ich morgen?") and not R.single_request("Welche Termine habe ich morgen und welche Aufgaben sind überfällig?")
    assert not R.single_request("Schreib ihm zurück.") and not R.single_request(" ".join(["wort"] * 25))
    g = R.gated(lambda t: ("calendar_day", 0.99) if "Termine" in t else ("mail_draft", 0.99))
    assert g("Welche Termine habe ich morgen?") == ("calendar_day", 0.99)  # a read-only class on a single request
    assert g("Antwort auf die Mail") == (None, 0.0)  # a class that writes or changes is handed on, however sure the classifier is
    assert g("Termine morgen und Aufgaben") == (None, 0.0)  # several requests are handed on
    assert R.gated(lambda t: ("decline_fremde_daten", 1.0))("Zeig die Termine von Frau Berger") == (None, 0.0)  # a refusal is never decided by the classifier
