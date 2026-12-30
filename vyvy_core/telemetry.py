"""Performance telemetry of ONE request (P0-003): where the time and the memory of an answer went, measured, never assumed.

Per request (`Recorder.summary`, attached to `Answer.telemetry` and to every turn record of a run):
  total_s            wall time of the request in the engine
  spans              router (choosing the tool, incl. its model call), tool (retrieval and calculation in code), check (verification of a written text); the model calls inside a span are listed apart
  calls              every model call: role (router, writer, extract), client wall time, the server's own measurement (prompt_n, prompt_ms, cache_n, predicted_n, predicted_ms), time to first token of that call,
                     and `overhead_s` = wall time minus the server's own time (transport, queueing, JSON; a call that waited for a slot shows it here)
  model_s / engine_s the model calls together, and everything else (scope check, follow-up, resolution, tools, checks, formatting)
  prefill, generation  tokens and seconds as the SERVER measured them (so tokens per second can be stated separately for prompt processing and for generation)
  ttft_s             time until the first token of the LAST model call (the one that writes the answer): request start + earlier calls + that call's prefill; without a model call: None
  cache_hit_rate     cache_n / (cache_n + prompt_n) over the calls, None when the server reports neither
  rss_mb             resident memory of the server process(es) named in VYVY_SERVER_PIDS at the end of the request (Linux /proc, otherwise ps)
Generation throughput (tokens per second while generating) is NOT end-to-end throughput (answer tokens per second of wall time); `speed()` states both next to each other.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from contextlib import contextmanager

from .resources import arbeitssatz_mib


def rss_mb(pids: list[int]) -> float | None:
    total, seen = 0.0, False
    for pid in pids:
        if sys.platform == "win32":
            if (mib := arbeitssatz_mib(pid)) is not None:
                total, seen = total + mib, True
            continue
        try:
            for line in open(f"/proc/{pid}/status", encoding="utf-8"):
                if line.startswith("VmRSS:"):
                    total += int(line.split()[1]) / 1024
                    seen = True
                    break
            continue
        except OSError:
            pass
        try:
            out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True, timeout=2).stdout.strip()
            if out:
                total += int(out) / 1024
                seen = True
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return round(total, 1) if seen else None


def server_pids() -> list[int]:
    return [int(x) for x in os.environ.get("VYVY_SERVER_PIDS", "").replace(";", ",").split(",") if x.strip().isdigit()]


class Recorder:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.t0 = time.perf_counter()
        self.spans: dict[str, float] = {}
        self.calls: list[dict] = []

    @contextmanager
    def span(self, name: str):
        t = time.perf_counter()
        try:
            yield
        finally:
            self.spans[name] = self.spans.get(name, 0.0) + time.perf_counter() - t

    def call(self, role: str, wall_s: float, timings: dict | None) -> None:
        tm = timings or {}
        server_s = ((tm.get("prompt_ms") or 0) + (tm.get("predicted_ms") or 0)) / 1000
        rec = {"role": role, "wall_s": round(wall_s, 3)}
        rec.update({k: tm[k] for k in ("prompt_n", "prompt_ms", "cache_n", "predicted_n", "predicted_ms") if k in tm})
        if "prompt_ms" in tm:
            rec["ttft_s"] = round(tm["prompt_ms"] / 1000 + ((tm.get("predicted_ms") or 0) / max(tm.get("predicted_n") or 1, 1) / 1000 if tm.get("predicted_n") else 0), 3)
            rec["overhead_s"] = round(max(wall_s - server_s, 0.0), 3)
        self.calls.append(rec)

    def summary(self, pids: list[int] | None = None) -> dict:
        total = time.perf_counter() - self.t0
        model_s = sum(c["wall_s"] for c in self.calls)
        measured = [c for c in self.calls if "prompt_ms" in c]
        pre_n, pre_ms = sum(c.get("prompt_n", 0) for c in measured), sum(c.get("prompt_ms", 0) for c in measured)
        gen_n, gen_ms = sum(c.get("predicted_n", 0) for c in measured), sum(c.get("predicted_ms", 0) for c in measured)
        cache_n = sum(c.get("cache_n", 0) for c in measured)
        ttft = None
        if self.calls:
            last = self.calls[-1]
            gen_last_s = (last.get("predicted_ms") or 0) / 1000
            ttft = round(max(total - gen_last_s, 0.0), 3) if "predicted_ms" in last else None
        pids = server_pids() if pids is None else pids
        return {"total_s": round(total, 3), "spans": {k: round(v, 3) for k, v in sorted(self.spans.items())}, "model_s": round(model_s, 3), "engine_s": round(max(total - model_s, 0.0), 3),
                "calls": self.calls, "prefill": {"tokens": pre_n, "seconds": round(pre_ms / 1000, 3)}, "generation": {"tokens": gen_n, "seconds": round(gen_ms / 1000, 3)}, "ttft_s": ttft,
                "cache_hit_rate": round(cache_n / (cache_n + pre_n), 3) if measured and (cache_n + pre_n) else None, "rss_mb": rss_mb(pids) if pids else None}


def speed(summaries: list[dict]) -> dict:
    """Generation throughput (server-measured tokens per second of generation) next to end-to-end throughput (generated tokens per second of wall time of the requests that generated)."""
    gen_n = sum(s["generation"]["tokens"] for s in summaries)
    gen_s = sum(s["generation"]["seconds"] for s in summaries)
    pre_n, pre_s = sum(s["prefill"]["tokens"] for s in summaries), sum(s["prefill"]["seconds"] for s in summaries)
    wall = sum(s["total_s"] for s in summaries if s["generation"]["tokens"])
    return {"generation_tps": round(gen_n / gen_s, 2) if gen_s else None, "prefill_tps": round(pre_n / pre_s, 2) if pre_s else None, "end_to_end_tps": round(gen_n / wall, 2) if wall else None}
