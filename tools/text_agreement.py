#!/usr/bin/env python3
"""How much do the answers of two engine runs agree? (E-127/E-128) Reads the reports of tools/engine_pair.py, takes the texts of the same turn of two engines, and counts exact matches and the common prefix.

    python tools/text_agreement.py --report pair.json --a llama --b litert --out agreement.json

Greedy decoding with the same prompts: a perfect copy of the weights would agree completely; a difference is a difference of weights, quantisation, operators or template, in this order of suspicion
unknown. The metric says HOW MUCH they differ, never WHICH is better: quality is judged by the suites.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def common_prefix(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def agreement(texts_a: list[list[str]], texts_b: list[list[str]]) -> dict:
    """texts_x[run][turn]; the runs of both engines are paired by position."""
    rows = []
    for ra, rb in zip(texts_a, texts_b):
        for i, (x, y) in enumerate(zip(ra, rb)):
            rows.append({"turn": i + 1, "exact": x == y, "prefix_chars": common_prefix(x, y), "len_a": len(x), "len_b": len(y), "prefix_share": round(common_prefix(x, y) / max(len(x), len(y), 1), 3)})
    exact = sum(r["exact"] for r in rows)
    return {"pairs": len(rows), "exact": exact, "mean_prefix_share": round(sum(r["prefix_share"] for r in rows) / max(len(rows), 1), 3), "rows": rows}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", required=True, type=Path)
    ap.add_argument("--a", required=True)
    ap.add_argument("--b", required=True)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args(argv)
    d = json.loads(a.report.read_text(encoding="utf-8"))

    def texts(name: str) -> list[list[str]]:
        runs = d["runs"][name]["warm"]
        return [[t["text"] for t in r["result"].get("turns", [])] for r in runs if r["result"].get("turns")]

    rep = agreement(texts(a.a), texts(a.b))
    rep.update({"a": a.a, "b": a.b})
    a.out.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: rep[k] for k in ("a", "b", "pairs", "exact", "mean_prefix_share")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
