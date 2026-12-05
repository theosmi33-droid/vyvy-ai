"""Vyvy-DE-MicroMoE: a small sparse mixture-of-experts built from a dense decoder (sparse upcycling).

Own code, no MoE library. Attention, embeddings and norms stay shared and frozen; the feed-forward block of the
chosen layers becomes E experts behind a learned top-k router. Two kinds of expert:

  full   each expert is a copy of the dense MLP and trains in full (sparse upcycling, Komatsuzaki et al.)
  delta  one shared frozen MLP plus a low-rank delta per expert (expert deltas): E experts cost E*r*(inter+hidden)

Both start as the exact function of the dense model: the gates of the selected experts sum to 1 and every expert
starts equal (full) or with a zero delta (delta), so attaching changes no output before training (tested).
Routing is top-k softmax with renormalised gates and a load-balance loss (Switch Transformer: E * sum f_e * P_e).

The module needs torch only; it is imported by research/moe/upcycle_moe.py and by the cloud self-test.
"""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path

import torch
from torch import nn
import torch.nn.functional as F

KINDS = ("full", "delta")


class MoEState:
    """Shared by all MoE layers of one model: the padding mask of the batch, the aux losses, routing statistics."""

    def __init__(self, experts: int) -> None:
        self.experts = experts
        self.mask: torch.Tensor | None = None  # [B, S] 1 = real token; None counts every token
        self.aux: list[torch.Tensor] = []
        self.collect = False
        self.counts: dict[int, torch.Tensor] = {}
        self.router_probs: dict[int, torch.Tensor] = {}
        self.tokens: dict[int, int] = {}

    def reset(self) -> None:
        self.aux = []

    def clear_stats(self) -> None:
        self.counts, self.router_probs, self.tokens = {}, {}, {}


