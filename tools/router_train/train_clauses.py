#!/usr/bin/env python3
"""Train and judge the CLAUSE ROLE classifier (REQUEST, CHATTER, FRAGMENT) on the CPU, in the cloud: hashed word and character n-grams (vyvy_core/smart_router.feature_indices), multinomial logistic regression,
temperature calibration and ONE decision threshold chosen on VALIDATION only. The independent holdout (semantic families the model never saw) and the hand-written dev set are looked at once.

What matters for the product is not accuracy but the two harmful errors, counted apart:
  dropped request      a REQUEST that the classifier would drop as chatter: a lost task (the harmful direction, the threshold is chosen so that validation has none)
  kept chatter         a CHATTER that stays a candidate request: only costs a model call, which is today's behaviour

The decision rule is deliberately selective: a sentence is DROPPED only if P(CHATTER) >= tau; everything else goes on as before. The baseline is the wordlist rule the engine uses today (router._request_like),
judged on the same sentences. Nothing here is used by the product yet.

    python tools/router_train/train_clauses.py --out clauses_report.json [--weights-dir out]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.router_train import clause_data as CD  # noqa: E402
from vyvy_core import smart_router as SR  # noqa: E402

K = len(CD.LABELS)
INDEX = {l: i for i, l in enumerate(CD.LABELS)}
DEV = ROOT / "research" / "screening" / "clause_set_v1.json"


def pad(rows: list[list[int]]) -> tuple[np.ndarray, np.ndarray]:
    width = max(len(r) for r in rows)
    idx = np.zeros((len(rows), width), dtype=np.int64)
    mask = np.zeros((len(rows), width), dtype=bool)
    for i, r in enumerate(rows):
        idx[i, :len(r)] = r
        mask[i, :len(r)] = True
    return idx, mask


def softmax(z: np.ndarray, t: float = 1.0) -> np.ndarray:
    z = (z - z.max(1, keepdims=True)) / t
    e = np.exp(z)
    return e / e.sum(1, keepdims=True)


def logits_of(w: np.ndarray, b: np.ndarray, x: list[list[int]]) -> np.ndarray:
    out = np.zeros((len(x), K))
    for s in range(0, len(x), 1024):
        idx, mask = pad(x[s:s + 1024])
        out[s:s + 1024] = (w[idx] * mask[..., None]).sum(1) + b
    return out


def train(x: list[list[int]], y: np.ndarray, epochs: int, lr: float, l2: float, seed: int, class_weight: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    w = np.zeros((SR.DIM, K), dtype=np.float32)
    b = np.zeros(K, dtype=np.float32)
    g = np.full((SR.DIM, K), 1e-6, dtype=np.float32)
    gb = np.full(K, 1e-6, dtype=np.float32)
    for _ in range(epochs):
        order = rng.permutation(len(x))
        for s in range(0, len(x), 128):
            bi = order[s:s + 128]
            idx, mask = pad([x[i] for i in bi])
            p = softmax((w[idx] * mask[..., None]).sum(1) + b)
            p[np.arange(len(bi)), y[bi]] -= 1.0
            d = p * class_weight[y[bi]][:, None] / len(bi)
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
        nll = -np.log(np.clip(softmax(z, t)[np.arange(len(y)), y], 1e-12, 1)).mean()
        if nll < best_nll:
            best, best_nll = float(t), float(nll)
    return round(best, 2)


def featurize(texts: list[str]) -> list[list[int]]:
    return [SR.feature_indices(t) for t in texts]


def choose_tau(p: np.ndarray, y: np.ndarray, max_dropped_requests: int = 0) -> float:
    """The lowest P(CHATTER) at which validation drops no request (or at most `max_dropped_requests`): the largest coverage of chatter at that risk. 1.01 means 'never drop'."""
    for tau in np.arange(0.5, 0.9999, 0.0025):
        drop = p[:, INDEX["CHATTER"]] >= tau
        if int((drop & (y == INDEX["REQUEST"])).sum()) <= max_dropped_requests:
            return float(round(tau, 4))
    return 1.01


def judge(name: str, texts: list[str], labels: list[str], families: list[str], p: np.ndarray, tau: float) -> dict:
    y = np.array([INDEX[l] for l in labels])
    pred = p.argmax(1)
    drop = p[:, INDEX["CHATTER"]] >= tau
    conf = [[int(((y == i) & (pred == j)).sum()) for j in range(K)] for i in range(K)]
    chatter, req = y == INDEX["CHATTER"], y == INDEX["REQUEST"]
    dropped_requests = [texts[i] for i in np.where(drop & req)[0]]
    fam: dict[str, dict] = defaultdict(lambda: {"n": 0, "dropped": 0, "correct": 0})
    for i, f in enumerate(families):
        fam[f]["n"] += 1
        fam[f]["dropped"] += int(drop[i])
        fam[f]["correct"] += int(pred[i] == y[i])
    return {"set": name, "n": len(y), "accuracy": round(float((pred == y).mean()), 4), "confusion_rows_true_cols_pred": {"labels": CD.LABELS, "matrix": conf},
            "dropped_requests": len(dropped_requests), "dropped_request_examples": dropped_requests[:8], "chatter": int(chatter.sum()), "chatter_dropped": int((drop & chatter).sum()),
            "chatter_drop_coverage": round(float((drop & chatter).sum() / max(chatter.sum(), 1)), 4), "fragments_dropped": int((drop & (y == INDEX["FRAGMENT"])).sum()),
            "by_family": {f: {**v, "accuracy": round(v["correct"] / v["n"], 3)} for f, v in sorted(fam.items())}}


def judge_wordlist(name: str, texts: list[str], labels: list[str]) -> dict:
    """The rule the engine uses today (router._request_like: a sentence is a request when it asks) as a classifier on the same sentences: CHATTER and FRAGMENT when it is not request-like."""
    from vyvy_core.router import _request_like

    dropped = [not _request_like(t) for t in texts]
    y = labels
    dropped_requests = [t for t, d, l in zip(texts, dropped, y) if d and l == "REQUEST"]
    chatter = sum(1 for l in y if l == "CHATTER")
    return {"set": name, "n": len(y), "dropped_requests": len(dropped_requests), "dropped_request_examples": dropped_requests[:8], "chatter": chatter, "chatter_dropped": sum(1 for d, l in zip(dropped, y) if d and l == "CHATTER"),
            "chatter_drop_coverage": round(sum(1 for d, l in zip(dropped, y) if d and l == "CHATTER") / max(chatter, 1), 4)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--weights-dir", type=Path)
    ap.add_argument("--train-n", type=int, default=8000)
    ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--lr", type=float, default=0.4)
    ap.add_argument("--l2", type=float, default=1e-5)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--chatter-weight", type=float, default=1.0)
    a = ap.parse_args(argv)
    t0 = time.time()
    seen: set[str] = set()
    data = {}
    for split in ("train", "validation", "holdout"):
        data[split] = CD.generate(split, a.train_n if split == "train" else a.train_n // 3, a.seed, seen)
        seen |= {CD._norm(r["text"]) for r in data[split]}
    dev = json.loads(DEV.read_text(encoding="utf-8"))["items"]
    dev_overlap = len({CD._norm(r["text"]) for r in data["train"]} & {CD._norm(d["text"]) for d in dev})
    xs = {s: featurize([r["text"] for r in rows]) for s, rows in data.items()}
    xdev = featurize([d["text"] for d in dev])
    y = {s: np.array([INDEX[r["label"]] for r in rows]) for s, rows in data.items()}
    cw = np.array([1.0, a.chatter_weight, 1.0])
    w, b = train(xs["train"], y["train"], a.epochs, a.lr, a.l2, a.seed, cw)
    temp = best_temperature(logits_of(w, b, xs["validation"]), y["validation"])
    prob = {s: softmax(logits_of(w, b, xs[s]), temp) for s in data}
    pdev = softmax(logits_of(w, b, xdev), temp)
    tau = choose_tau(prob["validation"], y["validation"])
    rep = {"config": {"train_n": a.train_n, "epochs": a.epochs, "lr": a.lr, "l2": a.l2, "seed": a.seed, "chatter_weight": a.chatter_weight, "temperature": temp, "tau_chosen_on_validation": tau,
                      "feature": "hashed word, bigram and char 3-5 grams, dim %d" % SR.DIM}, "data": {s: {**CD.stats(r), "digest": CD.digest(r)} for s, r in data.items()}, "dev_overlap_with_train": dev_overlap,
           "seconds": round(time.time() - t0, 1)}
    rep["config_hash"] = hashlib.sha256(json.dumps(rep["config"], sort_keys=True).encode()).hexdigest()[:12]
    for s in ("validation", "holdout"):
        rows = data[s]
        rep[s] = judge(s, [r["text"] for r in rows], [r["label"] for r in rows], [r["family"] for r in rows], prob[s], tau)
        rep[s + "_wordlist_today"] = judge_wordlist(s, [r["text"] for r in rows], [r["label"] for r in rows])
    rep["dev"] = judge("dev_regression", [d["text"] for d in dev], [d["label"] for d in dev], ["dev_" + d["label"].lower() for d in dev], pdev, tau)
    rep["dev_wordlist_today"] = judge_wordlist("dev_regression", [d["text"] for d in dev], [d["label"] for d in dev])
    a.out.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.weights_dir:
        a.weights_dir.mkdir(parents=True, exist_ok=True)
        np.save(a.weights_dir / "clauses_w.npy", w)
        np.save(a.weights_dir / "clauses_b.npy", b)
        (a.weights_dir / "clauses_meta.json").write_text(json.dumps({"temperature": temp, "tau": tau, "labels": CD.LABELS, "config_hash": rep["config_hash"]}), encoding="utf-8")
    short = lambda r: {k: r[k] for k in ("n", "accuracy", "dropped_requests", "chatter", "chatter_dropped", "chatter_drop_coverage", "fragments_dropped") if k in r}  # noqa: E731
    print(json.dumps({"config_hash": rep["config_hash"], "temperature": temp, "tau": tau, "seconds": rep["seconds"], "dev_overlap_with_train": dev_overlap}))
    for k in ("validation", "holdout", "dev"):
        print(k, "Klassifikator", json.dumps(short(rep[k])), "| Wortliste heute", json.dumps(short(rep[k + "_wordlist_today"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
