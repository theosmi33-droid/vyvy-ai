#!/usr/bin/env python3
"""Development set v2: the 245 sentences of v1 plus new sentences for the intents that fell short of their quota.

v1 (data/holdout_dev_c2.json) stays as it is, for comparisons with every number measured so far. v2 is a new file
(data/devset_c2_v2.json; the name is outside data/holdout_*.json on purpose: the loop's rule fingerprint covers
the acceptance files and v1, a research-only set must not change it). A new sentence is taken only when it is outside
the cosine limit of everything known (training sentences, templates, probes, both acceptance sets, v1) and of the
sentences taken before it, with the same model as tools/holdout_semantic.py; the draw is deterministic.

    python tools/research_devset_extend.py --out data/devset_c2_v2.json --report report.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import check_holdout_leak as lock  # noqa: E402
import research_devset  # noqa: E402

DATA = ROOT / "data"


def extend(base: list[dict], candidates: list[dict], model, per_intent: int, per_unknown: int, seed: str) -> tuple[list[dict], dict]:
    have = Counter(i["expected_intent"] for i in base)
    taken_text = {lock.normalise(i["text"]) for i in base}
    new: list[dict] = []
    drops: Counter[str] = Counter()
    short: dict[str, int] = {}
    for intent in sorted({i["expected_intent"] for i in base}):
        want = (per_unknown if intent == "unknown" else per_intent) - have[intent]
        got = 0
        for c in sorted((c for c in candidates if c["expected_intent"] == intent), key=lambda c: research_devset.rank(seed, c["text"])):
            if got >= want:
                break
            if lock.normalise(c["text"]) in taken_text:
                drops["already in the set"] += 1
                continue
            reason = model.near(c["text"])
            if reason:
                drops[reason] += 1
                continue
            model.add("semantic_candidate", [c["text"]])
            taken_text.add(lock.normalise(c["text"]))
            new.append({"text": c["text"], "expected_intent": intent, "origin": c.get("origin", "round 6")})
            got += 1
        if got < want:
            short[intent] = want - got
    return new, {"drops": dict(drops), "short_per_intent": short, "added": len(new), "added_per_intent": dict(Counter(n["expected_intent"] for n in new))}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--candidates", type=Path, default=DATA / "devset_candidates_c2_v2.json")
    p.add_argument("--max-cosine", type=float, default=0.85)
    p.add_argument("--seed", default="dev-c2-v2")
    args = p.parse_args(argv)
    import holdout_build as hb

    v1 = json.loads((DATA / "holdout_dev_c2.json").read_text(encoding="utf-8"))
    cands = json.loads(args.candidates.read_text(encoding="utf-8"))["items"]
    acceptance = [json.loads((DATA / f"holdout_{n}_c2.json").read_text(encoding="utf-8"))["items"] for n in ("decision", "shadow")]
    model = hb.Semantic(args.max_cosine)
    for kind, texts in hb.known_sentences().items():
        model.add(f"semantic_{kind}", texts)
    model.add("semantic_holdout", [i["text"] for items in acceptance for i in items])
    model.add("semantic_dev_v1", [i["text"] for i in v1["items"]])
    new, report = extend(v1["items"], cands, model, research_devset.PER_INTENT, research_devset.PER_UNKNOWN, args.seed)
    items = list(v1["items"]) + [{"id": f"c2d-{n:04d}", "set": "dev", **x} for n, x in enumerate(new, len(v1["items"]) + 1)]
    complete = not report["short_per_intent"]
    out = {"contract": 2, "complete": complete, "version": 2, "extends": "data/holdout_dev_c2.json (v1, unchanged)",
           "kind": "development set v2 for research; never an acceptance set, never training data",
           "description": "v1 plus sentences written on 04.12.2026 for the intents that were short, each outside the cosine limit "
                          f"{args.max_cosine} of everything known. Writers and assigners were the same language model; absolute accuracy "
                          "on it is internal, not independent. Numbers measured on v1 and on v2 are never put in one table.",
           "items": items}
    args.out.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    args.report.write_text(json.dumps({**report, "complete": complete, "items": len(items), "v1_items": len(v1["items"]),
                                       "per_intent_counts": dict(Counter(i["expected_intent"] for i in items))}, indent=1) + "\n", encoding="utf-8")
    print(f"development set v2: {len(items)} items ({report['added']} new), short {report['short_per_intent'] or 'none'}")
    return 0 if complete else 3


if __name__ == "__main__":
    sys.exit(main())
