import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import hw_profile as hp  # noqa: E402

REF = json.loads((Path(__file__).resolve().parent.parent / "core" / "hardware_reference.json").read_text(encoding="utf-8"))


def test_theoretical_bandwidth_of_the_three_profiles():
    bw = {k: hp.theoretical_gb_s(p) for k, p in REF["profiles"].items()}
    assert bw == {"A": 25.6, "B": 51.2, "C": 89.6}


def test_estimates_are_ordered_and_say_what_they_are():
    est = hp.predict(REF, "Q4_K_M")
    assert est["A"]["tokens_per_s_estimate"]["typical"] < est["B"]["tokens_per_s_estimate"]["typical"] < est["C"]["tokens_per_s_estimate"]["typical"]
    assert all("nicht gemessen" in e["evidence"] for e in est.values())
    assert est["C"]["tokens_per_s_estimate"]["high"] < 30  # 30 tokens/s with the 4B Q4_K_M weights is out of reach even on profile C


def test_bandwidth_needed_for_the_floor():
    assert round(hp.bandwidth_needed(30, 2_783_000_000), 1) == 83.5


def test_stream_parse_and_summary():
    text = "Copy:      20000.0     0.1\nScale:     19000.0\nAdd:       21000.0\nTriad:     22000.0\n"
    assert hp.parse_stream(text)["triad_mb_s"] == 22000.0
    bench = json.dumps([{"n_prompt": 0, "n_gen": 32, "avg_ts": 11.0}])
    s = hp.summarize(text, '{"threads": 4, "mib": 2048, "best_read_gb_s": 25.0, "check": 1}\n', bench, 2_783_000_000, "Q4_K_M", REF)
    assert s["model_effective_gb_s"] == 30.6 and s["model_over_best_read"] == 1.22 and "Cloud-Messung" in s["evidence"]


def test_largest_model_that_still_reaches_the_floor():
    gb = {k: hp.max_bytes_for(REF, k, 30, 0.70, 0.85) / 1e9 for k in "ABC"}
    assert round(gb["A"], 2) == 0.51 and round(gb["B"], 2) == 1.02 and round(gb["C"], 2) == 1.78
    assert gb["C"] < 2.783  # the 4B Q4_K_M weights do not fit this limit even on profile C
