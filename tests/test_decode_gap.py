"""decode_gap: Decoderate nach dem ersten Stück, Zusammenfassung je Modus (die Messung selbst läuft in der Cloud)."""

from __future__ import annotations

from tools.benchmark import decode_gap as G


def test_the_rate_excludes_the_first_chunk_and_a_run_with_one_token_has_none():
    assert G.tps(101, 10.0, 0.0) == 10.0 and G.tps(101, 12.0, 2.0) == 10.0
    assert G.tps(1, 5.0, 4.0) == 0.0 and G.tps(0, 5.0, 4.0) == 0.0


def test_the_summary_is_per_mode_with_median_and_range():
    rows = [{"mode": "stream_short", "tps": t, "tokens": 190, "first_s": 0.5} for t in (28.0, 29.0, 30.0)] + [{"mode": "blocking_short", "tps": 0.0, "tokens": 1, "first_s": 0.0}]
    s = G.summarise(rows)
    assert s["stream_short"]["tps_median"] == 29.0 and s["stream_short"]["tps_min"] == 28.0 and s["stream_short"]["tps_max"] == 30.0
    assert "blocking_short" not in s  # no run with a rate, no entry
