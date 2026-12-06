"""Progressive expert quantisation with router fine-tuning (tiny model on the CPU; skipped without torch)."""

import sys
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("transformers")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research" / "moe"))
import gemq_router as gq  # noqa: E402
import lowbit_ladder as ladder  # noqa: E402
import micromoe  # noqa: E402
import micromoe_selftest as st  # noqa: E402
import upcycle_moe  # noqa: E402

CPU = torch.device("cpu")


def snapshot(model):
    return {n: p.detach().clone() for n, p in model.named_parameters()}


def test_only_the_routers_train_and_the_flags_come_back():
    model, state, _ = st.attached("delta", seed=5, layers="even")
    flags = {n: p.requires_grad for n, p in model.named_parameters()}
    before = snapshot(model)
    train, held = st.toy_rows(64, 1), st.toy_rows(32, 2)
    with gq.only_routers_train(model):
        assert {n for n, p in model.named_parameters() if p.requires_grad} == {n for n in before if ".router." in n}
    gq.finetune_router(model, state, train, held, collator=st.collate, device=CPU, epochs=2, batch=16, accum=1, lr=3e-3, aux=0.01, seed=0)
    after = snapshot(model)
    assert {n: p.requires_grad for n, p in model.named_parameters()} == flags
    assert any(not torch.equal(before[n], after[n]) for n in before if ".router." in n)
    assert all(torch.equal(before[n], after[n]) for n in before if ".router." not in n)  # experts, base and embeddings untouched


@pytest.mark.parametrize("kind", ["delta", "full"])
def test_the_progressive_stages_round_from_the_original_weights_tune_the_routers_and_restore_everything(kind):
    model, state, _ = st.attached(kind, seed=6, layers="even")
    train, held = st.toy_rows(64, 1), st.toy_rows(32, 2)
    loader = torch.utils.data.DataLoader(held, batch_size=16, collate_fn=st.collate)
    before = snapshot(model)
    seen = []

    def measure():
        return {"accuracy": -upcycle_moe.eval_loss(model, state, loader, CPU)}

    def run_pass():
        with torch.no_grad():
            for b in loader:
                state.mask = b["attention_mask"]
                model(**b)
        state.mask = None

    def tune():
        e0 = {n: p.detach().clone() for n, p in model.named_parameters() if ".router." not in n}
        r0 = {n: p.detach().clone() for n, p in model.named_parameters() if ".router." in n}
        out = gq.finetune_router(model, state, train, held, collator=st.collate, device=CPU, epochs=1, batch=16, accum=1, lr=3e-3, aux=0.01, seed=0)
        assert all(torch.equal(e0[n], p) for n, p in model.named_parameters() if ".router." not in n)
        seen.append(any(not torch.equal(r0[n], p) for n, p in model.named_parameters() if ".router." in n))
        return out

    res = gq.progressive(model, state, options=["int4", "int3", "int2", "ternary", "binary"], budgets=[3.0, 1.6], measure=measure, tune=tune, run_pass=run_pass)
    assert [r["stage"] for r in res["rows"]] == ["16bit", "gemq@3.0", "gemq@1.6"] and all(seen) and len(seen) == 2
    r = res["rows"]
    assert r[1]["average_bits_of_experts"] <= 3.0 + 1e-9 and r[2]["average_bits_of_experts"] <= 1.6 + 1e-9
    assert r[2]["average_bits_of_experts"] < r[1]["average_bits_of_experts"]
    assert all(r[i]["accuracy_before_router_tuning"] is not None and r[i]["accuracy_after_router_tuning"] is not None for i in (1, 2))
    after = snapshot(model)
    assert all(torch.equal(before[n], after[n]) for n in before)  # the experts and the routers are as they were
    assert micromoe.moe_modules(model) and ladder.items_of(model, "experts")
