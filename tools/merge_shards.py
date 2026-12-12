#!/usr/bin/env python3
"""Merges the result files of the shards of one suite (each file maps case id to the records of the case, as written by `python -m vyvy_core.cases --shard i/k`) into one file per suite and prints the totals. A case id
that appears in two shards is an error (the shards must not overlap); a missing shard is reported by its count, never silently completed.

    python tools/merge_shards.py shards/ --out merged/ [--expect-shards 3]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

NAME = re.compile(r"^cases-(?P<suite>[a-z_0-9]+)-(?P<i>\d+)\.json$")


def merge(files: list[Path]) -> dict[str, dict]:
    """suite -> {"cases": merged, "shards": [indices], "duplicates": [ids]}"""
    out: dict[str, dict] = defaultdict(lambda: {"cases": {}, "shards": [], "duplicates": []})
    for f in sorted(files):
        m = NAME.match(f.name)
        if not m:
            continue
        s = out[m["suite"]]
        s["shards"].append(int(m["i"]))
        for cid, recs in json.loads(f.read_text(encoding="utf-8")).items():
            if cid in s["cases"]:
                s["duplicates"].append(cid)
            s["cases"][cid] = recs
    return dict(out)


def totals(cases: dict) -> dict:
    n = ok = crit = 0
    for recs in cases.values():
        r = recs[-1] if isinstance(recs, list) else recs
        n += 1
        ok += bool(r.get("ok"))
        crit += bool(r.get("critical"))
    return {"cases": n, "ok": ok, "critical": crit}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("src", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--expect-shards", type=int, default=0)
    a = ap.parse_args(argv)
    res = merge(list(a.src.rglob("cases-*.json")))
    a.out.mkdir(parents=True, exist_ok=True)
    bad = False
    for suite, s in sorted(res.items()):
        (a.out / f"cases-{suite}.json").write_text(json.dumps(s["cases"], ensure_ascii=False, indent=1), encoding="utf-8")
        t = totals(s["cases"])
        missing = a.expect_shards and len(set(s["shards"])) != a.expect_shards
        bad |= bool(s["duplicates"]) or bool(missing)
        print(f"{suite:16s} {t['ok']}/{t['cases']} kritisch {t['critical']}  Teilmengen {sorted(set(s['shards']))}" + (f"  DOPPELT {s['duplicates'][:3]}" if s["duplicates"] else "") + ("  TEILMENGEN FEHLEN" if missing else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
