"""Hardware profile manager of the one Vyvy engine.

Reads the profiles from core/profiles.json (no memory class is hard-coded), detects the host, and decides whether a model package fits a profile. The AI budget is the
SUM of everything the AI side keeps in memory at the same time: weights, context cache, inference buffers, the file cache attributed to the model, the draft model
and every other AI component that is active together (OCR, audio, vision, embeddings). Nothing is silently downgraded: a package that does not fit is refused with
the numbers, and a smaller profile is only OFFERED when it is released.

GB is 10^9 bytes, GiB is 2^30 bytes; reports name the unit.
"""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

GB = 10**9
GIB = 2**30
ISA_FLAGS = ("sse4_2", "avx", "avx2", "fma", "f16c", "bmi2", "avx512f", "avx512bw", "avx512vl", "avx512_vnni", "avx_vnni", "avx512_bf16", "amx_tile", "amx_int8", "neon", "asimd", "asimddp", "i8mm", "sve", "sve2")
_WINDOWS_FEATURES = {38: "sse4_2", 39: "avx", 40: "avx2", 41: "avx512f", 43: "asimddp", 46: "sve", 66: "i8mm"}  # IsProcessorFeaturePresent ids; AVX-VNNI has none, so it stays unknown (absent) there
PROFILES_FILE = Path(__file__).resolve().parent.parent / "core" / "profiles.json"
RAM_TOLERANZ = 0.9  # what an "8 GB" machine reports is less than 8.0 x 10^9 bytes (reserved graphics memory, firmware): a class fits from 90 % of its target, the same tolerance for the choice of the class and for install_check
RESERVE_FOR_PARTNER_APP_BYTES = 2 * GB  # operating system, database and partner application on the same machine (conservative planning value, to be measured)


@dataclass(frozen=True)
class Profile:
    key: str
    label: str
    ai_budget_bytes: int
    target_system_ram_bytes: int
    min_tokens_per_s: float
    context_tokens: int
    concurrent_users: int
    released: bool = False
    planned: bool = False
    target_avg_tokens_per_s: float | None = None
    native_context_target_tokens: tuple[int, ...] = ()
    warm_ttft_target_ms: int | None = None


@dataclass(frozen=True)
class Host:
    ram_bytes: int | None
    cpu_model: str
    physical_cores: int | None
    logical_cores: int | None
    flags: tuple[str, ...] = ()
    gpu: str | None = None
    vram_bytes: int | None = None
    os: str = ""


@dataclass
class Package:
    """What one model package keeps in memory when it runs. Every field is bytes that were measured or computed from the model, never guessed."""

    name: str
    weights: int
    kv_cache_per_token: int
    context_tokens: int
    inference_buffers: int
    file_cache: int = 0
    draft_model: int = 0
    components: dict[str, int] = field(default_factory=dict)  # ocr, audio, vision, embeddings, ... that are active at the same time
    concurrent_users: int = 1

    def total(self) -> int:
        kv = self.kv_cache_per_token * self.context_tokens * self.concurrent_users
        return self.weights + kv + self.inference_buffers + self.file_cache + self.draft_model + sum(self.components.values())

    def parts(self) -> dict[str, int]:
        return {"weights": self.weights, "kv_cache": self.kv_cache_per_token * self.context_tokens * self.concurrent_users, "inference_buffers": self.inference_buffers,
                "file_cache": self.file_cache, "draft_model": self.draft_model, **self.components}


def load_profiles(path: Path = PROFILES_FILE) -> dict[str, Profile]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for key, p in doc["profiles"].items():
        out[key] = Profile(key, p["label"], int(p["ai_budget_gb"] * GB), int(p["target_system_ram_gb"] * GB), p["min_tokens_per_s"], p["context_tokens"], p["concurrent_users"],
                           bool(p.get("released", False)), bool(p.get("planned", False)),
                           p.get("target_avg_tokens_per_s"), tuple(p.get("native_context_target_tokens", ())), p.get("warm_ttft_target_ms"))
    return out


