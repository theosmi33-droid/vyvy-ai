"""Adaptive runtime manager: choose the best APPROVED inference candidate for the machine, with a controlled fallback.

One Vyvy engine, several candidates behind one OpenAI-compatible interface. Candidates are builds of open engines from pinned source, for example llama.cpp with its CPU, Vulkan,
OpenVINO, Metal, SYCL or CUDA ggml backend, or an optimised fork. The choice is never made from a memory class alone and never from vendor numbers:

  1. compatibility: SIMD level, GPU or Apple silicon, VRAM, the quantisation of the package, the context the profile needs, MTP only if the package has the head
  2. approval: a candidate is selectable automatically only with an approval for exactly this package on exactly this hardware signature, backed by an acceptance run (the ten office
     tasks, speed and memory protocol, security checks). No approval, no automatic selection.
  3. measurement: among approved and compatible candidates the one with the best measured speed on this hardware signature wins, quality being a precondition, not a trade.
  4. fallback: llama.cpp on the CPU is always the approved baseline; any failure to start, any health failure at run time and any quality gate failure falls back to it, visibly.

Measurements of one hardware signature say nothing about another; a candidate without a measurement for this signature is not preferred over the baseline.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from .hardware import Host, Package, Profile

SIMD_ORDER = ["none", "sse4_2", "avx", "avx2", "avx_vnni", "avx512f", "avx512_vnni", "amx_tile"]  # avx_vnni: 256-bit integer dot product (Intel 12th generation onward, Zen 5), also the class of ARM dot product


def simd_tier(host: Host) -> str:
    best = "none"
    for t in SIMD_ORDER:
        if t in host.flags or (t == "avx2" and "fma" in host.flags and "avx2" in host.flags):
            best = t
    if "neon" in host.flags or "asimd" in host.flags or "apple" in (host.cpu_model or "").lower():
        best = "avx2" if best == "none" else best  # arm64 NEON is treated as the AVX2 class for planning; measurements decide
        if {"asimddp", "i8mm", "sdot"} & set(host.flags) and SIMD_ORDER.index(best) < SIMD_ORDER.index("avx_vnni"):
            best = "avx_vnni"  # ARM dot product is the integer dot-product class
    return best


def signature(host: Host) -> str:
    """Hardware signature of a measurement: CPU model, SIMD tier, core counts, GPU and VRAM class, operating system. Same signature, comparable measurement."""
    raw = "|".join([(host.cpu_model or "?").lower(), simd_tier(host), str(host.physical_cores), str(host.logical_cores), (host.gpu or "-").lower(), str((host.vram_bytes or 0) // 2**30), host.os.split()[0].lower() if host.os else "?"])
    return hashlib.sha256(raw.encode()).hexdigest()[:12]


@dataclass(frozen=True)
class Candidate:
    id: str
    engine: str  # llama.cpp, ik_llama.cpp, strata
    ggml_backend: str  # cpu, vulkan, openvino, metal, cuda, sycl, hip, zendnn
    needs_gpu: bool = False
    min_simd: str = "avx2"
    quants: frozenset[str] = frozenset({"Q4_K_M", "Q5_K_M", "Q6_K", "Q8_0", "Q3_K_M", "Q2_K", "IQ3_XXS", "IQ2_XS"})
    supports_mtp: bool = False
    status: str = "candidate"  # baseline | candidate | parked
    note: str = ""


CANDIDATES: dict[str, Candidate] = {c.id: c for c in [
    Candidate("llama.cpp-cpu", "llama.cpp", "cpu", status="baseline", supports_mtp=True, note="always available, always approved first, the fallback of every other choice"),
    Candidate("litert-lm-cpu", "litert-lm", "cpu", quants=frozenset({"LITERTLM-INT2-INT4-INT8"}), supports_mtp=True, note="Google container format with mixed 2/4/8-bit weights (0.778 GB per token), in-process native interface; faster than llama.cpp on every VM measured; no approval yet: the quality run of the one-engine variant is open"),
    Candidate("llama.cpp-vulkan", "llama.cpp", "vulkan", needs_gpu=True, note="integrated and discrete GPUs of every vendor through Vulkan; to be measured on office hardware"),
    Candidate("llama.cpp-openvino", "llama.cpp", "openvino", note="Intel CPU, integrated GPU and NPU through the OpenVINO backend of llama.cpp; same GGUF; to be measured"),
    Candidate("llama.cpp-metal", "llama.cpp", "metal", needs_gpu=True, min_simd="none", note="Apple silicon"),
    Candidate("ik_llama.cpp-cpu", "ik_llama.cpp", "cpu", note="fork with extra CPU kernels and quantisations (MIT); only standard GGUF types of the package count; to be measured"),
    Candidate("strata", "strata", "cuda/hip/metal", needs_gpu=True, status="parked", note="large-MoE engine for graphics cards; Qwen3.5-4B not listed; parked until a feasibility run shows a product advantage"),
]}


@dataclass(frozen=True)
class Approval:
    candidate: str
    package: str
    signature: str
    evidence: tuple[str, ...]  # run ids or report names: acceptance, speed protocol, memory, security


@dataclass(frozen=True)
class Measurement:
    candidate: str
    package: str
    signature: str
    tokens_per_s: float  # emitted model tokens, single user
    quality_gate_passed: bool


@dataclass
class Decision:
    chosen: str
    fallback: str
    reasons: list[str] = field(default_factory=list)
    considered: dict[str, str] = field(default_factory=dict)  # candidate -> why not / selected


def compatible(c: Candidate, host: Host, profile: Profile, pkg_quant: str, pkg_has_mtp: bool, mtp_wanted: bool) -> str | None:
    """None when the candidate can run this package on this host, else the reason it cannot."""
    if SIMD_ORDER.index(simd_tier(host)) < SIMD_ORDER.index(c.min_simd) and not (c.ggml_backend in ("vulkan", "metal", "cuda", "hip") and host.gpu):
        return f"SIMD level {simd_tier(host)} below {c.min_simd}"
    if c.needs_gpu and not host.gpu and "apple" not in (host.cpu_model or "").lower():
        return "needs a GPU or Apple silicon, none known"
    if pkg_quant not in c.quants:
        return f"quantisation {pkg_quant} not supported by this candidate"
    if mtp_wanted and not (c.supports_mtp and pkg_has_mtp):
        return "MTP wanted but not supported by candidate or package"
    return None


def select(host: Host, profile: Profile, pkg: Package, pkg_quant: str, approvals: list[Approval], measurements: list[Measurement], *, pkg_has_mtp: bool = False, mtp_wanted: bool = False,
           candidates: dict[str, Candidate] = CANDIDATES) -> Decision:
    sig = signature(host)
    base = next(c.id for c in candidates.values() if c.status == "baseline")
    dec = Decision(chosen=base, fallback=base)
    approved = {a.candidate for a in approvals if a.package == pkg.name and a.signature == sig and a.evidence}
    meas = {m.candidate: m for m in measurements if m.package == pkg.name and m.signature == sig and m.quality_gate_passed}
    best, best_tps = base, meas[base].tokens_per_s if base in meas else 0.0
    for c in candidates.values():
        if c.status == "baseline":
            dec.considered[c.id] = "baseline and fallback"
            continue
        why = compatible(c, host, profile, pkg_quant, pkg_has_mtp, mtp_wanted)
        if c.status == "parked":
            why = why or "parked: not evaluated, never automatic"
        elif why is None and c.id not in approved:
            why = "compatible, but not approved for this package on this hardware signature"
        elif why is None and c.id not in meas:
            why = "approved, but no passing measurement on this hardware signature"
        elif why is None and base not in meas:
            why = "no passing baseline measurement on this signature to compare against: baseline stays"
        elif why is None and meas[c.id].tokens_per_s <= best_tps:
            why = f"approved, measured {meas[c.id].tokens_per_s:.1f} tokens/s, not faster than {best} ({best_tps:.1f})"
        if why:
            dec.considered[c.id] = why
        else:
            best, best_tps = c.id, meas[c.id].tokens_per_s
            dec.considered[c.id] = f"selected: {best_tps:.1f} tokens/s measured on signature {sig}"
    dec.chosen = best
    dec.reasons.append(f"hardware signature {sig}; fallback is {base}")
    return dec


def health_fallback(decision: Decision, failure: str) -> Decision:
    """A start failure, health failure or quality-gate failure at run time returns the baseline, with the reason, never silently."""
    return Decision(chosen=decision.fallback, fallback=decision.fallback, reasons=[*decision.reasons, f"fell back from {decision.chosen}: {failure}"], considered=decision.considered)
