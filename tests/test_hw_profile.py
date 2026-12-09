import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import hw_profile as hp  # noqa: E402

REF = json.loads((Path(__file__).resolve().parent.parent / "core" / "hardware_reference.json").read_text(encoding="utf-8"))


def test_theoretical_bandwidth_of_the_three_owner_profiles_in_both_channel_configurations():
    bw = {k: round(hp.theoretical_gb_s(p), 1) for k, p in hp.variants(REF).items()}
    assert bw == {"A": 19.2, "A-1K": 19.2, "A-2K": 38.4, "B": 42.7, "B-1K": 21.3, "B-2K": 42.7, "C": 51.2, "C-1K": 25.6, "C-2K": 51.2}


def test_estimates_say_what_they_are_and_30_tokens_per_s_is_out_of_reach_on_every_reference_configuration_with_the_whole_file_read_per_token():
    for fmt in ("gemma-4-e2b-q40-ple-q3", "gemma-4-e4b-q40-ple-q3"):
        est = hp.predict(REF, fmt)
        assert all("nicht gemessen" in e["evidence"] for e in est.values())
        assert est["A-1K"]["tokens_per_s_estimate"]["typical"] < est["A-2K"]["tokens_per_s_estimate"]["typical"] < est["C-2K"]["tokens_per_s_estimate"]["typical"]
        assert max(e["tokens_per_s_estimate"]["high"] for e in est.values()) < 30  # upper bound: the file size is the most that can be read per token; whether less is read is for the cloud calibration to show


def test_the_ram_left_for_the_ai_after_the_assumed_office_load_is_small_on_8_gb():
    assert hp.ram_headroom_gb(REF, "A") == 2.4 and hp.ram_headroom_gb(REF, "B", 8) == 2.4 and hp.ram_headroom_gb(REF, "C") == 10.4
    assert REF["office_load"]["evidence"].startswith("Annahme, nicht gemessen")


def test_bandwidth_needed_for_the_floor():
    assert round(hp.bandwidth_needed(30, 2_783_000_000), 1) == 83.5


def test_stream_parse_and_summary():
    text = "Copy:      20000.0     0.1\nScale:     19000.0\nAdd:       21000.0\nTriad:     22000.0\n"
    assert hp.parse_stream(text)["triad_mb_s"] == 22000.0
    bench = json.dumps([{"n_prompt": 0, "n_gen": 32, "avg_ts": 11.0}])
    s = hp.summarize(text, '{"threads": 4, "mib": 2048, "best_read_gb_s": 25.0, "check": 1}\n', bench, 2_783_000_000, "Q4_K_M", REF)
    assert s["model_effective_gb_s"] == 30.6 and s["model_over_best_read"] == 1.22 and "Cloud-Messung" in s["evidence"]


def test_largest_bytes_read_per_token_that_still_reach_the_floor():
    gb = {k: hp.max_bytes_for({"profiles": hp.variants(REF)}, k, 30, 0.70, 0.85) / 1e9 for k in ("A-1K", "B-2K", "C-2K")}
    assert {k: round(v, 2) for k, v in gb.items()} == {"A-1K": 0.38, "B-2K": 0.85, "C-2K": 1.02}
    assert gb["C-2K"] < 2.432  # the whole E2B file does not fit this limit even on the fastest reference configuration


def test_rates_from_the_measured_bytes_and_what_it_takes_to_reach_the_floor():
    e2b, e4b = (hp.predict_from_implicit_bytes(REF, k) for k in ("gemma-4-e2b-q40-ple-q3", "gemma-4-e4b-q40-ple-q3"))
    assert all("implizite Schätzung" in r["evidence"] and "nicht gemessen" in r["evidence"] for r in e2b.values()) and "IMPLIZITE SCHÄTZUNG" in REF["implicit_bytes_per_token_estimate"]["evidence"]
    assert e2b["C-2K"]["tokens_per_s_if_bandwidth_bound"]["typical"] == 19.8 and e4b["C-2K"]["tokens_per_s_if_bandwidth_bound"]["high"] == 11.6
    assert max(r["tokens_per_s_if_bandwidth_bound"]["high"] for r in e4b.values()) < 30  # the E4B reads about its whole file per token: 30 t/s is out of reach on every reference configuration
    needed = hp.max_bytes_for({"profiles": hp.variants(REF)}, "C-2K", 30, 0.70) / 1e9
    assert round(needed, 2) == 1.19 and needed < REF["implicit_bytes_per_token_estimate"]["gemma-4-e2b-q40-ple-q3"]["bytes"] / 1e9  # for the E2B only the unmeasured lower part of the bytes could make it
