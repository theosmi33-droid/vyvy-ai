#!/usr/bin/env python3
"""Development set for research (EXP-100): reserve sentences nobody has used, checked for meaning.

The decision and shadow sets are for acceptance only. Research needs numbers it may look at
again and again, so it gets its own set, drawn from the contract 2 reserve: sentences that did
not replace anything in the acceptance sets, and that are not within the cosine limit of any
training sentence, any holdout, any probe, any template, any acceptance sentence or any
sentence already taken. The semantic model is the one of tools/holdout_semantic.py.

    python tools/research_devset.py --out data/holdout_dev_c2.json --report report.json

Exit 0 when every intent has its quota, 3 when one is short (the set is written, marked incomplete);
with --allow-short a short intent is reported and written, and the exit is 0 (narrow intents have few
sentences that are both unused and far from everything known; the report says how many are missing).
The file name matches data/holdout_*.json, so the training lock and the loop's rule fingerprint
cover it like every other holdout.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import check_holdout_leak as lock  # noqa: E402

DATA = ROOT / "data"
PER_INTENT, PER_UNKNOWN, SEED = 10, 40, "dev-c2"


def rank(seed: str, text: str) -> str:
    return hashlib.sha256((seed + lock.normalise(text)).encode("utf-8")).hexdigest()


def select(reserve: list[dict], used_texts: set[str], model, per_intent: int, per_unknown: int, seed: str,
           intents: list[str]) -> tuple[list[dict], dict]:
    """Deterministic stratified draw. model.near(text) returns a reason or None, model.add(kind, texts) remembers."""
    drops: Counter[str] = Counter()
    pool: dict[str, list[dict]] = {i: [] for i in intents}
    for r in sorted(reserve, key=lambda r: rank(seed, r["text"])):
        if lock.normalise(r["text"]) in used_texts:
            drops["used_in_acceptance_sets"] += 1
            continue
        if r["expected_intent"] in pool:
            pool[r["expected_intent"]].append(r)
    kept: list[dict] = []
    short: dict[str, int] = {}
    for intent in intents:
        want = per_unknown if intent == "unknown" else per_intent
        got: list[dict] = []
        for r in pool[intent]:
            if len(got) == want:
                break
            reason = model.near(r["text"])
            if reason:
                drops[reason] += 1
                continue
            model.add("semantic_candidate", [r["text"]])
            got.append(r)
        if len(got) < want:
            short[intent] = want - len(got)
        kept.extend(got)
    return kept, {"drops": dict(drops), "short_per_intent": short, "taken": len(kept)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--per-intent", type=int, default=PER_INTENT)
    p.add_argument("--per-unknown", type=int, default=PER_UNKNOWN)
    p.add_argument("--max-cosine", type=float, default=0.85)
    p.add_argument("--seed", default=SEED)
    p.add_argument("--allow-short", action="store_true", help="write the set although an intent has fewer than its quota")
    args = p.parse_args(argv)
    import holdout_build as hb

    reserve = json.loads((DATA / "holdout_reserve_c2.json").read_text(encoding="utf-8"))
    acceptance = [json.loads((DATA / f"holdout_{n}_c2.json").read_text(encoding="utf-8"))["items"]
                  for n in ("decision", "shadow")]
    used = {lock.normalise(i["text"]) for items in acceptance for i in items}
    intents = sorted({i["expected_intent"] for i in acceptance[0]})
    model = hb.Semantic(args.max_cosine)
    for kind, texts in hb.known_sentences().items():
        model.add(f"semantic_{kind}", texts)
    model.add("semantic_holdout", [i["text"] for items in acceptance for i in items])
    kept, report = select(reserve["items"], used, model, args.per_intent, args.per_unknown, args.seed, intents)
    complete = not report["short_per_intent"]
    items = [{"id": f"c2d-{n:04d}", "set": "dev", "text": r["text"], "expected_intent": r["expected_intent"],
              "origin": r["origin"]} for n, r in enumerate(kept, 1)]
    out = {"contract": 2, "complete": complete,
           "kind": "development set for research; never an acceptance set, never training data",
           "description": "Drawn from the contract 2 reserve: not used in the acceptance sets, outside the cosine "
                          f"limit {args.max_cosine} of everything known. Writers and assigners were the same "
                          "language model; absolute accuracy on it is internal, not independent."
                          + ("" if complete else " Intents with fewer sentences than the quota are named in "
                             "research/results/EXP-100_devset_report.json; read their accuracy with that in mind."),
           "items": items}
    args.out.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    args.report.write_text(json.dumps({**report, "complete": complete, "max_cosine": args.max_cosine,
                                       "per_intent": args.per_intent, "per_unknown": args.per_unknown,
                                       "items": len(items), "per_intent_counts": dict(Counter(i["expected_intent"] for i in items))},
                                      indent=1) + "\n", encoding="utf-8")
    print(f"development set: {len(items)} items, short {report['short_per_intent'] or 'none'}")
    return 0 if complete or args.allow_short else 3


if __name__ == "__main__":
    raise SystemExit(main())
