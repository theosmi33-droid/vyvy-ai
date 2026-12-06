"""Low-bit quantisation of a MicroMoE: the rounding, the effective bits with their metadata, the global expert allocation, and that a measurement leaves the model as it was
(tiny model on the CPU; skipped without torch)."""

import sys
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("transformers")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research" / "moe"))
import lowbit as lb  # noqa: E402
import lowbit_ladder as ladder  # noqa: E402
import micromoe_selftest as st  # noqa: E402


def gauss(*shape):
    torch.manual_seed(0)
    return torch.randn(*shape)


def test_the_effective_bits_count_scales_and_masks():
    assert lb.effective_bits("int4", 10 ** 6, group=64) == pytest.approx(4.25)
    assert lb.effective_bits("int8", 10 ** 6, group=128) == pytest.approx(8.125)
    assert lb.effective_bits("ternary", 10 ** 6, group=64) == pytest.approx(1.585 + 0.25, abs=1e-3)
    assert lb.effective_bits("binary", 10 ** 6, group=64) == pytest.approx(1.25)
    assert lb.effective_bits("billm_like", 10 ** 6, group=64) > 2.0  # the mask of the magnitude groups is paid for: this is not the 1.08 bits of the paper
    assert lb.effective_bits("fp16", 1) == 16.0
    with pytest.raises(ValueError):
        lb.effective_bits("int5x", 1)


def test_fewer_bits_mean_more_error_and_the_shape_and_dtype_stay():
    w = gauss(64, 256)
    err = {s: lb.relative_error(w, s) for s in lb.SCHEMES if not s.endswith("_had")}
    assert err["int8"] < err["int4"] < err["int3"] < err["int2"]
    assert err["ternary"] < err["binary"] and err["billm_like"] < err["binary"]
    for s in lb.SCHEMES:
        q = lb.fake_quant(w.half(), s)
        assert q.shape == w.shape and q.dtype == torch.float16
    assert torch.equal(lb.fake_quant(w, "fp16"), w)
    q = lb.fake_quant(w, "ternary", group=64).reshape(-1, 64)
    assert all(len(torch.unique(r)) <= 3 for r in q)
    b = lb.fake_quant(w, "binary", group=64).reshape(-1, 64)
    assert all(len(torch.unique(r)) <= 2 for r in b)
    odd = gauss(5, 7)  # a size that is no multiple of the group
    assert lb.fake_quant(odd, "int4", group=64).shape == odd.shape


def test_the_global_allocation_keeps_the_budget_and_gives_the_important_experts_more_bits():
    errs = {"int4": 0.01, "int3": 0.03, "int2": 0.12, "ternary": 0.15, "binary": 0.4}
    items = [{"name": f"e{i}", "weights": 1000, "error": errs, "importance": imp} for i, imp in enumerate([4.0, 1.0, 0.2, 0.05])]
    cost = {o: lb.effective_bits(o, 10 ** 9) for o in errs}
    last = None
    for budget in (1.25, 1.6, 2.5, 3.2, 4.25):
        a = lb.allocate(items, list(errs), budget)
        assert a["average_bits"] <= budget + 1e-9
        assert last is None or a["weighted_error"] <= last + 1e-12  # more budget never makes it worse
        last = a["weighted_error"]
    mid = lb.allocate(items, list(errs), 2.5)["pick"]
    assert cost[mid["e0"]] >= cost[mid["e3"]]
    assert set(lb.allocate(items, list(errs), 1.25)["pick"].values()) == {"binary"} and set(lb.allocate(items, list(errs), 4.25)["pick"].values()) == {"int4"}
    with pytest.raises(ValueError):
        lb.allocate(items, list(errs), 1.0)


@pytest.mark.parametrize("kind", ["delta", "full"])
def test_a_measurement_leaves_the_model_untouched_and_counts_the_bits_of_the_whole_model(kind):
    model, _state, _ = st.attached(kind, seed=2, layers="even")
    exp = ladder.items_of(model, "experts")
    assert len(exp) == (2 * 4 * 2 if kind == "delta" else 2 * 4 * 3) and all(i["weights"] > 0 for i in exp)
    mlp, lin = ladder.items_of(model, "mlp"), ladder.items_of(model, "linear")
    assert len(lin) > len(mlp) > 0 and not any(".router." in i["name"] or "embed" in i["name"] for i in lin)
    before = {n: p.detach().clone() for n, p in model.named_parameters()}
    schemes = {i["name"]: "ternary" for i in exp}
    with ladder.Applied(exp, schemes):
        changed = sum(not torch.equal(before[n], p) for n, p in model.named_parameters())
        assert changed > 0
    assert all(torch.equal(before[n], p) for n, p in model.named_parameters())
    size = ladder.model_size(model, exp, schemes, 64)
    assert size["bits_of_rounded"] == pytest.approx(lb.effective_bits("ternary", 10 ** 9, group=64), abs=1e-3)
    assert size["bits_overall"] < 16.0 and size["bits_overall"] > size["bits_of_rounded"]


