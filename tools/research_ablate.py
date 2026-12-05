#!/usr/bin/env python3
"""Routing ablations of a trained MicroMoE from a Kaggle kernel output: fetch, verify (tools/research_import.py), then research/moe/ablate.py.

    python tools/research_ablate.py run --task T-301-micromoe-upcycling --out out --exp EXP-007 --label ablate-t301 --run 123 [--every 3]

A folder that fails a check is not measured. The result file carries the table of variants (accuracy, interval, seconds) and how each compares with the learned
routing; it never claims an effect that lies inside the interval of the learned value.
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
    r.add_argument("--every", type=int, default=3)
    a = p.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    doc: dict = {"experiment": a.exp, "label": a.label, "kind": "routing ablations of a trained MicroMoE on the development set (CPU runner, a subsample); not an acceptance result",
                 "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "workflow_run": a.run, "code_commit": os.environ.get("GITHUB_SHA"),
                 "task": a.own_task or a.task, "decision": None, "speed": None}

    def finish(code: int, **more) -> int:
        doc["ablation"] = more
        (a.out / f"{a.exp}_{a.label}_{a.run}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({k: v for k, v in more.items() if k in ("stage", "reason", "versus_learned")}, ensure_ascii=False))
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
        return finish(1, stage="verify", reason="verification failed" if not report["ok"] else f"a {report['kind']} adapter has no routing to ablate",
                      checks={c["name"]: c["status"] for c in report["checks"]})
    import ablate

    try:
        result = ablate.run(report["base"], folder / report["weights_dir"], ROOT / "data" / "holdout_dev_c2.json", a.every)
    except Exception as exc:  # noqa: BLE001  (the reason is the result)
        return finish(1, stage="ablate", reason=f"{type(exc).__name__}: {str(exc)[:300]}")
    return finish(0, stage="done", **result)


if __name__ == "__main__":
    sys.exit(main())
