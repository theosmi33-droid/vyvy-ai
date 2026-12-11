#!/usr/bin/env python3
"""Reads the German part of the public MASSIVE data set (CC-BY-4.0, jsonl of the tar `amazon-massive-dataset-1.1`) and maps every utterance to a COARSE VYVY class by the fixed table
research/screening/massive_intent_map.json: which tool family the request belongs to, or that the product must decline or ignore it. Nothing is trained or changed here; the output is
(a) counts per class and partition (the size of an external check set), (b) the utterances as a jsonl file for the screening tools, (c) the license and attribution of the source.

The table was fixed from the intent NAMES alone, before looking at the utterances; the partition of MASSIVE is kept (train, dev, test), so the test part stays an independent external check.

    python tools/router_train/massive_import.py --jsonl de-DE.jsonl --out-dir out
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAP = ROOT / "research" / "screening" / "massive_intent_map.json"


def intent_table(spec: dict) -> dict[str, tuple[str, list[str]]]:
    """intent name -> (class, acceptable routes); an intent in two classes is a mistake of the table."""
    out: dict[str, tuple[str, list[str]]] = {}
    for cls, c in spec["classes"].items():
        for intent in c["intents"]:
            if intent in out:
                raise ValueError(f"Absicht in zwei Klassen: {intent}")
            out[intent] = (cls, list(c["expect"]))
    return out


def classify_rows(rows, table: dict) -> tuple[list[dict], Counter, set[str]]:
    mapped: list[dict] = []
    counts: Counter = Counter()
    unknown: set[str] = set()
    for r in rows:
        intent = r.get("intent")
        if intent not in table:
            unknown.add(str(intent))
            continue
        cls, expect = table[intent]
        part = str(r.get("partition", ""))
        counts[(cls, part)] += 1
        mapped.append({"id": r.get("id"), "partition": part, "intent": intent, "class": cls, "expect": expect, "utterance": r.get("utt", "")})
    return mapped, counts, unknown


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jsonl", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    a = ap.parse_args(argv)
    spec = json.loads(MAP.read_text(encoding="utf-8"))
    table = intent_table(spec)
    rows = [json.loads(line) for line in a.jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]
    locales = {r.get("locale") for r in rows}
    mapped, counts, unknown = classify_rows(rows, table)
    a.out_dir.mkdir(parents=True, exist_ok=True)
    with (a.out_dir / "massive_de.jsonl").open("w", encoding="utf-8") as f:
        for m in mapped:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    classes = sorted({c for c, _ in counts})
    report = {"source": spec["source"], "rows": len(rows), "locales": sorted(str(x) for x in locales), "mapped": len(mapped), "unknown_intents": sorted(unknown),
              "per_class_partition": {c: {p: counts[(c, p)] for p in ("train", "dev", "test")} for c in classes}}
    (a.out_dir / "massive_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if not unknown else 2


if __name__ == "__main__":
    sys.exit(main())