class MoEMLP(nn.Module):
    def __init__(self, dense: nn.Module, layer: int, state: MoEState, *, experts: int, topk: int, kind: str, rank: int,
                 noise: float = 0.0, jitter: float = 0.0, seed: int = 0) -> None:
        super().__init__()
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {KINDS}")
        if not 1 <= topk <= experts:
            raise ValueError("topk must be between 1 and the number of experts")
        self.layer, self.state, self.experts, self.topk, self.kind, self.jitter = layer, state, experts, topk, kind, jitter
        hidden, inter = dense.gate_proj.in_features, dense.gate_proj.out_features
        gen = torch.Generator().manual_seed(seed * 1000 + layer)
        self.router = nn.Linear(hidden, experts, bias=False)
        with torch.no_grad():
            self.router.weight.copy_(torch.randn(experts, hidden, generator=gen) * 0.02)
        self.router.float()
        if kind == "full":
            self.moe_experts = nn.ModuleList()
            for e in range(experts):
                x = copy.deepcopy(dense).float()
                if noise and e:
                    with torch.no_grad():
                        for p in x.parameters():
                            p.add_(torch.randn(p.shape, generator=gen) * noise * p.float().std())
                x.requires_grad_(True)
                self.moe_experts.append(x)
            self.dense = None
        else:
            self.dense = dense
            self.dense.requires_grad_(False)
            self.a = nn.Parameter(torch.randn(experts, inter, rank, generator=gen) / math.sqrt(inter))
            self.b = nn.Parameter(torch.zeros(experts, rank, hidden))
        # The new parts are built on the CPU: put them where the dense layer is (a model on a GPU would otherwise fail at the first forward, 05.12.2026).
        self.to(next(dense.parameters()).device)

    def route(self, flat: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        logits = self.router(flat.float())
        if self.training and self.jitter:
            logits = logits + torch.randn_like(logits) * self.jitter
        probs = F.softmax(logits, dim=-1)
        topv, topi = probs.topk(self.topk, dim=-1)
        gates = topv / topv.sum(-1, keepdim=True)
        return probs, topi, gates

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        shape = x.shape
        flat = x.reshape(-1, shape[-1])
        probs, topi, gates = self.route(flat)
        st = self.state
        mask = st.mask.reshape(-1).to(flat.device).float() if st.mask is not None and st.mask.numel() == flat.shape[0] else None
        counts = torch.zeros_like(probs).scatter_(1, topi, 1.0)
        if mask is None:
            f, p, n = counts.mean(0) / self.topk, probs.mean(0), flat.shape[0]
        else:
            n = mask.sum().clamp(min=1)
            f, p = (counts * mask[:, None]).sum(0) / (n * self.topk), (probs * mask[:, None]).sum(0) / n
        st.aux.append(self.experts * (f * p).sum())
        if st.collect:
            st.counts[self.layer] = st.counts.get(self.layer, 0) + (counts * (mask[:, None] if mask is not None else 1.0)).sum(0).detach().cpu()
            st.tokens[self.layer] = st.tokens.get(self.layer, 0) + int(n)
        if self.kind == "full":
            out = torch.zeros(flat.shape[0], shape[-1], dtype=flat.dtype, device=flat.device)
            for e, expert in enumerate(self.moe_experts):
                rows, slot = (topi == e).nonzero(as_tuple=True)
                if rows.numel():
                    y = expert(flat[rows].float()) * gates[rows, slot][:, None]
                    out.index_add_(0, rows, y.to(out.dtype))
            return out.reshape(shape)
        d = self.dense
        h = d.act_fn(d.gate_proj(flat)) * d.up_proj(flat)
        out = d.down_proj(h)
        h32 = h.float()
        for e in range(self.experts):
            rows, slot = (topi == e).nonzero(as_tuple=True)
            if rows.numel():
                delta = (h32[rows] @ self.a[e]) @ self.b[e]
                out = out.index_add(0, rows, (delta * gates[rows, slot][:, None]).to(out.dtype))
        return out.reshape(shape)


def parse_layers(spec: str, total: int) -> list[int]:
    """'all', 'even', 'odd', 'last:N', 'first:N' or '1,3,5' to a sorted list of layer indices."""
    spec = spec.strip().lower()
    if spec == "all":
        out = list(range(total))
    elif spec == "even":
        out = list(range(0, total, 2))
    elif spec == "odd":
        out = list(range(1, total, 2))
    elif spec.startswith("last:"):
        out = list(range(total - int(spec[5:]), total))
    elif spec.startswith("first:"):
        out = list(range(int(spec[6:])))
    else:
        out = sorted({int(x) for x in spec.split(",") if x.strip()})
    if not out or min(out) < 0 or max(out) >= total:
        raise ValueError(f"layers {spec!r} do not fit a model with {total} layers")
    return out


def attach(model: nn.Module, *, layers: str = "even", experts: int = 4, topk: int = 2, kind: str = "delta", rank: int = 16,
           noise: float = 0.0, jitter: float = 0.0, seed: int = 0) -> tuple[MoEState, dict]:
    """Replace the MLP of the chosen layers; freeze everything else. Returns the shared state and the config to save."""
    blocks = model.model.layers
    chosen = parse_layers(layers, len(blocks))
    state = MoEState(experts)
    model.requires_grad_(False)
    for i in chosen:
        blocks[i].mlp = MoEMLP(blocks[i].mlp, i, state, experts=experts, topk=topk, kind=kind, rank=rank, noise=noise,
                               jitter=jitter, seed=seed)
    def take_mask(_module, _args, kwargs):
        mask = kwargs.get("attention_mask")
        state.mask = mask if mask is not None and mask.dim() == 2 else None

    model.register_forward_pre_hook(take_mask, with_kwargs=True)
    cfg = {"format": "vyvy-micromoe-1", "layers": chosen, "experts": experts, "topk": topk, "kind": kind, "rank": rank,
           "total_layers": len(blocks)}
    return state, cfg


def moe_modules(model: nn.Module) -> list[MoEMLP]:
    return [m for m in model.modules() if isinstance(m, MoEMLP)]


def trainable(model: nn.Module) -> dict[str, nn.Parameter]:
    return {n: p for n, p in model.named_parameters() if p.requires_grad}


def aux_loss(state: MoEState) -> torch.Tensor:
    return torch.stack(state.aux).mean() if state.aux else torch.zeros(())


def param_report(model: nn.Module) -> dict:
    """Total and per-token active parameters. Active = everything shared + topk experts of every MoE layer."""
    total = sum(p.numel() for p in model.parameters())
    moe = moe_modules(model)
    if not moe:
        return {"total": total, "active": total, "moe_layers": 0}
    saved = 0
    for m in moe:
        if m.kind == "full":
            one = sum(p.numel() for p in m.moe_experts[0].parameters())
            saved += (m.experts - m.topk) * one
        else:
            per = m.a[0].numel() + m.b[0].numel()
            saved += (m.experts - m.topk) * per
    router = sum(m.router.weight.numel() for m in moe)
    return {"total": total, "active": total - saved, "moe_layers": len(moe), "experts": moe[0].experts, "topk": moe[0].topk,
            "router_params": router, "trainable": sum(p.numel() for p in trainable(model).values())}


def routing_report(state: MoEState) -> dict:
    """Share of tokens per expert and entropy per layer, from the tokens seen while state.collect was on."""
    layers = {}
    for layer, counts in sorted(state.counts.items()):
        total = float(counts.sum())
        share = [round(float(c) / total, 4) if total else 0.0 for c in counts]
        ent = -sum(s * math.log(s) for s in share if s > 0)
        layers[str(layer)] = {"share": share, "entropy_ratio": round(ent / math.log(len(share)), 4) if len(share) > 1 else 1.0,
                              "dead_experts": sum(1 for s in share if s < 0.01), "tokens": state.tokens.get(layer, 0)}
    return layers


def save(model: nn.Module, cfg: dict, directory: Path, base: dict) -> dict:
    """Router and expert weights only (the frozen base is the pinned Hugging Face revision named in the config)."""
    from safetensors.torch import save_file

    directory.mkdir(parents=True, exist_ok=True)
    tensors = {n: p.detach().cpu().contiguous() for n, p in trainable(model).items()}
    path = directory / "micromoe.safetensors"
    save_file(tensors, str(path))
    (directory / "micromoe_config.json").write_text(json.dumps({**cfg, "base": base}, indent=1) + "\n", encoding="utf-8")
    return {"file": path.name, "bytes": path.stat().st_size, "tensors": len(tensors)}


def load(model: nn.Module, directory: Path) -> tuple[MoEState, dict]:
    """Attach the saved structure to a fresh dense model and load the weights."""
    from safetensors.torch import load_file

    cfg = json.loads((directory / "micromoe_config.json").read_text(encoding="utf-8"))
    state, _ = attach(model, layers=",".join(map(str, cfg["layers"])), experts=cfg["experts"], topk=cfg["topk"], kind=cfg["kind"],
                      rank=cfg["rank"])
    tensors = load_file(str(directory / "micromoe.safetensors"))
    missing = model.load_state_dict(tensors, strict=False)
    if missing.unexpected_keys:
        raise ValueError(f"unexpected keys in the weights: {missing.unexpected_keys[:3]}")
    return state, cfg
