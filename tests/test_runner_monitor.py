"""tools/runner_monitor.py: readings are parsed from the system files, the CSV carries numbers and process names only, the summary shows the minimum free memory and the last progress marker."""

import csv
from pathlib import Path

from tools import runner_monitor as M


def test_meminfo_gives_free_memory_and_used_swap():
    r = M.read_meminfo("MemTotal: 16000000 kB\nMemAvailable: 2048000 kB\nSwapTotal: 14000000 kB\nSwapFree: 13000000 kB\nHugePages_Total: 0\n")
    assert r == {"mem_available_mb": 2000.0, "swap_used_mb": round(1000000 / 1024, 1)}


def test_cpu_busy_share_comes_from_two_readings():
    a = M.cpu_times("cpu 100 0 100 800 0 0 0 0\n")
    b = M.cpu_times("cpu 200 0 200 1000 0 0 0 0\n")
    assert a == (1000, 800) and b == (1400, 1000) and round(100 * (1 - (b[1] - a[1]) / (b[0] - a[0])), 1) == 50.0


def test_top_processes_lists_names_and_memory_only(tmp_path):
    for pid, name, rss in ((10, "python", 3_000_000), (11, "cc1plus", 9_000_000), (12, "bash", 4_000)):
        d = tmp_path / str(pid)
        d.mkdir()
        (d / "comm").write_text(name + "\n")
        (d / "status").write_text(f"Name:\t{name}\nVmRSS:\t{rss} kB\n")
    (tmp_path / "self").mkdir()
    assert M.top_processes(tmp_path, 2) == "cc1plus:8789MB;python:2929MB"


def test_the_summary_shows_minimum_memory_and_the_last_progress_marker(tmp_path):
    with (tmp_path / "resources.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, M.FIELDS)
        w.writeheader()
        w.writerow({"time_utc": "10:00:00", "elapsed_s": 0, "mem_available_mb": 9000, "swap_used_mb": 0, "disk_free_gb_root": 30, "load1": 0.5, "progress": ""})
        w.writerow({"time_utc": "10:00:15", "elapsed_s": 15, "mem_available_mb": 1200, "swap_used_mb": 800, "disk_free_gb_root": 28, "load1": 3.9, "progress": "10:00:10 rebuild:convert"})
    s = M.summarize(tmp_path)
    assert s["readings"] == 2 and s["min_mem_available_mb"] == 1200 and s["max_swap_used_mb"] == 800 and s["max_load1"] == 3.9 and s["last_progress"].endswith("rebuild:convert")


def test_the_monitor_stops_when_the_stop_file_exists(tmp_path):
    (tmp_path / "stop").write_text("")
    assert M.run(tmp_path, 0.01) == 0 and (tmp_path / "resources.csv").is_file()
