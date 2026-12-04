#!/usr/bin/env python3
"""Join the pieces of one research measurement into one result file and one table row.

    python tools/research_result.py --exp EXP-101 --label NAME --cell cell.json --speed speed.json \
        --meta model_meta.json --machine machine.txt --data data/holdout_dev_c2.json --out result.json

Nothing is invented: a missing piece stays null. The result says what it is: a measurement on a
cloud runner, on the development set, with the commit of the code and the SHA-256 of the data.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

KIND = "runner measurement on the development set (not an office mini PC, not an acceptance result)"


def machine_info(text: str) -> dict:
    """lscpu text to the few facts a speed number needs."""
    def field(name: str) -> str | None:
        m = re.search(rf"^{name}:\s+(.+)$", text, re.M)
        return m.group(1).strip() if m else None

    flags = (field("Flags") or "").split()
    return {"cpu_model": field("Model name"), "logical_cpus": field(r"CPU\(s\)"), "threads_per_core": field(r"Thread\(s\) per core"),
            "avx2": "avx2" in flags, "avx512f": "avx512f" in flags, "avx512_vnni": "avx512_vnni" in flags,
            "amx": any(f.startswith("amx") for f in flags),
            "llama_cpp_python": field("llama_cpp_python"), "runtime_track": field("runtime_track")}


def load(path: Path | None):
    return json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else None


def build(*, exp: str, label: str, cell: dict | None, speed: dict | None, meta: dict | None, machine: dict,
          data_sha: str | None, commit: str | None, run: str | None, now: str) -> dict:
    return {"experiment": exp, "label": label, "kind": KIND, "measured_at": now, "workflow_run": run, "code_commit": commit,
            "data_sha256": data_sha, "model": meta, "machine": machine, "decision": cell, "speed": speed,
            "size_mb": None if not meta else round(meta["size_bytes"] / 1024 / 1024, 1)}


def row(r: dict) -> str:
    d, s = r.get("decision") or {}, (r.get("speed") or {}).get("median") or {}
    f = lambda v, u="": "n/a" if v is None else f"{v}{u}"  # noqa: E731
    acc = None if not d.get("measured") else f"{d['accuracy']:.1%}"
    return (f"| {r['label']} | {f(r['size_mb'], ' MB')} | {f(acc)} | {f(d.get('median_ms'), ' ms')} | {f(d.get('p95_ms'), ' ms')} "
            f"| {f(d.get('peak_gb'), ' GB')} | {f(s.get('generation_tokens_per_s'), ' t/s')} | {f(s.get('prompt_tokens_per_s'), ' t/s')} "
            f"| {f(s.get('first_token_ms'), ' ms')} | {f(s.get('chars_per_s'), ' ch/s')} |")


HEADER = ("| Model | File | Accuracy | Median | p95 | Peak RAM | Generation | Prompt | First token | Chars/s |\n"
          "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--exp", required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--cell", type=Path)
    p.add_argument("--speed", type=Path)
    p.add_argument("--meta", type=Path)
    p.add_argument("--machine", type=Path)
    p.add_argument("--data", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    machine = machine_info(args.machine.read_text(encoding="utf-8")) if args.machine and args.machine.exists() else {}
    data_sha = hashlib.sha256(args.data.read_bytes()).hexdigest() if args.data and args.data.exists() else None
    r = build(exp=args.exp, label=args.label, cell=load(args.cell), speed=load(args.speed), meta=load(args.meta),
              machine=machine, data_sha=data_sha, commit=os.environ.get("GITHUB_SHA"), run=os.environ.get("GITHUB_RUN_ID"),
              now=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    args.out.write_text(json.dumps(r, indent=1) + "\n", encoding="utf-8")
    print(HEADER)
    print(row(r))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
