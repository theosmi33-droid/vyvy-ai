"""Hardware telemetry of a training or synthesis kernel: how many GPUs, how busy, how much memory, and where the wall time went. Measured, never assumed.

    sampler = Sampler(out_dir); sampler.start(); ...; sampler.stop()      # writes out_dir/telemetry.json
    with phase("forward"): ...                                             # wall seconds per named phase (Phases.totals)

The sampler calls `nvidia-smi --query-gpu=... --format=csv,noheader,nounits` every few seconds on a background thread and keeps per GPU the mean and the maximum of the
utilisation, the memory used and the power drawn, and the share of samples in which the GPU was idle (utilisation under 5 per cent). `nvidia-smi -L` lists the devices.
Without nvidia-smi (a CPU runner) the report says so and nothing is invented. A failure here never stops a training run: every call is wrapped.
"""

from __future__ import annotations

import json
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path

FIELDS = "index,name,memory.total,memory.used,utilization.gpu,utilization.memory,power.draw"
IDLE_BELOW = 5.0


def _run(args: list[str]) -> str | None:
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=20)
    except Exception:  # noqa: BLE001
        return None
    return out.stdout if out.returncode == 0 else None


def parse_row(line: str) -> dict | None:
    """One csv line of the query above; fields that nvidia-smi cannot give ("[N/A]") become None."""
    parts = [p.strip() for p in line.split(",")]
    if len(parts) != 7 or not parts[0].isdigit():
        return None

    def num(v: str):
        try:
            return float(v)
        except ValueError:
            return None

    return {"index": int(parts[0]), "name": parts[1], "memory_total_mb": num(parts[2]), "memory_used_mb": num(parts[3]), "util_gpu": num(parts[4]),
            "util_memory": num(parts[5]), "power_w": num(parts[6])}


def snapshot() -> list[dict] | None:
    text = _run(["nvidia-smi", f"--query-gpu={FIELDS}", "--format=csv,noheader,nounits"])
    if text is None:
        return None
    return [r for r in (parse_row(line) for line in text.splitlines()) if r]


def summarise(samples: list[list[dict]]) -> dict:
    """samples: one list of per-GPU rows per tick. Per GPU: mean and maximum of each reading and the share of idle ticks."""
    per: dict[int, list[dict]] = {}
    for tick in samples:
        for row in tick:
            per.setdefault(row["index"], []).append(row)
    out = {}
    for index, rows in sorted(per.items()):
        def stat(key):
            vals = [r[key] for r in rows if r.get(key) is not None]
            return {"mean": round(sum(vals) / len(vals), 1), "max": round(max(vals), 1)} if vals else None

        util = [r["util_gpu"] for r in rows if r.get("util_gpu") is not None]
        out[str(index)] = {"name": rows[0]["name"], "memory_total_mb": rows[0]["memory_total_mb"], "ticks": len(rows), "util_gpu": stat("util_gpu"), "util_memory": stat("util_memory"),
                           "memory_used_mb": stat("memory_used_mb"), "power_w": stat("power_w"),
                           "idle_share": round(sum(1 for u in util if u < IDLE_BELOW) / len(util), 3) if util else None}
    return out


class Phases:
    """Wall seconds per named phase (data loading, tokenisation, forward, backward, optimiser, checkpoint, ...)."""

    def __init__(self) -> None:
        self.totals: dict[str, float] = {}
        self.counts: dict[str, int] = {}

    @contextmanager
    def phase(self, name: str):
        t0 = time.perf_counter()
        try:
            yield
        finally:
            self.totals[name] = self.totals.get(name, 0.0) + time.perf_counter() - t0
            self.counts[name] = self.counts.get(name, 0) + 1

    def report(self) -> dict:
        total = sum(self.totals.values()) or 1.0
        return {k: {"seconds": round(v, 2), "calls": self.counts[k], "share": round(v / total, 3)} for k, v in sorted(self.totals.items(), key=lambda kv: -kv[1])}


class Sampler:
    def __init__(self, out_dir: Path, every: float = 5.0) -> None:
        self.path = Path(out_dir) / "telemetry.json"
        self.every = every
        self.samples: list[list[dict]] = []
        self.started = time.time()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.devices = _run(["nvidia-smi", "-L"])

    def start(self) -> None:
        try:
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
        except Exception:  # noqa: BLE001
            self._thread = None

    def _loop(self) -> None:
        while not self._stop.is_set():
            snap = snapshot()
            if snap:
                self.samples.append(snap)
            self._stop.wait(self.every)

    def report(self) -> dict:
        lines = [x.strip() for x in (self.devices or "").splitlines() if x.strip()]
        return {"nvidia_smi": self.devices is not None, "devices_listed": len(lines), "device_lines": lines[:4], "interval_s": self.every,
                "wall_seconds": round(time.time() - self.started, 1), "ticks": len(self.samples), "per_gpu": summarise(self.samples),
                "note": "utilisation.gpu is the share of the sampling window in which a kernel ran, not the share of the peak throughput; a busy GPU is not a fast one"}

    def stop(self, phases: Phases | None = None) -> dict:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)
        doc = self.report()
        if phases is not None:
            doc["phases"] = phases.report()
        try:
            self.path.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
        return doc
