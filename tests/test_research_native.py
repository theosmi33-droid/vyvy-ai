import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import research_native as rn  # noqa: E402

ROWS = [{"build_commit": "1579b02", "cpu_info": "AMD EPYC", "backends": "CPU", "model_size": 1000, "model_n_params": 1500, "n_threads": 4, "n_prompt": 128, "n_gen": 0, "avg_ts": 210.5, "stddev_ts": 3.2},
        {"build_commit": "1579b02", "cpu_info": "AMD EPYC", "backends": "CPU", "model_size": 1000, "model_n_params": 1500, "n_threads": 4, "n_prompt": 0, "n_gen": 64, "avg_ts": 31.25, "stddev_ts": 0.4}]


def test_summary_separates_prompt_and_generation_speed():
    s = rn.summarize(ROWS)
    assert s["prompt_tokens_per_s"] == 210.5 and s["generation_tokens_per_s"] == 31.25 and s["generation_tokens"] == 64 and s["threads"] == 4 and s["build_commit"] == "1579b02"
    with pytest.raises(ValueError):
        rn.summarize([{"n_prompt": 5, "n_gen": 5, "avg_ts": 1}])


def test_the_result_file_names_the_engine_and_claims_no_accuracy(tmp_path):
    (tmp_path / "b.json").write_text(json.dumps(ROWS))
    out = tmp_path / "r.json"
    assert rn.main(["--bench", str(tmp_path / "b.json"), "--label", "native-x", "--engine", "llama.cpp", "--engine-commit", "abc", "--out", str(out)]) == 0
    r = json.loads(out.read_text())
    assert r["engine"] == {"name": "llama.cpp", "commit": "abc"} and r["decision"] is None and r["speed"]["median"]["generation_tokens_per_s"] == 31.25
