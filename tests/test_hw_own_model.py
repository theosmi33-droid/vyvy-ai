"""tools/hw_own_model.py: aus llama-bench und Lesebandbreite folgen die je Token gelesenen Bytes (wenn bandbreitengebunden) und die Skalierung mit den Fäden."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import hw_own_model as h  # noqa: E402

BENCH = "\n".join(json.dumps([r]) for r in (
    {"n_threads": 1, "n_prompt": 0, "n_gen": 64, "avg_ts": 6.0}, {"n_threads": 1, "n_prompt": 256, "n_gen": 0, "avg_ts": 20.0},
    {"n_threads": 2, "n_prompt": 0, "n_gen": 64, "avg_ts": 10.0}, {"n_threads": 2, "n_prompt": 256, "n_gen": 0, "avg_ts": 38.0},
    {"n_threads": 4, "n_prompt": 0, "n_gen": 64, "avg_ts": 14.0}, {"n_threads": 4, "n_prompt": 256, "n_gen": 0, "avg_ts": 70.0}))
READ = '{"threads": 1, "mib": 2048, "best_read_gb_s": 14.0}\n{"threads": 2, "mib": 2048, "best_read_gb_s": 24.0}\n{"threads": 4, "mib": 2048, "best_read_gb_s": 28.0}\n'


def test_the_implied_bytes_per_token_and_the_thread_scaling():
    rows = h.parse_bench(BENCH)
    assert len(rows) == 6
    r = h.summarize(rows, h.parse_readbw(READ), 2_432_011_808)
    assert r["by_threads"]["4"]["implied_bytes_per_token_if_bandwidth_bound"] == 2_000_000_000
    assert r["by_threads"]["4"]["implied_share_of_file"] == 0.822 and r["tg_scaling_last_over_first_thread_count"] == 2.33
    assert "implizite Schätzung" in r["evidence"] and r["by_threads"]["2"]["pp_tokens_per_s"] == 38.0


def test_garbage_between_the_outputs_is_skipped():
    assert len(h.parse_bench("log line [not json\n" + BENCH)) == 6


def test_the_batch_size_sweep_is_read_by_micro_batch_size():
    rows = h.parse_bench("\n".join(json.dumps([r]) for r in ({"n_ubatch": 32, "n_prompt": 256, "n_gen": 0, "avg_ts": 100.0}, {"n_ubatch": 128, "n_prompt": 256, "n_gen": 0, "avg_ts": 140.0}, {"n_ubatch": 512, "n_prompt": 256, "n_gen": 0, "avg_ts": 150.0})))
    assert h.ubatch_sweep(rows) == {"32": 100.0, "128": 140.0, "512": 150.0}
