#!/usr/bin/env python3
"""Does the training data come close to a question of the contract 2 development, reserve, decision or shadow sets?

tools/check_holdout_leak.py guards the contract 1 holdouts. The contract 2 sets are not in its list, and the first composed training file (04.12.2026,
tools/build_c2_deterministic.py) had 52 candidates within 0.8 of one of their questions. This check closes that gap WITHOUT touching the existing lock:
the same pair test (find_leaks of check_holdout_leak: characters or words at or above the threshold, same sentence after filler words), the same
threshold 0.8, against these sets:

    data/holdout_dev_c2.json  data/devset_c2_v2.json  data/devset_candidates_c2_v2.json
    data/holdout_reserve_c2.json  data/holdout_decision_c2.json  data/holdout_shadow_c2.json

The sets are read, never changed. Older training lines may already sit close to a question; those pairs are listed in the baseline file
data/c2_sets_leak_baseline.json (training file, line, set id) and reported, so the check can be introduced without hiding anything. A pair that is not
in the baseline fails the check. A hit is dealt with by removing the training line from the generator or by regenerating it, never by editing a set.

    python tools/check_c2_sets_leak.py                      # fail on pairs that are not in the baseline
    python tools/check_c2_sets_leak.py --write-baseline     # record today's pairs (first run only; the file is reviewed like data)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import check_holdout_leak as lock  # noqa: E402

SETS = ["holdout_dev_c2.json", "devset_c2_v2.json", "devset_candidates_c2_v2.json", "holdout_reserve_c2.json", "holdout_decision_c2.json",
        "holdout_shadow_c2.json"]
BASELINE = ROOT / "data" / "c2_sets_leak_baseline.json"
THRESHOLD = lock.MAX_SIMILARITY


def load_sets() -> list[dict]:
    items = []
    for name in SETS:
        path = ROOT / "data" / name
        if path.exists():
            items += [{"id": f"{name}:{it.get('id', i)}", "text": it["text"]} for i, it in enumerate(json.loads(path.read_text(encoding="utf-8")).get("items", []))]
    return items


def _work(args: tuple) -> list[dict]:
    train, hold, threshold = args
    return lock.find_leaks(train, hold, threshold)


def find(train: list[tuple[str, str]], hold: list[dict], threshold: float = THRESHOLD, jobs: int = 1) -> list[dict]:
    if jobs <= 1 or len(train) < 2000:
        return lock.find_leaks(train, hold, threshold)
    size = max(500, len(train) // (jobs * 4))
    chunks = [(train[i:i + size], hold, threshold) for i in range(0, len(train), size)]
    with ProcessPoolExecutor(jobs) as pool:
        return [leak for part in pool.map(_work, chunks) for leak in part]


def pair_key(leak: dict) -> str:
    return f"{leak['train']}~{leak['holdout']}"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--write-baseline", action="store_true")
    p.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    p.add_argument("--threshold", type=float, default=THRESHOLD)
    a = p.parse_args(argv)
    hold = load_sets()
    train = lock.load_train(sorted(lock.TRAIN_DIR.glob("*.jsonl")))
    leaks = find(train, hold, a.threshold, a.jobs)
    keys = sorted(pair_key(k) for k in leaks)
    if a.write_baseline:
        BASELINE.write_text(json.dumps({"note": "pairs that existed when the check was introduced (04.12.2026); never extended afterwards without a review",
                                        "threshold": a.threshold, "sets": SETS, "pairs": keys}, indent=1) + "\n", encoding="utf-8")
        print(f"baseline written: {len(keys)} pair(s) from {len(train)} training lines against {len(hold)} questions")
        return 0
    known = set(json.loads(BASELINE.read_text(encoding="utf-8"))["pairs"]) if BASELINE.exists() else set()
    new = [k for k in leaks if pair_key(k) not in known]
    print(f"{len(train)} training lines against {len(hold)} questions: {len(leaks)} pair(s) at or above {a.threshold}, {len(leaks) - len(new)} in the baseline, {len(new)} new")
    for leak in new:
        print(f"  NEW {leak['train']} ~ {leak['holdout']} (chars {leak['chars']}, words {leak['words']})\n    train:   {leak['text']}\n    holdout: {leak['holdout_text']}", file=sys.stderr)
    return 1 if new else 0


if __name__ == "__main__":
    raise SystemExit(main())
