"""research/moe/qwen4_lite.py: properties of the two blocks, and exact parity with the original Qwen4 code of transformers where it is installed.
Needs torch (the cloud runners have it; the development machine does not and skips)."""

import sys
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "research" / "moe"))
import qwen4_lite as q  # noqa: E402


def rand(*shape, seed=0):
    return torch.randn(*shape, generator=torch.Generator().manual_seed(seed))


def test_delta_rule_writes_and_reads_an_association():
    k = q.l2norm(rand(1, 1, 1, 8))
    v = rand(1, 1, 1, 5, seed=1)
    out, s = q.gated_delta_rule(k, k, v, torch.zeros(1, 1, 1), torch.ones(1, 1, 1), qk_norm=False)
    assert torch.allclose(s[0, 0].T @ k[0, 0, 0], v[0, 0, 0], atol=1e-5)  # beta 1, no decay: the state returns the written value for that key


def test_delta_rule_overwrites_instead_of_adding():
    k = q.l2norm(rand(1, 1, 1, 8))
    v1, v2 = rand(1, 1, 1, 5, seed=1), rand(1, 1, 1, 5, seed=2)
    _, s = q.gated_delta_rule(k, k, v1, torch.zeros(1, 1, 1), torch.ones(1, 1, 1), qk_norm=False)
    _, s = q.gated_delta_rule(k, k, v2, torch.zeros(1, 1, 1), torch.ones(1, 1, 1), state=s, qk_norm=False)
    assert torch.allclose(s[0, 0].T @ k[0, 0, 0], v2[0, 0, 0], atol=1e-5)  # the second write replaced the first (linear attention would give v1 + v2)


def test_decay_forgets_and_zero_beta_writes_nothing():
    k, v = rand(1, 3, 2, 8), rand(1, 3, 2, 4, seed=1)
    _, s = q.gated_delta_rule(k, k, v, torch.zeros(1, 3, 2), torch.zeros(1, 3, 2))
    assert s.abs().max() == 0
    _, s1 = q.gated_delta_rule(k, k, v, torch.zeros(1, 3, 2), torch.full((1, 3, 2), 0.7))
    _, s2 = q.gated_delta_rule(k, k, v, torch.full((1, 3, 2), -5.0), torch.full((1, 3, 2), 0.7))
    assert s2.abs().mean() < s1.abs().mean()


def test_streaming_in_pieces_equals_one_pass_and_state_size_is_constant():
    b, t, h, dk, dv = 2, 12, 3, 8, 6
    qq, kk, vv = rand(b, t, h, dk), rand(b, t, h, dk, seed=1), rand(b, t, h, dv, seed=2)
    g, beta = -torch.rand(b, t, h, generator=torch.Generator().manual_seed(3)), torch.rand(b, t, h, generator=torch.Generator().manual_seed(4))
    full, sf = q.gated_delta_rule(qq, kk, vv, g, beta)
    o1, s1 = q.gated_delta_rule(qq[:, :5], kk[:, :5], vv[:, :5], g[:, :5], beta[:, :5])
    o2, s2 = q.gated_delta_rule(qq[:, 5:], kk[:, 5:], vv[:, 5:], g[:, 5:], beta[:, 5:], state=s1)
    assert torch.allclose(torch.cat([o1, o2], 1), full, atol=1e-5) and torch.allclose(s2, sf, atol=1e-5)
    assert s1.shape == s2.shape == (b, h, dk, dv)


def test_moe_shared_expert_only_when_routed_experts_are_zero():
    m = q.SharedGatedMoE(8, 6, 6, experts=4, topk=2)
    for p in (m.experts_gate_up, m.experts_down):
        torch.nn.init.zeros_(p)
    x = rand(2, 5, 8)
    flat = x.reshape(-1, 8)
    shared = m.shared_down_proj(torch.nn.functional.silu(m.shared_gate_proj(flat)) * m.shared_up_proj(flat))
    assert torch.allclose(m(x).reshape(-1, 8), torch.sigmoid(m.shared_expert_gate(flat)) * shared, atol=1e-6)


def test_moe_routing_selects_topk_and_gates_sum_to_one():
    m = q.SharedGatedMoE(8, 6, 6, experts=6, topk=3)
    val, idx = m.route(rand(10, 8))
    assert idx.shape == (10, 3) and torch.allclose(val.sum(-1), torch.ones(10), atol=1e-5)


def test_parity_with_original_qwen4_moe_block():
    mod = pytest.importorskip("transformers.models.qwen4_moe.modeling_qwen4_moe")
    cfg_mod = pytest.importorskip("transformers.models.qwen4_moe.configuration_qwen4_moe")
    cfg = cfg_mod.Qwen4MoeTextConfig(hidden_size=32, moe_intermediate_size=16, shared_expert_intermediate_size=24, num_experts=8, num_experts_per_tok=3)
    ref = mod.Qwen4MoeTextSparseMoeBlock(cfg).eval()
    g = torch.Generator().manual_seed(7)
    with torch.no_grad():
        for p in ref.parameters():
            p.copy_(torch.randn(p.shape, generator=g) * 0.2)
    mine = q.SharedGatedMoE(32, 16, 24, experts=8, topk=3).eval()
    mine.load_qwen4_block({k: v for k, v in ref.state_dict().items()})
    x = rand(2, 7, 32, seed=11)
    with torch.no_grad():
        assert torch.allclose(mine(x), ref(x), atol=1e-5), (mine(x) - ref(x)).abs().max()


def test_parity_with_original_gated_delta_rule():
    mod = pytest.importorskip("transformers.models.qwen4_moe.modeling_qwen4_moe")
    b, t, h, dk, dv = 2, 9, 3, 8, 6
    qq, kk, vv = rand(b, t, h, dk), rand(b, t, h, dk, seed=1), rand(b, t, h, dv, seed=2)
    g, beta = -torch.rand(b, t, h, generator=torch.Generator().manual_seed(3)), torch.rand(b, t, h, generator=torch.Generator().manual_seed(4))
    ref, rs = mod.torch_recurrent_gated_delta_rule(qq, kk, vv, g, beta, output_final_state=True, use_qk_l2norm_in_kernel=True)
    out, s = q.gated_delta_rule(qq, kk, vv, g, beta)
    assert torch.allclose(out, ref.float(), atol=1e-5) and torch.allclose(s, rs, atol=1e-5)
