import json
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import prefill_bench as pb  # noqa: E402

FAKE = """#!/usr/bin/env python3
import json
print("some log line")
print(json.dumps([{"n_prompt": 512, "n_gen": 0, "avg_ts": 40.0, "stddev_ts": 1.0}, {"n_prompt": 0, "n_gen": 32, "avg_ts": 12.5, "stddev_ts": 0.2}]))
"""


def test_prefill_and_generation_are_reported_apart_and_converted_to_request_time(tmp_path):
    exe = tmp_path / "fake-bench"
    exe.write_text(FAKE)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    row = pb.run_bench(str(exe), "m.gguf", 4, 512, 512, 32, 1)
    assert row["prefill_tps"] == 40.0 and row["generation_tps"] == 12.5 and row["returncode"] == 0
    assert pb.seconds_for(row, 3063, 120) == round(3063 / 40.0 + 120 / 12.5, 1)
    out = tmp_path / "o.json"
    assert pb.main(["--bench", str(exe), "--models", "a.gguf,b.gguf", "--threads", "2,4", "--ubatch", "128", "--out", str(out)]) == 0
    assert len(json.loads(out.read_text())) == 4


def test_missing_values_give_no_invented_request_time():
    assert pb.seconds_for({"prefill_tps": 10.0}, 100, 10) is None
