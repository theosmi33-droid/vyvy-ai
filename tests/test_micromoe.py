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


def test_smoke_stages_are_queued_and_allowed_by_the_worker() -> None:
    wf = (ROOT / ".github" / "workflows" / "research-worker.yml").read_text(encoding="utf-8")
    q = {t["id"]: t for t in json.loads((ROOT / "research" / "queue.json").read_text(encoding="utf-8"))["tasks"]}
    for task, stage in (("T-308-micromoe-smoke-structure", "structure"), ("T-309-micromoe-smoke-learning", "learning"),
                        ("T-310-micromoe-smoke-distill", "distill")):
        tool = q[task]["params"]["tool"]
        assert tool == f"micromoe-smoke-{stage}" and tool in wf and "--stages \"$stages\"" in wf
        assert q[task]["kind"] == "cpu_tool" and not q[task].get("depends_on")  # no training data needed, the data gate stays untouched


def test_selftest_stages_cover_the_directive() -> None:
    text = (ROOT / "research" / "moe" / "micromoe_selftest.py").read_text(encoding="utf-8")
    for name in ("check_reference", "check_sparse", "check_collapse", "check_seeds", "check_stability", "check_lean_loss", "check_distillation"):
        assert f"def {name}" in text


def test_lean_loss_matches_a_plain_cross_entropy() -> None:
    torch = pytest.importorskip("torch")
    import lean_loss

    torch.manual_seed(0)
    head = torch.nn.Linear(8, 20, bias=False)
    h = torch.randn(11, 8, requires_grad=True)
    y = torch.randint(0, 20, (11,))
    want = torch.nn.functional.cross_entropy(head(h).float(), y)
    want.backward()
    ref_grad = h.grad.clone()
    h.grad = None
    got = lean_loss.chunked_cross_entropy(head, h, y, chunk=4)
    got.backward()
    assert abs(float(got) - float(want)) < 1e-6
    assert torch.allclose(h.grad, ref_grad, atol=1e-6)
    assert float(lean_loss.chunked_cross_entropy(head, h[:0], y[:0])) == 0.0


def test_trainer_paths_point_at_the_repository_root() -> None:
    """upcycle_moe.py lives in research/moe/: its ROOT must be the repository, or data/train and the pinned revisions are not found."""
    import re

    text = (ROOT / "research" / "moe" / "upcycle_moe.py").read_text(encoding="utf-8")
    assert "ROOT = Path(__file__).resolve().parent.parent.parent" in text
    for path in (ROOT / "data" / "train", ROOT / "models.json", ROOT / "research" / "catalog" / "base_revisions.json", ROOT / "runner", ROOT / "training"):
        assert path.exists(), path
    base = json.loads((ROOT / "research" / "catalog" / "base_revisions.json").read_text(encoding="utf-8"))
    assert set(base["base"]) <= set(base["license"]), "every pinned research base needs a recorded licence for the model specification"
    assert re.search(r"def write_spec", text)
