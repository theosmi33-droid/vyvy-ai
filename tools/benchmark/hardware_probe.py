#!/usr/bin/env python3
"""What machine is this? Standard library only, Windows, Linux and macOS, no network, no personal data (no host name, no user name, no address): CPU model, architecture, physical and virtual cores, memory, the
SIMD instruction sets that matter for inference, and the limits of a container (cgroup). Optionally a memory read bandwidth measured with a small own loop; without a compiler or numpy the value stays
null and the method says why. A value that cannot be read is null, never a guess.

    python tools/benchmark/hardware_probe.py [--bandwidth] [--out probe.json]
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import subprocess
import sys
import time
from pathlib import Path

SIMD_WANTED = ("sse4_2", "avx", "avx2", "fma", "f16c", "avx512f", "avx512bw", "avx512vl", "avx512_vnni", "avx_vnni", "avx512_bf16", "amx_tile", "neon", "asimd", "asimddp", "sdot", "i8mm", "sve", "sve2", "bf16")
_ALIASES = {"avx512vnni": "avx512_vnni", "avx_vnni": "avx_vnni", "asimddp": "sdot", "avx512vbmi": "avx512vbmi"}


def _run(argv: list[str], timeout: int = 10) -> str:
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _linux() -> dict:
    info = Path("/proc/cpuinfo").read_text(errors="replace") if Path("/proc/cpuinfo").exists() else ""
    model = next((m.group(1).strip() for m in re.finditer(r"^(?:model name|Model name|Hardware|cpu model)\s*:\s*(.+)$", info, re.M)), None) or next((m.group(1).strip() for m in re.finditer(r"^Model name:\s*(.+)$", _run(["lscpu"]), re.M)), None)
    flags = set()
    for m in re.finditer(r"^(?:flags|Features)\s*:\s*(.+)$", info, re.M):
        flags |= set(m.group(1).split())
    pairs = {(m.group(1), m.group(2)) for m in re.finditer(r"^physical id\s*:\s*(\d+)\n(?:.*\n)*?core id\s*:\s*(\d+)", info, re.M)}
    phys = len(pairs) or None
    if phys is None:
        out = _run(["lscpu", "-p=CORE,SOCKET"])
        rows = {tuple(line.split(",")) for line in out.splitlines() if line and not line.startswith("#")}
        phys = len(rows) or None
    mem = re.search(r"^MemTotal:\s*(\d+)\s*kB", Path("/proc/meminfo").read_text(), re.M) if Path("/proc/meminfo").exists() else None
    return {"cpu_model": model, "flags": flags, "physical_cores": phys, "ram_mb": int(mem.group(1)) // 1024 if mem else None}


def _mac() -> dict:
    model = _run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip() or None
    phys = _run(["sysctl", "-n", "hw.physicalcpu"]).strip()
    mem = _run(["sysctl", "-n", "hw.memsize"]).strip()
    flags = set(_run(["sysctl", "-n", "machdep.cpu.features"]).lower().split()) | set(_run(["sysctl", "-n", "machdep.cpu.leaf7_features"]).lower().split())
    for key, name in (("hw.optional.neon", "neon"), ("hw.optional.arm.FEAT_DotProd", "sdot"), ("hw.optional.arm.FEAT_I8MM", "i8mm"), ("hw.optional.arm.FEAT_BF16", "bf16")):
        if _run(["sysctl", "-n", key]).strip() == "1":
            flags.add(name)
    return {"cpu_model": model, "flags": flags, "physical_cores": int(phys) if phys.isdigit() else None, "ram_mb": int(mem) // 2**20 if mem.isdigit() else None}


_WIN_FEATURES = {38: "sse4_2", 39: "avx", 40: "avx2", 41: "avx512f", 43: "sdot", 46: "sve", 66: "i8mm"}  # IsProcessorFeaturePresent ids; AVX-VNNI has none and stays absent (unknown)


def _windows() -> dict:
    """wmic is gone from current Windows 11 builds: PowerShell (Get-CimInstance) first, wmic as the older way. Instruction sets from the operating system's own answer (IsProcessorFeaturePresent)."""
    model = os.environ.get("PROCESSOR_IDENTIFIER")
    phys = None
    ram = None
    out = _run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores | ConvertTo-Json -Compress"], timeout=30)
    try:
        doc = json.loads(out)
        for c in (doc if isinstance(doc, list) else [doc]):
            phys = (phys or 0) + int(c.get("NumberOfCores") or 0)
            model = str(c.get("Name") or model).strip()
    except (ValueError, TypeError):
        out = _run(["wmic", "cpu", "get", "Name,NumberOfCores", "/format:csv"])
        for line in out.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 3 and parts[1].isdigit():
                phys = (phys or 0) + int(parts[1])
                model = parts[2] or model
    mem = _run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory"], timeout=30).strip()
    if mem.isdigit():
        ram = int(mem) // 2**20
    else:
        m = re.search(r"TotalPhysicalMemory=(\d+)", _run(["wmic", "computersystem", "get", "TotalPhysicalMemory", "/value"]))
        ram = int(m.group(1)) // 2**20 if m else None
    flags: set[str] = set()
    try:
        import ctypes

        present = ctypes.windll.kernel32.IsProcessorFeaturePresent  # type: ignore[attr-defined]
        flags = {name for pf, name in _WIN_FEATURES.items() if present(pf)}
        if "avx2" in flags:
            flags.add("fma")
    except (AttributeError, OSError, ImportError):
        pass
    return {"cpu_model": model, "flags": flags, "physical_cores": phys, "ram_mb": ram}


