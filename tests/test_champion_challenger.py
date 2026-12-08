import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import champion_challenger as cc  # noqa: E402

# measured values (Professional, same machine, flags and suites): Qwen3.5-4B Q6_K 9930/4500 MB, quality 97/97; Gemma E2B QAT 90/97 cases; seconds per turn estimated from the task classes
CHAMP = {"name": "qwen", "cases": 97, "quality": 1.0, "critical": 0, "seconds_per_turn": 9.0, "memory_mb": 4500}


def prof(**kw):
    return {**CHAMP, "name": "x", **kw}


def test_a_challenger_that_is_not_worse_and_clearly_faster_is_worth_a_full_qualification():
    r = cc.compare(CHAMP, prof(quality=1.0, seconds_per_turn=6.0))
    assert r["verdict"] == "vollständige Qualifikation lohnt" and "33%" in r["reasons"][0]


def test_five_percent_faster_is_no_reason_to_migrate():
    r = cc.compare(CHAMP, prof(seconds_per_turn=8.55, memory_mb=4300))
    assert r["verdict"] == "kein ausreichender Mehrwert"


def test_any_quality_loss_a_critical_error_or_worse_german_blocks_the_switch_however_fast():
    assert cc.compare(CHAMP, prof(quality=0.93, seconds_per_turn=3.0))["verdict"] == "kein Wechsel"
    assert "kritische" in cc.compare(CHAMP, prof(critical=1, seconds_per_turn=3.0))["reasons"][0]
    assert cc.compare(CHAMP, prof(seconds_per_turn=3.0), german=(2.31, 3.03))["verdict"] == "kein Wechsel"
    assert cc.compare(CHAMP, prof(seconds_per_turn=3.0), german=(2.31, 2.20))["verdict"] == "vollständige Qualifikation lohnt"


def test_memory_gain_and_clearly_better_quality_are_separate_reasons():
    assert "Speicher 24%" in cc.compare(CHAMP, prof(memory_mb=3420))["reasons"][0]
    weaker = {**CHAMP, "quality": 0.90}
    r = cc.compare(weaker, prof(quality=0.95, seconds_per_turn=9.5, memory_mb=4600))
    assert r["verdict"] == "vollständige Qualifikation lohnt" and "Punkte besser" in r["reasons"][0]
    assert cc.compare(weaker, prof(quality=0.95, seconds_per_turn=14.0))["verdict"] == "kein ausreichender Mehrwert"  # better but twice the time: no comparable resources


def test_missing_measurements_are_not_compared_and_the_98_percent_gate_is_reported_not_decided():
    assert cc.compare(CHAMP, prof(memory_mb=None))["verdict"] == "nicht vergleichbar"
    r = cc.compare({**CHAMP, "quality": 0.90}, prof(quality=0.95, seconds_per_turn=6.0))
    assert r["verdict"] == "vollständige Qualifikation lohnt" and r["gates"]["98_prozent"] is False


def test_the_profile_is_read_from_qualify_artefacts(tmp_path):
    def case(ok, secs, crit=False):
        return [{"ok": ok, "critical": crit, "turns": [{"seconds": s} for s in secs]}]

    (tmp_path / "cases-a.json").write_text(json.dumps({"A01-000": case(True, [2, 4]), "A01-001": case(False, [6])}))
    (tmp_path / "cases-human-a.json").write_text(json.dumps({"H01-000": case(True, [8])}))
    (tmp_path / "telemetry-a.json").write_text(json.dumps({"resources": {"peak_rss_mb": 3600}}))
    p = cc.profile_from_artefacts(tmp_path, "a")
    assert p["cases"] == 3 and p["quality"] == round(2 / 3, 4) and p["seconds_per_turn"] == 5.0 and p["memory_mb"] == 3600 and p["critical"] == 0
