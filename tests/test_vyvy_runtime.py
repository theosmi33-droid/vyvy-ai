import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import hardware as hw  # noqa: E402
from vyvy_core import runtime_manager as rm  # noqa: E402

PROF = hw.load_profiles()
PKG = hw.Package("qwen3.5-4b-q4_k_m", weights=2_741_000_000, kv_cache_per_token=40_000, context_tokens=4096, inference_buffers=300_000_000)
CPU_PC = hw.Host(8_000_000_000, "Intel Core i5-1235U", 10, 12, ("avx", "avx2", "fma"), None, None, "Windows 11")
IGPU_PC = hw.Host(16_000_000_000, "Intel Core i7-1360P", 12, 16, ("avx", "avx2", "fma"), "Intel Iris Xe", 2_000_000_000, "Windows 11")


def test_signature_separates_hardware_and_is_stable():
    assert rm.signature(CPU_PC) == rm.signature(CPU_PC) and rm.signature(CPU_PC) != rm.signature(IGPU_PC)


def test_without_approval_the_baseline_is_used_even_if_a_candidate_looks_faster():
    sig = rm.signature(CPU_PC)
    meas = [rm.Measurement("llama.cpp-cpu", PKG.name, sig, 12.0, True), rm.Measurement("ik_llama.cpp-cpu", PKG.name, sig, 20.0, True)]
    d = rm.select(CPU_PC, PROF["edge-4gb"], PKG, "Q4_K_M", [], meas)
    assert d.chosen == "llama.cpp-cpu" and "not approved" in d.considered["ik_llama.cpp-cpu"]


def test_an_approved_measured_faster_candidate_is_chosen_only_on_the_same_signature():
    sig = rm.signature(CPU_PC)
    appr = [rm.Approval("ik_llama.cpp-cpu", PKG.name, sig, ("acceptance-run-1", "speed-run-2"))]
    meas = [rm.Measurement("llama.cpp-cpu", PKG.name, sig, 12.0, True), rm.Measurement("ik_llama.cpp-cpu", PKG.name, sig, 17.5, True)]
    assert rm.select(CPU_PC, PROF["edge-4gb"], PKG, "Q4_K_M", appr, meas).chosen == "ik_llama.cpp-cpu"
    other = rm.select(IGPU_PC, PROF["professional-8gb"], PKG, "Q4_K_M", appr, meas)  # approvals and numbers of another machine do not carry over
    assert other.chosen == "llama.cpp-cpu"


def test_quality_gate_failure_and_slower_candidates_do_not_win():
    sig = rm.signature(CPU_PC)
    appr = [rm.Approval("ik_llama.cpp-cpu", PKG.name, sig, ("a",)), rm.Approval("llama.cpp-openvino", PKG.name, sig, ("b",))]
    meas = [rm.Measurement("llama.cpp-cpu", PKG.name, sig, 12.0, True), rm.Measurement("ik_llama.cpp-cpu", PKG.name, sig, 30.0, False), rm.Measurement("llama.cpp-openvino", PKG.name, sig, 9.0, True)]
    d = rm.select(CPU_PC, PROF["edge-4gb"], PKG, "Q4_K_M", appr, meas)
    assert d.chosen == "llama.cpp-cpu" and "no passing measurement" in d.considered["ik_llama.cpp-cpu"] and "not faster" in d.considered["llama.cpp-openvino"]


def test_unsupported_quantisation_and_mtp_requirements_exclude_candidates_and_parked_never_wins():
    sig = rm.signature(IGPU_PC)
    appr = [rm.Approval(c, PKG.name, sig, ("x",)) for c in ("llama.cpp-vulkan", "strata")]
    meas = [rm.Measurement(c, PKG.name, sig, v, True) for c, v in (("llama.cpp-cpu", 10.0), ("llama.cpp-vulkan", 25.0), ("strata", 99.0))]
    d = rm.select(IGPU_PC, PROF["professional-8gb"], PKG, "Q4_K_M", appr, meas)
    assert d.chosen == "llama.cpp-vulkan" and "parked" in d.considered["strata"]
    d2 = rm.select(IGPU_PC, PROF["professional-8gb"], PKG, "Q4_K_M", appr, meas, pkg_has_mtp=True, mtp_wanted=True)
    assert d2.chosen == "llama.cpp-cpu" and "MTP" in d2.considered["llama.cpp-vulkan"]
    d3 = rm.select(IGPU_PC, PROF["professional-8gb"], PKG, "Q5_0", appr, meas)
    assert "quantisation Q5_0 not supported" in d3.considered["llama.cpp-vulkan"]


def test_runtime_failure_falls_back_visibly():
    sig = rm.signature(CPU_PC)
    appr = [rm.Approval("ik_llama.cpp-cpu", PKG.name, sig, ("a",))]
    meas = [rm.Measurement("llama.cpp-cpu", PKG.name, sig, 12.0, True), rm.Measurement("ik_llama.cpp-cpu", PKG.name, sig, 17.5, True)]
    d = rm.select(CPU_PC, PROF["edge-4gb"], PKG, "Q4_K_M", appr, meas)
    f = rm.health_fallback(d, "server did not answer the health check within 60 s")
    assert d.chosen == "ik_llama.cpp-cpu" and f.chosen == "llama.cpp-cpu" and "fell back from ik_llama.cpp-cpu" in f.reasons[-1]
