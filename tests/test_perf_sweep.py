"""Pure parts of the performance sweep (tools/benchmark/perf_sweep.py): core topology, placement lists, parsing of what the benchmark prints, peak memory. The measurement itself runs in the cloud."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "benchmark"))

import perf_sweep as P  # noqa: E402

SMT = "# CPU,Core,Socket\n0,0,0\n1,1,0\n2,0,0\n3,1,0\n"  # cpus 0 and 2 are the two threads of core 0, 1 and 3 of core 1 (Linux numbering on many VMs)
NO_SMT = "0,0,0\n1,1,0\n2,2,0\n3,3,0\n"


def test_the_topology_groups_hardware_threads_by_core():
    assert P.topology(SMT) == {0: [0, 2], 1: [1, 3]} and P.topology(NO_SMT) == {0: [0], 1: [1], 2: [2], 3: [3]}


def test_spread_takes_one_thread_per_core_and_siblings_fill_whole_cores():
    c = P.topology(SMT)
    assert P.pin_list(c, 2, "spread") == "0,1" and P.pin_list(c, 2, "siblings") == "0,2" and P.pin_list(c, 4, "siblings") == "0,2,1,3" and P.pin_list(c, 1, "free") is None


def test_a_placement_that_does_not_apply_is_not_measured_and_not_faked():
    assert P.pin_list(P.topology(SMT), 3, "spread") is None  # more threads than cores
    assert P.pin_list(P.topology(NO_SMT), 2, "siblings") is None  # no SMT on this machine
    assert P.pin_list({}, 2, "siblings") is None


def test_the_rates_and_times_are_read_by_the_label_the_command_printed():
    out = "Init Time: 812 ms\nTime to first token: 2.4 s\nPrefill Speed: 435.2 tokens/s\nDecode Speed: 41.8 tokens/sec\n"
    r = P.parse(out)
    assert r["rates"] == {"prefill speed": [435.2], "decode speed": [41.8]} and r["seconds"]["init time"] == [0.812] and r["seconds"]["time to first token"] == [2.4]
    assert P.parse("nothing here") == {"rates": {}, "seconds": {}}  # negative control: no invented number


def test_the_peak_memory_comes_from_the_time_report_and_is_none_without_it():
    assert P.peak_rss_mb("\tMaximum resident set size (kbytes): 3584000\n") == 3500.0 and P.peak_rss_mb("") is None


def test_the_latency_split_tool_uses_names_that_exist_in_the_product_code():
    # the first cloud run failed because the tool named a class that does not exist (LiteRTEngine instead of LiteRtEngine): the names it uses are checked against the real modules
    import inspect

    import route_latency_split as RL
    from vyvy_core import litert_engine, route_schema, router

    assert hasattr(litert_engine, "LiteRtEngine") and callable(route_schema.compact_grammar) and callable(router.compact_messages)
    src = inspect.getsource(RL)
    assert "LiteRtEngine(" in src and "LiteRTEngine" not in src
    assert {"prefix_clone", "isolation_verified", "threads"} <= set(inspect.signature(litert_engine.LiteRtEngine.__init__).parameters)
    assert RL.messages(RL.catalog(3, 0))[0]["role"] == "system" and "Anfrage der Person" in RL.messages(RL.catalog(3, 0))[1]["content"]
