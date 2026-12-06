#!/usr/bin/env python3
"""The low-bit ladder of a trained MicroMoE from a kernel output (or a checked-in run): fetch, verify (tools/research_import.py), then research/moe/lowbit_ladder.py.

    python tools/research_lowbit.py run --task T-301-micromoe-upcycling --out out --exp EXP-007 --label lowbit-t301 --run 123 [--every 4]

A folder that fails a check is not measured. The result file carries one row per variant: effective bits of the rounded tensors (scales and masks included), bits and size of
the whole model, accuracy with its 95 % interval, and the points against the 16 bit model; it never claims a difference that lies inside the interval.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "research" / "moe"))

import research_import as ri  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--task", required=True)
    r.add_argument("--own-task", default="")
    r.add_argument("--work", type=Path, default=Path("kout"))
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--exp", required=True)
    r.add_argument("--label", required=True)
    r.add_argument("--run", required=True)
    r.add_argument("--every", type=int, default=0, help="every n-th development question; 0 = 4 for a model up to 0.6B parameters, 8 above")
    a = p.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    doc: dict = {"experiment": a.exp, "label": a.label, "kind": "low-bit ladder of a trained MicroMoE on the development set (fake quantisation, CPU runner, a subsample); not an acceptance result",
                 "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "workflow_run": a.run, "code_commit": os.environ.get("GITHUB_SHA"),
                 "task": a.own_task or a.task, "decision": None, "speed": None}

    def finish(code: int, **more) -> int:
        doc["lowbit"] = more
        (a.out / f"{a.exp}_{a.label}_{a.run}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({k: v for k, v in more.items() if k in ("stage", "reason", "minutes")}, ensure_ascii=False))
        return code

    source = ri.kernel_of(a.task)
    if source is None:
        return finish(2, stage="find", reason=f"no GPU result with a kernel for {a.task}")
    fetched = ri.fetch(source["kernel"], a.work)
    if not fetched["ok"]:
        return finish(1, stage="fetch", reason=fetched["stderr_tail"] or "nothing came back", kernel=source["kernel"])
    folder = ri.weights_folder(a.task, a.work)
    report = ri.verify(folder, source)
    if not report["ok"] or report["kind"] != "micromoe":
        return finish(1, stage="verify", reason="verification failed" if not report["ok"] else f"a {report['kind']} adapter has no experts to round",
                      checks={c["name"]: c["status"] for c in report["checks"]})
    import lowbit_ladder
    import time

    every = a.every or (4 if "0.5B" in report["base"] else 8)
    t0 = time.perf_counter()
    try:
        result = lowbit_ladder.run(report["base"], folder / report["weights_dir"], ROOT / "data" / "holdout_dev_c2.json", every)
    except Exception as exc:  # noqa: BLE001  (the reason is the result)
        return finish(1, stage="measure", reason=f"{type(exc).__name__}: {str(exc)[:300]}")
    return finish(0, stage="done", minutes=round((time.perf_counter() - t0) / 60, 1), **result)


if __name__ == "__main__":
    sys.exit(main())
