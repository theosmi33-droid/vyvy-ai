#!/usr/bin/env python3
"""Decisions of the training collector: which dispatched entries of research/training_plan.json have a finished Kaggle kernel, and what happens next. The Kaggle calls and the workflow starts are done by the workflow
(router-collect.yml); this module holds the pure parts so that they can be tested: reading the status text of the Kaggle CLI, choosing the entries to look at, and the inputs of the collect run.

    python tools/training_collect.py candidates [--plan P] [--min-age-min 20]     JSON list of {id, kernel_slug, base, base_rev, slug}
    python tools/training_collect.py status "<text of kaggle kernels status>"     complete | failed | running
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAN = ROOT / "research" / "training_plan.json"


def classify_status(text: str) -> str:
    """complete, failed (error, cancelled, failed) or running; an unreadable text counts as running (nothing is collected or given up on a guess)."""
    low = text.lower()
    if "complete" in low:
        return "complete"
    if any(w in low for w in ("error", "cancel", "failed")):
        return "failed"
    return "running"


def candidates(plan: dict, now: dt.datetime, min_age_min: int = 20) -> list[dict]:
    """Entries of router-train.yml marked `dispatched` for at least `min_age_min` minutes (the start workflow needs time to push the kernel); one slug per entry."""
    out = []
    for e in plan["entries"]:
        if e.get("status") != "dispatched" or e.get("workflow") != "router-train.yml":
            continue
        starts = [h for h in e.get("history", []) if h.get("status") == "dispatched"]
        if not starts:
            continue
        at = dt.datetime.fromisoformat(starts[-1]["at"].replace("Z", "+00:00"))
        if (now - at).total_seconds() < min_age_min * 60:
            continue
        inp = e.get("inputs") or {}
        out.append({"id": e["id"], "slug": inp.get("slug", ""), "base": inp.get("base", ""), "base_rev": inp.get("base_rev", "")})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("candidates")
    c.add_argument("--plan", type=Path, default=PLAN)
    c.add_argument("--min-age-min", type=int, default=20)
    s = sub.add_parser("status")
    s.add_argument("text")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        print(classify_status(a.text))
        return 0
    print(json.dumps(candidates(json.loads(a.plan.read_text(encoding="utf-8")), dt.datetime.now(dt.timezone.utc), a.min_age_min), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
