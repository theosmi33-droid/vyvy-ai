#!/usr/bin/env python3
"""Technical smoke test of a Kaggle TPU session for Vyvy (run on the TPU kernel, never locally).

It answers three questions with measurements, and says "not available" for what it could not run:
  1. which devices does the session really have (JAX and PyTorch/XLA), how much memory each
  2. what does a bf16 matrix product reach (TFLOP/s per chip and for all chips)
  3. does a small training step (a two-layer transformer-like block, static shapes, bf16) compile and how many steps per second

This is NOT a claim that MicroMoE trains on TPU: the CUDA-specific parts (bitsandbytes 4-bit, the Hugging Face trainer of training/train_lora.py) are not tested here.
The result is manifest.json next to this file's output folder.

    python research/tpu/tpu_smoke.py --out /kaggle/working
"""

from __future__ import annotations

import argparse
import json
import time
import traceback
from pathlib import Path


def jax_part(out: dict) -> None:
    import jax
    import jax.numpy as jnp

    devs = jax.devices()
    out["jax"] = {"version": jax.__version__, "platform": devs[0].platform, "device_count": len(devs), "devices": [str(d) for d in devs]}
    stats = []
    for d in devs:
        try:
            s = d.memory_stats() or {}
            stats.append({"device": str(d), "bytes_limit_gb": round(s.get("bytes_limit", 0) / 2**30, 2) or None})
        except Exception as exc:  # noqa: BLE001  (memory statistics are optional)
            stats.append({"device": str(d), "error": type(exc).__name__})
    out["jax"]["memory"] = stats

    n = 8192
    x = jnp.ones((n, n), jnp.bfloat16)
    mm = jax.jit(lambda a, b: a @ b)
    mm(x, x).block_until_ready()
    t0 = time.perf_counter()
    iters = 20
    for _ in range(iters):
        r = mm(x, x)
    r.block_until_ready()
    dt = time.perf_counter() - t0
    out["jax"]["matmul_bf16_8192"] = {"iterations": iters, "seconds": round(dt, 4), "tflops_one_chip": round(2 * n ** 3 * iters / dt / 1e12, 2)}

    d_model, hidden, seq, batch = 1024, 4096, 512, 8
    key = jax.random.PRNGKey(0)
    k1, k2, k3 = jax.random.split(key, 3)
    params = {"w1": jax.random.normal(k1, (d_model, hidden), jnp.bfloat16) * 0.02, "w2": jax.random.normal(k2, (hidden, d_model), jnp.bfloat16) * 0.02}
    data = jax.random.normal(k3, (batch, seq, d_model), jnp.bfloat16)

    def loss_fn(p, xb):
        h = jax.nn.gelu(xb @ p["w1"])
        return jnp.mean((h @ p["w2"] - xb).astype(jnp.float32) ** 2)

    @jax.jit
    def step(p, xb):
        loss, g = jax.value_and_grad(loss_fn)(p, xb)
        return {k: p[k] - 1e-3 * g[k].astype(p[k].dtype) for k in p}, loss

    t0 = time.perf_counter()
    params, loss = step(params, data)
    loss.block_until_ready()
    compile_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    steps = 50
    for _ in range(steps):
        params, loss = step(params, data)
    loss.block_until_ready()
    dt = time.perf_counter() - t0
    out["jax"]["train_step"] = {"shape": [batch, seq, d_model], "hidden": hidden, "compile_seconds": round(compile_s, 2), "steps": steps, "steps_per_second": round(steps / dt, 2),
                                "tokens_per_second": round(steps * batch * seq / dt), "final_loss_finite": bool(jnp.isfinite(loss))}


def torch_xla_part(out: dict) -> None:
    import torch
    import torch_xla.core.xla_model as xm

    dev = xm.xla_device()
    x = torch.ones(1024, 1024, device=dev, dtype=torch.bfloat16)
    y = (x @ x).sum()
    xm.mark_step()
    out["torch_xla"] = {"torch": torch.__version__, "device": str(dev), "matmul_sum": float(y.cpu())}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("."))
    args = ap.parse_args()
    out: dict = {"kind": "tpu_smoke", "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    for name, fn in (("jax", jax_part), ("torch_xla", torch_xla_part)):
        try:
            fn(out)
        except Exception as exc:  # noqa: BLE001  (what does not run is the result)
            out.setdefault("unavailable", {})[name] = f"{type(exc).__name__}: {str(exc)[:300]}"
            out.setdefault("tracebacks", {})[name] = traceback.format_exc()[-1500:]
    out["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    out["ran_on_tpu"] = bool(out.get("jax", {}).get("platform") == "tpu")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "manifest.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "tracebacks"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
