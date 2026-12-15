#!/usr/bin/env python3
"""Assemble the payload directory of one registry entry from workflow artifacts, without redundant copies.

Preset `qwen4`: if a verified loadable candidate exists it carries every kept weight byte (the ingest parts hold the same bytes under other names), so only the
candidate is stored, plus the expert statistics, the manifests and the reports (the evidence). Without a candidate the ingest parts themselves are stored.
Hard links are used where the filesystem allows it, so the payload needs no second copy on the runner's disk.

    python tools/model_store_payload.py qwen4 --parts parts --candidate candidate --reports reports --out payload
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path


def link(src: Path, dst: Path) -> None:
    """The payload is flat (Kaggle zips sub-directories): the former path becomes part of the name, 'a/b/c' -> 'a__b__c'."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def qwen4(parts: Path, candidate: Path | None, reports: Path | None, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    have_candidate = bool(candidate and (candidate / "model.safetensors.index.json").is_file())
    kept: list[str] = []
    if have_candidate:
        for f in sorted(candidate.rglob("*")):
            if f.is_file():
                link(f, out / ("candidate__" + f.relative_to(candidate).as_posix().replace("/", "__")))
                kept.append(f.name)
    for f in sorted(parts.rglob("*")):
        if not f.is_file():
            continue
        is_weight = f.name.endswith(".safetensors")
        if is_weight and have_candidate:
            continue
        if is_weight or f.suffix in (".npz", ".json"):
            link(f, out / ("ingest__" + f.name))
            kept.append(f.name)
    if reports and reports.exists():
        for f in sorted(reports.rglob("*.json")):
            link(f, out / ("reports__" + f.name))
            kept.append(f.name)
    return {"candidate_included": have_candidate, "files": len(kept)}


def router(src: Path, out: Path) -> dict:
    """The router candidate of one run: every file of the artifact, flat, prefixed `router__`."""
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    for f in sorted(src.rglob("*")):
        if f.is_file():
            link(f, out / ("router__" + f.relative_to(src).as_posix().replace("/", "__")))
            n += 1
    return {"files": n}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("preset", choices=["qwen4", "router"])
    p.add_argument("--parts", type=Path)
    p.add_argument("--src", type=Path)
    p.add_argument("--candidate", type=Path)
    p.add_argument("--reports", type=Path)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    if a.preset == "router":
        print(json.dumps(router(a.src, a.out)))
        return 0
    print(json.dumps(qwen4(a.parts, a.candidate, a.reports, a.out)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
