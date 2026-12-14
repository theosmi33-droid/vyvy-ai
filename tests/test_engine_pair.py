"""The pairing tool of E-127: order A B B A, cold and warm per engine, every value kept, a difference only without overlap."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import engine_pair as E  # noqa: E402

CHILD = """
import json, os, sys, time
open(sys.argv[1], "w").write(str(os.getpid()))
turn = {"ttft_s": 0.5, "total_s": 2.0, "completion_tokens": 30, "decode_tok_s": %s, "text": "ok"}
print(json.dumps({"engine": "%s", "start_s": 1.0, "stop_s": 0.2, "ready": True, "turns": [turn, turn]}))
"""


def _child(tmp_path, name, rate):
    p = tmp_path / f"{name}.py"
    p.write_text(CHILD % (rate, name))
    return f'{name}:{sys.executable} {p} {{pidfile}}'


def test_stats_keep_every_value_and_distinct_needs_separated_ranges():
    s = E.stats([10.0, 12.0, 11.0])
    assert s["median"] == 11.0 and s["min"] == 10.0 and s["max"] == 12.0 and s["values"] == [10.0, 12.0, 11.0]
    assert E.distinct(E.stats([10, 11]), E.stats([20, 21])) == "second higher"
    assert E.distinct(E.stats([10, 15]), E.stats([14, 21])) == "overlap"
    assert E.distinct({}, E.stats([1])) == "no data"


def test_the_order_is_a_b_b_a_per_round_and_each_engine_is_measured_cold_and_warm(tmp_path):
    out = tmp_path / "pair.json"
    rc = E.main(["--run", _child(tmp_path, "slow", 10.0), "--run", _child(tmp_path, "fast", 20.0), "--reps", "2", "--out", str(out)])
    rep = json.loads(out.read_text())
    assert rc == 0 and rep["order"] == ["slow", "fast", "fast", "slow"] * 2
    for n in ("slow", "fast"):
        assert rep["summary"][n]["cold"]["ok"] == 4 and rep["summary"][n]["warm"]["ok"] == 4
        assert len(rep["summary"][n]["warm"]["per_turn"]) == 2
    assert rep["comparison"]["decode_turn1_warm"] == "second higher"


def test_a_failing_child_is_counted_not_hidden(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("import sys; sys.exit(3)")
    r = E.one_run(f"{sys.executable} {bad}", cold=False, pidfile=tmp_path / "p.txt", cache_dirs=[])
    assert r["exit_code"] == 3 and r["result"] == {}
    s = E.summarize([r])
    assert s["ok"] == 0 and s["exit_codes"] == [3]


@pytest.mark.skipif(not Path("/proc/self/smaps_rollup").exists(), reason="Linux only")
def test_memory_comes_from_the_kernel_as_pss_rss_anon_and_file():
    import os

    m = E.sample_memory(os.getpid())
    assert m["pss_mb"] > 0 and m["rss_mb"] >= m["pss_mb"] * 0.5 and "pss_anon_mb" in m and "pss_file_mb" in m
    assert E.sample_memory(2**22 + 1) == {}
