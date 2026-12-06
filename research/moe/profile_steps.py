"""Where does a training step of a MicroMoE spend its time and memory? A few real micro-batches with timers around the phases and the PyTorch profiler around the whole.

Phases (CUDA synchronised, so the time is the device's): forward (decoder), loss (output head and cross-entropy), backward. The profiler adds the operators that cost most
(CUDA time on a GPU, CPU time otherwise) and the number of calls. Nothing is trained: gradients are cleared, no optimiser step is taken, the weights stay as they were.
`token_stats` counts what the batches really carry: real tokens, padded tokens, and the share of the prompt that is the same in every sentence (a prompt shared by all
sentences is recomputed for every sentence of every step).
"""

from __future__ import annotations

import time


def token_stats(data: list[dict], sample: int = 512) -> dict:
    """Length statistics of the encoded sentences and the common start of all of them."""
    rows = data[:sample]
    lengths = [len(r["input_ids"]) for r in rows]
    first = rows[0]["input_ids"]
    common = len(first)
    for r in rows[1:]:
        k = 0
        while k < min(common, len(r["input_ids"])) and first[k] == r["input_ids"][k]:
            k += 1
        common = k
    answer = [sum(1 for x in r["labels"] if x != -100) for r in rows]
    mean = sum(lengths) / len(lengths)
    return {"sentences_sampled": len(rows), "mean_tokens": round(mean, 1), "max_tokens": max(lengths), "common_start_tokens": common, "common_start_share": round(common / mean, 3),
            "mean_labelled_tokens": round(sum(answer) / len(answer), 2), "labelled_share": round(sum(answer) / sum(lengths), 4)}


def _sync(device) -> None:
    import torch

    if device.type == "cuda":
        torch.cuda.synchronize(device)


def profile(model, state, data: list[dict], *, collator, device, batch: int, loss_fn, aux: float, steps: int = 4, top: int = 12) -> dict:
    import torch
    from torch.profiler import ProfilerActivity, profile as torch_profile

    import micromoe

    params = micromoe.trainable(model)
    model.train()
    batches = [collator(data[i * batch:(i + 1) * batch]) for i in range(steps + 1)]

    def to(b):
        return {k: v.to(device) for k, v in b.items()}

    def one(b):
        b = to(b)
        state.reset()
        state.mask = b["attention_mask"]
        _sync(device)
        t0 = time.perf_counter()
        loss = loss_fn(model, b)  # forward and loss together (the lean loss runs the decoder inside)
        _sync(device)
        t1 = time.perf_counter()
        (loss + aux * micromoe.aux_loss(state).to(loss.device)).backward()
        _sync(device)
        t2 = time.perf_counter()
        for p in params.values():
            p.grad = None
        state.mask = None
        return t1 - t0, t2 - t1, int(b["attention_mask"].sum()), int(b["input_ids"].numel())

    one(batches[0])  # warm-up: kernels, allocator
    fwd = bwd = 0.0
    real = padded = 0
    activities = [ProfilerActivity.CPU] + ([ProfilerActivity.CUDA] if device.type == "cuda" else [])
    peak0 = torch.cuda.max_memory_allocated(device) if device.type == "cuda" else 0
    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)
    with torch_profile(activities=activities) as prof:
        for b in batches[1:steps + 1]:
            f, k, r, n = one(b)
            fwd, bwd, real, padded = fwd + f, bwd + k, real + r, padded + n
    key = "cuda_time_total" if device.type == "cuda" else "cpu_time_total"

    def cuda_ms(e) -> float:
        return getattr(e, "device_time_total", getattr(e, "cuda_time_total", 0)) / 1000

    ops = []
    for e in sorted(prof.key_averages(), key=(lambda e: cuda_ms(e)) if device.type == "cuda" else (lambda e: e.cpu_time_total), reverse=True)[:top]:
        ops.append({"op": e.key[:70], "calls": e.count, "cuda_ms": round(cuda_ms(e), 2), "cpu_ms": round(e.cpu_time_total / 1000, 2)})
    total = fwd + bwd
    return {"device": str(device), "steps": steps, "batch": batch, "forward_and_loss_s": round(fwd, 3), "backward_s": round(bwd, 3), "backward_over_forward": round(bwd / fwd, 2) if fwd else None,
            "seconds_per_micro_batch": round(total / steps, 3), "real_tokens_per_s": round(real / total, 1), "padded_tokens_per_s": round(padded / total, 1),
            "padding_share": round(1 - real / padded, 4), "peak_memory_gb": round(torch.cuda.max_memory_allocated(device) / 1024 ** 3, 2) if device.type == "cuda" else None,
            "peak_before_profile_gb": round(peak0 / 1024 ** 3, 2) if device.type == "cuda" else None, "top_operators": ops, "sorted_by": key}
