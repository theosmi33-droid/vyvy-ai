"""research_result and research_speed: the numbers are joined honestly, a missing piece stays n/a."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import research_result as rr  # noqa: E402
import research_speed as rs  # noqa: E402

LSCPU = """Architecture:          x86_64
CPU(s):                4
Thread(s) per core:    2
Model name:            AMD EPYC 7763 64-Core Processor
Flags:                 fpu sse4_2 avx avx2 avx512f avx512_vnni amx_tile
"""


def test_machine_info() -> None:
    m = rr.machine_info(LSCPU)
    assert m["cpu_model"].startswith("AMD EPYC") and m["logical_cpus"] == "4"
    assert m["avx2"] and m["avx512f"] and m["avx512_vnni"] and m["amx"]
    assert rr.machine_info("Flags: fpu sse")["avx2"] is False


def test_a_missing_piece_stays_unknown() -> None:
    r = rr.build(exp="EXP-101", label="m", cell=None, speed=None, meta=None, machine={}, data_sha=None, commit=None,
                 run=None, now="2026-12-03T00:00:00Z")
    assert r["size_mb"] is None and "not an office mini PC" in r["kind"]
    assert rr.row(r).count("n/a") == 9


def test_the_row_carries_the_numbers() -> None:
    cell = {"measured": True, "accuracy": 0.9234, "median_ms": 410, "p95_ms": 900, "peak_gb": 1.2}
    speed = {"median": {"generation_tokens_per_s": 21.5, "prompt_tokens_per_s": 130.0, "first_token_ms": 380, "chars_per_s": 80.1}}
    meta = {"size_bytes": 1048576 * 400}
    row = rr.row(rr.build(exp="e", label="q4", cell=cell, speed=speed, meta=meta, machine={}, data_sha="x", commit="c",
                          run="1", now="t"))
    assert "92.3%" in row and "400.0 MB" in row and "21.5 t/s" in row and "410 ms" in row and "1.2 GB" in row


def test_speed_summary_is_the_median_of_the_runs() -> None:
    runs = [{"prompt_tokens_per_s": 100, "generation_tokens_per_s": g, "first_token_ms": 10, "chars_per_s": 5,
             "generated_tokens": 96} for g in (10, 30, 20)]
    assert rs.summarize(runs)["generation_tokens_per_s"] == 20
