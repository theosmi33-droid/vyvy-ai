"""Leistungsentscheidungen: Spekulation nur bei messbarem Gewinn, gleichen Antworten und freiem Speicher; sonst aus, mit Begründung je Variante. Eingaben sind die gemessenen Werte des Laufs 48355856704 (Gemma E2B, 2-Kern-VM)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import perf_engine as pe  # noqa: E402

MEASURED_E2B = {  # run 48355856704, ABBA against the plain generation
    "mtp2": {"change_percent": -24.2, "answers_identical_to_baseline": 0.75, "ram_difference_mb": 277.0},
    "mtp4": {"change_percent": -32.3, "answers_identical_to_baseline": 0.75, "ram_difference_mb": 279.2},
    "ngram-map-k": {"change_percent": -10.7, "answers_identical_to_baseline": 1.0, "ram_difference_mb": 81.9},
    "ngram-mod": {"change_percent": -18.9, "answers_identical_to_baseline": 0.875, "ram_difference_mb": 50.4},
    "ngram-simple": {"change_percent": -35.8, "answers_identical_to_baseline": 0.875, "ram_difference_mb": 80.0},
}


def test_with_the_measured_values_of_the_e2b_run_speculation_stays_off_and_every_variant_has_a_reason():
    d = pe.decide_speculation(MEASURED_E2B, ram_headroom_mb=223)
    assert d.choice == "off" and len(d.reasons) == 5
    assert any("mtp2" in r and "Speicher" in r and "andere Antworten" in r and "nicht schneller" in r for r in d.reasons)
    assert d.to_log()["inputs"]["ram_headroom_mb"] == 223


def test_a_variant_wins_only_with_speed_identical_answers_and_memory_together():
    good = {"x": {"change_percent": 22.0, "answers_identical_to_baseline": 1.0, "ram_difference_mb": 60.0}, "y": {"change_percent": 40.0, "answers_identical_to_baseline": 0.9, "ram_difference_mb": 10.0},
            "z": {"change_percent": 35.0, "answers_identical_to_baseline": 1.0, "ram_difference_mb": 400.0}}
    d = pe.decide_speculation(good, ram_headroom_mb=100)
    assert d.choice == "x" and any(r.startswith("y: abgelehnt") for r in d.reasons) and any(r.startswith("z: abgelehnt") for r in d.reasons)
    assert pe.decide_speculation({}, None).choice == "off" and pe.decide_speculation({"m": {"error": "Server beendet"}}, None).choice == "off"


def test_the_same_numbers_give_the_same_decision():
    assert pe.decide_speculation(MEASURED_E2B, 223).to_log() == pe.decide_speculation(MEASURED_E2B, 223).to_log()


def test_the_request_path_counts_model_calls_only():
    assert pe.request_path({"route": {"tool": "calendar_day", "_fast": True}}, 0) == {"model_calls": 0, "fast_path": True, "tool": "calendar_day", "resolved_by_code": [], "followup_of": None}
    p = pe.request_path({"route": {"tool": "pdf_find"}, "doc_id_resolved_by_code": "d2", "followup_of": "object_clarification"}, 1)
    assert p["fast_path"] is False and p["resolved_by_code"] == ["doc_id_resolved_by_code"] and p["followup_of"] == "object_clarification"
