#!/usr/bin/env python3
"""Full resource control (owner decision 09.12.2026): what the AI processes really take from the machine, read from /proc while a command runs against the server.

Resident memory (RSS) alone is not the budget: it counts shared file pages of the memory-mapped model fully for every process and says nothing about swapping or reading from the SSD. Per sample and summed over all AI processes:
RSS, PSS (proportional share), private and shared pages, swap, plus the cumulative counters minor and major page faults, bytes actually read from the storage device, CPU seconds; system wide the swap-in and swap-out
pages (vmstat) and the lowest available memory. The summary keeps the peaks, the growth of the resident memory after the load (cache growth) and a short timeline.

A major fault or a read from the device after the load means the model is paged in from disk while it works: that is the on-demand SSD paging that is no way around the hardware limit. Linux only; elsewhere the
sampler returns {"available": false} and says so, nothing is invented.
"""

from __future__ import annotations

import os
import re
import threading
import time

KB = 1024


def _read(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def smaps_rollup(pid: int, root: str = "/proc") -> dict | None:
    text = _read(f"{root}/{pid}/smaps_rollup")
    if text is None:
        return None
    vals = {m.group(1): int(m.group(2)) * KB for m in re.finditer(r"^([A-Za-z_]+):\s+(\d+) kB", text, re.M)}
    if not vals:
        return None
    return {"rss": vals.get("Rss", 0), "pss": vals.get("Pss", 0), "private": vals.get("Private_Clean", 0) + vals.get("Private_Dirty", 0), "shared": vals.get("Shared_Clean", 0) + vals.get("Shared_Dirty", 0), "swap": vals.get("Swap", 0)}


def status_mem(pid: int, root: str = "/proc") -> dict | None:
    text = _read(f"{root}/{pid}/status")
    if text is None:
        return None
    v = {m.group(1): int(m.group(2)) * KB for m in re.finditer(r"^(VmRSS|VmHWM|VmSwap):\s+(\d+) kB", text, re.M)}
    return {"rss": v.get("VmRSS", 0), "hwm": v.get("VmHWM", 0), "swap": v.get("VmSwap", 0)} if v else None


def stat_counters(pid: int, root: str = "/proc") -> dict | None:
    """minflt, majflt, utime, stime from /proc/<pid>/stat (the command name in parentheses may hold spaces: split after the last closing parenthesis)."""
    text = _read(f"{root}/{pid}/stat")
    if not text or ")" not in text:
        return None
    f = text[text.rindex(")") + 2:].split()
    try:
        tick = os.sysconf("SC_CLK_TCK")
    except (ValueError, OSError, AttributeError):
        tick = 100
    return {"minflt": int(f[7]), "majflt": int(f[9]), "cpu_s": (int(f[11]) + int(f[12])) / tick}


def io_counters(pid: int, root: str = "/proc") -> dict | None:
    text = _read(f"{root}/{pid}/io")
    if text is None:
        return None
    return {"read_bytes": int((re.search(r"^read_bytes:\s+(\d+)", text, re.M) or [0, 0])[1])}


def vmstat(root: str = "/proc") -> dict:
    text = _read(f"{root}/vmstat") or ""
    return {k: int(v) for k, v in re.findall(r"^(pswpin|pswpout|pgmajfault)\s+(\d+)", text, re.M)}


def mem_available(root: str = "/proc") -> int | None:
    m = re.search(r"^MemAvailable:\s+(\d+) kB", _read(f"{root}/meminfo") or "", re.M)
    return int(m.group(1)) * KB if m else None


def sample(pids: list[int], root: str = "/proc") -> dict | None:
    """One snapshot summed over the processes; None when no process can be read (not Linux, or all ended)."""
    tot = {"rss": 0, "pss": 0, "private": 0, "shared": 0, "swap": 0, "minflt": 0, "majflt": 0, "cpu_s": 0.0, "read_bytes": 0}
    got = 0
    for pid in pids:
        sm = smaps_rollup(pid, root)
        if sm is None:  # no smaps_rollup (old kernel, no permission): resident and swap from status, the rest stays unknown (counted as 0, the summary shows None when no sample has it)
            st = status_mem(pid, root)
            sm = {"rss": st["rss"], "swap": st["swap"], "pss": 0, "private": 0, "shared": 0} if st else None
        if sm is None:
            continue
        got += 1
        for k in ("rss", "swap", "pss", "private", "shared"):
            tot[k] += sm.get(k) or 0
        st = stat_counters(pid, root) or {}
        for k in ("minflt", "majflt", "cpu_s"):
            tot[k] += st.get(k, 0)
        tot["read_bytes"] += (io_counters(pid, root) or {}).get("read_bytes", 0)
    return tot if got else None


class Sampler:
    """Samples the processes every `interval` seconds in a thread; `summary()` after `stop()`."""

    def __init__(self, pids: list[int], interval: float = 2.0, root: str = "/proc") -> None:
        self.pids, self.interval, self.root = pids, interval, root
        self.samples: list[tuple[float, dict]] = []
        self.vm0 = vmstat(root)
        self.avail_min: int | None = None
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _take(self) -> None:
        s = sample(self.pids, self.root)
        if s:
            self.samples.append((time.time(), s))
        a = mem_available(self.root)
        if a is not None:
            self.avail_min = a if self.avail_min is None else min(self.avail_min, a)

    def _run(self) -> None:
        while not self._stop.is_set():
            self._take()
            self._stop.wait(self.interval)

    def start(self) -> "Sampler":
        self._take()
        self._t.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._t.join(timeout=10)
        self._take()

    def summary(self) -> dict:
        if not self.samples:
            return {"available": False, "reason": "keine lesbaren Prozessdaten (kein Linux oder Prozess beendet)"}
        mb = lambda b: round(b / 1e6)  # noqa: E731
        first, last = self.samples[0][1], self.samples[-1][1]
        peak = lambda k: max(s[k] for _, s in self.samples)  # noqa: E731
        vm1 = vmstat(self.root)
        step = max(1, len(self.samples) // 40)
        return {"available": True, "samples": len(self.samples), "interval_s": self.interval, "peak_rss_mb": mb(peak("rss")), "peak_pss_mb": mb(peak("pss")) if peak("pss") else None,
                "peak_private_mb": mb(peak("private")) if peak("private") else None, "peak_shared_mb": mb(peak("shared")) if peak("shared") else None, "peak_swap_mb": mb(peak("swap")),
                "rss_growth_mb": mb(last["rss"] - first["rss"]), "minor_faults": last["minflt"] - first["minflt"], "major_faults": last["majflt"] - first["majflt"],
                "disk_read_mb": mb(last["read_bytes"] - first["read_bytes"]), "cpu_seconds": round(last["cpu_s"] - first["cpu_s"], 1),
                "system_swap_in_pages": vm1.get("pswpin", 0) - self.vm0.get("pswpin", 0), "system_swap_out_pages": vm1.get("pswpout", 0) - self.vm0.get("pswpout", 0),
                "system_major_faults": vm1.get("pgmajfault", 0) - self.vm0.get("pgmajfault", 0), "mem_available_min_mb": mb(self.avail_min) if self.avail_min is not None else None,
                "timeline_rss_mb": [[round(t - self.samples[0][0]), mb(s["rss"])] for t, s in self.samples[::step]]}
