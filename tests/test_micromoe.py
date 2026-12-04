"""MicroMoE: the structural parts that need no torch run everywhere; the numerical self-test runs in the cloud worker (T-304)."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research" / "moe"))


def test_the_selftest_is_wired_into_worker_and_queue() -> None:
    wf = (ROOT / ".github" / "workflows" / "research-worker.yml").read_text(encoding="utf-8")
    assert "micromoe-selftest" in wf and "research/moe/micromoe_selftest.py" in wf
    q = {t["id"]: t for t in json.loads((ROOT / "research" / "queue.json").read_text(encoding="utf-8"))["tasks"]}
    assert q["T-304-micromoe-selftest"]["params"]["tool"] == "micromoe-selftest"


def test_research_bases_are_pinned_not_floating() -> None:
    pins = json.loads((ROOT / "research" / "catalog" / "base_revisions.json").read_text(encoding="utf-8"))["base"]
    assert all(len(v) == 40 and set(v) <= set("0123456789abcdef") for v in pins.values())


def test_layer_selection() -> None:
    pytest.importorskip("torch")
    import micromoe

    assert micromoe.parse_layers("even", 6) == [0, 2, 4]
    assert micromoe.parse_layers("last:2", 6) == [4, 5]
    assert micromoe.parse_layers("1,3", 6) == [1, 3]
    with pytest.raises(ValueError):
        micromoe.parse_layers("9", 6)
