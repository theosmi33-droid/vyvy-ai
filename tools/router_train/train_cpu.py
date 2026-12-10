#!/usr/bin/env python3
"""Train the SMART PATH classifier (vyvy_core/smart_router.py) on the CPU in seconds: multinomial logistic regression over hashed n-gram features, AdaGrad, temperature calibration on the validation split, one
probability threshold per class chosen on the VALIDATION split, and an independent report on the TEST split (other wording templates and other names than training, tools/router_train/generate.py). The
acceptance suites are not used anywhere: the generator drops every request of them. Needs numpy (development only; the runtime uses the stdlib).

    python tools/router_train/train_cpu.py [--train-n 30000] [--out core]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.router_train import generate  # noqa: E402
from vyvy_core import smart_router as SR  # noqa: E402

K = len(SR.LABELS)
INDEX = {l: i for i, l in enumerate(SR.LABELS)}
DIRECT_CANDIDATES = ["tasks_overdue", "task_from_note"]  # classes without arguments whose confusion is harmless to the person; `none` and the refusals are decided by the engine's own deterministic checks (measured: the classifier confused "Wie viele Einwohner hat Frankfurt?" with a request for another person's data)


def load(split: str, n: int, seed: int, exclude: set[str]) -> tuple[list[list[int]], np.ndarray, str]:
    rows = generate.generate(split, n, seed, exclude)
    x = [SR.feature_indices(r["utterance"]) for r in rows]
    y = np.array([INDEX[SR.label_of(r["target"])] for r in rows])
    digest = hashlib.sha256("\n".join(json.dumps([r["utterance"], r["target"]], ensure_ascii=False) for r in rows).encode()).hexdigest()
    return x, y, digest


def pad(rows: list[list[int]]) -> tuple[np.ndarray, np.ndarray]:
    width = max(len(r) for r in rows)
    idx = np.zeros((len(rows), width), dtype=np.int64)
    mask = np.zeros((len(rows), width), dtype=bool)
    for i, r in enumerate(rows):
        idx[i, :len(r)] = r
        mask[i, :len(r)] = True
    return idx, mask


def logits_of(w: np.ndarray, b: np.ndarray, rows: list[list[int]]) -> np.ndarray:
    out = np.zeros((len(rows), K), dtype=np.float64)
    for s in range(0, len(rows), 1024):
        idx, mask = pad(rows[s:s + 1024])
        out[s:s + 1024] = (w[idx] * mask[..., None]).sum(1) + b
    return out


def softmax(z: np.ndarray, t: float = 1.0) -> np.ndarray:
    z = (z - z.max(1, keepdims=True)) / t
    e = np.exp(z)
    return e / e.sum(1, keepdims=True)


def train(x: list[list[int]], y: np.ndarray, epochs: int, lr: float, l2: float, seed: int) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    w = np.zeros((SR.DIM, K), dtype=np.float32)
    b = np.zeros(K, dtype=np.float32)
    g = np.full((SR.DIM, K), 1e-6, dtype=np.float32)
    gb = np.full(K, 1e-6, dtype=np.float32)
    n = len(x)
    for _ in range(epochs):
        order = rng.permutation(n)
        for s in range(0, n, 256):
            bi = order[s:s + 256]
            idx, mask = pad([x[i] for i in bi])
            p = softmax((w[idx] * mask[..., None]).sum(1) + b)
            p[np.arange(len(bi)), y[bi]] -= 1.0
            d = p / len(bi)
            rows = idx[mask]
            d_rows = np.repeat(d, mask.sum(1), axis=0)
            uniq, inv = np.unique(rows, return_inverse=True)
            gw = np.zeros((len(uniq), K))
            np.add.at(gw, inv, d_rows)
            gw += l2 * w[uniq]
            g[uniq] += (gw ** 2).astype(np.float32)
            w[uniq] -= (lr * gw / np.sqrt(g[uniq])).astype(np.float32)
            gdb = d.sum(0)
            gb += (gdb ** 2).astype(np.float32)
            b -= (lr * gdb / np.sqrt(gb)).astype(np.float32)
    return w, b


def best_temperature(z: np.ndarray, y: np.ndarray) -> float:
    best, best_nll = 1.0, 1e18
    for t in np.arange(0.4, 4.01, 0.05):
        p = softmax(z, t)[np.arange(len(y)), y]
        nll = -np.log(np.clip(p, 1e-12, 1)).mean()
        if nll < best_nll:
            best, best_nll = float(t), float(nll)
    return round(best, 2)


def thresholds(p: np.ndarray, y: np.ndarray, target_precision: float = 0.998, min_support: int = 30) -> tuple[dict[str, float], list[str]]:
    """Per class the lowest probability at which the class is right at least `target_precision` of the time on the validation split; a class without enough support or precision is not decided alone."""
    pred = p.argmax(1)
    conf = p.max(1)
    out, direct = {}, []
    for label in SR.LABELS:
        j = INDEX[label]
        sel = pred == j
        best = None
        for tau in np.arange(0.50, 0.9991, 0.005):
            m = sel & (conf >= tau)
            if m.sum() >= min_support and (y[m] == j).mean() >= target_precision:
                best = float(round(tau, 3))
                break
        out[label] = best if best is not None else 2.0
        if label in DIRECT_CANDIDATES and best is not None:
            direct.append(label)
    return out, direct


def report(p: np.ndarray, y: np.ndarray, th: dict[str, float], direct: list[str]) -> dict:
    pred = p.argmax(1)
    conf = p.max(1)
    taken = np.array([SR.LABELS[j] in direct and c >= th[SR.LABELS[j]] for j, c in zip(pred, conf)])
    return {"samples": int(len(y)), "accuracy": round(float((pred == y).mean()), 4), "taken_alone": int(taken.sum()), "taken_share": round(float(taken.mean()), 4),
            "taken_wrong": int((taken & (pred != y)).sum()), "taken_precision": round(float((pred[taken] == y[taken]).mean()), 4) if taken.any() else None}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--train-n", type=int, default=30000)
    ap.add_argument("--eval-n", type=int, default=4000)
    ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--lr", type=float, default=0.4)
    ap.add_argument("--l2", type=float, default=1e-5)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path, default=ROOT / "core")
    a = ap.parse_args(argv)
    ex = generate.acceptance_utterances()
    xt, yt, ht = load("train", a.train_n, a.seed, ex)
    xv, yv, hv = load("val", a.eval_n, a.seed, ex)
    xs, ys, hs = load("test", a.eval_n, a.seed, ex)
    w, b = train(xt, yt, a.epochs, a.lr, a.l2, a.seed)
    zv, zs = logits_of(w, b, xv), logits_of(w, b, xs)
    temp = best_temperature(zv, yv)
    pv, ps = softmax(zv, temp), softmax(logits_of(w, b, xs), temp)
    th, direct = thresholds(pv, yv)
    meta = {"labels": SR.LABELS, "dim": SR.DIM, "bias": [float(v) for v in b], "temperature": temp, "thresholds": th, "direct": direct, "seed": a.seed, "epochs": a.epochs, "lr": a.lr, "l2": a.l2,
            "data": {"train": {"samples": len(yt), "sha256": ht}, "val": {"samples": len(yv), "sha256": hv}, "test": {"samples": len(ys), "sha256": hs}},
            "metrics": {"train": report(softmax(logits_of(w, b, xt[:4000]), temp), yt[:4000], th, direct), "val": report(pv, yv, th, direct), "test": report(ps, ys, th, direct)},
            "note": "Trainiert auf synthetischen Daten (tools/router_train/generate.py), nie auf den Abnahmesuiten; Schwellen auf der Validierung gewählt, Bericht 'test' mit anderem Wortlaut und anderen Namen."}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "smart_router.bin").write_bytes(w.astype("<f4").tobytes())
    (a.out / "smart_router.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"temperature": temp, "direct": direct, "metrics": meta["metrics"]}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
