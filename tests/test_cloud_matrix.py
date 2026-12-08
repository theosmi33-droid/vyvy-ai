"""The cloud matrix keeps CPUs apart, names the hardware class and the target, and never states anything about customer hardware."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import cloud_matrix as cm  # noqa: E402


def doc(file, cpu, gen, rss, run="1"):
    s = {"ok": 99, "cases": 100, "critical": {}, "speed": {"generation_tokens_per_second": gen, "prefill_tokens_per_second": 26.0, "ttft_seconds_mean": 2.0, "turns": 10}, "model_seconds_p50": 5.0, "model_seconds_p95": 30.0,
         "telemetry": {"per_family": {"A01": {"model_calls_per_turn": 1.0, "cache_hit_rate": 0.9, "rss_mb_max": rss}, "A04": {"model_calls_per_turn": 2.0, "cache_hit_rate": 0.5, "rss_mb_max": rss - 100}}, "speed": {"end_to_end_tps": 4.0}}}
    run = {"file": file, "suite": "clean", "run_id": run}
    if cpu:
        run["environment"] = {"cpu_model": cpu, "simd": ["avx2"]}
    return {"run": run, "summary": s}


def test_rows_of_different_cpus_stay_apart_and_each_class_has_its_budget_and_target():
    rows = cm.build([doc("q-Q4_K_M-x.gguf", "AMD EPYC 7763", 9.8, 3500, "2"), doc("q-Q6_K-x.gguf", "Intel Xeon", 10.4, 4400, "3"), doc("q-Q6_K-x.gguf", None, 10.0, 4300, "4")])
    assert [r["cpu"][:12] for r in rows] == ["AMD EPYC 776", "Intel Xeon", "unbekannt (v"]
    edge = rows[0]
    assert edge["class"] == "Edge" and edge["budget_mb"] == 4000 and edge["fits_budget"] is True and edge["target_min_tps"] == 30 and edge["meets_min_tps"] is False and edge["calls_per_turn"] == 1.5 and edge["cache"] == 0.7
    assert rows[1]["class"] == "Professional" and rows[1]["budget_mb"] == 8000 and rows[1]["target_avg_tps"] == 80


def test_the_markdown_says_that_it_is_no_statement_about_customer_hardware_and_no_acceptance():
    md = cm.markdown(cm.build([doc("q-Q4_K_M-x.gguf", "AMD EPYC 7763", 9.8, 3500)]))
    assert "keine Aussage über Kundenhardware" in md and "keine unabhängige Abnahme" in md and "| Edge |" in md
