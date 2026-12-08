"""The environment of a measurement is recorded with every benchmark: CPU, cores, instruction sets, memory, limits, model hash."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import env_probe as ep  # noqa: E402

CPU = """processor\t: 0
model name\t: AMD EPYC 7763 64-Core Processor
physical id\t: 0
core id\t: 0
flags\t\t: fpu sse4_2 avx avx2 fma f16c bmi2

processor\t: 1
model name\t: AMD EPYC 7763 64-Core Processor
physical id\t: 0
core id\t: 0
flags\t\t: fpu sse4_2 avx avx2 fma f16c bmi2

processor\t: 2
model name\t: AMD EPYC 7763 64-Core Processor
physical id\t: 0
core id\t: 1
flags\t\t: fpu sse4_2 avx avx2 fma f16c bmi2
"""


def test_cpu_model_cores_and_the_instruction_sets_that_matter():
    r = ep.parse_cpuinfo(CPU)
    assert r["cpu_model"].startswith("AMD EPYC 7763") and r["logical_cores"] == 3 and r["physical_cores"] == 2
    assert r["simd"] == ["avx", "avx2", "f16c", "fma"]  # no avx512 and no amx: a result here says nothing about a machine with them


def test_memory_and_a_busy_fraction_and_the_quantisation_of_a_file_name():
    m = ep.parse_meminfo("MemTotal:       16384000 kB\nMemAvailable:   12000000 kB\n")
    assert m == {"mem_total_bytes": 16384000 * 1024, "mem_available_bytes": 12000000 * 1024}
    assert ep.cpu_busy_fraction("cpu  100 0 100 800 0 0 0 0", "cpu  200 0 200 1000 0 0 0 0") == 0.5
    assert ep.quantisation("qwen3.5-4b-Q4_K_M-mixed-imatrix-de.gguf") == "Q4_K_M" and ep.quantisation("qwen3.5-4b-Q6_K-imatrix-de.gguf") == "Q6_K"


def test_the_probe_labels_itself_as_a_cloud_profile_and_hashes_the_model(tmp_path):
    f = tmp_path / "m-Q5_K_M.gguf"
    f.write_bytes(b"abc")
    r = ep.probe(str(f), "rev123", 4096, cpuinfo=CPU, meminfo="MemTotal: 1000 kB\nMemAvailable: 500 kB\n")
    assert r["profile_kind"].startswith("Cloud-Hardwareprofil") and "keine Kundenhardware" in r["profile_kind"]
    assert r["model_sha256"] == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad" and r["quantisation"] == "Q5_K_M" and r["runtime_revision"] == "rev123" and r["context"] == 4096


def test_an_arm_core_is_identified_by_implementer_and_part_when_cpuinfo_has_no_model_name():
    arm = "processor\t: 0\nBogoMIPS\t: 50.00\nFeatures\t: fp asimd sve i8mm\nCPU implementer\t: 0x41\nCPU part\t: 0xd49\n\nprocessor\t: 1\nFeatures\t: fp asimd sve i8mm\nCPU implementer\t: 0x41\nCPU part\t: 0xd49\n"
    r = ep.parse_cpuinfo(arm)
    assert r["cpu_model"] == "ARM implementer 0x41 part 0xd49" and r["simd"] == ["asimd", "i8mm", "sve"] and r["logical_cores"] == 2
