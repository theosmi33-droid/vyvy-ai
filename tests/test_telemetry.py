"""Telemetry: the nvidia-smi rows are parsed, a missing reading is None and never zero, per-GPU summaries and idle shares follow from the samples, phases add up."""

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "training"))

import telemetry as tm  # noqa: E402


def test_a_row_is_parsed_and_a_missing_reading_is_none_not_zero():
    r = tm.parse_row("0, Tesla T4, 15360, 2048, 87, 40, 61.5")
    assert r == {"index": 0, "name": "Tesla T4", "memory_total_mb": 15360.0, "memory_used_mb": 2048.0, "util_gpu": 87.0, "util_memory": 40.0, "power_w": 61.5}
    assert tm.parse_row("1, Tesla T4, 15360, 0, 0, 0, [N/A]")["power_w"] is None
    assert tm.parse_row("not a row") is None and tm.parse_row("x, a, 1, 2, 3, 4, 5") is None


def test_the_summary_is_per_gpu_with_mean_max_and_the_idle_share():
    def row(i, util, mem):
        return {"index": i, "name": "Tesla T4", "memory_total_mb": 15360.0, "memory_used_mb": mem, "util_gpu": util, "util_memory": 10.0, "power_w": None}

    ticks = [[row(0, 90, 1000), row(1, 0, 10)], [row(0, 70, 3000), row(1, 2, 10)], [row(0, 0, 3000), row(1, 50, 5000)]]
    s = tm.summarise(ticks)
    assert set(s) == {"0", "1"} and s["0"]["util_gpu"] == {"mean": 53.3, "max": 90.0} and s["0"]["memory_used_mb"]["max"] == 3000.0
    assert s["0"]["idle_share"] == 0.333 and s["1"]["idle_share"] == 0.667 and s["0"]["power_w"] is None


def test_phases_add_up_and_the_report_gives_shares(tmp_path):
    ph = tm.Phases()
    with ph.phase("forward"):
        time.sleep(0.02)
    with ph.phase("forward"):
        time.sleep(0.01)
    with ph.phase("backward"):
        time.sleep(0.01)
    rep = ph.report()
    assert rep["forward"]["calls"] == 2 and rep["forward"]["seconds"] >= 0.03 and abs(sum(v["share"] for v in rep.values()) - 1) < 0.01


def test_without_nvidia_smi_the_sampler_says_so_and_writes_a_file_and_does_not_fail(tmp_path, monkeypatch):
    monkeypatch.setattr(tm, "_run", lambda args: None)
    s = tm.Sampler(tmp_path, every=0.01)
    s.start()
    time.sleep(0.05)
    doc = s.stop(tm.Phases())
    assert doc["nvidia_smi"] is False and doc["devices_listed"] == 0 and doc["per_gpu"] == {}
    assert json.loads((tmp_path / "telemetry.json").read_text(encoding="utf-8"))["ticks"] == 0
