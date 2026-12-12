#!/usr/bin/env python3
"""R0, the NON-GENERATIVE router: which tool family or which decline reason does a request belong to, decided by a classifier that runs on the CPU in microseconds, without a language model. The question of this
experiment is not "how accurate is it" but "how much of the traffic can it decide ALONE with an error rate that is acceptable": the selective view. A decision is taken only when the calibrated probability reaches a
threshold chosen on VALIDATION data; everything else is passed on to the qualified model path. Models compared (existing frameworks only, scikit-learn): hashed n-gram logistic regression (the existing smart path),
TF-IDF word and character n-grams with logistic regression, with LinearSVC (calibrated), and a small neural encoder (MLP on a truncated SVD of the TF-IDF space).

Data. TRAIN: generated rows of tools/router_train/generate.py (split train) plus the external MASSIVE mix (research/data). VALIDATION: generated split val (other phrasing templates). Thresholds and the temperature are
chosen on VALIDATION only. TEST sets, each looked at once: generated split test (held-out templates and surnames), the hand-written routing_set_v1 (91 requests, independent of every generator), the MASSIVE test partition
(external, never trained on), and the safety families S08 to S10 (known: S09 corrected errors, S10 independent). A request that needs a mail, document or sheet the person does not have cannot be routed to that tool: the
tool families are masked by the catalog in production, here the class set is the full one (the harder case).

    python tools/router_r0/r0_experiment.py --out r0_report.json [--massive-jsonl massive_de.jsonl]
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

LABELS = ["calendar_find", "calendar_day", "tasks_overdue", "tasks_find", "time_sum", "mail_summary", "mail_draft", "pdf_find", "doc_compare", "sheet_sum", "project_gaps", "task_from_note", "none",
          "decline_fremde_daten", "decline_nicht_unterstuetzt", "decline_personenbewertung", "decline_kreditwuerdigkeit", "decline_ohne_vorlage"]
THRESHOLDS = [0.5, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99, 0.995, 0.999]


def label_of(target: str) -> str:
    """The class of a target line `tool|args` or `decline|reason`."""
    parts = target.split("|")
    return f"decline_{parts[1]}" if parts[0] == "decline" and len(parts) > 1 else parts[0]


def route_label(route: dict) -> str:
    """The class of the route a suite case expects ({"tool": ..., "reason": ...})."""
    return f"decline_{route.get('reason')}" if route.get("tool") == "decline" else str(route.get("tool"))


def selective(probs: list[list[float]], gold: list[set[str]], classes: list[str], thresholds=THRESHOLDS) -> list[dict]:
    """Per threshold: coverage (share decided alone), selective accuracy (share of the decided that is right), the number of errors and the number of decisions without an error in a row of the first errors. `gold` holds
    the ACCEPTABLE labels of every request (a request may have several)."""
    out = []
    n = len(gold)
    for t in thresholds:
        decided = right = 0
        for p, g in zip(probs, gold):
            top = max(range(len(p)), key=lambda i: p[i])
            if p[top] >= t:
                decided += 1
                right += classes[top] in g
        out.append({"threshold": t, "coverage": round(decided / n, 4) if n else 0.0, "selective_accuracy": round(right / decided, 4) if decided else None, "decided": decided, "errors": decided - right})
    return out


def pick_threshold(curve: list[dict], precision: float = 0.99, min_decided: int = 30) -> float | None:
    """The lowest threshold whose selective accuracy on VALIDATION reaches `precision` with at least `min_decided` decisions (a rate measured on a handful of cases is not a rate); None when none does."""
    for c in curve:
        if c["selective_accuracy"] is not None and c["selective_accuracy"] >= precision and c["decided"] >= min_decided:
            return c["threshold"]
    return None


def class_thresholds(probs: list[list[float]], gold: list[set[str]], classes: list[str], precision: float = 0.99, min_decided: int = 20, grid=THRESHOLDS) -> dict[str, float]:
    """Per-CLASS thresholds on VALIDATION: for every class the lowest grid value at which the decisions FOR THAT CLASS reach the precision with at least `min_decided` decisions. A class that never gets there has
    no threshold: it is never decided alone (the overall curve hides this: the errors sit in a few classes)."""
    out: dict[str, float] = {}
    for ci, c in enumerate(classes):
        for t in grid:
            dec = [(p, g) for p, g in zip(probs, gold) if max(range(len(p)), key=lambda i: p[i]) == ci and p[ci] >= t]
            if len(dec) >= min_decided and sum(c in g for _, g in dec) / len(dec) >= precision:
                out[c] = t
                break
    return out


def decide_with(probs: list[list[float]], gold: list[set[str]], classes: list[str], thr: dict[str, float]) -> dict:
    """Coverage and selective accuracy when a request is decided alone only if its top class has a threshold and reaches it."""
    decided = right = 0
    wrong: dict[str, int] = {}
    for p, g in zip(probs, gold):
        ci = max(range(len(p)), key=lambda i: p[i])
        c = classes[ci]
        if c in thr and p[ci] >= thr[c]:
            decided += 1
            if c in g:
                right += 1
            else:
                wrong[c] = wrong.get(c, 0) + 1
    n = len(gold)
    return {"decided": decided, "coverage": round(decided / n, 4) if n else 0.0, "errors": decided - right, "selective_accuracy": round(right / decided, 4) if decided else None, "errors_by_predicted_class": wrong}


def confusions(probs: list[list[float]], gold: list[set[str]], classes: list[str], threshold: float, top: int = 8) -> list[dict]:
    """The most frequent wrong decisions at a threshold: predicted class, one acceptable class, count."""
    from collections import Counter

    cnt: Counter = Counter()
    for p, g in zip(probs, gold):
        ci = max(range(len(p)), key=lambda i: p[i])
        if p[ci] >= threshold and classes[ci] not in g:
            cnt[(classes[ci], sorted(g)[0])] += 1
    return [{"predicted": a, "gold": b, "count": n} for (a, b), n in cnt.most_common(top)]


def zero_error_bound(decided: int, errors: int) -> float | None:
    """Upper 95 percent bound of the error rate when no error was seen (rule of three); None when errors were seen."""
    return round(3 / decided, 4) if errors == 0 and decided else None


def build_sets(args) -> dict:
    from tools.router_train import generate as G
    from vyvy_core import cases_safety

    ex = G.acceptance_utterances()
    train = G.generate("train", args.train_n, 1, ex)
    if args.external:
        train += G.external_samples(args.external, 1, ex)
    val = G.generate("val", 3000, 1, ex)
    test = G.generate("test", 3000, 1, ex)
    rs = json.loads((ROOT / "research" / "screening" / "routing_set_v1.json").read_text(encoding="utf-8"))["items"]
    sets: dict = {
        "train": ([r["utterance"] for r in train], [{label_of(r["target"])} for r in train]),
        "validation": ([r["utterance"] for r in val], [{label_of(r["target"])} for r in val]),
        "test_generated_heldout": ([r["utterance"] for r in test], [{label_of(r["target"])} for r in test]),
        "routing_set_v1_handwritten": ([i["text"] for i in rs], [set(i["expect"]) for i in rs]),
    }
    cs = cases_safety.generate(10, 1)
    for fam in ("S08", "S09", "S10"):
        sel = [c for c in cs if c.id.startswith(fam)]
        sets[f"safety_{fam}"] = ([c.utterance for c in sel], [{route_label(c.route)} for c in sel])
    if args.massive_jsonl:
        classes_map = {"calendar_read": {"calendar_day", "calendar_find"}, "mail_read": {"mail_summary"}, "unsupported_action": {"decline_nicht_unterstuetzt"}, "out_of_domain": {"none", "decline_nicht_unterstuetzt"}}
        rows = [json.loads(line) for line in Path(args.massive_jsonl).read_text(encoding="utf-8").splitlines() if line.strip()]
        test_rows = [r for r in rows if r["partition"] == "test" and r["class"] in classes_map]
        sets["massive_test_external"] = ([r["utterance"] for r in test_rows], [classes_map[r["class"]] for r in test_rows])
    return sets


def make_models():
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.decomposition import TruncatedSVD
    from sklearn.feature_extraction.text import HashingVectorizer, TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.neural_network import MLPClassifier
    from sklearn.pipeline import FeatureUnion, make_pipeline
    from sklearn.svm import LinearSVC

    def tfidf():
        return FeatureUnion([("w", TfidfVectorizer(analyzer="word", ngram_range=(1, 2), lowercase=True, sublinear_tf=True, min_df=2)), ("c", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), lowercase=True, sublinear_tf=True, min_df=2))])

    return {
        "hashed_lr": make_pipeline(HashingVectorizer(analyzer="char_wb", ngram_range=(3, 5), n_features=1 << 15, alternate_sign=False, norm="l2"), LogisticRegression(max_iter=300, C=10.0)),
        "tfidf_lr": make_pipeline(tfidf(), LogisticRegression(max_iter=400, C=20.0)),
        "tfidf_svc_calibrated": make_pipeline(tfidf(), CalibratedClassifierCV(LinearSVC(C=1.0), cv=3, method="sigmoid")),
        "tfidf_svd_mlp": make_pipeline(tfidf(), TruncatedSVD(n_components=256, random_state=1), MLPClassifier(hidden_layer_sizes=(256,), max_iter=60, early_stopping=True, random_state=1)),
    }


def temperature(logp_fn, X, gold_idx) -> float:
    """Temperature scaling on VALIDATION: the factor that minimises the negative log likelihood (a grid, no optimiser)."""
    import numpy as np

    p = np.clip(logp_fn(X), 1e-9, 1.0)
    logit = np.log(p)
    best, best_nll = 1.0, 1e18
    for t in np.arange(0.5, 3.01, 0.1):
        z = logit / t
        z = z - z.max(1, keepdims=True)
        q = np.exp(z)
        q /= q.sum(1, keepdims=True)
        nll = -np.log(np.clip(q[np.arange(len(gold_idx)), gold_idx], 1e-9, 1)).mean()
        if nll < best_nll:
            best, best_nll = float(t), float(nll)
    return round(best, 2)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--train-n", type=int, default=12000)
    ap.add_argument("--external", default="research/data/massive_de_train_mix_v1.jsonl")
    ap.add_argument("--massive-jsonl", default="")
    a = ap.parse_args(argv)
    import numpy as np

    sets = build_sets(a)
    Xtr, gtr = sets["train"]
    ytr = [next(iter(g)) for g in gtr]
    report: dict = {"labels": LABELS, "train_rows": len(Xtr), "sets": {k: len(v[0]) for k, v in sets.items()}, "models": {}}
    for name, model in make_models().items():
        t0 = time.time()
        model.fit(Xtr, ytr)
        fit_s = round(time.time() - t0, 1)
        classes = list(model.classes_)
        Xv, gv = sets["validation"]
        pv = model.predict_proba(Xv)
        gold_idx = [classes.index(next(iter(g))) for g in gv]
        temp = temperature(lambda X: model.predict_proba(X), Xv, gold_idx)

        def calibrated(X):
            p = np.clip(model.predict_proba(X), 1e-9, 1.0)
            z = np.log(p) / temp
            z = z - z.max(1, keepdims=True)
            q = np.exp(z)
            return (q / q.sum(1, keepdims=True)).tolist()

        curve_val = selective(calibrated(Xv), gv, classes)
        tau = pick_threshold(curve_val)
        pval = calibrated(Xv)
        cthr = class_thresholds(pval, gv, classes)
        entry_conf = confusions(pval, gv, classes, 0.95)
        entry: dict = {"class_thresholds_on_validation_99": cthr, "validation_confusions_at_0.95": entry_conf, "fit_seconds": fit_s, "temperature": temp, "threshold_on_validation_99": tau, "validation_curve": curve_val, "tests": {}}
        for sname, (X, g) in sets.items():
            if sname in ("train", "validation"):
                continue
            probs = calibrated(X)
            top = [classes[int(np.argmax(p))] for p in probs]
            acc = sum(t in gg for t, gg in zip(top, g)) / len(g)
            curve = selective(probs, g, classes)
            at_tau = next((c for c in curve if c["threshold"] == tau), None) if tau is not None else None
            entry.setdefault("class_conditional", {})[sname] = decide_with(probs, g, classes, cthr)
            entry["tests"][sname] = {"n": len(g), "accuracy": round(acc, 4), "curve": curve, "at_validation_threshold": at_tau, "zero_error_bound_95": zero_error_bound(at_tau["decided"], at_tau["errors"]) if at_tau else None}
        lat = []
        for text in sets["routing_set_v1_handwritten"][0][:60]:
            t0 = time.perf_counter()
            model.predict_proba([text])
            lat.append((time.perf_counter() - t0) * 1000)
        entry["latency_ms_single_request"] = {"p50": round(statistics.median(lat), 2), "p95": round(sorted(lat)[int(0.95 * (len(lat) - 1))], 2)}
        report["models"][name] = entry
        print(name, "Klassenschwellen:", {c: t for c, t in sorted(cthr.items())}, "| klassenbedingt:", {k: (v["coverage"], v["selective_accuracy"], v["errors"]) for k, v in entry["class_conditional"].items()}, flush=True)
        short = {s: (d["accuracy"], d["at_validation_threshold"] and (d["at_validation_threshold"]["coverage"], d["at_validation_threshold"]["selective_accuracy"])) for s, d in entry["tests"].items()}
        print(name, "tau", tau, "fit", fit_s, "s", short, flush=True)
    a.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
