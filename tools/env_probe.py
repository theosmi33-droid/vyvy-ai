#!/usr/bin/env python3
"""What machine a measurement ran on (Cloud-Hardwareprofil): recorded with EVERY benchmark so that results of different CPUs are never mixed and no cloud result is ever read as a statement about customer hardware.

Recorded: CPU model, physical and logical cores, the SIMD flags that matter for inference (avx2, fma, f16c, avx512*, vnni, amx, neon, i8mm), memory total and available, cgroup limits (cpu.max, memory.max) when the
job runs under a limit, a GPU if one is really there, the runtime revision, the SHA-256 of the model file, the quantisation, the context size, and the CPU utilisation sampled during the run. The memory bandwidth
itself is measured by `hw-profile.yml` (STREAM and a model-like read test) on the same kind of VM and is not repeated per case run.

    python tools/env_probe.py [--model file.gguf --runtime-rev SHA --context 4096]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

SIMD = ("avx", "avx2", "fma", "f16c", "avx512f", "avx512_vnni", "avx512bw", "avx_vnni", "amx_tile", "amx_int8", "amx_bf16", "neon", "asimd", "i8mm", "sve")


def _read(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def parse_cpuinfo(text: str) -> dict:
    model = next((m.group(1).strip() for m in re.finditer(r"(?m)^(?:model name|Model name|Hardware|Processor)\s*:\s*(.+)$", text)), "unbekannt")
    if model == "unbekannt":  # ARM: no model name in /proc/cpuinfo; implementer and part identify the core (0x41 = Arm Ltd., 0xd49 = Neoverse N2, 0xd4f = Neoverse V2, and so on)
        impl = next((m.group(1) for m in re.finditer(r"(?m)^CPU implementer\s*:\s*(\S+)", text)), None)
        part = next((m.group(1) for m in re.finditer(r"(?m)^CPU part\s*:\s*(\S+)", text)), None)
        if impl and part:
            model = f"ARM implementer {impl} part {part}"
        else:
            try:
                out = subprocess.run(["lscpu"], capture_output=True, text=True, timeout=10).stdout
                model = next((m.group(1).strip() for m in re.finditer(r"(?m)^Model name:\s*(.+)$", out)), model)
            except (OSError, subprocess.SubprocessError):
                pass
    flags_line = next((m.group(1) for m in re.finditer(r"(?m)^(?:flags|Features)\s*:\s*(.+)$", text)), "")
    flags = set(flags_line.split())
    physical = {(m.group(1), m.group(2)) for m in re.finditer(r"(?m)^physical id\s*:\s*(\d+)\n(?:.*\n)*?core id\s*:\s*(\d+)", text)}
    return {"cpu_model": model, "simd": sorted(f for f in SIMD if f in flags), "physical_cores": len(physical) or None, "logical_cores": len(re.findall(r"(?m)^processor\s*:", text)) or None}


def parse_meminfo(text: str) -> dict:
    g = lambda k: next((int(m.group(1)) * 1024 for m in re.finditer(rf"(?m)^{k}:\s+(\d+) kB", text)), None)  # noqa: E731
    return {"mem_total_bytes": g("MemTotal"), "mem_available_bytes": g("MemAvailable")}


def cgroup_limits() -> dict:
    cpu, mem = _read("/sys/fs/cgroup/cpu.max").strip(), _read("/sys/fs/cgroup/memory.max").strip()
    return {"cgroup_cpu_max": cpu or None, "cgroup_memory_max": None if mem in ("", "max") else mem}


def gpu() -> str:
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, timeout=10).stdout.strip()
            if out:
                return out.splitlines()[0]
        except (OSError, subprocess.SubprocessError):
            pass
    return "none"


def sha256_file(path: str, limit: int = 8_000_000_000) -> str | None:
    p = Path(path)
    if not p.is_file() or p.stat().st_size > limit:
        return None
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def cpu_busy_fraction(stat_before: str, stat_after: str) -> float | None:
    """Share of the CPU time that was not idle between two reads of /proc/stat (first line)."""
    def parse(t: str) -> tuple[int, int] | None:
        m = re.match(r"cpu\s+(.+)", t)
        if not m:
            return None
        v = [int(x) for x in m.group(1).split()[:8]]
        return sum(v), v[3] + (v[4] if len(v) > 4 else 0)

    a, b = parse(stat_before), parse(stat_after)
    if not a or not b or b[0] == a[0]:
        return None
    return round(1 - (b[1] - a[1]) / (b[0] - a[0]), 3)


def quantisation(name: str) -> str:
    m = re.search(r"(Q\d_[A-Z0-9_]+|Q\d_\d|F16|BF16|IQ\d_[A-Z]+)", name, re.I)
    return m.group(1).upper() if m else "unbekannt"


def probe(model: str = "", runtime_rev: str = "", context: int | None = None, cpuinfo: str | None = None, meminfo: str | None = None, hash_model: bool = True) -> dict:
    env = {"profile_kind": "Cloud-Hardwareprofil (keine Kundenhardware)", **parse_cpuinfo(cpuinfo if cpuinfo is not None else _read("/proc/cpuinfo")), **parse_meminfo(meminfo if meminfo is not None else _read("/proc/meminfo")),
           **cgroup_limits(), "gpu": gpu(), "runtime_revision": runtime_rev or os.environ.get("RUNTIME_REV", ""), "context": context, "os_cpus_visible": os.cpu_count()}
    if model:
        env.update({"model_file": Path(model).name, "model_sha256": sha256_file(model) if hash_model else None, "quantisation": quantisation(Path(model).name)})
    return env


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--model", default="")
    p.add_argument("--runtime-rev", default="")
    p.add_argument("--context", type=int, default=None)
    a = p.parse_args(argv)
    print(json.dumps(probe(a.model, a.runtime_rev, a.context), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