def windows_flags(present=None) -> tuple[str, ...]:
    """The instruction sets the operating system reports as usable (IsProcessorFeaturePresent): the check a binary needs BEFORE it is loaded, so that an older processor never meets an illegal instruction. `present`
    is injectable for tests. Unknown stays absent."""
    if present is None:
        try:
            import ctypes

            present = ctypes.windll.kernel32.IsProcessorFeaturePresent  # type: ignore[attr-defined]
        except (AttributeError, OSError, ImportError):
            return ()
    found = set()
    for pf, name in _WINDOWS_FEATURES.items():
        try:
            if present(pf):
                found.add(name)
        except OSError:
            pass
    if "avx2" in found:
        found.add("fma")  # every processor with AVX2 has FMA3 (Haswell and Excavator onward); the OS call has no separate id
    return tuple(sorted(found))


def windows_memory_status(call=None) -> dict | None:
    """The memory of the whole machine as Windows reports it (GlobalMemoryStatusEx), in bytes: installed `total`, `available` (ullAvailPhys: free plus standby pages, what can be given without
    writing anything out), `commit_limit` and `commit_available` (ullTotalPageFile, ullAvailPageFile: RAM plus page file) and the memory `load` in percent. Only read and reported (owner's order
    18.12.2026: measure first); the mode choice does not use it. `call` is injectable for tests; None where the call is missing (not Windows) or fails."""
    try:
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong), ("tpf", ctypes.c_ulonglong), ("apf", ctypes.c_ulonglong), ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("ext", ctypes.c_ulonglong)]

        st = Status()
        st.length = ctypes.sizeof(Status)
        if (call or ctypes.windll.kernel32.GlobalMemoryStatusEx)(ctypes.byref(st)):  # type: ignore[attr-defined]
            return {"total": int(st.total), "available": int(st.avail), "commit_limit": int(st.tpf), "commit_available": int(st.apf), "load": int(st.load)}
    except (AttributeError, OSError, ImportError):
        pass
    return None


def windows_ram_bytes() -> int | None:
    s = windows_memory_status()
    return s["total"] if s else None


def detect_host() -> Host:
    """Best-effort facts of this machine; every field that cannot be read stays None or empty and is reported as unknown, never guessed."""
    ram = cpu = None
    flags: tuple[str, ...] = ()
    phys = None
    logical = os.cpu_count()
    system = platform.system()
    try:
        if system == "Linux":
            mem = Path("/proc/meminfo").read_text()
            m = re.search(r"MemTotal:\s+(\d+) kB", mem)
            ram = int(m.group(1)) * 1024 if m else None
            info = Path("/proc/cpuinfo").read_text()
            m = re.search(r"model name\s*:\s*(.+)", info)
            cpu = m.group(1).strip() if m else None
            m = re.search(r"flags\s*:\s*(.+)", info)
            flags = tuple(sorted(set(x for x in (m.group(1).split() if m else []) if x in ISA_FLAGS) | set(x for x in (re.search(r"^Features\s*:\s*(.+)$", info, re.M).group(1).split() if re.search(r"^Features\s*:\s*(.+)$", info, re.M) else []) if x in ISA_FLAGS)))  # x86: flags, ARM: Features
            ids = {(a, b) for a, b in re.findall(r"physical id\s*:\s*(\d+)\n(?:.*\n)*?core id\s*:\s*(\d+)", info)}
            phys = len(ids) or None
        elif system == "Darwin":
            ram = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout.strip())
            cpu = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip() or None
            phys = int(subprocess.run(["sysctl", "-n", "hw.physicalcpu"], capture_output=True, text=True).stdout.strip())
            found = set()
            for key, name in (("hw.optional.neon", "neon"), ("hw.optional.arm.FEAT_DotProd", "asimddp"), ("hw.optional.arm.FEAT_I8MM", "i8mm"), ("hw.optional.avx2_0", "avx2"), ("hw.optional.avx512f", "avx512f")):
                if subprocess.run(["sysctl", "-n", key], capture_output=True, text=True).stdout.strip() == "1":
                    found.add(name)
            flags = tuple(sorted(found))
        elif system == "Windows":
            flags = windows_flags()
            ram = windows_ram_bytes()
    except (OSError, ValueError):
        pass
    return Host(ram, cpu or platform.processor() or "unknown", phys, logical, flags, None, None, f"{system} {platform.release()}")


