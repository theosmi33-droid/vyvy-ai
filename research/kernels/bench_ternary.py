#!/usr/bin/env python3
"""Parity and speed of the packed ternary matrix-vector kernel (research/kernels/ternary_gemv.c) on this machine's CPU, against NumPy and a float32 baseline.

    python research/kernels/bench_ternary.py [--rows 4864 --cols 896 ...] [--json out.json]

What is measured: one matrix-vector product (the heart of decoding one token), one thread. Parity: the integer result of the scalar reference and of the AVX2 kernel must equal
NumPy's exact integer product for every row. Speed: best of several repeats, in microseconds per product, the bytes the weights occupy, and the weight bytes read per second.
What is NOT measured: a whole model, attention, the activation quantisation, the scales, several threads, memory behaviour of a real decode loop. The "weight-limited" line
turns the speed of ONE matrix into the number of products per second; it is a bound for a model made only of matrices of this shape, not tokens per second of a model.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SHAPES = [(4864, 896), (896, 4864), (2048, 2048), (8960, 1536), (1536, 8960)]  # feed-forward of a 0.5B and a 1.5B model, and a square block


def cpu_info() -> dict:
    model, flags = platform.processor(), ""
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name") and not model:
                model = line.split(":", 1)[1].strip()
            if line.startswith("model name"):
                model = line.split(":", 1)[1].strip()
            if line.startswith("flags"):
                flags = line.split(":", 1)[1]
                break
    except OSError:
        pass
    return {"model": model, "avx2": " avx2" in flags + " ", "avx512f": " avx512f" in flags + " ", "avx512_vnni": " avx512_vnni" in flags + " ", "machine": platform.machine()}


def build(workdir: Path) -> ctypes.CDLL:
    """gcc with AVX2 where the machine has it; without it (an Arm machine, an old CPU) only the scalar reference and the float baseline are built."""
    so = workdir / "ternary_gemv.so"
    # -ffast-math lets gcc vectorise the float32 baseline (without it the sum is evaluated in order and the baseline is unfairly slow); the integer kernels are unaffected
    for flags in (["-mavx2", "-mfma", "-ffast-math"], ["-ffast-math"]):
        proc = subprocess.run(["gcc", "-O3", *flags, "-fPIC", "-shared", "-o", str(so), str(HERE / "ternary_gemv.c")], capture_output=True)
        if proc.returncode == 0:
            return ctypes.CDLL(str(so))
    raise RuntimeError(proc.stderr.decode()[-300:])


def pack(w: np.ndarray) -> np.ndarray:
    rows, cols = w.shape
    u = (w + 1).astype(np.uint8).reshape(rows, cols // 128, 4, 32)
    return (u[:, :, 0] | (u[:, :, 1] << 2) | (u[:, :, 2] << 4) | (u[:, :, 3] << 6)).reshape(rows, -1).copy()


def timed(fn, repeats: int, inner: int) -> float:
    best = float("inf")
    for _ in range(repeats):
        t0 = time.perf_counter()
        for _ in range(inner):
            fn()
        best = min(best, (time.perf_counter() - t0) / inner)
    return best * 1e6


def run(shapes, repeats: int = 7) -> dict:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:  # Windows hält die geladene Bibliothek fest
        lib = build(Path(d))
        has = bool(lib.have_avx2())
        rng = np.random.default_rng(0)
        out_rows = []
        for rows, cols in shapes:
            w = rng.integers(-1, 2, size=(rows, cols), dtype=np.int8)
            x = rng.integers(-127, 128, size=cols, dtype=np.int8)
            packed = pack(w)
            exact = (w.astype(np.int32) @ x.astype(np.int32)).astype(np.int32)
            ref, fast = np.zeros(rows, np.int32), np.zeros(rows, np.int32)
            P = lambda a: a.ctypes.data_as(ctypes.c_void_p)  # noqa: E731
            lib.ternary_gemv_ref(P(packed), P(x), rows, cols, P(ref))
            row = {"rows": rows, "cols": cols, "weights": rows * cols, "packed_bytes": int(packed.nbytes), "bits_per_weight": round(packed.nbytes * 8 / (rows * cols), 3),
                   "parity_reference_equals_numpy": bool(np.array_equal(ref, exact))}
            wf, xf, of = w.astype(np.float32), x.astype(np.float32), np.zeros(rows, np.float32)
            row["f32_bytes"] = int(wf.nbytes)
            row["f32_us"] = round(timed(lambda: lib.f32_gemv(P(wf), P(xf), rows, cols, P(of)), repeats, 5), 1)
            row["scalar_reference_us"] = round(timed(lambda: lib.ternary_gemv_ref(P(packed), P(x), rows, cols, P(ref)), 3, 1), 1)
            if has:
                lib.ternary_gemv_avx2(P(packed), P(x), rows, cols, P(fast))
                row["parity_avx2_equals_numpy"] = bool(np.array_equal(fast, exact))
                row["avx2_us"] = round(timed(lambda: lib.ternary_gemv_avx2(P(packed), P(x), rows, cols, P(fast)), repeats, 50), 1)
                row["avx2_weight_gb_per_s"] = round(packed.nbytes / (row["avx2_us"] * 1e-6) / 1e9, 2)
                row["speedup_over_f32"] = round(row["f32_us"] / row["avx2_us"], 2)
                row["memory_ratio_vs_f32"] = round(wf.nbytes / packed.nbytes, 1)
            out_rows.append(row)
            print(json.dumps(row), flush=True)
    return {"cpu": cpu_info(), "avx2_built": has, "rows": out_rows, "threads": 1,
            "note": "one matrix-vector product, one thread, integer accumulation without scales or activation quantisation; the float32 baseline is compiled with -ffast-math (vectorised); not tokens per second of a model"}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--json", type=Path)
    p.add_argument("--repeats", type=int, default=7)
    a = p.parse_args(argv)
    res = run(SHAPES, a.repeats)
    ok = all(r["parity_reference_equals_numpy"] and r.get("parity_avx2_equals_numpy", True) for r in res["rows"])
    print(json.dumps({"cpu": res["cpu"], "parity_all_equal": ok}))
    if a.json:
        a.json.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
