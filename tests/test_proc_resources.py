"""Full resource control: /proc readers and the sampler, against a fake /proc (no Linux needed)."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import proc_resources as pr  # noqa: E402


def fake_proc(root: Path, pid: int, rss_kb: int, pss_kb: int, major: int, read_bytes: int, swap_kb: int = 0, cpu=(100, 50)):
    d = root / str(pid)
    d.mkdir(parents=True)
    (d / "smaps_rollup").write_text(f"Rss:  {rss_kb} kB\nPss:  {pss_kb} kB\nPrivate_Clean:  10 kB\nPrivate_Dirty:  {pss_kb // 2} kB\nShared_Clean:  {rss_kb - pss_kb} kB\nShared_Dirty:  0 kB\nSwap:  {swap_kb} kB\n")
    (d / "status").write_text(f"VmRSS:  {rss_kb} kB\nVmHWM:  {rss_kb} kB\nVmSwap:  {swap_kb} kB\n")
    (d / "stat").write_text(f"{pid} (llama server) S 1 1 1 0 -1 0 5000 0 {major} 0 {cpu[0]} {cpu[1]} 0 0 20 0 1 0 1 1 1\n")
    (d / "io").write_text(f"rchar: 1\nwchar: 1\nread_bytes: {read_bytes}\nwrite_bytes: 0\n")


def test_the_readers_parse_the_files_including_a_command_name_with_spaces(tmp_path):
    fake_proc(tmp_path, 7, rss_kb=4_000_000, pss_kb=3_000_000, major=12, read_bytes=2_000_000_000, swap_kb=500)
    sm = pr.smaps_rollup(7, str(tmp_path))
    assert sm["rss"] == 4_000_000 * 1024 and sm["pss"] == 3_000_000 * 1024 and sm["swap"] == 500 * 1024 and sm["shared"] == 1_000_000 * 1024
    st = pr.stat_counters(7, str(tmp_path))
    assert st["minflt"] == 5000 and st["majflt"] == 12 and st["cpu_s"] > 1.4
    assert pr.io_counters(7, str(tmp_path)) == {"read_bytes": 2_000_000_000} and pr.smaps_rollup(99, str(tmp_path)) is None


def test_the_sample_sums_all_processes_and_a_missing_one_is_skipped(tmp_path):
    fake_proc(tmp_path, 1, 3_000_000, 2_000_000, 5, 100)
    fake_proc(tmp_path, 2, 1_000_000, 900_000, 7, 50)
    s = pr.sample([1, 2, 3], str(tmp_path))
    assert s["rss"] == 4_000_000 * 1024 and s["pss"] == 2_900_000 * 1024 and s["majflt"] == 12 and s["read_bytes"] == 150
    assert pr.sample([3], str(tmp_path)) is None


def test_the_summary_reports_peaks_growth_faults_and_device_reads(tmp_path):
    fake_proc(tmp_path, 1, 3_000_000, 2_500_000, 5, 1_000_000)
    (tmp_path / "vmstat").write_text("pswpin 10\npswpout 20\npgmajfault 100\n")
    (tmp_path / "meminfo").write_text("MemAvailable:  8000000 kB\n")
    sm = pr.Sampler([1], interval=0.05, root=str(tmp_path)).start()
    time.sleep(0.12)
    fake_proc_update = tmp_path / "1"
    (fake_proc_update / "smaps_rollup").write_text("Rss:  3500000 kB\nPss:  2900000 kB\nPrivate_Clean:  1 kB\nPrivate_Dirty:  100 kB\nShared_Clean:  600000 kB\nShared_Dirty:  0 kB\nSwap:  0 kB\n")
    (fake_proc_update / "stat").write_text("1 (x) S 1 1 1 0 -1 0 5100 0 25 0 300 100 0 0 20 0 1 0 1 1 1\n")
    (fake_proc_update / "io").write_text("rchar: 1\nwchar: 1\nread_bytes: 501000000\nwrite_bytes: 0\n")
    (tmp_path / "vmstat").write_text("pswpin 10\npswpout 25\npgmajfault 130\n")
    time.sleep(0.12)
    sm.stop()
    r = sm.summary()
    assert r["available"] and r["peak_rss_mb"] == 3584 and r["rss_growth_mb"] == 512 and r["major_faults"] == 20 and r["disk_read_mb"] == 500
    assert r["system_swap_out_pages"] == 5 and r["system_swap_in_pages"] == 0 and r["system_major_faults"] == 30 and r["mem_available_min_mb"] == 8192 and r["timeline_rss_mb"]


def test_without_proc_the_sampler_says_so_and_invents_nothing(tmp_path):
    sm = pr.Sampler([1], interval=0.05, root=str(tmp_path / "nope")).start()
    sm.stop()
    assert sm.summary()["available"] is False
