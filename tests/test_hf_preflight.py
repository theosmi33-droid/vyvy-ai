import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import hf_preflight as h  # noqa: E402

SHA = "a" * 40
SIB = [{"rfilename": "config.json", "size": 4000}, {"rfilename": "LICENSE", "size": 11000},
       {"rfilename": "model-00001-of-00033.safetensors", "size": 3_990_000_000}, {"rfilename": "q4/Qwen4-Q4_K_M-00002-of-00003.gguf", "size": 27_990_000_000}]


def test_metadata_patterns_select_only_small_files():
    p = h.plan_download(SIB, h.META_PATTERNS, revision=SHA, free_disk=10**9, byte_budget=10**6)
    assert p["ok"] and p["files"] == ["config.json", "LICENSE"] and p["bytes"] == 15000


def test_star_pattern_and_unpinned_revision_are_refused():
    assert not h.plan_download(SIB, ["*"], revision=SHA, free_disk=10**12, byte_budget=10**12)["ok"]
    assert not h.plan_download(SIB, ["config.json"], revision="main", free_disk=10**12, byte_budget=10**12)["ok"]
    assert not h.plan_download(SIB, [], revision=SHA, free_disk=10**12, byte_budget=10**12)["ok"]


def test_too_large_for_disk_or_budget_is_refused_before_download():
    p = h.plan_download(SIB, ["*.gguf"], revision=SHA, free_disk=20 * 10**9, byte_budget=10**12)
    assert not p["ok"] and "disk" in p["why"]
    p = h.plan_download(SIB, ["*.gguf"], revision=SHA, free_disk=10**12, byte_budget=10**9)
    assert not p["ok"] and "byte budget" in p["why"]


def test_unknown_measure_is_a_refusal_not_a_pass():
    assert not h.plan_download(SIB, ["config.json"], revision=SHA, free_disk=None, byte_budget=10**6)["ok"]
    assert not h.plan_download(SIB, ["config.json"], revision=SHA, free_disk=10**9, byte_budget=10**6, free_ram=None, need_ram=10)["ok"]


def test_paid_resource_and_empty_match_are_refused():
    assert not h.plan_download(SIB, ["config.json"], revision=SHA, free_disk=10**9, byte_budget=10**6, paid=True)["ok"]
    assert not h.plan_download(SIB, ["nothing.bin"], revision=SHA, free_disk=10**9, byte_budget=10**6)["ok"]