def _cgroup_limits() -> dict:
    out: dict = {"memory_max_mb": None, "cpu_quota_cores": None}
    mem = Path("/sys/fs/cgroup/memory.max")
    if mem.exists():
        v = mem.read_text().strip()
        out["memory_max_mb"] = int(v) // 2**20 if v.isdigit() else None
    cpu = Path("/sys/fs/cgroup/cpu.max")
    if cpu.exists():
        a = cpu.read_text().split()
        if len(a) == 2 and a[0].isdigit() and a[1].isdigit():
            out["cpu_quota_cores"] = round(int(a[0]) / int(a[1]), 2)
    return out


def measure_bandwidth(mb: int = 512, repeats: int = 5) -> tuple[float | None, str]:
    """Read bandwidth in GB/s of ONE process over a buffer far larger than the caches, and the method. numpy (sum of a float32 array) is the only route; without it: null."""
    try:
        import numpy as np
    except ImportError:
        return None, "numpy fehlt: nicht gemessen"
    a = np.ones(mb * 2**20 // 4, dtype=np.float32)
    best = 0.0
    a.sum()
    for _ in range(repeats):
        t = time.perf_counter()
        a.sum()
        best = max(best, a.nbytes / (time.perf_counter() - t) / 1e9)
    return round(best, 1), f"numpy sum über {mb} MB, ein Prozess, beste von {repeats} (ein Kern; kein Ersatz für STREAM mit allen Kernen)"


def probe(bandwidth: bool = False) -> dict:
    system = platform.system()
    base = _linux() if system == "Linux" else _mac() if system == "Darwin" else _windows() if system == "Windows" else {"cpu_model": None, "flags": set(), "physical_cores": None, "ram_mb": None}
    flags = {_ALIASES.get(f, f) for f in (x.lower() for x in base["flags"])}
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "x86_64" if machine in ("x86_64", "amd64") else machine
    rec = {"cpu_model": base["cpu_model"] or platform.processor() or None, "architecture": arch, "physical_cores": base["physical_cores"], "virtual_cores": os.cpu_count(), "ram_mb": base["ram_mb"],
           "simd": sorted(f for f in flags if f in SIMD_WANTED), "os": f"{system} {platform.release()}", "python": sys.version.split()[0], "container_limits": _cgroup_limits()}
    if bandwidth:
        rec["memory_bandwidth_gb_s"], rec["memory_bandwidth_method"] = measure_bandwidth()
    else:
        rec["memory_bandwidth_gb_s"], rec["memory_bandwidth_method"] = None, "nicht angefordert"
    return rec


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bandwidth", action="store_true")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    text = json.dumps(probe(a.bandwidth), ensure_ascii=False, indent=1)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
