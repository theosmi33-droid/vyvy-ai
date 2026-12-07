import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import serve_and_run as sr  # noqa: E402
import size_compare as sc  # noqa: E402


def test_serve_and_run_requires_both_separators(capsys):
    assert sr.main(["--server", "x", "--", "-m", "a"]) == 2


def test_size_compare_derives_request_time_from_the_measured_pair(tmp_path, monkeypatch):
    model = tmp_path / "m.gguf"
    model.write_bytes(b"x" * 2_000_000)

    def fake(bench_bin, m, args, timeout=0):
        if "-d" in args:
            return [{"n_prompt": 0, "n_gen": 32, "avg_ts": 4.0}], 3.9
        return [{"n_prompt": 512, "n_gen": 0, "avg_ts": 60.0}, {"n_prompt": 0, "n_gen": 64, "avg_ts": 12.0}], 2.5

    monkeypatch.setattr(sc, "bench", fake)
    row = sc.one("b", str(model), True)
    assert row["prefill_tps"] == 60.0 and row["generation_tps_at_16k_q8kv"] == 4.0 and row["rss_gb_16k_q8kv_ub128"] == 3.9
    assert row["request_3063_in_120_out_s"] == round(3063 / 60 + 120 / 12, 1) and row["ttft_3063_s"] == round(3063 / 60, 1)
