#!/usr/bin/env python3
"""Does the training data name every intent of the current contract? A GPU run must not start without it.

On 04.12.2026 the first contract 2 adapter (vyvy-1.5b-d42029b0f, 105 GPU minutes) was trained on
the contract 1 lines plus the rule-based relabelling: 6 of the 25 intents had no line at all
and 10 more fewer than 30. The adapter answered "unknown" for them and was rejected
(bench-lora run 47282437032). The teacher synthesis that writes the missing lines was still
running. This check is an extra condition on top of the loop lock (tools/loop_guard.py), never a
replacement: plan_train.py and the Collect scheduler apply both.

    python tools/train_coverage.py            # counts per intent, exit 0 when every intent has enough lines
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "runner"))
sys.path.insert(0, str(ROOT / "tools"))

import bench  # noqa: E402
import quarantine as quarantine_lines  # noqa: E402
import relabel_v2  # noqa: E402

#: Lines an intent needs in the training data (as contract 2 reads them) before a GPU run starts.
MIN_PER_INTENT = 30


def normalise(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.casefold()).split())


def counts(folder: Path, overlay: dict | None = None) -> Counter:
    """Distinct sentences per intent as contract 2 reads them: the same sentence twice counts once."""
    overlay = relabel_v2.load() if overlay is None else overlay
    quarantine = quarantine_lines.load(folder / quarantine_lines.PATH.name)
    seen: dict[str, set[str]] = {}
    for path in sorted(folder.glob("*.jsonl")):
        for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.strip():
                if quarantine_lines.excluded(quarantine, path.name, no, json.loads(line)):
                    continue  # near a contract 2 evaluation set: not trained on, so not counted
                r = relabel_v2.apply(overlay, path.name, no, json.loads(line))
                seen.setdefault(r.get("intent"), set()).add(normalise(r.get("text", "")))
    return Counter({k: len(v) for k, v in seen.items()})


def check(folder: Path = ROOT / "data" / "train", minimum: int = MIN_PER_INTENT, overlay: dict | None = None,
          intents: tuple[str, ...] | None = None) -> tuple[bool, str]:
    intents = intents or tuple(bench.grammar_intents(bench.DEFAULT_GRAMMAR.read_text(encoding="utf-8")))
    have = counts(folder, overlay)
    short = {i: have.get(i, 0) for i in intents if i != "unknown" and have.get(i, 0) < minimum}
    if short:
        worst = ", ".join(f"{i} {n}" for i, n in sorted(short.items(), key=lambda x: x[1])[:6])
        return False, (f"training data covers {len(intents) - 1 - len(short)} of {len(intents) - 1} intents with at least {minimum} distinct lines; "
                       f"short: {worst}{' ...' if len(short) > 6 else ''}; the teacher synthesis comes first")
    return True, f"every intent has at least {minimum} training lines"


def main() -> int:
    ok, why = check()
    have = counts(ROOT / "data" / "train")
    for i, n in sorted(have.items(), key=lambda x: x[1]):
        print(f"{str(i):28}{n}")
    print(("OK: " if ok else "NOT READY: ") + why)
    return 0 if ok else 3


if __name__ == "__main__":
    sys.exit(main())