def memory_report(profile: Profile, pkg: Package) -> dict:
    total = pkg.total()
    return {"profile": profile.key, "unit": "decimal GB (10^9 bytes)", "package": pkg.name, "parts_gb": {k: round(v / GB, 3) for k, v in pkg.parts().items()},
            "total_gb": round(total / GB, 3), "total_gib": round(total / GIB, 3), "budget_gb": profile.ai_budget_bytes / GB, "fits": total <= profile.ai_budget_bytes,
            "free_gb": round((profile.ai_budget_bytes - total) / GB, 3)}


def decide(host: Host, profiles: dict[str, Profile], profile_key: str, pkg: Package) -> dict:
    """Accept, or refuse with the reason. A smaller released profile is offered, never applied silently."""
    prof = profiles[profile_key]
    rep = memory_report(prof, pkg)
    reasons = []
    if not rep["fits"]:
        reasons.append(f"AI memory {rep['total_gb']} GB exceeds the {prof.label} budget of {rep['budget_gb']} GB")
    if host.ram_bytes is None:
        reasons.append("system RAM unknown: refused until it is measured")
    elif host.ram_bytes - RESERVE_FOR_PARTNER_APP_BYTES < pkg.total():
        reasons.append(f"system RAM {host.ram_bytes / GB:.1f} GB leaves {(host.ram_bytes - RESERVE_FOR_PARTNER_APP_BYTES) / GB:.1f} GB after the {RESERVE_FOR_PARTNER_APP_BYTES / GB:.0f} GB "
                       f"reserve for system, database and partner application, the package needs {pkg.total() / GB:.1f} GB")
    offers = sorted((p.key for p in profiles.values() if p.released and p.ai_budget_bytes < prof.ai_budget_bytes and p.key != profile_key), key=lambda k: -profiles[k].ai_budget_bytes)
    return {"accepted": not reasons, "reasons": reasons, "report": rep, "offer_released_smaller_profiles": offers if reasons else [], "silent_downgrade": False}


def context_sweep(profile: Profile, base: Package, contexts: tuple[int, ...] = (4096, 8192, 16384, 32768, 65536), measured_total: dict[int, int] | None = None) -> list[dict]:
    """The whole AI memory at each context size against the profile budget. A value from a measurement (peak memory of the process at that fill level) is marked 'measured', a value
    computed from the per-token cache size is marked 'computed': computed values never stand in for a measurement in a release report."""
    rows = []
    for c in contexts:
        pkg = Package(base.name, base.weights, base.kv_cache_per_token, c, base.inference_buffers, base.file_cache, base.draft_model, dict(base.components), base.concurrent_users)
        if measured_total and c in measured_total:
            total, src = measured_total[c], "measured"
        else:
            total, src = pkg.total(), "computed"
        rows.append({"context_tokens": c, "total_gb": round(total / GB, 3), "budget_gb": profile.ai_budget_bytes / GB, "fits": total <= profile.ai_budget_bytes, "source": src,
                     "free_gb": round((profile.ai_budget_bytes - total) / GB, 3)})
    return rows


def measured_peaks(path: str | None = None) -> list[dict]:
    """Measured process memory peaks (core/measured_memory.json): the source of every 'measured' value in a context sweep."""
    import json
    from pathlib import Path

    p = Path(path) if path else Path(__file__).resolve().parent.parent / "core" / "measured_memory.json"
    return json.loads(p.read_text(encoding="utf-8"))["measurements"]


def fits_budget(profile: Profile, model: str, context: int, kv: str, repack: bool, ubatch: int = 128, extra_components_bytes: int = 0) -> dict:
    """Does a measured configuration fit the class budget? No measurement for exactly this combination means `unmeasured`: nothing is assumed."""
    for m in measured_peaks():
        if (m["model"], m["context"], m["kv"], m["repack"], m["ubatch"]) == (model, context, kv, repack, ubatch):
            total = int(m["peak_gb"] * GB) + extra_components_bytes
            return {"measured": True, "total_gb": round(total / GB, 3), "budget_gb": profile.ai_budget_bytes / GB, "fits": total <= profile.ai_budget_bytes, "tokens_per_s_at_depth": m["tokens_per_s_at_depth"], "run": m["run"]}
    return {"measured": False, "fits": None}


def available_bytes() -> int | None:
    """What the system says it can give without swapping (Linux: MemAvailable); None where this is not read the same way (the mode choice then decides on the installed memory alone)."""
    try:
        for line in open("/proc/meminfo", encoding="utf-8"):
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except OSError:
        return None
    return None
