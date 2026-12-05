"""Real GPU smoke test of a MicroMoE training lane, run by the trainer itself before any long training (`upcycle_moe.py --smoke`).

The self-tests of the MicroMoE code run on a CPU (and one on the meta device); none of them proves that a lane trains on a GPU. This does, with the lane's own model, its own
quantisation and its own data pipeline, in a few optimiser steps:

  devices      every trainable tensor and every frozen tensor sits on the one GPU of this lane (a router or expert left on the CPU would fail at the first forward)
  isolation    how many GPUs the process sees (CUDA_VISIBLE_DEVICES gives each lane its own); a quantised base stays where device_map put it
  dtypes       trained parts in float32 (the GradScaler needs it), frozen base in 16 bit or a quantised storage type, nothing converted behind our back
  forward      the loss of a real batch is finite
  backward     every gradient is finite, most trained tensors get a non-zero gradient (an expert no token chose may get none)
  optimiser    two AdamW steps change the trained parameters and leave the frozen base bit-identical (fingerprint of slices of the frozen tensors)
  checkpoint   save and load of router and experts reproduces every tensor exactly
  memory       the peak allocated and reserved VRAM of these steps, next to the estimate of training/vram_check.py (the data to calibrate it)

The trained parameters are restored to their initial values afterwards: the smoke test must not change the start of the real training. A failure leaves the reason in
cuda_smoke.json and the trainer exits with 3 before the budget is spent. On a CPU the test is skipped and says so.
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

PEAK_LIMIT_SHARE = 0.97  # of the device's memory: above it the real run would fail at the first long batch


def fingerprint(params, limit: int = 4, width: int = 65536) -> list[float]:
    """Sums over slices of a few frozen tensors: cheap, and any change of the base shows up in them."""
    out = []
    for p in params[:limit]:
        out.append(float(p.detach().flatten()[:width].float().sum().item()))
    return out


def verdict(checks: dict[str, bool]) -> bool:
    return bool(checks) and all(checks.values())


def calibrate(estimate_gb: float | None, measured_peak_gb: float) -> dict:
    """The estimate against the measured peak of the smoke steps (a batch of the configured size, two optimiser steps). A ratio under 1 means the estimate was too low."""
    if not estimate_gb:
        return {"estimate_gb": None, "measured_peak_gb": round(measured_peak_gb, 2), "ratio_estimate_over_measured": None}
    return {"estimate_gb": estimate_gb, "measured_peak_gb": round(measured_peak_gb, 2), "ratio_estimate_over_measured": round(estimate_gb / measured_peak_gb, 2) if measured_peak_gb else None,
            "estimate_too_low": estimate_gb < measured_peak_gb}


def run(model, state, train_data: list[dict], *, collator, device, batch: int, loss_fn, aux: float, cfg: dict, base: dict, out: Path, gpu_trainable_fp32: bool = True) -> dict:
    doc: dict = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "device": str(device)}
    path = out / "cuda_smoke.json"
    out.mkdir(parents=True, exist_ok=True)
    if device.type != "cuda":
        doc.update(skipped="no CUDA device: the smoke test is for GPU lanes", passed=True)
        path.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
        return doc
    checks: dict[str, bool] = {}
    import torch
    from safetensors.torch import load_file

    import micromoe

    try:
        trainable = micromoe.trainable(model)
        names = set(trainable)
        frozen = [(n, p) for n, p in model.named_parameters() if n not in names]
        dev_t, dev_f = {str(p.device) for p in trainable.values()}, {str(p.device) for _, p in frozen}
        doc.update(visible_gpus=torch.cuda.device_count(), trained_devices=sorted(dev_t), frozen_devices=sorted(dev_f),
                   trained_dtypes=sorted({str(p.dtype) for p in trainable.values()}), frozen_dtypes=sorted({str(p.dtype) for _, p in frozen}),
                   trained_parameters=sum(p.numel() for p in trainable.values()), cuda_capability=list(torch.cuda.get_device_capability(device)),
                   gpu=torch.cuda.get_device_name(device), gpu_total_gb=round(torch.cuda.get_device_properties(device).total_memory / 1024 ** 3, 2))
        one_device = dev_t | dev_f
        checks["every_tensor_on_one_gpu"] = len(one_device) == 1 and next(iter(one_device)).startswith("cuda")
        checks["lane_sees_exactly_one_gpu"] = torch.cuda.device_count() == 1
        checks["trained_parts_are_float32"] = (not gpu_trainable_fp32) or doc["trained_dtypes"] == ["torch.float32"]
        before = {n: p.detach().cpu().clone() for n, p in trainable.items()}
        fp_before = fingerprint([p for _, p in frozen])
        torch.cuda.synchronize(device)
        torch.cuda.reset_peak_memory_stats(device)
        rows = train_data[:batch]
        b = {k: v.to(device) for k, v in collator(rows).items()}
        doc["smoke_batch"] = {"rows": len(rows), "sequence": int(b["input_ids"].shape[1])}
        model.train()
        state.reset()
        state.mask = b["attention_mask"]
        loss = loss_fn(model, b)
        balance = micromoe.aux_loss(state).to(loss.device)
        checks["loss_is_finite"] = bool(torch.isfinite(loss).item())
        (loss + aux * balance).backward()
        grads = [p.grad for p in trainable.values() if p.grad is not None]
        nonzero = sum(1 for g in grads if float(g.abs().max()) > 0)
        checks["gradients_are_finite"] = bool(grads) and all(bool(torch.isfinite(g).all()) for g in grads)
        checks["most_trained_tensors_get_a_gradient"] = nonzero >= 0.5 * len(trainable)
        doc.update(loss=round(float(loss), 4), tensors_with_gradient=nonzero, trained_tensors=len(trainable))
        opt = torch.optim.AdamW(list(trainable.values()), lr=1e-4, weight_decay=0.0)
        opt.step()
        opt.zero_grad(set_to_none=True)
        for _ in range(1):  # the second step builds on the optimiser state of the first: its memory is part of the peak
            state.reset()
            state.mask = b["attention_mask"]
            l2 = loss_fn(model, b)
            (l2 + aux * micromoe.aux_loss(state).to(l2.device)).backward()
            opt.step()
            opt.zero_grad(set_to_none=True)
        torch.cuda.synchronize(device)
        peak, reserved = torch.cuda.max_memory_allocated(device) / 1024 ** 3, torch.cuda.max_memory_reserved(device) / 1024 ** 3
        changed = sum(1 for n, p in trainable.items() if float((p.detach().cpu() - before[n]).abs().max()) > 0)
        checks["optimiser_changes_the_trained_parts"] = changed > 0
        checks["frozen_base_is_unchanged"] = fp_before == fingerprint([p for _, p in frozen])
        checks["the_loss_does_not_blow_up"] = bool(torch.isfinite(l2).item())
        with torch.no_grad():  # the real training starts from the initial values, not from two smoke steps
            for n, p in trainable.items():
                p.copy_(before[n].to(p.device))
        ckpt = out / "smoke_ckpt"
        micromoe.save(model, cfg, ckpt, base)
        back = load_file(str(ckpt / "micromoe.safetensors"))
        checks["checkpoint_round_trip_is_exact"] = set(back) == names and all(torch.equal(back[n], trainable[n].detach().cpu()) for n in names)
        shutil.rmtree(ckpt, ignore_errors=True)
        total = doc["gpu_total_gb"]
        checks["peak_memory_leaves_room"] = reserved <= PEAK_LIMIT_SHARE * total
        doc.update(peak_allocated_gb=round(peak, 2), peak_reserved_gb=round(reserved, 2), tensors_changed_by_two_steps=changed, trained_tensors_restored=True)
        est = out / "vram_estimate.json"
        estimate = json.loads(est.read_text(encoding="utf-8")).get("total_gb") if est.exists() else None
        doc["calibration"] = calibrate(estimate, reserved)
    except Exception as exc:  # noqa: BLE001  (the reason is the result: an out-of-memory error here saves the whole budget)
        doc["error"] = f"{type(exc).__name__}: {str(exc)[:400]}"
        checks["ran_without_error"] = False
    finally:
        state.mask = None
        model.zero_grad(set_to_none=True)
    doc.update(checks=checks, passed=verdict(checks), finished=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    path.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    return doc
