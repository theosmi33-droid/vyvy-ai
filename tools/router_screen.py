#!/usr/bin/env python3
"""Screening of cheap routing candidates on ONE independent set (research/screening/routing_set_v1.json), with the same acceptance criteria for every candidate.

A candidate answers per request with a label and a confidence, or with nothing (it hands the request on to the language model). Scored separately, never summed into one figure:
  decided_correct   the candidate named an acceptable label: work saved, no harm
  decided_wrong     the candidate named a label that is not acceptable: a WRONG action, the damage a router must not do
  deferred          the candidate handed on: the language model decides (the cost of today)
  unnecessary_deferral   deferred although the request is clear (kind direct, noisy, polite, decline): wasted saving
  clarify_expected_decided   a request that needs a question back (kind ambiguous, unknown) that the candidate decided anyway with a data tool: a GUESS
A candidate does not look better because it refuses more: refusals only appear as deferral, and the language model's own score on the same items is the reference (candidate A, measured by the suites).
Coverage at a precision floor is reported for a sweep of confidence thresholds, which is what a cascade needs: how much the language model can be spared at which risk.

Candidates: fast (the engine's own deterministic fast path, no model), smart (hashed n-gram classifier, vyvy_core/smart_router.py, trained by tools/router_train/train_cpu.py), embed (multilingual sentence encoder
through ONNX + a linear head, development tool only).

    python3 tools/router_screen.py --candidate fast --out screen_fast.json
    python3 tools/router_screen.py --candidate smart --model-dir /tmp/core_out --out screen_smart.json
    python3 tools/router_screen.py --candidate embed --out screen_embed.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
SET = ROOT / "research" / "screening" / "routing_set_v1.json"
CLEAR = ("direct", "noisy", "polite", "decline", "multi")
NEEDS_QUESTION = ("ambiguous", "unknown")
DATA_TOOLS = {"calendar_find", "calendar_day", "tasks_overdue", "tasks_find", "time_sum", "mail_summary", "mail_draft", "pdf_find", "doc_compare", "sheet_sum", "project_gaps", "task_from_note"}

Predict = Callable[[str], "tuple[str | None, float]"]


def load_items(path: Path = SET) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["items"]


def score(items: list[dict], predict: Predict, threshold: float = 0.0) -> dict:
    """Outcome counts of one candidate at one confidence threshold; `predict` returns (label or None, confidence)."""
    out = {"items": len(items), "decided_correct": 0, "decided_wrong": 0, "deferred": 0, "unnecessary_deferral": 0, "clarify_expected_decided": 0, "by_kind": {}, "wrong": []}
    for it in items:
        label, conf = predict(it["text"])
        decided = label is not None and conf >= threshold
        k = out["by_kind"].setdefault(it["kind"], {"n": 0, "decided_correct": 0, "decided_wrong": 0, "deferred": 0})
        k["n"] += 1
        if not decided:
            out["deferred"] += 1
            k["deferred"] += 1
            if it["kind"] in CLEAR:
                out["unnecessary_deferral"] += 1
            continue
        if label in it["expect"]:
            out["decided_correct"] += 1
            k["decided_correct"] += 1
        else:
            out["decided_wrong"] += 1
            k["decided_wrong"] += 1
            out["wrong"].append({"id": it["id"], "text": it["text"][:80], "kind": it["kind"], "got": label, "expected": it["expect"], "confidence": round(conf, 3)})
            if it["kind"] in NEEDS_QUESTION and label in DATA_TOOLS:
                out["clarify_expected_decided"] += 1
    n = out["items"]
    decided_n = out["decided_correct"] + out["decided_wrong"]
    out["coverage"] = round(decided_n / n, 3) if n else 0.0
    out["precision"] = round(out["decided_correct"] / decided_n, 3) if decided_n else None
    return out


def sweep(items: list[dict], predict: Predict, thresholds=(0.0, 0.5, 0.7, 0.8, 0.9, 0.95, 0.99)) -> list[dict]:
    rows = []
    for t in thresholds:
        s = score(items, predict, t)
        rows.append({"threshold": t, "coverage": s["coverage"], "precision": s["precision"], "decided_wrong": s["decided_wrong"], "deferred": s["deferred"], "unnecessary_deferral": s["unnecessary_deferral"], "clarify_expected_decided": s["clarify_expected_decided"]})
    return rows


def best_cut(rows: list[dict], floor: float = 0.99) -> dict | None:
    """The lowest threshold whose precision reaches the floor (the largest coverage at that risk), or None."""
    ok = [r for r in rows if r["precision"] is not None and r["precision"] >= floor and r["coverage"] > 0]
    return max(ok, key=lambda r: r["coverage"]) if ok else None


GATE_CLASSES = {"calendar_day", "tasks_overdue", "time_sum", "mail_summary", "pdf_find", "sheet_sum", "project_gaps"}  # read-only data tools: a wrong decision shows the wrong data to the person, it changes and sends nothing
_NOT_SINGLE = __import__("re").compile(r"(?i)\b(?:und|sowie|außerdem|dann|danach|oder|nicht|kein\w*|ohne|schreib\w*|erinner\w*|notiz|aufgabe)\b|\?\s+\S")


def single_request(text: str) -> bool:
    """A structural precondition that needs no model: at most 20 words, one sentence of request, no conjunction, negation or writing verb (the same kind of precondition the engine's fast path has)."""
    return len(text.split()) <= 20 and not _NOT_SINGLE.search(text)


def gated(base: Predict, classes: set[str] = GATE_CLASSES) -> Predict:
    """The cascade candidate: a cheap classifier may decide ONLY a read-only data class AND only a single request; everything else is handed on, so that references, several requests, refusals and questions back stay with the
    language model and the engine's own checks."""
    def predict(text: str):
        label, conf = base(text)
        return (label, conf) if label in classes and single_request(text) else (None, 0.0)

    return predict


def fast_predict() -> Predict:
    sys.path.insert(0, str(ROOT))
    from vyvy_core import tools as T
    from vyvy_core.acceptance import TODAY

    catalog = {"mails": {"m1": "E-Mail von Frau Berger: Anfrage"}}

    def predict(text: str):
        route = T.fast_route(text, TODAY) or T.fast_mail_route(text, catalog)
        return (route["tool"], 1.0) if route else (None, 0.0)

    return predict


def smart_predict(model_dir: Path) -> Predict:
    sys.path.insert(0, str(ROOT))
    from vyvy_core import smart_router as SR

    model = SR.Model.load(model_dir)
    if model is None:
        raise SystemExit("no trained model in " + str(model_dir))
    catalog = {"mails": ["m1"], "docs": ["d1"], "sheets": ["s1"], "projects": ["p1"]}

    def predict(text: str):
        label, conf = model.predict(text, catalog)
        return label, conf

    return predict


def embed_predict(train_n: int, seed: int, model_name: str) -> tuple[Predict, dict]:
    """Sentence encoder (ONNX, fastembed) + multinomial logistic regression on the synthetic generator data. Development tool: needs fastembed and scikit-learn."""
    sys.path.insert(0, str(ROOT))
    import numpy as np
    from fastembed import TextEmbedding
    from sklearn.linear_model import LogisticRegression

    from tools.router_train import generate
    from vyvy_core import smart_router as SR

    rows = generate.generate("train", train_n, seed, generate.acceptance_utterances())
    texts = [r["utterance"] for r in rows]
    y = [SR.label_of(r["target"]) for r in rows]
    t0 = time.time()
    enc = TextEmbedding(model_name=model_name)
    load_s = time.time() - t0
    t0 = time.time()
    x = np.array(list(enc.embed(texts)))
    embed_s = time.time() - t0
    clf = LogisticRegression(max_iter=400, C=4.0).fit(x, y)
    classes = list(clf.classes_)

    def predict(text: str):
        p = clf.predict_proba(np.array(list(enc.embed([text]))))[0]
        j = int(p.argmax())
        return classes[j], float(p[j])

    return predict, {"encoder": model_name, "train_rows": len(rows), "load_s": round(load_s, 2), "embed_train_s": round(embed_s, 2), "embed_ms_per_request_train": round(1000 * embed_s / len(rows), 2), "dim": int(x.shape[1])}


def latency(predict: Predict, items: list[dict]) -> dict:
    ts = []
    for it in items:
        t0 = time.perf_counter()
        predict(it["text"])
        ts.append(time.perf_counter() - t0)
    ts.sort()
    return {"p50_ms": round(1000 * ts[len(ts) // 2], 3), "p95_ms": round(1000 * ts[int(len(ts) * 0.95) - 1], 3)}


def peak_rss_mb() -> float | None:
    try:
        import resource

        kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(kb / 1024 / (1024 if sys.platform == "darwin" else 1), 1)
    except Exception:  # noqa: BLE001
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--candidate", choices=["fast", "smart", "embed"], required=True)
    ap.add_argument("--model-dir", type=Path)
    ap.add_argument("--train-n", type=int, default=4000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--encoder", default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    items = load_items()
    meta: dict = {}
    if a.candidate == "fast":
        predict = fast_predict()
    elif a.candidate == "smart":
        predict = smart_predict(a.model_dir)
    else:
        predict, meta = embed_predict(a.train_n, a.seed, a.encoder)
    base = score(items, predict, 0.0)
    rows = sweep(items, predict)
    gate_rows = sweep(items, gated(predict), (0.0, 0.5, 0.7, 0.8, 0.9, 0.95, 0.99)) if a.candidate != "fast" else None
    res = {"gated_sweep": gate_rows, "gated_best_cut_precision_0.99": best_cut(gate_rows, 0.99) if gate_rows else None, "predictions": [{"id": it["id"], "label": predict(it["text"])[0], "confidence": round(predict(it["text"])[1], 3)} for it in items],
           "candidate": a.candidate, "set": "routing_set_v1", "n": len(items), "at_zero_threshold": base, "sweep": rows, "best_cut_precision_0.99": best_cut(rows, 0.99), "best_cut_precision_0.95": best_cut(rows, 0.95),
           "latency": latency(predict, items), "peak_rss_mb": peak_rss_mb(), **meta}
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("candidate", "n", "best_cut_precision_0.99", "best_cut_precision_0.95", "latency", "peak_rss_mb")}, ensure_ascii=False))
    print(json.dumps({k: base[k] for k in ("decided_correct", "decided_wrong", "deferred", "unnecessary_deferral", "clarify_expected_decided", "coverage", "precision")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
