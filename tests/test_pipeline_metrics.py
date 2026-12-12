"""pipeline_metrics: Wartezeit, Laufzeit, Fehlerzahl und gleichzeitig aktive Läufe aus Laufprotokollen."""

from __future__ import annotations

from tools import pipeline_metrics as M


def run(name, created, started, updated, conclusion="success", status="completed"):
    return {"name": name, "status": status, "conclusion": conclusion, "created_at": created, "run_started_at": started, "updated_at": updated}


def test_queue_run_time_failures_and_parallelism_are_computed_from_the_records():
    runs = [run("A", "2026-12-12T00:00:00Z", "2026-12-12T00:00:10Z", "2026-12-12T00:10:10Z"), run("A", "2026-12-12T00:05:00Z", "2026-12-12T00:05:30Z", "2026-12-12T00:15:30Z", conclusion="failure"),
            run("B", "2026-12-12T00:06:00Z", "2026-12-12T00:06:00Z", "2026-12-12T00:07:00Z"), run("C", "2026-12-12T00:20:00Z", "2026-12-12T00:20:05Z", "2026-12-12T00:20:05Z", status="in_progress", conclusion=None)]
    r = M.summarise(runs)
    a = r["workflows"]["A"]
    assert a["runs"] == 2 and a["not_success"] == 1 and a["queue_p50_s"] in (10.0, 30.0) and a["run_p50_s"] == 600.0 and a["wall_minutes_total"] == 20.0
    assert r["peak_parallel_runs"] == 3 and r["runs"] == 4  # A (00:00-00:10), A (00:05-00:15) and B (00:06-00:07) overlap
    assert r["workflows"]["C"]["not_success"] == 0  # a run that has not completed is neither counted as failed nor given a duration


def test_the_percentile_of_an_empty_list_is_zero_and_the_table_renders():
    assert M.pct([], 0.5) == 0.0 and M.pct([1.0, 2.0, 3.0, 4.0], 0.95) == 4.0
    assert "| A |" in M.render(M.summarise([run("A", "2026-12-12T00:00:00Z", "2026-12-12T00:00:00Z", "2026-12-12T00:01:00Z")]), "2026-12-12")
