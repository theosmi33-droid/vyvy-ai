"""Export tool: the quantisation names are the llama.cpp file types, a failing type is a recorded reason and never an exception, and a missing source stops with a result file."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import research_export as rx  # noqa: E402


def test_the_quantisation_names_are_unique_known_types():
    assert rx.parse_quant("q8_0, Q4_K_M") == ["q8_0", "q4_k_m"]
    for bad in ("q9_9", "q8_0,q8_0"):
        with pytest.raises(SystemExit):
            rx.parse_quant(bad)


def test_the_file_type_numbers_are_the_ones_of_llama_cpp():
    # enum llama_ftype: F16 1, Q8_0 7, Q4_K_M 15, IQ4_XS 30 - a wrong number would quantise to another type under the right name
    assert (rx.FTYPES["f16"], rx.FTYPES["q8_0"], rx.FTYPES["q4_k_m"], rx.FTYPES["iq4_xs"]) == (1, 7, 15, 30)


def test_a_failing_quantisation_is_a_recorded_reason_not_an_exception(tmp_path):
    res = rx.quantise(tmp_path / "missing.gguf", tmp_path / "out.gguf", "q8_0")
    assert res["ok"] is False and res["type"] == "q8_0" and res["reason"]


def test_every_tokenizer_source_is_a_base_with_a_pinned_revision():
    revisions = json.loads((ROOT / "research" / "catalog" / "base_revisions.json").read_text(encoding="utf-8"))["base"]
    assert set(rx.TOKENIZER_SOURCES) <= set(revisions) | set(json.loads((ROOT / "models.json").read_text(encoding="utf-8"))["base"])


def test_without_a_gpu_result_the_tool_writes_a_result_file_and_exits_with_2(tmp_path, monkeypatch):
    monkeypatch.setattr(rx.ri, "kernel_of", lambda task: None)
    code = rx.main(["run", "--task", "T-404-none", "--out", str(tmp_path), "--exp", "EXP-007", "--label", "x", "--run", "1"])
    doc = json.loads((tmp_path / "EXP-007_x_1.json").read_text(encoding="utf-8"))
    assert code == 2 and doc["model_export"]["stage"] == "find" and doc["workflow_run"] == "1"


def test_the_ablation_tool_stops_with_a_result_file_when_there_is_no_source(tmp_path, monkeypatch):
    import research_ablate as ra

    monkeypatch.setattr(ra.ri, "kernel_of", lambda task: None)
    code = ra.main(["run", "--task", "T-404-none", "--out", str(tmp_path), "--exp", "EXP-007", "--label", "ab", "--run", "5"])
    doc = json.loads((tmp_path / "EXP-007_ab_5.json").read_text(encoding="utf-8"))
    assert code == 2 and doc["ablation"]["stage"] == "find" and doc["workflow_run"] == "5"


def test_the_lowbit_tool_stops_with_a_result_file_when_there_is_no_source(tmp_path, monkeypatch):
    import research_lowbit as rl

    monkeypatch.setattr(rl.ri, "kernel_of", lambda task: None)
    code = rl.main(["run", "--task", "T-404-none", "--out", str(tmp_path), "--exp", "EXP-007", "--label", "lb", "--run", "6"])
    doc = json.loads((tmp_path / "EXP-007_lb_6.json").read_text(encoding="utf-8"))
    assert code == 2 and doc["lowbit"]["stage"] == "find" and doc["workflow_run"] == "6"
