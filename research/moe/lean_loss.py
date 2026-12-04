"""Memory-lean training loss: the logits are computed only where a label exists, and in chunks that are not kept for the backward pass.

The Hugging Face loss builds logits of shape (batch, positions, vocabulary) for every position, although the answer (the
labelled part) is a few tokens at the end of a prompt of a few hundred. With a vocabulary of 152k and float32 that is the largest
tensor of a step. Here:

  1. the decoder runs as usual (hidden states, shape batch x positions x hidden),
  2. the positions whose next token is labelled are selected (shift by one, label -100 ignored, as in the reference),
  3. the output head and the cross-entropy run over those rows in chunks; each chunk is recomputed in the backward pass
     (activation checkpointing) so only one chunk of logits exists at a time.

The value is the same quantity as the reference: the mean over labelled tokens of -log softmax(logits)[label], computed in float32.
It is a rearrangement, not a different objective. The self-test (research/moe/micromoe_selftest.py) compares value and gradients
with the reference. Apple's Cut Cross-Entropy and Liger's fused linear cross-entropy go further (they never build the chunk of
logits at all) and need GPU kernels; this module is the CPU-checkable reference they can be compared against.
"""

from __future__ import annotations

import torch
import torch.nn.functional as F
from torch.utils.checkpoint import checkpoint


def reference_loss(model, batch: dict) -> torch.Tensor:
    """The loss of the Hugging Face model: full logits, mean over labelled tokens."""
    return model(**batch).loss


def selected_rows(hidden: torch.Tensor, labels: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """Hidden states and target ids of the positions that predict a labelled token (shifted by one, -100 ignored)."""
    h, y = hidden[:, :-1], labels[:, 1:]
    keep = y != -100
    return h[keep], y[keep]


def _chunk_sum(head: torch.nn.Module, h: torch.Tensor, y: torch.Tensor) -> torch.Tensor:
    return F.cross_entropy(head(h).float(), y, reduction="sum")


def chunked_cross_entropy(head: torch.nn.Module, h: torch.Tensor, y: torch.Tensor, *, chunk: int = 256, recompute: bool = True) -> torch.Tensor:
    """Mean cross-entropy of head(h) against y, one chunk of rows at a time."""
    n = y.numel()
    if n == 0:
        return (h.sum() * 0.0).float()
    total = h.new_zeros((), dtype=torch.float32)
    for i in range(0, n, chunk):
        hi, yi = h[i:i + chunk], y[i:i + chunk]
        if recompute and torch.is_grad_enabled() and h.requires_grad:
            total = total + checkpoint(_chunk_sum, head, hi, yi, use_reentrant=False)
        else:
            total = total + _chunk_sum(head, hi, yi)
    return total / n


def selective_loss(model, batch: dict, *, chunk: int = 256, recompute: bool = True) -> torch.Tensor:
    """Same value as reference_loss, without the (batch, positions, vocabulary) logits tensor. For the Qwen2 / Llama layout (model.model, model.lm_head)."""
    hidden = model.model(input_ids=batch["input_ids"], attention_mask=batch.get("attention_mask"), use_cache=False).last_hidden_state
    h, y = selected_rows(hidden, batch["labels"])
    return chunked_cross_entropy(model.lm_head, h, y, chunk=chunk, recompute=recompute)


LOSSES = {"full": reference_loss, "selective": selective_loss}