def test_every_scope_picks_its_own_tensors():
    model, _state, _ = st.attached("delta", seed=2, layers="even")
    n = {sc: ladder.items_of(model, sc) for sc in ladder.SCOPE_SCHEMES}
    assert len(n["router"]) == 2 and all(".router." in i["name"] for i in n["router"])
    assert all("embed_tokens" in i["name"] or "lm_head" in i["name"] for i in n["embed"]) and 1 <= len(n["embed"]) <= 2
    assert all(".self_attn." in i["name"] for i in n["attention"]) and len(n["attention"]) > 0
    assert all(".mlp.dense." in i["name"] for i in n["shared"]) and len(n["shared"]) == 2 * 3  # gate, up, down of the two MoE layers
    assert len(n["mlp"]) > len(n["shared"]) and len(n["linear"]) >= len(n["mlp"]) + len(n["attention"]) - len(n["experts"])
    assert not any(".router." in i["name"] or "embed" in i["name"] for i in n["linear"])
    assert len(n["all"]) >= len(n["linear"]) + len(n["embed"])
    full, _s, _ = st.attached("full", seed=2, layers="even")
    assert ladder.items_of(full, "shared") == []


def test_the_hadamard_matrix_is_orthonormal_and_its_own_inverse():
    for n in (2, 8, 64):
        h = lb.hadamard(n)
        assert torch.allclose(h @ h.T, torch.eye(n), atol=1e-5) and torch.equal(h, h.T)
    with pytest.raises(ValueError):
        lb.hadamard(48)
    x = gauss(4, 128)
    assert torch.allclose(lb.rotate_blocks(lb.rotate_blocks(x, 64), 64), x, atol=1e-5)


def test_the_rotation_costs_no_bits_keeps_shape_and_leaves_gaussian_weights_as_they_are():
    torch.manual_seed(1)
    w = torch.randn(128, 256) * 0.02
    for base in ("ternary", "int2", "binary"):
        plain, rotated = lb.relative_error(w, base), lb.relative_error(w, base + "_had")
        assert rotated == pytest.approx(plain, rel=0.08)  # a rotation of i.i.d. Gaussian weights is i.i.d. Gaussian again
    assert lb.effective_bits("ternary_had", 10 ** 6) == lb.effective_bits("ternary", 10 ** 6)
    q = lb.fake_quant(w.half(), "ternary_had")
    assert q.shape == w.shape and q.dtype == torch.float16
    small = gauss(16, 16)  # the last dimension is no multiple of the block: no rotation, the base rounding
    assert torch.equal(lb.fake_quant(small, "ternary_had"), lb.fake_quant(small, "ternary"))


def test_the_rotation_rescues_ternary_and_binary_rounding_of_a_weight_with_huge_channels_but_not_int2():
    """Measured 06.12.2026 on the Colab VM, a weight with every 37th input channel 30 times larger (relative error, plain -> rotated): ternary 0.889 -> 0.118, binary 0.915 -> 0.169,
    int3 0.0402 -> 0.0245, but int2 0.0947 -> 0.1883 (its absmax scale already follows the outliers). The idea of Bonsai 2 holds for the absmean-scaled ternary and binary
    rounding on such a weight; whether it holds for the weights of a real model is decided by the accuracy rows of the low-bit ladder."""
    torch.manual_seed(1)
    w = torch.randn(128, 256) * 0.02
    w[:, ::37] *= 30
    for base in ("ternary", "binary", "int3"):
        assert lb.relative_error(w, base + "_had") < lb.relative_error(w, base)
    assert lb.relative_error(w, "ternary") > 0.5 and lb.relative_error(w, "ternary_had") < 0.2
    assert lb.relative_error(w, "int2_had") > lb.relative_error(w, "int2")
