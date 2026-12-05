"""The GPU smoke test: its verdict and calibration logic and its skip on a CPU run everywhere; the real steps need a GPU and run in the cloud kernel."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research" / "moe"))

import cuda_smoke as cs  # noqa: E402


def test_the_verdict_needs_every_check_and_at_least_one():
    assert cs.verdict({"a": True, "b": True}) and not cs.verdict({"a": True, "b": False}) and not cs.verdict({})


def test_calibration_names_an_estimate_that_was_too_low_and_one_that_cannot_be_compared():
    low = cs.calibrate(10.0, 12.0)
    assert low["estimate_too_low"] is True and low["ratio_estimate_over_measured"] == 0.83
    assert cs.calibrate(14.0, 7.0)["estimate_too_low"] is False
    assert cs.calibrate(None, 7.0)["ratio_estimate_over_measured"] is None


def test_on_a_cpu_the_test_is_skipped_says_so_and_passes(tmp_path):
    doc = cs.run(None, None, [], collator=None, device=SimpleNamespace(type="cpu"), batch=1, loss_fn=None, aux=0.0, cfg={}, base={}, out=tmp_path)
    assert doc["passed"] is True and "skipped" in doc
    assert json.loads((tmp_path / "cuda_smoke.json").read_text(encoding="utf-8"))["skipped"].startswith("no CUDA")


def test_the_trainer_runs_it_before_the_budget_is_spent_and_stops_with_3():
    src = (ROOT / "research" / "moe" / "upcycle_moe.py").read_text(encoding="utf-8")
    assert "args.smoke" in src and "raise SystemExit(3)" in src and src.index("cuda_smoke.run") < src.index("result = run_training")
