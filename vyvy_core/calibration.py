"""Hardware class and the one short local calibration of the thread count.

The class (ultra_low, low, office, modern) is a PLANNING label from facts the machine reports (memory, instruction set, physical cores); it picks defaults, never a claim about speed. Speed comes from the
calibration: a few short runs at 1, 2, 4 and 8 threads (never more than the physical cores allow), the best rate wins, a tie within 5 percent goes to the smaller thread count (less energy, less contention;
measured on 2-core VMs: 2 threads reach 87 to 100 percent of 4). The result is stored per (hardware signature, model hash, runtime version) and is dropped when any of them changes. It never runs per request.
The measuring function is injected, so this module does not know any engine. An accelerator (graphics card, NPU) is only ever a candidate of vyvy_core/runtime_manager.py with its own approval.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Callable

from .hardware import GIB, Host
from .runtime_manager import SIMD_ORDER, signature, simd_tier

TIE = 0.05  # within this fraction of the best rate the smaller thread count wins


def runtime_class(host: Host) -> str:
    ram_gib = (host.ram_bytes or 0) / GIB
    tier = SIMD_ORDER.index(simd_tier(host))
    cores = host.physical_cores or max((host.logical_cores or 2) // 2, 1)
    if ram_gib < 4 or tier < SIMD_ORDER.index("avx2"):
        return "ultra_low"
    if ram_gib < 8 or cores < 4:
        return "low"
    if tier >= SIMD_ORDER.index("avx_vnni") and cores >= 4:
        return "modern"
    return "office"


def thread_candidates(host: Host, cap: int = 8) -> list[int]:
    cores = host.physical_cores or max((host.logical_cores or 2) // 2, 1)
    top = max(1, min(cores, cap))
    return sorted({t for t in (1, 2, 4, 8) if t <= top} | {top})


def profile_key(host: Host, model_hash: str, runtime_version: str) -> str:
    return hashlib.sha256("|".join([signature(host), model_hash, runtime_version]).encode()).hexdigest()[:16]


def pick(results: dict[int, float]) -> int:
    ok = {t: r for t, r in results.items() if r and r > 0}
    if not ok:
        raise ValueError("no thread count produced a rate")
    best = max(ok.values())
    return min(t for t, r in ok.items() if r >= best * (1 - TIE))


def load(store: Path, host: Host, model_hash: str, runtime_version: str) -> dict | None:
    f = store / f"calibration-{profile_key(host, model_hash, runtime_version)}.json"
    try:
        doc = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if doc.get("key") != profile_key(host, model_hash, runtime_version) or not isinstance(doc.get("threads"), int):
        return None
    return doc


def calibrate(measure: Callable[[int], float | None], host: Host, model_hash: str, runtime_version: str, store: Path, *, budget_s: float = 90.0, force: bool = False) -> dict:
    """`measure(threads)` returns decode tokens per second or None when that run failed. Stops adding thread counts when the time budget is used up."""
    if not force and (doc := load(store, host, model_hash, runtime_version)):
        return {**doc, "from_store": True}
    t0, results = time.time(), {}
    for t in thread_candidates(host):
        if results and time.time() - t0 > budget_s:
            break
        try:
            r = measure(t)
        except Exception:  # noqa: BLE001 a failing run is a missing value, not a crash of the product start
            r = None
        if r:
            results[t] = float(r)
    doc = {"key": profile_key(host, model_hash, runtime_version), "signature": signature(host), "model_hash": model_hash, "runtime_version": runtime_version, "class": runtime_class(host),
           "results_tok_s": {str(t): round(r, 2) for t, r in results.items()}, "threads": pick(results) if results else min(thread_candidates(host)[-1], 2), "measured": bool(results), "created": int(time.time())}
    store.mkdir(parents=True, exist_ok=True)
    (store / f"calibration-{doc['key']}.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    return {**doc, "from_store": False}
