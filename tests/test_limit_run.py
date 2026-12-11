"""limit_run: Auswertung der Speicherereignisse und das Urteil (die Messung selbst braucht root und läuft in der Cloud)."""

from __future__ import annotations

from tools.benchmark import limit_run as L


def test_memory_events_are_parsed_and_junk_lines_are_ignored():
    text = "low 0\nhigh 0\nmax 12\noom 3\noom_kill 2\nbroken line here\n"
    assert L.parse_events(text) == {"low": 0, "high": 0, "max": 12, "oom": 3, "oom_kill": 2}


def test_the_verdict_separates_fits_oom_and_other_failures():
    assert L.verdict(0, {"oom_kill": 0}) == "fits"
    assert L.verdict(0, {"oom_kill": 1}) == "oom"  # the kernel ended a child although the command reported success
    assert L.verdict(137, {}) == "oom" and L.verdict(-9, {}) == "oom"
    assert L.verdict(1, {"oom_kill": 0}) == "failed"
