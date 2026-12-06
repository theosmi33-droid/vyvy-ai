#!/usr/bin/env python3
"""Per-question predictions of a benchmark run, and the paired comparison of two runs on the same questions.

A result file keeps counts; two counts cannot say whether one model is better than another, because the same 245 questions are hard for
both. With the prediction of every question, the two models are compared pairwise: how many questions only A gets right, how many only B,
an exact McNemar test on those, and the difference of accuracies with a confidence interval that uses the pairing.

    python tools/research_predictions.py extract --json client.json --label NAME --run ID --data data/devset.json --out research/predictions/NAME_ID.json
    python tools/research_predictions.py compare research/predictions/A.json research/predictions/B.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path


def extract(result: dict, label: str, run: str, data_sha256: str) -> dict:
    """Compact predictions from a bench.py --json result (its `items`: id, expected, got)."""
    return {"format": "vyvy-predictions-1", "label": label, "run": run, "data_sha256": data_sha256,
            "items": [{"id": it["id"], "expected": it["expected"], "got": it["got"], **({"confidence": it["confidence"], "intent": it["intent"]} if "confidence" in it else {})}
                      for it in result["items"]]}


def mcnemar_exact(only_a: int, only_b: int) -> float:
    """Two-sided exact p-value of a McNemar test: under 'no difference' the discordant questions split 50:50."""
    n = only_a + only_b
    if n == 0:
        return 1.0
    k = min(only_a, only_b)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def compare(a: dict, b: dict) -> dict:
    if a["data_sha256"] != b["data_sha256"]:
        raise ValueError("the two runs used different question sets; a paired comparison is not defined")
    ia, ib = {it["id"]: it for it in a["items"]}, {it["id"]: it for it in b["items"]}
    if set(ia) != set(ib):
        raise ValueError("the two runs answered different questions")
    ids = sorted(ia)
    n = len(ids)
    ok_a = {i: ia[i]["got"] == ia[i]["expected"] for i in ids}
    ok_b = {i: ib[i]["got"] == ib[i]["expected"] for i in ids}
    both = sum(ok_a[i] and ok_b[i] for i in ids)
    only_a = sum(ok_a[i] and not ok_b[i] for i in ids)
    only_b = sum(ok_b[i] and not ok_a[i] for i in ids)
    neither = n - both - only_a - only_b
    diff = (only_b - only_a) / n  # accuracy of B minus accuracy of A
    se = math.sqrt(max(only_a + only_b - (only_b - only_a) ** 2 / n, 0.0)) / n
    per_intent: dict[str, dict] = {}
    for i in ids:
        row = per_intent.setdefault(ia[i]["expected"], {"n": 0, "a": 0, "b": 0})
        row["n"] += 1
        row["a"] += ok_a[i]
        row["b"] += ok_b[i]
    return {"a": a["label"], "b": b["label"], "n": n, "accuracy_a": round(sum(ok_a.values()) / n, 4), "accuracy_b": round(sum(ok_b.values()) / n, 4),
            "both_right": both, "only_a_right": only_a, "only_b_right": only_b, "both_wrong": neither,
            "difference_b_minus_a": round(diff, 4), "ci95": [round(diff - 1.96 * se, 4), round(diff + 1.96 * se, 4)],
            "mcnemar_exact_p": round(mcnemar_exact(only_a, only_b), 6), "per_intent": dict(sorted(per_intent.items()))}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("--json", type=Path, required=True)
    e.add_argument("--label", required=True)
    e.add_argument("--run", required=True)
    e.add_argument("--data", type=Path, required=True)
    e.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("compare")
    c.add_argument("a", type=Path)
    c.add_argument("b", type=Path)
    a = p.parse_args(argv)
    if a.cmd == "extract":
        doc = extract(json.loads(a.json.read_text(encoding="utf-8")), a.label, a.run, hashlib.sha256(a.data.read_bytes()).hexdigest())
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(doc, ensure_ascii=False) + "\n", encoding="utf-8")
        return 0
    try:
        out = compare(json.loads(a.a.read_text(encoding="utf-8")), json.loads(a.b.read_text(encoding="utf-8")))
    except ValueError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
