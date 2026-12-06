"""Token statistics, phase timing and the profiler of a MicroMoE training step (tiny model on the CPU; skipped without torch)."""

import sys
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("transformers")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research" / "moe"))
import lean_loss  # noqa: E402
import micromoe  # noqa: E402
import micromoe_selftest as st  # noqa: E402
import profile_steps as ps  # noqa: E402


def test_the_token_statistics_find_the_prompt_all_sentences_share():
    prefix = list(range(90))
    rows = [{"input_ids": prefix + [200 + i, 300 + i, 400 + i], "labels": [-100] * 91 + [300 + i, 400 + i]} for i in range(20)]
    s = ps.token_stats(rows)
    assert s["common_start_tokens"] == 90 and s["mean_tokens"] == 93.0 and s["common_start_share"] == pytest.approx(0.968, abs=1e-3)
    assert s["mean_labelled_tokens"] == 2.0 and s["labelled_share"] == pytest.approx(2 / 93, abs=1e-3)


@pytest.mark.parametrize("loss", ["full", "selective"])
def test_the_profile_times_the_phases_and_changes_nothing(loss):
    model, state, _ = st.attached("delta", seed=3)
    before = {n: p.detach().clone() for n, p in model.named_parameters()}
    out = ps.profile(model, state, st.toy_rows(40, 2), collator=st.collate, device=torch.device("cpu"), batch=4, loss_fn=lean_loss.LOSSES[loss], aux=0.01, steps=3)
    assert out["steps"] == 3 and out["forward_and_loss_s"] > 0 and out["backward_s"] > 0 and out["real_tokens_per_s"] > 0
    assert out["padding_share"] == 0.0 and len(out["top_operators"]) > 0 and {"op", "calls", "cpu_ms"} <= set(out["top_operators"][0])
    assert all(torch.equal(before[n], p) for n, p in model.named_parameters())
    assert all(p.grad is None for p in micromoe.trainable(model).values())
