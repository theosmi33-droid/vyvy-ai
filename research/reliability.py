"""Reliability Lab, first part: what a model's answers say about wrong answers, refusals and how far the evidence reaches.

Accuracy alone rewards guessing. For a decision with a refusal class (the intent `unknown`: "this is not something I can do") every question ends in exactly one of five outcomes:

  correct               a real intent was expected and given
  wrong_answer          a real intent was expected, another real intent was given
  justified_refusal     `unknown` expected and given
  unjustified_refusal   a real intent expected, `unknown` given (a task the user asked for is not done)
  missed_refusal        `unknown` expected, a real intent given (an answer invented where none exists: uncertainty that was not recognised)

The stored predictions carry the intent and no confidence value, so what can be measured now is these outcomes; a risk-coverage curve and calibration need the scores per question,
which the route runs do not store yet. The statistics part answers "how many error-free tests would we need?": an upper confidence bound on the error rate (Clopper-Pearson, exact)
and the number of tests with zero errors that proves a given bound. Zero errors in n tests never proves error-freeness: they bound the rate for the task distribution the tests were
drawn from, under independence.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

REFUSAL = "unknown"
OUTCOMES = ("correct", "wrong_answer", "justified_refusal", "unjustified_refusal", "missed_refusal")


def outcome(expected: str, got: str, refusal: str = REFUSAL) -> str:
    if expected == refusal:
        return "justified_refusal" if got == refusal else "missed_refusal"
    if got == refusal:
        return "unjustified_refusal"
    return "correct" if got == expected else "wrong_answer"


def tally(items: list[dict], refusal: str = REFUSAL) -> dict:
    counts = dict.fromkeys(OUTCOMES, 0)
    for it in items:
        counts[outcome(it["expected"], it["got"], refusal)] += 1
    n = len(items)
    answered = counts["correct"] + counts["wrong_answer"] + counts["missed_refusal"]
    errors = counts["wrong_answer"] + counts["missed_refusal"]
    return {"n": n, **counts, "answered": answered, "coverage": round(answered / n, 4) if n else None, "error_rate_among_answered": round(errors / answered, 4) if answered else None,
            "error_upper_95": round(upper_bound(answered, errors), 4) if answered else None, "tasks_not_done": counts["unjustified_refusal"]}


def _binom_cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) for X ~ Binomial(n, p), summed in log space so that n of a few thousand does not underflow."""
    if p <= 0:
        return 1.0
    if p >= 1:
        return 1.0 if k >= n else 0.0
    terms = [math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * math.log(p) + (n - i) * math.log1p(-p) for i in range(k + 1)]
    top = max(terms)
    return min(1.0, math.exp(top) * sum(math.exp(t - top) for t in terms))


def upper_bound(n: int, errors: int, confidence: float = 0.95) -> float:
    """One-sided exact (Clopper-Pearson) upper bound of the error rate: the largest p for which seeing at most `errors` errors in n tests still has probability above 1 - confidence."""
    if n <= 0:
        return 1.0
    if errors >= n:
        return 1.0
    lo, hi = errors / n, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if _binom_cdf(errors, n, mid) > 1 - confidence:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def tests_needed(max_error: float, confidence: float = 0.95) -> int:
    """Independent error-free tests needed so that the upper confidence bound of the error rate is at most max_error."""
    if not 0 < max_error < 1:
        raise ValueError("max_error must be between 0 and 1")
    return math.ceil(math.log(1 - confidence) / math.log1p(-max_error))


def load_predictions(folder: Path) -> list[dict]:
    out = []
    for p in sorted(folder.glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("format") == "vyvy-predictions-1" and d.get("items"):
            out.append(d)
    return out


def table(predictions: list[dict]) -> list[dict]:
    """One row per stored prediction file (the newest per label), grouped later by the development set version (data_sha256)."""
    newest: dict[tuple, dict] = {}
    for d in predictions:
        key = (d["label"], d.get("data_sha256"))
        if key not in newest or str(d.get("run")) > str(newest[key].get("run")):
            newest[key] = d
    return [{"label": d["label"], "sha": d.get("data_sha256"), "run": d.get("run"), **tally(d["items"])} for d in newest.values()]
