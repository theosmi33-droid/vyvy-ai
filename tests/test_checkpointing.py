"""Checkpoint and resume of a MicroMoE training: an interrupted run that resumes ends where the uninterrupted run ends (tiny model, float32, CPU; skipped without torch)."""

import json
import sys
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("transformers")
pytest.importorskip("safetensors")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research" / "moe"))
import checkpointing as ck  # noqa: E402
import micromoe  # noqa: E402
import micromoe_selftest as st  # noqa: E402
import upcycle_moe  # noqa: E402

CPU = torch.device("cpu")
IDENT = {"base": "tiny", "seed": 0}


class Interrupted(Exception):
    pass


class Dying(ck.Checkpointer):
    """A session that ends right after its n-th checkpoint."""

    def __init__(self, *a, die_after: int, **k):
        super().__init__(*a, **k)
        self.die_after = die_after

    def due(self):
        return True

    def save(self, **k):
        out = super().save(**k)
        if self.saves >= self.die_after:
            raise Interrupted
        return out


def train(checkpointer=None, kind="delta"):
    model, state, _ = st.attached(kind, seed=4)
    rows, held = st.toy_rows(96, 6), st.toy_rows(32, 7)
    result = upcycle_moe.run_training(model, state, rows, held, collator=st.collate, device=CPU, epochs=3, batch=16, accum=2, lr=1e-3, router_lr=3e-3, aux=0.01, seed=0,
                                      log=lambda *a, **k: None, checkpointer=checkpointer)
    return {n: p.detach().clone() for n, p in micromoe.trainable(model).items()}, result


@pytest.mark.parametrize("kind", ["delta", "full"])
@pytest.mark.parametrize("die_after", [1, 3, 4])  # a checkpoint inside the first epoch, at its last step, and at the epoch boundary (three steps per epoch)
def test_an_interrupted_run_resumes_and_ends_where_the_uninterrupted_run_ends(tmp_path, kind, die_after):
    ref, ref_result = train(kind=kind)
    with pytest.raises(Interrupted):
        train(Dying(tmp_path, IDENT, every_s=0, die_after=die_after), kind=kind)
    assert ck.verify(next(iter(sorted(tmp_path.glob("ckpt-*"))))) == (True, "ok")
    got, result = train(ck.Checkpointer(tmp_path, IDENT, every_s=1e9), kind=kind)
    assert result["resumed"] is not None and result["steps"] == ref_result["steps"]
    assert result["history"] == ref_result["history"]
    assert max(float((ref[n] - got[n]).abs().max()) for n in ref) < 1e-6


def test_only_a_verified_checkpoint_of_the_same_run_is_resumed(tmp_path):
    with pytest.raises(Interrupted):
        train(Dying(tmp_path, IDENT, every_s=0, die_after=1))
    folder = next(iter(tmp_path.glob("ckpt-*")))
    with pytest.raises(SystemExit):  # another run (other settings): refused, not silently restarted
        ck.Checkpointer(tmp_path, {**IDENT, "seed": 1}).latest()
    assert ck.Checkpointer(tmp_path, IDENT).latest() == folder
    f = folder / ck.TENSORS
    f.write_bytes(f.read_bytes()[:-1] + bytes([f.read_bytes()[-1] ^ 1]))  # one flipped bit
    assert ck.verify(folder)[0] is False and ck.Checkpointer(tmp_path, IDENT).latest() is None


def test_an_old_checkpoint_is_deleted_only_after_the_new_one_verified(tmp_path):
    c = ck.Checkpointer(tmp_path, IDENT, every_s=0)
    t = {"a": torch.zeros(2)}
    state = {"x": torch.zeros(1), "history": [], "carry": []}
    c.save(tensors=t, best=None, state=state, step=1)
    c.save(tensors=t, best={"a": torch.ones(2)}, state=state, step=2)
    assert [p.name for p in c.folders()] == ["ckpt-2"] and (tmp_path / "LATEST").read_text().strip() == "ckpt-2"
    tensors, best, _ = c.load(c.latest())
    assert torch.equal(best["a"], torch.ones(2)) and torch.equal(tensors["a"], torch.zeros(2))


def test_the_interval_never_lets_saving_take_more_than_a_twentieth_of_the_time(tmp_path):
    now = [0.0]
    c = ck.Checkpointer(tmp_path, IDENT, every_s=60, clock=lambda: now[0])
    assert not c.due()
    now[0] = 61
    assert c.due()
    c.last_save_s, c.last_at = 30.0, 61.0  # a save of thirty seconds (a lane with gigabytes of state)
    now[0] = 61 + 100
    assert not c.due()
    now[0] = 61 + 600
    assert c.due()
