#!/usr/bin/env python3
"""Does the training data come close to a question of the contract 2 development, reserve, decision or shadow sets?

tools/check_holdout_leak.py guards the contract 1 holdouts. The contract 2 sets are not in its list, and the first composed training file (04.12.2026,
tools/build_c2_deterministic.py) had candidates within 0.8 of their questions. This check closes that gap WITHOUT touching the existing lock: the same pair test
(find_leaks of check_holdout_leak: characters or words at or above the threshold, same sentence after filler words), the same threshold 0.8, against

    data/holdout_dev_c2.json  data/devset_c2_v2.json  data/devset_candidates_c2_v2.json
    data/holdout_reserve_c2.json  data/holdout_decision_c2.json  data/holdout_shadow_c2.json

The sets are read, never changed. The first run (cloud, 04.12.2026) found 92 pairs from 65 older training lines (teacher, partner and contract 1 files) next to 6 lines
of the composed file. The older lines stay in their files (history, fingerprints) and are listed in data/train/quarantine_c2_sets.json, which every loader and
every count honours (tools/quarantine.py): they are not trained on. A line of the composed file is never quarantined: the generator is fixed instead. Any pair
that is neither quarantined nor already fixed fails this check.

    python tools/check_c2_sets_leak.py                      # fail on pairs from lines that are not quarantined
    python tools/check_c2_sets_leak.py --write-quarantine   # list the lines of today's pairs (reviewed like data)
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
import quarantine  # noqa: E402

SETS = ["holdout_dev_c2.json", "devset_c2_v2.json", "devset_candidates_c2_v2.json", "holdout_reserve_c2.json", "holdout_decision_c2.json",
        "holdout_shadow_c2.json"]
THRESHOLD = lock.MAX_SIMILARITY
#: Files this repository generates from rules: a hit there is a generator bug and is never quarantined.
GENERATED_PREFIX = "vyvy_c2_det_"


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


def split_where(where: str) -> tuple[str, int]:
    name, _, no = where.rpartition(":")
    return name, int(no)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--write-quarantine", action="store_true")
    p.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    p.add_argument("--threshold", type=float, default=THRESHOLD)
    a = p.parse_args(argv)
    hold = load_sets()
    train = lock.load_train(sorted(lock.TRAIN_DIR.glob("*.jsonl")))
    leaks = find(train, hold, a.threshold, a.jobs)
    sets_of: dict[tuple[str, int], list[str]] = {}
    for k in leaks:
        sets_of.setdefault(split_where(k["train"]), []).append(k["holdout"])
    if a.write_quarantine:
        generated = [w for w in sets_of if w[0].startswith(GENERATED_PREFIX)]
        if generated:
            print(f"{len(generated)} line(s) of a generated file are near a set; fix the generator, they are not quarantined: {sorted(generated)[:5]}", file=sys.stderr)
        texts = {w: t for w, t in ((split_where(x), y) for x, y in train)}
        lines = [{"file": f, "line": n, "text_sha256": quarantine.text_sha(texts[(f, n)]), "sets": sorted(set(hs))}
                 for (f, n), hs in sorted(sets_of.items()) if not f.startswith(GENERATED_PREFIX)]
        quarantine.PATH.write_text(json.dumps({"note": "training lines within 0.8 of a question of a contract 2 evaluation set (check_c2_sets_leak.py, 04.12.2026): "
                                               "kept in their files, skipped by every loader and count (tools/quarantine.py)", "threshold": a.threshold, "sets": SETS,
                                               "lines": lines}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"quarantine written: {len(lines)} line(s) from {len(leaks)} pair(s); {len(train)} training lines against {len(hold)} questions")
        return 1 if generated else 0
    known = quarantine.load()
    bad = [k for k in leaks if split_where(k["train"]) not in known]
    print(f"{len(train)} training lines against {len(hold)} questions: {len(leaks)} pair(s) at or above {a.threshold}, "
          f"{len(leaks) - len(bad)} from quarantined lines, {len(bad)} from lines that are trained on")
    for leak in bad:
        print(f"  NEW {leak['train']} ~ {leak['holdout']} (chars {leak['chars']}, words {leak['words']})\n    train:   {leak['text']}\n    holdout: {leak['holdout_text']}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
