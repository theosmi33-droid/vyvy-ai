"""Two building blocks of Qwen4 as small, independent Vyvy code (prototype 1 and 2 of the Qwen4 study; no weights, torch only).

  SharedGatedMoE         sparse MoE with fused expert tensors, top-k softmax routing and an always-on shared expert behind a sigmoid gate
                         (Qwen4: 256 routed experts, 8 per token, one shared expert; here any size). With the shared expert initialised from a dense MLP this is
                         the shape of the Vyvy upcycling (research/moe/micromoe.py "delta": a shared MLP plus routed parts), made the same as Qwen4's.
  gated_delta_rule       linear attention with a constant-size state per head (Gated DeltaNet): decay g, write strength beta, delta-rule correction of what the
                         state already predicts for the key. Memory does not grow with the context, which is what makes long inputs cheap on a CPU.

Both are checked against the original Qwen4 code of transformers where that is installed (tests/test_qwen4_lite.py: exact parity of outputs with copied weights).
Nothing here claims the quality of Qwen4; it is the arithmetic of two blocks, tested.
"""

from __future__ import annotations

import torch
import torch.nn.functional as F
from torch import nn


def l2norm(x: torch.Tensor, eps: float = 1e-6) -> torch.Tensor:
    return x * torch.rsqrt((x * x).sum(-1, keepdim=True) + eps)


def gated_delta_rule(q: torch.Tensor, k: torch.Tensor, v: torch.Tensor, g: torch.Tensor, beta: torch.Tensor, state: torch.Tensor | None = None,
                     qk_norm: bool = True) -> tuple[torch.Tensor, torch.Tensor]:
    """q, k: [B, T, H, dk]; v: [B, T, H, dv]; g: [B, T, H] log of the decay (<= 0); beta: [B, T, H] in (0, 1). Returns (out [B, T, H, dv], state [B, H, dk, dv]).

    Per token:  S <- exp(g) * S;   S <- S + k (beta * (v - S^T k))^T;   out = S^T q / sqrt(dk).
    Passing the returned state as `state` of the next call continues the same sequence (streaming): the state is the only thing carried."""
    b, t, h, dk = q.shape
    dv = v.shape[-1]
    q, k, v, g, beta = (x.float() for x in (q, k, v, g, beta))
    if qk_norm:
        q, k = l2norm(q), l2norm(k)
    q = q / dk**0.5
    s = torch.zeros(b, h, dk, dv, dtype=torch.float32, device=q.device) if state is None else state.float()
    out = torch.empty(b, t, h, dv, dtype=torch.float32, device=q.device)
    for i in range(t):
        s = s * g[:, i].exp()[:, :, None, None]
        pred = torch.einsum("bhkv,bhk->bhv", s, k[:, i])
        s = s + torch.einsum("bhk,bhv->bhkv", k[:, i], (v[:, i] - pred) * beta[:, i, :, None])
        out[:, i] = torch.einsum("bhkv,bhk->bhv", s, q[:, i])
    return out, s


class SharedGatedMoE(nn.Module):
    """hidden [.., H] -> [.., H]. Parameter names follow Qwen4 (gate.weight, experts.gate_up_proj, experts.down_proj, shared_expert.*, shared_expert_gate.weight),
    so a tensor slice of the original (research/qwen4_ingest) loads without renaming."""

    def __init__(self, hidden: int, inter: int, shared_inter: int, experts: int, topk: int, norm_topk: bool = True) -> None:
        super().__init__()
        if not 1 <= topk <= experts:
            raise ValueError("topk must be between 1 and the number of experts")
        self.hidden, self.experts, self.topk, self.norm_topk = hidden, experts, topk, norm_topk
        self.gate = nn.Linear(hidden, experts, bias=False)
        self.experts_gate_up = nn.Parameter(torch.empty(experts, 2 * inter, hidden))
        self.experts_down = nn.Parameter(torch.empty(experts, hidden, inter))
        self.shared_gate_proj = nn.Linear(hidden, shared_inter, bias=False)
        self.shared_up_proj = nn.Linear(hidden, shared_inter, bias=False)
        self.shared_down_proj = nn.Linear(shared_inter, hidden, bias=False)
        self.shared_expert_gate = nn.Linear(hidden, 1, bias=False)
        for p in (self.experts_gate_up, self.experts_down):
            nn.init.normal_(p, std=0.02)

    def route(self, flat: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        probs = F.softmax(self.gate(flat), dtype=torch.float32, dim=-1)
        val, idx = probs.topk(self.topk, dim=-1)
        if self.norm_topk:
            val = val / val.sum(-1, keepdim=True)
        return val.to(flat.dtype), idx

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        shape = x.shape
        flat = x.reshape(-1, self.hidden)
        val, idx = self.route(flat)
        out = torch.zeros_like(flat)
        for e in range(self.experts):
            rows, slot = (idx == e).nonzero(as_tuple=True)
            if rows.numel():
                gate, up = F.linear(flat[rows], self.experts_gate_up[e]).chunk(2, dim=-1)
                y = F.linear(F.silu(gate) * up, self.experts_down[e]) * val[rows, slot, None]
                out.index_add_(0, rows, y.to(out.dtype))
        shared = self.shared_down_proj(F.silu(self.shared_gate_proj(flat)) * self.shared_up_proj(flat))
        out = out + torch.sigmoid(self.shared_expert_gate(flat)) * shared
        return out.reshape(shape)

    def load_qwen4_block(self, sd: dict[str, torch.Tensor]) -> None:
        """Load the tensors of one Qwen4 MoE block (names as in the original, prefix removed). A slice with fewer experts needs matching gate rows."""
        m = {"gate.weight": self.gate.weight, "experts.gate_up_proj": self.experts_gate_up, "experts.down_proj": self.experts_down,
             "shared_expert.gate_proj.weight": self.shared_gate_proj.weight, "shared_expert.up_proj.weight": self.shared_up_proj.weight,
             "shared_expert.down_proj.weight": self.shared_down_proj.weight, "shared_expert_gate.weight": self.shared_expert_gate.weight}
        with torch.no_grad():
            for name, p in m.items():
                p.copy_(sd[name])
