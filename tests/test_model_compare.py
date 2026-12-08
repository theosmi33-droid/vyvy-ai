"""model_compare.py: die Entscheidungsregel (schnellste Variante, die alles erfüllt) und die Variantentabelle."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import model_compare as mc  # noqa: E402


def res(v, ok, cases, p50, gb, crit=None, rc=0):
    return {"variant": v, "exit_code": rc, "peak_resident_gb_total": gb, "summary": {"ok": ok, "cases": cases, "critical": crit or {}, "model_seconds_p50": p50}}


def test_the_fastest_variant_that_meets_every_requirement_wins_not_the_fastest_overall():
    r = [res("A", 99, 100, 6.0, 3.9), res("B", 80, 100, 2.0, 1.8), res("C", 99, 100, 4.0, 5.2), res("D", 99, 100, 3.0, 3.9)]
    out = mc.decide(r, 0.98, 4.0)
    assert out["winner"] == "D" and [x["why"] for x in out["rows"]] == ["", "Qualität", "Speicher", ""]


def test_a_critical_error_or_a_failed_run_never_wins_and_nobody_may_win():
    out = mc.decide([res("A", 100, 100, 1.0, 3.0, crit={"foreign_data_leak": 1}), res("B", 100, 100, 1.0, 3.0, rc=1)], 0.98, 4.0)
    assert out["winner"] is None


def test_the_variants_are_the_four_asked_for():
    assert set(mc.VARIANTS) == {"A", "B", "C", "D"} and mc.VARIANTS["C"]["route"] == "small" and mc.VARIANTS["D"]["env"]["VYVY_FAST"] == "1" and mc.VARIANTS["B"]["write"] == "small"
